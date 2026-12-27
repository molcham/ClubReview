import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import pytest
from playwright.sync_api import sync_playwright

from club.config import ROOT
from club.crawler import runner as crawl


def test_urls():
    assert crawl.article_id("https://cafe.naver.com/f-e/cafes/123/articles/42?menuid=2") == "42"
    assert crawl.article_id("https://cafe.naver.com/ArticleRead.nhn?articleid=215") == "215"
    assert not crawl.allowed("https://naver.com.example.com/x")


@pytest.mark.skipif(
    os.getenv("TEST_BROWSER") != "1", reason="TEST_BROWSER=1 enables Chromium fixture"
)
def test_cafe(monkeypatch):
    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path
            if path in ["/study.png", "/buddy-A.pdf"]:
                data = (ROOT / "demo" / path[1:]).read_bytes()
                mime = "image/png" if path.endswith("png") else "application/pdf"
            else:
                html = '<iframe src="/list"></iframe>'
                if path == "/list":
                    html = "".join(
                        f'<a class="article" href="/articles/{i}">글</a>' for i in range(1, 4)
                    )
                if path.startswith("/articles/"):
                    html = f'<iframe src="/body/{path[-1]}"></iframe>'
                if path.startswith("/body/"):
                    extra = {
                        "1": "",
                        "2": '<img src="/study.png" data-original="/study.png">',
                        "3": '<a download href="/buddy-A.pdf">첨부</a>',
                    }[path[-1]]
                    html = (
                        '<h3 class="title_text">1주차</h3><div class="WriterInfo"><b class="nickname">36기 김모비</b></div><span class="date">2026.12.09. 16:30</span><div class="se-main-container">출석 : 김모비'
                        + extra
                        + "</div>"
                    )
                data = html.encode()
                mime = "text/html;charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(
        crawl,
        "allowed",
        lambda url, board=False: urlparse(url).netloc == urlparse(base).netloc,
    )
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(executable_path=os.getenv("CHROME_BIN") or None)
            page = b.new_page()
            links = crawl.discover(page, base, 1)
            assert len(links) == 3
            for n, k, file in [
                ("1", "task", None),
                ("2", "tech", "study.png"),
                ("3", "mentor", "buddy-A.pdf"),
            ]:
                p, files = crawl.read_post(page, k, n, links[n])
                assert (
                    p["author"] == "36기 김모비" and "출석" in p["body"] and not p["warnings"]
                )
                if file:
                    assert files[0][1] == (ROOT / "demo" / file).read_bytes()
                else:
                    assert not files
            b.close()
    finally:
        server.shutdown()


def test_source_link_excludes_temporary_query():
    assert (
        crawl.source_url("https://cafe.naver.com/club/42?art=temporary")
        == "https://cafe.naver.com/club/42"
    )
    assert crawl.source_url(
        "https://cafe.naver.com/ArticleRead.nhn?clubid=7&articleid=9&x=1"
    ).endswith("clubid=7&articleid=9")
