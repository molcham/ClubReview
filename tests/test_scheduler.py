import json
import os
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from club.crawler import runner as crawl
from club.crawler.status import CrawlFailure
from club.operations import notify
from club.operations.schedule import utc_cron
from club.repositories import storage as db
from club.services import review


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "HOME", tmp_path)
    monkeypatch.setattr(db, "SPACE", "scheduler_test")
    monkeypatch.setattr(review, "SPACE", "scheduler_test")
    monkeypatch.setattr(notify, "SPACE", "scheduler_test")
    monkeypatch.setattr(db, "DB", os.getenv("TEST_DATABASE_URL", ""))
    monkeypatch.setattr(crawl, "MODE", "live")
    monkeypatch.setattr(crawl, "sleep", lambda _: None)
    monkeypatch.setenv("NOTIFY_CHANNEL", "none")
    monkeypatch.setenv("MAX_PAGES", "100")
    state = tmp_path / "naver.json"
    state.write_text(json.dumps({"cookies": [], "origins": []}))
    monkeypatch.setattr(crawl, "SESSION", state)
    for board in crawl.BOARDS:
        monkeypatch.setenv(
            "BOARD_" + board.upper() + "_URL", "https://cafe.naver.com/test?menuid=" + board
        )
    db.init()
    # Also isolate successive invocations against a dedicated test PostgreSQL.
    with db.transaction() as q:
        for table in ("posts", "events", "crawl_runs", "crawl_alerts"):
            q("DELETE FROM " + table + " WHERE space=?", db.SPACE)


def fake_browser(monkeypatch):
    browser = Mock()
    monkeypatch.setattr(
        crawl,
        "sync_playwright",
        Mock(
            return_value=Mock(
                __enter__=Mock(
                    return_value=SimpleNamespace(
                        chromium=Mock(launch=Mock(return_value=browser))
                    )
                ),
                __exit__=Mock(return_value=False),
            )
        ),
    )
    return browser


def item(board="task", pid="one", body="본문"):
    return dict(
        id=pid,
        board=board,
        title="1주차",
        author="36기 김모비",
        date="2026.12.11",
        body=body,
        url="https://cafe.naver.com/test/1",
        warnings=[],
    )


def test_weekly_schedule():
    assert utc_cron() == "0 15 * * 0"
    assert utc_cron("mon", "00:10") == "10 15 * * 0"
    assert utc_cron("sat", "23:59") == "59 14 * * 6"
    with pytest.raises(ValueError):
        utc_cron("sun", "24:00")


@pytest.mark.parametrize("stage", ["open", "hold", "pending", "done"])
def test_repeat_preserves_review_state_and_files(stage):
    p = item()
    files = [(dict(name="a.pdf", type="pdf", quality="원본"), b"%PDF-test")]
    db.remember(p, files)
    with db.transaction() as q:
        q(
            "UPDATE posts SET stage=?,note=?,ai=? WHERE space=? AND id=?",
            stage,
            "검토 메모",
            '{"checked":true}',
            db.SPACE,
            p["id"],
        )
    before = db.posts()[0]
    assert not db.remember(p, files)
    assert db.posts() == [before]
    assert db.blob(before["assets"][0]) == b"%PDF-test"


def test_changed_post_reopens_but_pending_is_protected():
    p = item()
    db.remember(p, [])
    with db.transaction() as q:
        q("UPDATE posts SET stage='done' WHERE space=?", db.SPACE)
    assert db.remember(dict(p, body="변경"), [])
    assert len(db.posts()) == 1 and db.posts()[0]["stage"] == "open"
    with db.transaction() as q:
        q("UPDATE posts SET stage='pending' WHERE space=?", db.SPACE)
    with pytest.raises(Exception):
        db.remember(dict(p, body="추가 변경"), [])
    assert db.posts()[0]["body"] == "변경"


def test_lock_prevents_overlap():
    with db.crawl_lock() as first:
        with db.crawl_lock() as second:
            assert first and not second


