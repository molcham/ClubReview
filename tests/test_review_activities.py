from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from club import config
from club.config import ReviewError
from club.integrations import sheets
from club.repositories import storage as db
from club.services import review


def test_weekly_records_and_mentor_detail_offer_only_supported_activities(monkeypatch):
    post = dict(
        id="mentor-1",
        board="mentor",
        title="친바 안내가 포함된 1주차 멘토멘티",
        author="테스터",
        date="2026.12.14",
        body="출석: 김모비",
        assets=[],
        warnings=[],
        ai={},
        note="",
        stage="open",
        url="",
        rev="r1",
    )
    monkeypatch.setenv("ADMIN_PASSWORD", "test-password")
    monkeypatch.setenv("READ_ONLY", "0")
    monkeypatch.setenv("REMOTE_UI", "1")
    monkeypatch.setenv("AI_MODE", "off")
    monkeypatch.setattr(config, "MODE", "live")
    monkeypatch.setattr(config, "SINK", "google")
    monkeypatch.setattr(db, "posts", lambda: [post])
    monkeypatch.setattr(db, "crawl_summary", lambda: dict(last_attempt=None, last_success=None))
    monkeypatch.setattr(sheets, "client", lambda: None)
    monkeypatch.setattr(
        sheets, "grid", lambda *args: {"김모비": [(f"{col}3", None) for col in "CDEFGHI"]}
    )
    app = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=20)
    app.session_state["auth"] = True
    app.session_state["ready"] = True
    app.run()
    app.radio[0].set_value("주차별 기록").run()
    assert not app.error
    assert app.selectbox[0].options == ["과제 제출", "기술 스터디", "멘토멘티 출결"]
    app.radio[0].set_value("인증 게시글").run()
    app.button(key="card_mentor-1").click().run()
    assert not app.error
    assert not any(s.label == "기록 종류" for s in app.selectbox)
    assert any("멘토멘티" in str(m.value) and "1주차" in str(m.value) for m in app.markdown)


def test_legacy_buddy_approval_is_blocked_and_old_pending_can_be_released(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(db, "DB", "")
    monkeypatch.setattr(db, "HOME", tmp_path)
    db.init()
    target = Mock()
    with pytest.raises(ReviewError):
        review.approve(target, None, "buddy", 1, {"김모비": 1}, "담당자", "증빙")
    with db.transaction() as q:
        eid = db.event(q, "", "pending", dict(kind="buddy", title="이전 활동"))
    sync = Mock()
    monkeypatch.setattr(sheets, "sync", sync)
    with pytest.raises(ReviewError, match="이전 활동"):
        review.retry(target, eid)
    sync.assert_not_called()
    review.release(eid, "담당자", "기존 시트 확인")
    assert db.history()[0]["stage"] == "released"
    assert db.history()[0]["kind"] == "buddy"
