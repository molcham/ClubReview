import json

from club.config import SPACE, TABS, TEAM, ReviewError, roster
from club.integrations import sheets
from club.repositories import storage as db


def approve(s, p, kind, week, marks, actor, note="", preview=None):
    if (
        kind not in TABS
        or type(week) is not int
        or not 1 <= week <= 7
        or not actor.strip()
        or not marks
    ):
        raise ReviewError("담당자, 주차와 대상을 확인하세요.")
    if any(
        n not in roster(kind) or type(v) is not int or v not in (0, 1) for n, v in marks.items()
    ):
        raise ReviewError("대상 또는 값 오류")
    if kind == "mentor" and len({TEAM[n] for n in marks}) > 1:
        raise ReviewError("한 조씩 확인하세요.")
    if p and kind != p["board"]:
        raise ReviewError("게시판과 기록 종류가 다릅니다.")
    if not p and not note.strip():
        raise ReviewError("직접 입력 근거가 필요합니다.")
    pid = p["id"] if p else ""
    with db.transaction() as q:
        if p:
            db.ensure_current(q, p)
        sheets.check_members(s)
        rows = sheets.plan(s, kind, week, marks)
        if preview is not None and preview != rows:
            raise ReviewError("시트가 변경되었습니다. 다시 확인하세요.")
        sheets.check_conflicts(rows)
        detail = dict(
            kind=kind,
            week=week,
            marks=marks,
            rows=rows,
            actor=actor,
            note=note,
            title=p["title"] if p else "직접 입력",
            url=p["url"] if p else "",
            revision=p["rev"] if p else "",
        )
        eid = db.event(q, pid, "pending", detail)
        if p:
            q("UPDATE posts SET stage='pending' WHERE space=? AND id=?", SPACE, pid)
    retry(s, eid)
    return eid


def retry(s, eid):
    with db.transaction() as q:
        row = q(
            "SELECT post,detail FROM events WHERE space=? AND id=? AND stage='pending'",
            SPACE,
            eid,
        ).fetchone()
        if not row:
            return
        pid, raw = row
        d = json.loads(raw)
        if d["kind"] not in TABS:
            raise ReviewError(
                "이전 활동의 전송 대기 건입니다. 시트와 이력을 확인한 뒤 대기를 해제하세요."
            )
        sheets.sync(s, d)
        d["verified"] = db.now()
        q("UPDATE events SET stage='done',detail=? WHERE id=?", db.dump(d), eid)
        if pid:
            q(
                "UPDATE posts SET stage='done',note=? WHERE space=? AND id=?",
                d["note"],
                SPACE,
                pid,
            )


def release(eid, actor, reason):
    if not reason.strip():
        raise ReviewError("실제 시트 확인 결과를 적어주세요.")
    with db.transaction() as q:
        row = q(
            "SELECT post,detail FROM events WHERE space=? AND id=? AND stage='pending'",
            SPACE,
            eid,
        ).fetchone()
        if not row:
            return
        pid, raw = row
        d = dict(json.loads(raw), release_by=actor, reason=reason)
        q("UPDATE events SET stage='released',detail=? WHERE id=?", db.dump(d), eid)
        if pid:
            q(
                "UPDATE posts SET stage='hold',note=? WHERE space=? AND id=?",
                reason,
                SPACE,
                pid,
            )
