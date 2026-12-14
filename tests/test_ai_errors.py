import json

import pytest
import requests

from club import evidence as ev


@pytest.fixture
def post(monkeypatch):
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
        (404, "model_not_found", "설정한 모델"),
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
