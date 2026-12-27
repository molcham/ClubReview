"""Google credentials: service account, local user OAuth, or platform ADC.

Browser login is explicit and local only. A scheduled crawl never imports this module.
"""

import argparse
import json
import logging
import os
import tempfile
from pathlib import Path

from dotenv import set_key

from club.config import PRIVATE, ROOT, ReviewError

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def local_path(variable, default):
    path = Path(os.getenv(variable) or default)
    return path if path.is_absolute() else ROOT / path


def credentials():
    mode = os.getenv("GOOGLE_AUTH_MODE", "service_account")
    if mode == "oauth":
        if os.getenv("REMOTE_UI") == "1":
            raise ReviewError(
                "사용자 OAuth는 로컬 검증용입니다. 배포 환경은 승인된 ADC/서비스 계정 인증을 설정하세요."
            )
        from google.oauth2.credentials import Credentials

        try:
            result = Credentials.from_authorized_user_file(
                local_path("GOOGLE_OAUTH_TOKEN_FILE", PRIVATE / "google-token.json"),
                scopes=SCOPES,
            )
            if not result.refresh_token:
                raise ValueError()
            return result
        except (OSError, ValueError):
            raise ReviewError(
                "로컬에서 python -m club.google_auth login으로 Google 로그인을 완료하세요."
            ) from None
    if mode == "adc":
        import google.auth
        from google.auth.exceptions import DefaultCredentialsError

        try:
            result, _ = google.auth.default(scopes=SCOPES)
            return result
        except DefaultCredentialsError:
            raise ReviewError(
                "승인된 ADC 인증이 없습니다. 실행 계정·연합 인증 또는 로컬 ADC 설정을 확인하세요."
            ) from None
    if mode != "service_account":
        raise ReviewError("GOOGLE_AUTH_MODE는 service_account, oauth, adc 중 선택하세요.")
    from google.oauth2.service_account import Credentials

    secret = os.getenv("GOOGLE_SERVICE_JSON")
    try:
        info = (
            json.loads(secret)
            if secret
            else json.loads(
                local_path(
                    "GOOGLE_APPLICATION_CREDENTIALS", PRIVATE / "service.json"
                ).read_text(encoding="utf8")
            )
        )
        return Credentials.from_service_account_info(info, scopes=SCOPES)
    except (OSError, ValueError):
        raise ReviewError(
            "서비스 계정 키가 없습니다. 키 생성 제한 조직에서는 승인된 OAuth/ADC 방식을 사용하세요."
        ) from None


def save_token(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # mkstemp creates the file as 0600 before any token bytes are written.
    fd, name = tempfile.mkstemp(prefix="google-token-", suffix=".json.tmp", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as out:
            out.write(raw)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def login(open_browser=True):
    if os.getenv("REMOTE_UI") == "1":
        raise ReviewError("Google 브라우저 로그인은 신뢰하는 로컬 PC에서 실행하세요.")
    from google_auth_oauthlib.flow import InstalledAppFlow

    path = local_path("GOOGLE_OAUTH_CLIENT_FILE", PRIVATE / "google-client.json")
    try:
        config = json.loads(path.read_text(encoding="utf8"))
        client = config["installed"]
        if (
            client["auth_uri"] != "https://accounts.google.com/o/oauth2/auth"
            or client["token_uri"] != "https://oauth2.googleapis.com/token"
        ):
            raise ValueError()
    except (OSError, ValueError, KeyError, TypeError):
        raise ReviewError(
            "Google에서 발급한 데스크톱 앱 OAuth JSON을 private/google-client.json에 저장하세요."
        ) from None
    flow = InstalledAppFlow.from_client_config(config, SCOPES, autogenerate_code_verifier=True)
    # The callback URL contains a short-lived authorization code. Some dependency
    # loggers include it at INFO/DEBUG, so mute logging during this local CLI flow.
    previous_logging = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        result = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            open_browser=open_browser,
            timeout_seconds=300,
            authorization_prompt_message=(
                "브라우저에서 운영용 Google 계정으로 로그인하고 시트 접근을 승인하세요."
                if open_browser
                else "이 맥북의 브라우저에서 다음 Google 로그인 주소를 여세요:\n{url}"
            ),
            success_message="Google 인증이 완료되었습니다. 이 창을 닫고 터미널로 돌아가세요.",
            access_type="offline",
            prompt="consent",
        )
    finally:
        logging.disable(previous_logging)
    if not result or not result.refresh_token or not result.has_scopes(SCOPES):
        raise ReviewError(
            "시트 권한 승인이 완료되지 않았습니다. Google 로그인 권한을 확인하세요."
        )
    save_token(
        local_path("GOOGLE_OAUTH_TOKEN_FILE", PRIVATE / "google-token.json"), result.to_json()
    )
    env = ROOT / ".env"
    if env.exists():
        set_key(str(env), "GOOGLE_AUTH_MODE", "oauth", quote_mode="always")
        os.chmod(env, 0o600)
    print(
        "로컬 Google 인증을 저장했습니다. 대시보드를 재시작하세요. 시트 값은 변경하지 않았습니다."
    )


def main():
    parser = argparse.ArgumentParser(description="로컬 Google Sheets OAuth 로그인")
    parser.add_argument("action", choices=["login"])
    parser.add_argument(
        "--no-browser", action="store_true", help="자동 창 대신 Google 로그인 주소 표시"
    )
    args = parser.parse_args()
    try:
        login(open_browser=not args.no_browser)
        return 0
    except ReviewError as exc:
        print(str(exc))
    except (KeyboardInterrupt, EOFError):
        print("Google 인증을 취소했습니다.")
    except Exception:
        # OAuth exceptions may contain tokens, codes or callback URLs.
        print(
            "Google 인증을 완료하지 못했습니다. OAuth 클라이언트·테스트 사용자·조직 정책을 확인하세요."
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
