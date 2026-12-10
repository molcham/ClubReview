"""Local, masked setup helpers. No database connection or external writes."""

import argparse
import getpass
import os
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
PLACEHOLDER = "REPLACE_WITH_URL_ENCODED_DB_PASSWORD"


def with_password(uri, password):
    parts = urlsplit(uri)
    if (
        parts.scheme not in ("postgres", "postgresql")
        or not parts.hostname
        or not parts.username
    ):
        raise ValueError("DATABASE_URL의 호스트와 사용자 이름을 먼저 설정하세요.")
    if not password:
        raise ValueError("DB 비밀번호는 비워둘 수 없습니다.")
    host = parts.hostname
    if ":" in host:
        host = "[" + host + "]"
    host += ":" + str(parts.port or 5432)
    netloc = f"{parts.username}:{quote(password, safe='')}@{host}"
    query = dict(parse_qsl(parts.query))
    query["sslmode"] = "require"
    return urlunsplit((parts.scheme, netloc, parts.path or "/postgres", urlencode(query), ""))


def configure_database(path=ENV_FILE):
    values = dotenv_values(path)
    uri = values.get("DATABASE_URL") or ""
    if not uri:
        raise ValueError(".env에 Supabase 연결 URI를 먼저 입력하세요.")
    password = getpass.getpass("Supabase DB 비밀번호 (화면에 표시되지 않음): ")
    updated = with_password(uri, password)
    set_key(str(path), "DATABASE_URL", updated, quote_mode="always")
    os.chmod(path, 0o600)
    print("DATABASE_URL을 저장했습니다. 비밀번호와 연결 URI는 출력하지 않습니다.")


def readiness(path=ENV_FILE):
    # Inspect this project's file rather than exposing process environment values.
    values = dotenv_values(path)
    missing = []
    uri = values.get("DATABASE_URL") or ""
    try:
        parts = urlsplit(uri)
        password = parts.password or ""
        valid_db = (
            parts.hostname
            and parts.username
            and password
            and PLACEHOLDER not in password
            and "YOUR-DATABASE-PASSWORD" not in password
        )
    except ValueError:
        valid_db = False
    if not valid_db:
        missing.append("실제 DATABASE_URL / DB 비밀번호")
    for key in ("STUDY_ID", "TASK_ID", "MEMBERS_ID"):
        if not values.get(key):
            missing.append(key + " (실제 운영 문서)")
    mode = values.get("GOOGLE_AUTH_MODE", "service_account")
    auth_files = ["NAVER_SESSION_FILE"]
    if mode == "oauth":
        target = values.get("GOOGLE_OAUTH_TOKEN_FILE") or "private/google-token.json"
        if not (ROOT / target).is_file():
            missing.append("로컬 Google OAuth 로그인 (python -m club.google_auth login)")
    elif mode == "service_account":
        if not values.get("GOOGLE_SERVICE_JSON"):
            auth_files.append("GOOGLE_APPLICATION_CREDENTIALS")
    elif mode != "adc":
        missing.append("지원하는 GOOGLE_AUTH_MODE")
    for key in auth_files:
        target = values.get(key)
        if not target or not (ROOT / target).is_file():
            missing.append(key + " 파일")
    if not values.get("ADMIN_PASSWORD"):
        missing.append("ADMIN_PASSWORD")
    if values.get("NOTIFY_CHANNEL", "none") == "none" or not values.get("NOTIFY_WEBHOOK_URL"):
        missing.append("운영용 로그인 알림 채널 / NOTIFY_WEBHOOK_URL")
    if missing:
        print("추가 설정 필요:")
        for item in missing:
            print("- " + item)
        print("실제 명단·기수·조 구성은 club.json과 운영 시트에서 별도로 맞춰야 합니다.")
        return 1
    print(
        "필수 설정과 파일이 있습니다. ADC 인증·접속 권한·수집·시트 쓰기는 실환경 검증이 필요합니다."
    )
    return 0


def main():
    parser = argparse.ArgumentParser(description="로컬 .env 설정 도우미")
    parser.add_argument("action", choices=["database", "check"])
    args = parser.parse_args()
    try:
        if args.action == "database":
            configure_database()
            return 0
        return readiness()
    except (ValueError, OSError):
        print("설정하지 못했습니다. .env 파일 권한과 DATABASE_URL 형식을 확인하세요.")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("설정을 취소했습니다.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
