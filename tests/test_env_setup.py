from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from dotenv import dotenv_values

from club import setup_env
from club.config import ReviewError
from club.integrations import sheets


def test_password_setup_encodes_special_characters_and_keeps_other_settings(
    tmp_path, monkeypatch, capsys
):
    path = tmp_path / ".env"
    path.write_text(
        "DATABASE_URL='postgresql://postgres:PLACEHOLDER@example.invalid:5432/postgres'\nMODE=live\n"
    )
    password = 'a@b:/#%$"한글'
    monkeypatch.setattr(setup_env.getpass, "getpass", lambda _: password)
    setup_env.configure_database(path)
    values = dotenv_values(path)
    parsed = urlsplit(values["DATABASE_URL"])
    assert unquote(parsed.password) == password
    assert parsed.hostname == "example.invalid" and parsed.port == 5432
    assert parse_qs(parsed.query)["sslmode"] == ["require"]
    assert values["MODE"] == "live"
    assert path.stat().st_mode & 0o777 == 0o600
    assert password not in capsys.readouterr().out


def test_empty_password_does_not_overwrite_env(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    original = "DATABASE_URL=postgresql://postgres:PLACEHOLDER@example.invalid/postgres\n"
    path.write_text(original)
    monkeypatch.setattr(setup_env.getpass, "getpass", lambda _: "")
    with pytest.raises(ValueError):
        setup_env.configure_database(path)
    assert path.read_text() == original


def test_rejects_header_and_data_mismatch(monkeypatch):
    # This is the header/data mismatch observed in the supplied roster.
    class Roster:
        def read(self, *args):
            return [
                ["활동", "TERM", "기수", "부문", "병행", "이름"],
                ["BASE", "36기", "엔지니어링", "", "김모비"],
            ]

    monkeypatch.setattr(sheets, "NAMES", ["김모비"])
    monkeypatch.setattr(sheets, "COHORT", "36기")
    with pytest.raises(ReviewError, match="헤더와 데이터"):
        sheets.check_members(Roster())


def test_valid_roster_and_inactive_member_filter(monkeypatch):
    class Roster:
        def read(self, *args):
            header = [
                "활동",
                "기수",
                "부문",
                "병행",
                "이름",
                "전화번호",
                "이메일",
                "생년월일",
                "학교",
                "전공",
                "휴동",
            ]
            return [
                header,
                ["BASE", "36기", "엔지", "", "회원1"],
                ["BASE", "36기", "엔지", "", "회원2", "", "", "", "", "", "휴동"],
            ]

    monkeypatch.setattr(sheets, "NAMES", ["회원1"])
    monkeypatch.setattr(sheets, "COHORT", "36기")
    sheets.check_members(Roster())