@pytest.mark.parametrize(
    "failed_code", ["auth_required", "permission_denied", "network_error", "structure_changed"]
)
def test_partial_is_not_success(monkeypatch, failed_code):
    fake_browser(monkeypatch)
    monkeypatch.setattr(crawl, "discover", lambda page, url, limit: {})
    original = crawl.collect_board

    def collect(page, board, result, limit, *, new_only):
        if board == "tech":
            raise CrawlFailure(failed_code)
        original(page, board, result, limit, new_only=new_only)

    monkeypatch.setattr(crawl, "collect_board", collect)
    assert crawl.run() == 1
    run = db.crawl_summary()["last_attempt"]
    assert run["status"] == "partial"
    assert run["boards"]["task"]["status"] == "empty"
    assert run["boards"]["tech"]["status"] == failed_code
    assert not db.crawl_summary()["last_success"]


def test_empty_is_success_and_last_attempt_differs_from_last_success(monkeypatch):
    fake_browser(monkeypatch)
    monkeypatch.setattr(crawl, "discover", lambda *args: {})
    assert crawl.run(trigger="verification") == 0
    first = db.crawl_summary()["last_success"]
    assert all(b["status"] == "empty" for b in first["boards"].values())
    monkeypatch.setattr(crawl, "discover", Mock(side_effect=CrawlFailure("auth_required")))
    assert crawl.run() == 1
    summary = db.crawl_summary()
    assert summary["last_attempt"]["status"] == "failed"
    assert summary["last_success"]["id"] == first["id"]
    assert summary["last_attempt"]["session_tag"] == first["session_tag"]


def test_per_article_failure_counts_and_no_sheet_access(monkeypatch):
    fake_browser(monkeypatch)
    monkeypatch.setattr(
        crawl,
        "discover",
        lambda *args: {
            "1": "https://cafe.naver.com/test/1",
            "2": "https://cafe.naver.com/test/2",
        },
    )

    def read(page, board, pid, url):
        if url.endswith("/2"):
            raise CrawlFailure("network_error")
        return item(board, pid), [(dict(name="photo.png", type="image"), b"image")]

    monkeypatch.setattr(crawl, "read_post", read)
    from club.integrations import sheets

    sheet = Mock(side_effect=AssertionError("No Google Sheets access from crawler"))
    monkeypatch.setattr(sheets, "client", sheet)
    monkeypatch.setattr(review, "approve", sheet)
    assert crawl.run() == 1
    for b in db.crawl_summary()["last_attempt"]["boards"].values():
        assert b["status"] == "partial"
        assert b["collected"] == b["changed"] == b["failed"] == b["images"] == 1
    with db.transaction() as q:
        q("UPDATE posts SET stage='hold' WHERE space=?", db.SPACE)
    assert crawl.run() == 1
    for b in db.crawl_summary()["last_attempt"]["boards"].values():
        assert b["changed"] == 0 and b["unchanged"] == 1
    assert all(p["stage"] == "hold" for p in db.posts())
    sheet.assert_not_called()


def test_new_only_skips_saved_posts_before_opening_and_reports_no_new_posts(monkeypatch):
    fake_browser(monkeypatch)
    links = {
        "1": "https://cafe.naver.com/test/1",
        "2": "https://cafe.naver.com/test/2",
    }
    url = os.environ["BOARD_TASK_URL"]
    existing = item(pid=crawl.digest(url.encode())[:14] + "-1")
    db.remember(existing, [])
    db.hold(db.posts()[0], "검토 메모", "운영진")
    before = db.posts()[0]
    monkeypatch.setattr(
        crawl, "discover", lambda page, url, limit: links if url.endswith("=task") else {}
    )
    read = Mock(side_effect=lambda page, board, pid, link: (item(board, pid), []))
    monkeypatch.setattr(crawl, "read_post", read)

    assert crawl.run(new_only=True) == 0
    read.assert_called_once()
    assert read.call_args.args[-1] == links["2"]
    attempt = db.crawl_summary()["last_success"]
    assert attempt["new_only"] is True
    task = attempt["boards"]["task"]
    assert task["discovered"] == 2
    assert task["collected"] == task["skipped_existing"] == 1
    assert next(p for p in db.posts() if p["id"] == existing["id"]) == before

    read.reset_mock()
    assert crawl.run(new_only=True) == 0
    read.assert_not_called()
    attempt = db.crawl_summary()["last_success"]
    assert attempt["boards"]["task"]["status"] == "no_new_posts"
    assert attempt["boards"]["tech"]["status"] == "empty"


