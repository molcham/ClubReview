"""Persistent authentication incidents, shared by scheduled and manual runs."""

import os

import requests

from club.config import SPACE
from club.repositories import storage as db


def auth_incident(auth_failed, recovered, run_id):
    with db.transaction() as q:
        row = q(
            "SELECT active,notified,incident FROM crawl_alerts WHERE space=? AND kind=?",
            SPACE,
            "naver_auth",
        ).fetchone()
        if not auth_failed:
            # Unknown/network/permission failures are not proof that login recovered.
            if recovered:
                q(
                    "UPDATE crawl_alerts SET active=0,notified=0 WHERE space=? AND kind=?",
                    SPACE,
                    "naver_auth",
                )
            return "recovered" if recovered else "unchanged"
        if not row or not row[0]:
            row = (1, 0, run_id)
            q(
                "INSERT INTO crawl_alerts VALUES(?,?,?,?,?) ON CONFLICT(space,kind) "
                "DO UPDATE SET active=1,notified=0,incident=excluded.incident",
                SPACE,
                "naver_auth",
                1,
                0,
                run_id,
            )
        if row[1]:
            return "suppressed"
        channel = os.getenv("NOTIFY_CHANNEL", "none")
        if channel == "none":
            return "disabled"
        url = os.getenv("NOTIFY_WEBHOOK_URL", "")
        if channel not in ("webhook", "slack") or not url.startswith("https://"):
            return "config_error"
        message = (
            "ClubReview: 네이버 로그인 만료 또는 추가 인증이 확인되었습니다. "
            "로컬에서 python -m club.crawl login으로 직접 로그인한 뒤 "
            "배포 시크릿을 교체하고 수동 실행하세요. 운영 문서: docs/사용설명서.md"
        )
        payload = (
            {"text": message}
            if channel == "slack"
            else {
                "event": "naver_auth_required",
                "incident_id": row[2],
                "run_id": run_id,
                "message": message,
            }
        )
        try:
            response = requests.post(
                url,
                json=payload,
                headers={"Idempotency-Key": row[2]},
                timeout=10,
                allow_redirects=False,
            )
            if not 200 <= response.status_code < 300:
                return "delivery_failed"
        except requests.RequestException:
            return "delivery_failed"
        q("UPDATE crawl_alerts SET notified=1 WHERE space=? AND kind=?", SPACE, "naver_auth")
        return "sent"
