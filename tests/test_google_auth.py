import json
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
from dotenv import dotenv_values
from google.auth.exceptions import DefaultCredentialsError
from google.auth.transport.requests import AuthorizedSession

from club.config import ReviewError
from club.integrations import google_auth as auth
from club.integrations import sheets


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "ROOT", tmp_path)
    monkeypatch.setattr(auth, "PRIVATE", tmp_path / "private")
    for variable in (
        "GOOGLE_AUTH_MODE",
        "GOOGLE_SERVICE_JSON",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "GOOGLE_OAUTH_CLIENT_FILE",
        "GOOGLE_OAUTH_TOKEN_FILE",
        "REMOTE_UI",
    ):
        monkeypatch.delenv(variable, raising=False)


def token(expired=False):
    return dict(
        token="old-access",
        refresh_token="local-refresh-secret",
        client_id="client.apps.googleusercontent.com",
        client_secret="client-secret",
        token_uri="https://oauth2.googleapis.com/token",
        scopes=auth.SCOPES,
        expiry=(datetime.now(timezone.utc) + timedelta(hours=-1 if expired else 1)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
    )


def test_user_oauth_loads_and_refreshes_without_service_account_key(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_AUTH_MODE", "oauth")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "missing-service.json")
    path = tmp_path / "private/google-token.json"
    auth.save_token(path, json.dumps(token(expired=True)))
    credentials = auth.credentials()
    session = AuthorizedSession(credentials)
    # Let google-auth perform a real OAuth token refresh against a mock transport.
    response = Mock(
        status=200,
        data=json.dumps(
            {
                "access_token": "new-access",
                "expires_in": 3600,
                "token_type": "Bearer",
                "scope": auth.SCOPES[0],
            }
        ).encode(),
    )
    request = Mock(return_value=response)
    headers = {}
    session.credentials.before_request(request, "GET", "https://sheets.googleapis.com", headers)
    assert headers["authorization"] == "Bearer new-access"
    assert request.call_count == 1
    assert credentials.refresh_token == "local-refresh-secret"
    assert path.stat().st_mode & 0o777 == 0o600


def test_service_account_contract_preserved(monkeypatch):
    from google.oauth2.service_account import Credentials

    monkeypatch.setenv("GOOGLE_SERVICE_JSON", '{"type":"service_account"}')
    loader = Mock(return_value=object())
    monkeypatch.setattr(Credentials, "from_service_account_info", loader)
    result = auth.credentials()
    assert result is loader.return_value
    loader.assert_called_once_with({"type": "service_account"}, scopes=auth.SCOPES)


def test_adc_uses_approved_default_provider(monkeypatch):
    import google.auth

    monkeypatch.setenv("GOOGLE_AUTH_MODE", "adc")
    supplied = object()
    provider = Mock(return_value=(supplied, "project"))
    monkeypatch.setattr(google.auth, "default", provider)
    assert auth.credentials() is supplied
    provider.assert_called_once_with(scopes=auth.SCOPES)
    provider.side_effect = DefaultCredentialsError("credential-secret")
    with pytest.raises(ReviewError) as error:
        auth.credentials()
    assert "credential-secret" not in str(error.value)


def test_remote_deployment_does_not_use_local_user_tokens(monkeypatch):
    monkeypatch.setenv("GOOGLE_AUTH_MODE", "oauth")
    monkeypatch.setenv("REMOTE_UI", "1")
    with pytest.raises(ReviewError, match="로컬 검증용"):
        auth.credentials()
    with pytest.raises(ReviewError, match="로컬 PC"):
        auth.login()


def test_missing_or_invalid_token_gives_action_without_leaking(tmp_path, monkeypatch):
    monkeypatch.setenv("GOOGLE_AUTH_MODE", "oauth")
    for raw in (None, "oauth-secret-is-invalid"):
        if raw:
            auth.save_token(tmp_path / "private/google-token.json", raw)
        with pytest.raises(ReviewError, match="club.google_auth login") as error:
            auth.credentials()
        assert "oauth-secret-is-invalid" not in str(error.value)


def test_browser_login_saves_securely_and_selects_oauth(tmp_path, monkeypatch, capsys):
    from google_auth_oauthlib.flow import InstalledAppFlow

    client_path = tmp_path / "private/google-client.json"
    client_path.parent.mkdir()
    client_path.write_text(
        json.dumps(
            {
                "installed": {
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
        )
    )
    env = tmp_path / ".env"
    env.write_text("MODE=live\nGOOGLE_AUTH_MODE=service_account\n")
    credential = Mock(
        refresh_token="refresh-secret",
        has_scopes=Mock(return_value=True),
        to_json=Mock(return_value=json.dumps(token())),
    )
    flow = Mock(run_local_server=Mock(return_value=credential))
    builder = Mock(return_value=flow)
    monkeypatch.setattr(InstalledAppFlow, "from_client_config", builder)
    auth.login()
    path = tmp_path / "private/google-token.json"
    assert json.loads(path.read_text())["refresh_token"] == "local-refresh-secret"
    assert path.stat().st_mode & 0o777 == 0o600
    assert env.stat().st_mode & 0o777 == 0o600
    assert dotenv_values(env)["GOOGLE_AUTH_MODE"] == "oauth"
    assert dotenv_values(env)["MODE"] == "live"
    assert builder.call_args.kwargs["autogenerate_code_verifier"]
    params = flow.run_local_server.call_args.kwargs
    assert params["host"] == "127.0.0.1" and params["port"] == 0
    assert "{url}" not in params["authorization_prompt_message"]
    assert "refresh-secret" not in capsys.readouterr().out


def test_sheets_uses_selected_credentials_without_starting_browser(monkeypatch):
    monkeypatch.setattr(sheets, "IDS", {k: "a" * 25 for k in ("task", "study", "members")})
    credentials = Mock()
    monkeypatch.setattr(auth, "credentials", Mock(return_value=credentials))
    session = sheets.Google().http
    assert session.credentials is credentials


def test_oauth_failure_prints_no_callback_or_token(monkeypatch, capsys):
    monkeypatch.setattr(
        auth, "login", Mock(side_effect=RuntimeError("https://localhost/?code=secret-token"))
    )
    monkeypatch.setattr("sys.argv", ["club.google_auth", "login"])
    assert auth.main() == 1
    assert "secret-token" not in capsys.readouterr().out


def test_login_does_not_log_callback_code_even_when_info_is_enabled(
    tmp_path, monkeypatch, caplog
):
    import logging

    from google_auth_oauthlib.flow import InstalledAppFlow

    path = tmp_path / "private/google-client.json"
    path.parent.mkdir()
    path.write_text(
        json.dumps(
            {
                "installed": {
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                }
            }
        )
    )
    credential = Mock(
        refresh_token="refresh",
        has_scopes=Mock(return_value=True),
        to_json=Mock(return_value=json.dumps(token())),
    )

    def callback(**kwargs):
        logging.getLogger("google_auth_oauthlib.flow").info("GET /?code=private-callback-code")
        return credential

    monkeypatch.setattr(
        InstalledAppFlow,
        "from_client_config",
        Mock(return_value=Mock(run_local_server=callback)),
    )
    caplog.set_level(logging.INFO)
    prior = logging.root.manager.disable
    auth.login()
    assert "private-callback-code" not in caplog.text
    assert logging.root.manager.disable == prior