def test_rechecks_old_posts_and_reports_scan_limit(monkeypatch):
    p = item()
    db.remember(p, [])
    links = crawl.ArticleLinks()
    links.truncated = True
    monkeypatch.setattr(crawl, "discover", lambda *args: links)
    monkeypatch.setattr(crawl, "read_post", lambda *args: (dict(p, body="old edit"), []))
    result = crawl.board_result()
    crawl.collect_board(Mock(), "task", result, 1)
    assert result["collected"] == 1 and result["status"] == "partial"
    assert result["failures"][0]["code"] == "scan_limit"
    assert db.posts()[0]["body"] == "old edit"


def test_missing_session_is_config_error_without_auth_notification(monkeypatch):
    crawl.SESSION.unlink()
    assert crawl.run() == 1
    run = db.crawl_summary()["last_attempt"]
    assert run["reason"] == "config_error"
    assert run["notification"] == "unchanged"


def test_notification_persists_dedup_retries_and_rearms(monkeypatch):
    monkeypatch.setenv("NOTIFY_CHANNEL", "slack")
    monkeypatch.setenv("NOTIFY_WEBHOOK_URL", "https://example.invalid/notify-secret")
    send = Mock(return_value=Mock(status_code=200))
    monkeypatch.setattr(notify.requests, "post", send)
    assert notify.auth_incident(True, False, "first") == "sent"
    db.init()  # New worker/database connection does not forget the incident.
    assert notify.auth_incident(True, False, "second") == "suppressed"
    assert notify.auth_incident(False, False, "network") == "unchanged"
    assert notify.auth_incident(True, False, "third") == "suppressed"
    assert send.call_count == 1
    notify.auth_incident(False, True, "recovered")
    send.return_value.status_code = 500
    assert notify.auth_incident(True, False, "fourth") == "delivery_failed"
    send.return_value.status_code = 200
    assert notify.auth_incident(True, False, "fifth") == "sent"
    assert send.call_args.kwargs["headers"]["Idempotency-Key"] == "fourth"
    assert send.call_count == 3


def test_stale_runs_and_interruption_are_not_success(monkeypatch):
    old = db.start_crawl("manual")
    new = db.start_crawl("manual")
    runs = {r["id"]: r for r in db.crawl_runs()}
    assert runs[old]["status"] == "failed" and runs[old]["reason"] == "interrupted"
    db.save_crawl(new, "failed", {"boards": {}}, finished=True)
    fake_browser(monkeypatch)
    monkeypatch.setattr(crawl, "collect_board", Mock(side_effect=KeyboardInterrupt()))
    assert crawl.run() == 1
    assert db.crawl_summary()["last_attempt"]["reason"] == "interrupted"


def test_exception_text_and_session_not_logged(monkeypatch, capsys):
    fake_browser(monkeypatch)
    monkeypatch.setattr(
        crawl, "collect_board", Mock(side_effect=RuntimeError("cookie-super-secret"))
    )
    assert crawl.run() == 1
    assert "cookie-super-secret" not in capsys.readouterr().out
    assert "cookie-super-secret" not in db.dump(db.crawl_runs())


def test_failed_article_request_is_distinct_from_a_missing_selector(monkeypatch):
    listeners = {}
    page = Mock(on=lambda event, callback: listeners.__setitem__(event, callback))

    def navigate(page, url):
        listeners["requestfailed"](
            SimpleNamespace(
                url="https://article.cafe.naver.com/gw/v4/cafes/1/articles/5",
                resource_type="xhr",
                failure="net::ERR_FAILED",
            )
        )

    monkeypatch.setattr(crawl, "navigate", navigate)
    monkeypatch.setattr(
        crawl, "frame_with", Mock(side_effect=CrawlFailure("structure_changed"))
    )
    with pytest.raises(CrawlFailure) as exc:
        crawl.article_frame(page, "https://cafe.naver.com/f-e/cafes/1/articles/5")
    assert exc.value.code == "article_unavailable"
    assert page.remove_listener.call_count == 2
    with pytest.raises(CrawlFailure) as exc:
        crawl.article_frame(page, "https://cafe.naver.com/f-e/cafes/1/articles/6")
    assert exc.value.code == "structure_changed"


