from unittest.mock import Mock

from streamlit.testing.v1 import AppTest

from club import config
from club.integrations import sheets
from club.repositories import storage as db
from club.services import evidence
from club.ui.settings import load_ui_settings


def test_ui_settings_follow_current_environment(monkeypatch):
    monkeypatch.setattr(config, "SINK", "google")
    monkeypatch.setenv("READ_ONLY", "0")
    monkeypatch.setenv("AI_MODE", "text")
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    settings = load_ui_settings()

    assert settings.destination == "Google Sheets"
    assert settings.ai_ready

    monkeypatch.setenv("READ_ONLY", "1")
    monkeypatch.setattr(config, "SINK", "local")
    current = load_ui_settings()
    assert current.destination == "로컬 Excel"
    assert current.read_only and not current.ai_ready
    assert settings.ai_ready


def test_read_only_dashboard_never_initializes_write_services(monkeypatch):
    post = dict(
        id="test-post",
        board="task",
        title="1주차 과제",
        author="테스터",
        date="2026.12.14",
        body="제출 인증",
        assets=[],
        warnings=[],
        ai={},
        note="",
        stage="open",
        url="",
        rev="r1",
    )
    monkeypatch.setattr(config, "MODE", "live")
    monkeypatch.setattr(config, "SINK", "google")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-password")
    monkeypatch.setenv("READ_ONLY", "1")
    monkeypatch.setenv("AI_MODE", "vision")
    sheet_client = Mock(side_effect=AssertionError("read-only accessed Sheets"))
    init = Mock(side_effect=AssertionError("read-only initialized DB"))
    analyze = Mock(side_effect=AssertionError("read-only requested AI"))
    monkeypatch.setattr(sheets, "client", sheet_client)
    monkeypatch.setattr(db, "init", init)
    monkeypatch.setattr(evidence, "analyze", analyze)
    monkeypatch.setattr(db, "posts", lambda: [post])
    monkeypatch.setattr(db, "crawl_summary", lambda: dict(last_attempt=None, last_success=None))

    app = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=20).run()
    assert not app.exception
    assert not app.radio
    app.session_state["auth"] = True
    app.run()
    assert app.radio[0].options == ["인증 게시글"]
    app.button(key="card_test-post").click().run()
    assert not app.exception and not app.error
    assert any("읽기 전용" in info.value for info in app.info)
    assert all("반영" not in button.label for button in app.button)
    sheet_client.assert_not_called()
    init.assert_not_called()
    analyze.assert_not_called()
