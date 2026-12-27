import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from club.config import ReviewError
from club.crawler import runner as crawl
from club.crawler.status import CrawlFailure


@pytest.fixture(autouse=True)
def settings(tmp_path, monkeypatch):
    monkeypatch.setattr(crawl, "SESSION", tmp_path / "private/naver.json")
    for b in crawl.BOARDS:
        monkeypatch.setenv(
            "BOARD_" + b.upper() + "_URL", "https://cafe.naver.com/f-e/cafes/31830945/menus/1"
        )


def page(url, closed=False):
    return Mock(url=url, is_closed=Mock(return_value=closed))


def test_verification_uses_dedicated_page_without_reusing_manual_tabs(monkeypatch):
    original = page("https://nid.naver.com/nidlogin.login")
    cafe = page("https://cafe.naver.com/test")
    verifier = page("about:blank")
    ctx = SimpleNamespace(pages=[original, cafe], new_page=Mock(return_value=verifier))
    navigate = Mock()
    frame = Mock(return_value=None)  # Explicit empty board is a valid login check.
    monkeypatch.setattr(crawl, "navigate", navigate)
    monkeypatch.setattr(crawl, "frame_with", frame)
    crawl.verify_login(ctx, Mock(is_connected=Mock(return_value=True)))
    assert navigate.call_args.args[0] is verifier
    assert frame.call_args.args[0] is verifier
    verifier.close.assert_called_once()
    original.close.assert_not_called()
    cafe.close.assert_not_called()
    assert frame.call_args.kwargs == {"empty": True}


def test_closed_original_tab_does_not_break_context_login(monkeypatch):
    original = page("https://nid.naver.com/nidlogin.login", closed=True)
    current = page("https://www.naver.com")
    verifier = page("about:blank")
    navigate = Mock()
    monkeypatch.setattr(crawl, "navigate", navigate)
    monkeypatch.setattr(crawl, "frame_with", Mock())
    crawl.verify_login(
        SimpleNamespace(pages=[original, current], new_page=Mock(return_value=verifier)),
        Mock(is_connected=lambda: True),
    )
    assert navigate.call_args.args[0] is verifier


@pytest.mark.parametrize("connected,pages", [(False, []), (True, [])])
def test_closed_browser_is_explained(connected, pages):
    from playwright.sync_api import Error

    with pytest.raises(ReviewError, match="닫혔|연결이 끊"):
        crawl.verify_login(
            SimpleNamespace(pages=pages, new_page=Mock(side_effect=Error("closed"))),
            Mock(is_connected=lambda: connected),
        )


def test_unfinished_login_has_actionable_error(monkeypatch):
    monkeypatch.setattr(crawl, "navigate", Mock(side_effect=CrawlFailure("auth_required")))
    with pytest.raises(ReviewError, match="프로그램이 새로 연 Chrome"):
        crawl.verify_login(
            SimpleNamespace(new_page=Mock(return_value=page("about:blank"))),
            Mock(is_connected=lambda: True),
        )


def prepare_browser(monkeypatch):
    ctx = Mock(
        storage_state=Mock(
            return_value={"cookies": [{"value": "cookie-secret"}], "origins": []}
        )
    )
    browser = Mock(new_context=Mock(return_value=ctx))
    pw = SimpleNamespace(chromium=Mock(launch=Mock(return_value=browser)))
    monkeypatch.setattr(
        crawl,
        "sync_playwright",
        Mock(
            return_value=Mock(
                __enter__=Mock(return_value=pw), __exit__=Mock(return_value=False)
            )
        ),
    )
    monkeypatch.setattr("builtins.input", lambda _: "")
    return ctx, browser


def test_login_verifies_before_saving_and_keeps_secret_private(monkeypatch, capsys):
    ctx, browser = prepare_browser(monkeypatch)
    verification = Mock()
    monkeypatch.setattr(crawl, "verify_login", verification)
    crawl.save_login()
    verification.assert_called_once_with(ctx, browser)
    assert crawl.SESSION.stat().st_mode & 0o777 == 0o600
    assert json.loads(crawl.SESSION.read_text())["cookies"][0]["value"] == "cookie-secret"
    assert "cookie-secret" not in capsys.readouterr().out
    browser.close.assert_called_once()


def test_failed_login_does_not_replace_existing_session(monkeypatch):
    prepare_browser(monkeypatch)
    crawl.SESSION.parent.mkdir()
    crawl.SESSION.write_text("previous-session")
    monkeypatch.setattr(
        crawl, "verify_login", Mock(side_effect=CrawlFailure("permission_denied"))
    )
    with pytest.raises(CrawlFailure):
        crawl.save_login()
    assert crawl.SESSION.read_text() == "previous-session"
    assert not list(crawl.SESSION.parent.glob("*.tmp"))
    assert crawl.pending_session().is_file()
    assert crawl.pending_session().stat().st_mode & 0o777 == 0o600


def test_cli_prints_fixed_login_reason_without_database_blame(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["club.crawl", "login"])
    monkeypatch.setattr(crawl, "run", Mock(side_effect=CrawlFailure("auth_required")))
    assert crawl.main() == 1
    output = capsys.readouterr().out
    assert "로그인 만료" in output and "수집 시작/기록 실패" not in output


def test_unexpected_login_exception_does_not_leak_details(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["club.crawl", "login"])
    monkeypatch.setattr(crawl, "run", Mock(side_effect=RuntimeError("cookie-secret")))
    assert crawl.main() == 1
    output = capsys.readouterr().out
    assert "RuntimeError" in output and "cookie-secret" not in output


@pytest.mark.skipif(__import__("os").getenv("TEST_BROWSER") != "1", reason="requires Chromium")
def test_real_browser_keeps_original_login_tab_and_verifies_cafe():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            ctx = browser.new_context()

            def route(request):
                body = (
                    '<input type="password">'
                    if "nid.naver.com" in request.request.url
                    else '<a class="article" href="https://cafe.naver.com/test/1">글</a>'
                )
                request.fulfill(body=body, content_type="text/html;charset=utf-8")

            ctx.route("https://**/*", route)
            original = ctx.new_page()
            original.goto("https://nid.naver.com/nidlogin.login")
            cafe = ctx.new_page()
            cafe.goto("https://cafe.naver.com/test")
            crawl.verify_login(ctx, browser)
            assert original.url.startswith("https://nid.naver.com/")
            assert cafe.url == "https://cafe.naver.com/test"
            assert len(ctx.pages) == 2
            original.close()
            crawl.verify_login(ctx, browser)
        finally:
            browser.close()


def test_saved_pending_session_can_be_verified_without_relogin(monkeypatch):
    prepare_browser(monkeypatch)
    crawl.write_session(crawl.pending_session(), {"cookies": [], "origins": []})
    monkeypatch.setattr(crawl, "verify_login", Mock())
    crawl.verify_pending_login()
    assert crawl.SESSION.exists() and not crawl.pending_session().exists()


def test_invalid_pending_session_never_replaces_verified_session(monkeypatch):
    prepare_browser(monkeypatch)
    crawl.write_session(crawl.pending_session(), {"cookies": [], "origins": []})
    crawl.SESSION.write_text("old-verified-session")
    monkeypatch.setattr(crawl, "verify_login", Mock(side_effect=CrawlFailure("auth_required")))
    with pytest.raises(CrawlFailure):
        crawl.verify_pending_login()
    assert crawl.SESSION.read_text() == "old-verified-session"
    assert crawl.pending_session().exists()