@pytest.mark.skipif(os.getenv("TEST_BROWSER") != "1", reason="requires Chromium")
def test_real_browser_gate_empty_structure_network_and_assets(monkeypatch):
    import io

    from PIL import Image
    from playwright.sync_api import sync_playwright

    raw = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(raw, format="PNG")
    from pypdf import PdfWriter

    pdf_buf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(pdf_buf)
    pdf = pdf_buf.getvalue()
    pages = {
        "empty": '<div class="article-board"><div class="empty">등록된 게시글이 없습니다.</div></div>',
        "auth": '<form><input type="password"></form>',
        "challenge": "추가 인증이 필요합니다.",
        "permission": "이 게시판에 접근 권한이 없습니다.",
        "structure": "<div>이름이 바뀐 화면</div>",
        "list": '<a class="article" href="https://cafe.naver.com/test/1">글</a>',
        "post": '<h3 class="title_text">1주차</h3><div class="WriterInfo"><b class="nickname">36기 김모비</b></div><span class="date">2026.12.11</span><div class="se-main-container">본문<img src="https://cafe.naver.com/img.png" data-original="https://cafe.naver.com/img.png"><a download href="https://cafe.naver.com/report.pdf">PDF</a></div>',
        "discuss": '<h3 class="title_text">로그인이 필요합니다</h3><div class="WriterInfo"><b class="nickname">36기 김모비</b></div><span class="date">2026.12.11</span><div class="se-main-container">추가 인증 설명</div>',
    }
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN") or None)
        try:
            page = browser.new_page()

            def route(r):
                name = r.request.url.rsplit("/", 1)[-1]
                if name == "img.png":
                    r.fulfill(body=raw.getvalue(), content_type="image/png")
                elif name == "report.pdf":
                    r.fulfill(body=pdf, content_type="application/pdf")
                elif name == "network":
                    r.fulfill(status=503, body="unavailable")
                elif name == "iframe":
                    r.fulfill(
                        body='<iframe src="https://cafe.naver.com/empty"></iframe>',
                        content_type="text/html;charset=utf-8",
                    )
                else:
                    r.fulfill(body=pages[name], content_type="text/html;charset=utf-8")

            page.route("https://cafe.naver.com/**", route)
            assert crawl.discover(page, "https://cafe.naver.com/empty", 1) == {}
            assert crawl.discover(page, "https://cafe.naver.com/iframe", 1) == {}
            for name, code in [
                ("auth", "auth_required"),
                ("challenge", "auth_required"),
                ("permission", "permission_denied"),
                ("network", "network_error"),
                ("structure", "structure_changed"),
            ]:
                with pytest.raises(CrawlFailure) as exc:
                    crawl.discover(page, "https://cafe.naver.com/" + name, 1)
                assert exc.value.code == code
            assert len(crawl.discover(page, "https://cafe.naver.com/list", 1)) == 1

            # Browser APIRequestContext is separate from page routing.
            def download(url, **kwargs):
                return Mock(
                    status=200,
                    ok=True,
                    headers={"content-type": "application/octet-stream"},
                    body=lambda: raw.getvalue() if url.endswith("png") else pdf,
                )

            monkeypatch.setattr(page.context.request, "get", download)
            p, files = crawl.read_post(page, "task", "1", "https://cafe.naver.com/post")
            assert not p["warnings"]
            assert [m["type"] for m, _ in files] == ["image", "pdf"]
            assert files[0][1] == raw.getvalue() and files[1][1] == pdf
            db.remember(p, files)
            assert db.blob(db.posts()[0]["assets"][1]) == pdf
            crawl.read_post(page, "task", "2", "https://cafe.naver.com/discuss")
        finally:
            browser.close()


