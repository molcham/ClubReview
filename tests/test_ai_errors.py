import json

import pytest
import requests

from club.services import evidence as ev


@pytest.fixture
def post(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("AI_MODE", "text")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    return dict(
        title="1주차",
        author="테스트",
        body="테스트 본문",
        board="task",
        assets=[],
        warnings=[],
    )


@pytest.mark.parametrize(
    ("status", "code", "hint"),
    [
        (401, "invalid_api_key", "API 키"),
        (403, "insufficient_permissions", "키 권한"),
        (404, "model_not_found", "OPENAI_MODEL"),
        (429, "insufficient_quota", "크레딧"),
        (429, "credit_balance_exhausted", "크레딧"),
        (429, "rate_limit_exceeded", "호출 한도"),
        (400, "invalid_image", "이미지"),
        (500, None, "서버 오류"),
    ],
)
def test_analysis_reports_http_failure_without_raw_api_text(
    post, monkeypatch, status, code, hint
):
    response = requests.Response()
    response.status_code = status
    response.url = "https://api.openai.com/v1/chat/completions"
    response._content = json.dumps(
        {"error": {"message": "secret-API-response", "code": code}}
    ).encode()
    monkeypatch.setattr(ev.requests, "post", lambda *args, **kwargs: response)

    with pytest.raises(ev.AIAnalysisError, match=f"HTTP {status}.*{hint}") as exc:
        ev.analyze(post)
    assert "secret-API-response" not in str(exc.value)


def test_analysis_handles_model_returning_no_result(post, monkeypatch):
    response = requests.Response()
    response.status_code = 200
    response._content = b'{"choices":[{"message":{"content":null}}]}'
    monkeypatch.setattr(ev.requests, "post", lambda *args, **kwargs: response)
    with pytest.raises(ev.AIAnalysisError, match="분석 결과를 반환하지 않았습니다"):
        ev.analyze(post)


def test_successful_analysis_returns_existing_result_shape(post, monkeypatch):
    response = requests.Response()
    response.status_code = 200
    result = dict(summary="테스트", names=[], week=1, people=None, caution="")
    response._content = json.dumps(
        {"choices": [{"message": {"content": json.dumps(result)}}]}
    ).encode()
    monkeypatch.setattr(ev.requests, "post", lambda *args, **kwargs: response)
    assert ev.analyze(post) == dict(result, mode="text")


def test_baze_sends_only_baze_key_to_gateway(post, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "baze")
    monkeypatch.setenv("BAZE_API_KEY", "test-baze-key")
    monkeypatch.setenv("BAZE_MODEL", "test-baze-model")
    result = dict(summary="테스트", names=[], week=1, people=None, caution="")

    def send(url, **kwargs):
        assert url == "https://factchat-cloud.mindlogic.ai/v1/gateway/chat/completions/"
        assert kwargs["headers"]["Authorization"] == "Bearer test-baze-key"
        assert not kwargs["allow_redirects"]
        payload = kwargs["json"]
        assert payload["model"] == "test-baze-model"
        assert payload["response_format"]["type"] == "json_schema"
        assert "store" not in payload
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(
            {"choices": [{"message": {"content": json.dumps(result)}}]}
        ).encode()
        return response

    monkeypatch.setattr(ev.requests, "post", send)
    assert ev.analyze(post) == dict(result, mode="text")


def test_baze_requires_its_own_credentials_without_falling_back(post, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "baze")
    monkeypatch.delenv("BAZE_API_KEY", raising=False)
    with pytest.raises(ev.AIAnalysisError, match="BAZE_API_KEY"):
        ev.analyze(post)
    monkeypatch.setenv("BAZE_API_KEY", "test-baze-key")
    monkeypatch.delenv("BAZE_MODEL", raising=False)
    with pytest.raises(ev.AIAnalysisError, match="BAZE_MODEL"):
        ev.analyze(post)


@pytest.mark.parametrize("configured", [True, False])
def test_dashboard_exposes_baze_action_or_missing_setting(post, monkeypatch, configured):
    from streamlit.testing.v1 import AppTest

    from club import config
    from club.integrations import sheets
    from club.repositories import storage

    monkeypatch.setenv("ADMIN_PASSWORD", "test-password")
    monkeypatch.setenv("READ_ONLY", "0")
    monkeypatch.setenv("REMOTE_UI", "1")
    monkeypatch.setenv("AI_PROVIDER", "baze")
    monkeypatch.setenv("BAZE_API_KEY", "test-baze-key")
    monkeypatch.delenv("OPENAI_API_KEY")
    if configured:
        monkeypatch.setenv("BAZE_MODEL", "test-baze-model")
    else:
        monkeypatch.delenv("BAZE_MODEL", raising=False)

    monkeypatch.setattr(config, "MODE", "live")
    monkeypatch.setattr(sheets, "client", lambda: None)
    monkeypatch.setattr(storage, "posts", lambda: [])
    monkeypatch.setattr(
        storage, "crawl_summary", lambda: dict(last_attempt=None, last_success=None)
    )
    app = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=20)
    app.session_state["auth"] = True
    app.session_state["ready"] = True
    app.run()

    assert not app.exception and not app.error
    assert any("전송 및 분석" in b.label for b in app.button) == configured
    assert any("BAZE_MODEL" in w.value for w in app.warning) != configured