def test_dashboard_shows_attempt_and_success_separately(monkeypatch):
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    from club import config
    from club.integrations import sheets

    first = db.start_crawl("verification")
    db.save_crawl(first, "success", {"boards": {}}, finished=True)
    second = db.start_crawl("scheduled")
    result = crawl.board_result()
    result.update(status="auth_required", failures=[dict(code="auth_required")])
    db.save_crawl(second, "failed", {"boards": {"task": result}}, finished=True)
    monkeypatch.setattr(config, "MODE", "live")
    monkeypatch.setattr(config, "SINK", "local")
    monkeypatch.setattr(config, "DB", "")
    monkeypatch.setattr(sheets, "SINK", "local")
    monkeypatch.setenv("ADMIN_PASSWORD", "test-password")
    monkeypatch.setenv("REMOTE_UI", "1")
    original = st.get_option
    monkeypatch.setattr(
        st, "get_option", lambda key: "127.0.0.1" if key == "server.address" else original(key)
    )
    app = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=20)
    app.session_state["auth"] = True
    app.run()
    assert not app.exception
    captions = [c.value for c in app.caption]
    assert any("마지막 수집 시도:" in c for c in captions)
    assert any("마지막 전체 성공:" in c for c in captions)
    assert any(second in c for c in captions) and any(first in c for c in captions)
    assert app.table[0].value.iloc[0]["상태"].startswith("로그인 만료")


def test_hosted_dashboard_button_requires_login_and_collects_new_only(monkeypatch, tmp_path):
    import subprocess
    import sys

    from streamlit.testing.v1 import AppTest

    from club import config
    from club.integrations import sheets

    monkeypatch.setattr(config, "MODE", "live")
    monkeypatch.setattr(config, "DB", "configured-for-test")
    session = tmp_path / "hosted-session.json"
    monkeypatch.setattr(config, "NAVER_SESSION", session)
    monkeypatch.setattr(sheets, "client", lambda: None)
    monkeypatch.setenv("ADMIN_PASSWORD", "test-password")
    monkeypatch.setenv("REMOTE_UI", "1")
    monkeypatch.setenv("READ_ONLY", "0")
    launch = Mock(return_value=SimpleNamespace(returncode=0))
    monkeypatch.setattr(subprocess, "run", launch)

    dashboard = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=20).run()
    assert all(btn.label != "새 카페 글 수집" for btn in dashboard.button)
    dashboard.session_state["auth"] = True
    dashboard.run()
    assert next(btn for btn in dashboard.button if btn.label == "새 카페 글 수집").disabled

    session.touch()
    dashboard.run()
    next(btn for btn in dashboard.button if btn.label == "새 카페 글 수집").click().run()
    assert not dashboard.error and not dashboard.exception
    launch.assert_called_once()
    assert launch.call_args.args[0] == [
        sys.executable,
        "-m",
        "club.crawl",
        "--new-only",
        "--require-database",
    ]
    launch.return_value = SimpleNamespace(
        returncode=1,
        stdout=json.dumps(
            dict(boards={"task": {"failures": ["article_unavailable"]}}, reason="")
        ),
    )
    next(btn for btn in dashboard.button if btn.label == "새 카페 글 수집").click().run()
    assert any("과제 · 네이버에서 글 본문" in line.value for line in dashboard.text)


def test_attachment_login_redirect_is_auth_failure():
    response = Mock(status=302, headers={"location": "https://nid.naver.com/nidlogin.login"})
    page = Mock(url="https://cafe.naver.com/test/1")
    page.context.request.get.return_value = response
    with pytest.raises(CrawlFailure) as exc:
        crawl.fetch(page, "https://cafe.naver.com/a.pdf")
    assert exc.value.code == "auth_required"
    response.dispose.assert_called_once()


def test_asset_failure_is_partial(monkeypatch):
    monkeypatch.setattr(crawl, "discover", lambda *args: {"1": "https://cafe.naver.com/test/1"})
    monkeypatch.setattr(
        crawl,
        "read_post",
        lambda page, board, pid, url: (
            dict(item(board, pid), warnings=["사진 1 수집 실패"]),
            [],
        ),
    )
    result = crawl.board_result()
    crawl.collect_board(Mock(), "task", result, 100)
    assert result["status"] == "partial" and result["collected"] == 1
    assert result["failures"] == [dict(post_id=db.posts()[0]["id"], code="asset_error")]
