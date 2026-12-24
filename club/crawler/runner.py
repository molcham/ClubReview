import argparse
import io
import json
import os
import re
import signal
import sys
import tempfile
import time
from pathlib import Path
from time import sleep
from urllib.parse import parse_qs, unquote, urlencode, urljoin, urlparse

from PIL import Image
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from club.config import BOARDS, CFG, MODE, ReviewError, digest
from club.config import NAVER_SESSION as SESSION
from club.crawler.status import ALREADY_RUNNING_EXIT, MESSAGES, CrawlFailure
from club.operations.notify import auth_incident
from club.repositories import storage as db

TITLE = ".ArticleTitle .title_text,.title_text,.tit-box .title,h3.tit"
AUTHOR = ".ArticleWriterProfile .nickname,.WriterInfo .nickname,.nick_box .nickname,.p-nick"
DATE = ".article_info .date,.ArticleWriterProfile .date,.date.posted,.view-count + .date,.date"
BODY = ".ArticleContentBox .se-main-container,.se-main-container,.article_viewer,.ContentRenderer,#tbody"
LINKS = 'a.article,a.article_link,.article-board a[href],.ArticleList a[href],a[href*="/articles/"],a[href*="articleid="]'
ATTACH = '.AttachFile a,.AttachFileList a,.attach_file a,.file_list a,.file_box a,a[download],a[href*="cafefiles"],a[href*="FileDown"],a[href*=".pdf"],.se-module-file a'
MAX_BYTES = 18 * 1024 * 1024


def allowed(url, board=False):
    u = urlparse(url)
    host = u.hostname or ""
    return u.scheme == "https" and (
        host in ("cafe.naver.com", "m.cafe.naver.com")
        if board
        else any(
            host == h or host.endswith("." + h)
            for h in ("naver.com", "pstatic.net", "naver.net")
        )
    )


def article_id(url):
    u = urlparse(url)
    q = {k.lower(): v[0] for k, v in parse_qs(u.query).items()}
    match = re.search(r"/(?:articles|[^/]+)/(\d+)/?$", u.path)
    n = q.get("articleid", match[1] if match else "")
    return n if n.isdigit() else ""


def source_url(url):
    u = urlparse(url)
    fields = parse_qs(u.query)
    if any(k.lower() == "articleid" for k in fields):
        keep = {
            k: v[0] for k, v in fields.items() if k.lower() in {"clubid", "articleid", "menuid"}
        }
        return u._replace(query=urlencode(keep), fragment="").geturl()
    return u._replace(query="", fragment="").geturl()


# Empty means a rendered empty-state, never just the absence of article links.
EMPTY = ".article-board .empty,.ArticleList .empty,.nodata,.no_data,.no-article,.no_article"
EMPTY_TEXT = re.compile(r"(?:등록된 |작성된 )?(?:게시글|게시물|글)이? 없습니다[.!]?")
AUTH_TEXT = re.compile(
    r"로그인(?:이 필요| 후 이용|해 주세요|이 필요한)|추가 인증|본인 ?인증|보안 ?확인|자동입력 방지"
)
PERMISSION_TEXT = re.compile(
    r"접근 권한|읽기 권한|권한이 없|가입한 멤버만|가입 후 이용|등급.*(?:이상|부족)|멤버만.*(?:읽|이용)"
)


class ArticleLinks(dict):
    truncated = False


def text_failure(text):
    if AUTH_TEXT.search(text):
        return "auth_required"
    if PERMISSION_TEXT.search(text):
        return "permission_denied"
    return ""


def guard(page):
    code = getattr(page, "_crawl_dialog_failure", "")
    if code:
        raise CrawlFailure(code)
    for f in page.frames:
        u = urlparse(f.url)
        if u.hostname == "nid.naver.com" or re.search(
            r"/(?:captcha|login)(?:[/.?]|$)", u.path, re.I
        ):
            raise CrawlFailure("auth_required")
        if f.locator('input[type="password"],iframe[src*="captcha"],#captcha').count():
            raise CrawlFailure("auth_required")
        # Do not mistake an article discussing login for an authentication gate.
        if f.locator(BODY + "," + LINKS).count():
            continue
        body = f.locator("body")
        if body.count():
            code = text_failure(body.inner_text(timeout=2000)[:10000])
            if code:
                raise CrawlFailure(code)


def navigate(page, url):
    page._crawl_dialog_failure = ""
    response = page.goto(url, wait_until="domcontentloaded", timeout=30000)
    guard(page)
    if response and response.status >= 400:
        raise CrawlFailure(
            "auth_required"
            if response.status == 401
            else "permission_denied"
            if response.status == 403
            else "network_error"
        )


def frame_with(page, selector, empty=False):
    end = time.monotonic() + 10
    while time.monotonic() < end:
        guard(page)
        for f in page.frames:
            if f.locator(selector).count():
                return f
            if empty:
                markers = f.locator(EMPTY).filter(visible=True)
                if markers.count() and EMPTY_TEXT.search(markers.first.inner_text()):
                    return None
        page.wait_for_timeout(220)
    raise CrawlFailure("structure_changed")


def first_text(f, selectors):
    for selector in selectors.split(","):
        loc = f.locator(selector)
        if loc.count():
            value = loc.first.inner_text(timeout=2000).strip()
            if value:
                return value
    return ""


def discover(page, url, limit):
    navigate(page, url)
    seen = ArticleLinks()
    for index in range(1, limit + 1):
        f = frame_with(page, LINKS, empty=True)
        if f is None:
            if seen:
                raise CrawlFailure("structure_changed")
            return seen
        links = f.locator(LINKS).evaluate_all("(els)=>els.map(e=>e.href)")
        old = len(seen)
        for link in links:
            n = article_id(link)
            if (
                n
                and allowed(link, True)
                and not re.search(r"/(?:menus|members|cafes)/[0-9]+/?$", urlparse(link).path)
            ):
                seen[n] = link
        if len(seen) == old:
            raise CrawlFailure("structure_changed")
        nxt = f.locator(
            ".prev-next a,.paginate a,.Pagination a,.Pagination button,.pagination a"
        ).filter(has_text=re.compile(r"^\s*" + str(index + 1) + r"\s*$"))
        if not nxt.count():
            nxt = f.locator(".prev-next .pgR,.paginate .next,.Pagination .next")
        if not nxt.count() or not nxt.first.is_visible():
            break
        if index == limit:
            seen.truncated = True
            break
        nxt.first.click()
        page.wait_for_timeout(900)
    return seen


def fetch(page, url):
    for _ in range(4):
        if urlparse(url).hostname == "nid.naver.com":
            raise CrawlFailure("auth_required")
        if not allowed(url):
            raise ReviewError("첨부 호스트 확인 필요")
        r = page.context.request.get(
            url, headers={"Referer": page.url}, max_redirects=0, timeout=18000
        )
        try:
            if r.status == 401:
                raise CrawlFailure("auth_required")
            if 300 <= r.status < 400:
                url = urljoin(url, r.headers["location"])
                continue
            if not r.ok or int(r.headers.get("content-length", 0)) > MAX_BYTES:
                raise ReviewError("다운로드 실패 또는 용량 초과")
            raw = r.body()
            if (
                not raw
                or len(raw) > MAX_BYTES
                or "text/html" in r.headers.get("content-type", "")
                or raw.lstrip()[:1] == b"<"
            ):
                raise ReviewError("파일 확인 필요")
            cd = r.headers.get("content-disposition", "")
            m = re.search(r"filename\*?=(?:UTF-8'')?[\"']?([^\";]+)", cd, re.IGNORECASE)
            return raw, unquote(m[1] if m else Path(urlparse(url).path).name)
        finally:
            r.dispose()
    raise ReviewError("파일 이동 횟수 초과")


def safe_name(value):
    return re.sub(r"[^가-힣A-Za-z0-9._ -]", "_", Path(value).name)[:100] or "attachment.bin"


def collect_images(page, body, files, warnings):
    for i, img in enumerate(body.locator("img").all(), 1):
        try:
            img.scroll_into_view_if_needed(timeout=1800)
            urls = img.evaluate("""e=>{let a=e.closest('a'),m={};try{m=JSON.parse(a?.dataset.linkdata||e.dataset.linkdata||'{}')}catch{}
    return [m.originalUrl||m.originalSrc||m.src||e.dataset.original||e.dataset.originalSrc||'',e.dataset.src,e.currentSrc,e.src]}""")
            saved = False
            for j, url in enumerate(urls):
                if not url:
                    continue
                try:
                    raw, _ = fetch(page, urljoin(body.evaluate("e=>e.baseURI"), url))
                    with Image.open(io.BytesIO(raw)) as im:
                        ext = im.format.lower()
                        im.verify()
                    quality = "원본 링크" if j == 0 else "게시판 표시본"
                    files.append(
                        (
                            dict(name=f"photo-{i}.{ext}", type="image", quality=quality),
                            raw,
                        )
                    )
                    if j:
                        warnings.append(
                            "원본 링크가 없어 표시용 사진을 저장했습니다. 원문에서 해상도를 확인하세요."
                        )
                    saved = True
                    break
                except CrawlFailure:
                    raise
                except Exception:
                    continue
            if not saved:
                warnings.append(f"사진 {i} 수집 실패")
        except CrawlFailure:
            raise
        except Exception:
            warnings.append(f"사진 {i} 확인 필요")


def collect_files(page, f, files, warnings):
    toggle = f.locator(
        '.AttachFile button,.attach_file button,button:has-text("첨부파일"),a:has-text("첨부파일")'
    )
    if (
        toggle.count()
        and toggle.first.is_visible()
        and not f.locator(ATTACH).filter(visible=True).count()
    ):
        toggle.first.click(timeout=2500)
        page.wait_for_timeout(400)
    for menu in f.locator(
        ".AttachFileList button,.attach_file .btn_download,.file_list .btn_download,.AttachFile .button_download"
    ).all():
        if menu.is_visible() and not re.search("내 PC|MYBOX", menu.inner_text()):
            try:
                menu.click(timeout=1800)
                page.wait_for_timeout(250)
            except Exception:
                warnings.append("저장 메뉴를 직접 확인하세요.")
    seen = set()
    for link in f.locator(ATTACH + ',button:has-text("내 PC"),a:has-text("내 PC")').all():
        try:
            url = link.evaluate('a=>a.href||""')
            if (
                allowed(url)
                and not url.endswith("#")
                and "MYBOX" not in link.inner_text().upper()
            ):
                raw, name = fetch(page, url)
            elif link.is_visible() and re.search(r"다운로드|내\s*PC", link.inner_text()):
                with page.expect_download(timeout=6500) as result:
                    link.click(timeout=2500)
                download = result.value
                if download.path().stat().st_size > MAX_BYTES:
                    raise ReviewError("용량 초과")
                raw, name = download.path().read_bytes(), download.suggested_filename
            else:
                continue
            if digest(raw) in seen:
                continue
            seen.add(digest(raw))
            pdf = raw.startswith(b"%PDF")
            if pdf and not name.lower().endswith(".pdf"):
                name = "report.pdf"
            files.append(
                (
                    dict(
                        name=safe_name(name),
                        type="pdf" if pdf else "file",
                        quality="첨부 원본",
                    ),
                    raw,
                )
            )
        except CrawlFailure:
            raise
        except Exception:
            warnings.append("첨부파일을 가져오지 못했습니다. 카페 원문을 확인하세요.")

    if toggle.count() and not seen:
        warnings.append("첨부 목록은 있으나 원본을 확보하지 못했습니다.")


def article_frame(page, url):
    unavailable = False
    number = article_id(url)

    def is_article_request(request):
        target = urlparse(request.url)
        return (
            target.hostname == "article.cafe.naver.com"
            and request.resource_type in ("fetch", "xhr")
            and re.fullmatch(r"/gw/v\d+/cafes/\d+/articles/\d+/?", target.path)
            and article_id(request.url) == number
        )

    def request_failed(request):
        nonlocal unavailable
        if is_article_request(request) and request.failure != "net::ERR_ABORTED":
            unavailable = True

    def response_received(response):
        nonlocal unavailable
        if response.status >= 400 and is_article_request(response.request):
            unavailable = True

    page.on("requestfailed", request_failed)
    page.on("response", response_received)
    try:
        navigate(page, url)
        return frame_with(page, BODY)
    except CrawlFailure as exc:
        if exc.code == "structure_changed" and unavailable:
            raise CrawlFailure("article_unavailable") from None
        raise
    finally:
        page.remove_listener("requestfailed", request_failed)
        page.remove_listener("response", response_received)


def read_post(page, board, pid, url):
    f = article_frame(page, url)
    body = f.locator(BODY).first
    title, author, date = [first_text(f, x) for x in (TITLE, AUTHOR, DATE)]
    if not title or not author or not date:
        raise CrawlFailure("structure_changed")
    files, warnings = [], []
    text = body.inner_text().strip()
    if not text:
        warnings.append("본문 텍스트 없음")
    collect_images(page, body, files, warnings)
    collect_files(page, f, files, warnings)
    return dict(
        id=pid,
        board=board,
        title=title,
        author=author,
        date=date,
        body=text,
        url=source_url(url),
        warnings=warnings,
    ), files


def failure_code(exc, default="browser_error"):
    if isinstance(exc, CrawlFailure):
        return exc.code
    if isinstance(exc, PlaywrightError):
        return "network_error"
    return default


def board_result():
    return dict(
        status="not_run",
        discovered=0,
        collected=0,
        changed=0,
        unchanged=0,
        skipped_existing=0,
        images=0,
        pdfs=0,
        failed=0,
        failures=[],
    )


def collect_board(page, board, result, max_pages, *, new_only=False):
    url = os.getenv("BOARD_" + board.upper() + "_URL") or CFG["boards"].get(board, "")
    if not allowed(url, True):
        raise CrawlFailure("config_error")
    links = discover(page, url, max_pages)
    result["discovered"] = len(links)
    if getattr(links, "truncated", False):
        result["failures"].append(dict(code="scan_limit"))
    targets = {digest(url.encode())[:14] + "-" + n: link for n, link in links.items()}
    if new_only and targets:
        existing = db.post_ids()
        targets = {pid: link for pid, link in targets.items() if pid not in existing}
        result["skipped_existing"] = len(links) - len(targets)
    if not new_only:
        # Recheck known older posts so edits beyond the list window are detected.
        for p in db.posts():
            if p["board"] == board and p["id"] not in targets and allowed(p["url"], True):
                targets[p["id"]] = p["url"]
    for pid, link in targets.items():
        try:
            post, files = read_post(page, board, pid, link)
        except Exception as exc:
            code = failure_code(exc, "structure_changed")
            result["failed"] += 1
            result["failures"].append(dict(post_id=pid, code=code))
            if code == "auth_required":
                result["status"] = code
                return
        else:
            try:
                changed = db.remember(post, files)
            except Exception:
                result["failed"] += 1
                result["failures"].append(dict(post_id=pid, code="storage_error"))
            else:
                result["collected"] += 1
                result["changed" if changed else "unchanged"] += 1
                result["images"] += sum(m["type"] == "image" for m, _ in files)
                result["pdfs"] += sum(m["type"] == "pdf" for m, _ in files)
                if any(
                    "실패" in w or "못했" in w or "못했습니다" in w or "확인 필요" in w
                    for w in post["warnings"]
                ):
                    result["failures"].append(dict(post_id=pid, code="asset_error"))
        sleep(1)
    if result["failures"]:
        result["status"] = "partial"
    elif targets:
        result["status"] = "success"
    else:
        result["status"] = "no_new_posts" if links else "empty"


def verify_login(ctx, browser):
    if not browser.is_connected():
        raise ReviewError(
            "브라우저가 닫혔습니다. 새로 열린 Chrome 창을 닫지 말고 터미널에서 Enter를 누르세요."
        )
    # A terminal input wait can leave page-open/page-close events queued. Create a
    # dedicated verification page through the protocol instead of reusing a stale
    # original/popup Page object. This keeps manual tabs untouched.
    try:
        page = ctx.new_page()
    except PlaywrightError:
        raise ReviewError(
            "로그인용 브라우저와 연결이 끊겼습니다. 로그인 창을 다시 열어야 합니다."
        ) from None
    urls = [
        os.getenv("BOARD_" + b.upper() + "_URL") or CFG["boards"].get(b, "") for b in BOARDS
    ]
    url = next((u for u in urls if allowed(u, True)), "")
    if not url:
        raise ReviewError("로그인 확인용 게시판 URL을 먼저 설정하세요.")

    def dialog_handler(dialog):
        page._crawl_dialog_failure = text_failure(dialog.message) or "structure_changed"
        dialog.dismiss()

    page.on("dialog", dialog_handler)
    try:
        navigate(page, url)
        frame_with(page, LINKS, empty=True)
    except CrawlFailure as error:
        if error.code == "auth_required":
            raise ReviewError(
                "아직 이 브라우저에서 카페 로그인이 확인되지 않았습니다. "
                "프로그램이 새로 연 Chrome 창에서 직접 로그인·추가 인증을 마친 뒤 다시 실행하세요."
            ) from None
        raise
    except PlaywrightError:
        if not browser.is_connected() or page.is_closed():
            raise ReviewError(
                "로그인 확인 중 브라우저/탭이 닫혔습니다. 창을 유지하고 다시 진행하세요."
            ) from None
        raise CrawlFailure("network_error") from None
    finally:
        if browser.is_connected() and not page.is_closed():
            page.close()


def write_session(path, state):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix="naver-", suffix=".json.tmp", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as out:
            json.dump(state, out)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def pending_session():
    return SESSION.with_name(SESSION.stem + ".pending.json")


def verify_pending_login():
    try:
        state = json.loads(pending_session().read_text(encoding="utf8"))
    except (OSError, ValueError):
        raise ReviewError(
            "재검증할 임시 세션이 없습니다. python -m club.crawl login을 실행하세요."
        ) from None
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True, executable_path=os.getenv("CHROME_BIN") or None
        )
        try:
            ctx = browser.new_context(storage_state=state, locale="ko-KR")
            verify_login(ctx, browser)
            write_session(SESSION, ctx.storage_state())
            pending_session().unlink(missing_ok=True)
            print("네이버 세션 검증 및 저장 완료")
        finally:
            browser.close()


def save_login():
    # The only place that writes session state. Never used by the scheduled worker.
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=False, executable_path=os.getenv("CHROME_BIN") or None
        )
        try:
            ctx = browser.new_context(locale="ko-KR")
            page = ctx.new_page()
            page.goto("https://nid.naver.com/nidlogin.login")
            input(
                "새로 열린 Chrome 창에서 직접 로그인하고 카페를 확인하세요. "
                "브라우저를 닫지 말고 이 터미널로 돌아와 Enter를 누르세요. "
            )
            try:
                state = ctx.storage_state()
            except PlaywrightError:
                raise ReviewError(
                    "로그인 브라우저와 연결이 끊겨 세션을 저장하지 못했습니다. 창을 닫지 않고 다시 로그인해야 합니다."
                ) from None
            write_session(pending_session(), state)
            print("인증 상태를 비공개 임시 파일에 보관했습니다. 게시판 접근을 검증 중입니다.")
            verify_login(ctx, browser)
            write_session(SESSION, ctx.storage_state())
            pending_session().unlink(missing_ok=True)
            print("네이버 세션 저장 완료. 이제 python -m club.crawl로 수집할 수 있습니다.")
        finally:
            browser.close()


def run(login=False, trigger="manual", require_database=False, *, new_only=False):
    if login:
        save_login()
        return 0
    db.init()
    with db.crawl_lock() as acquired:
        if not acquired:
            print(json.dumps(dict(status="already_running")))
            return ALREADY_RUNNING_EXIT
        rid = db.start_crawl(trigger)
        detail = dict(boards={b: board_result() for b in BOARDS}, reason="", new_only=new_only)
        status = "failed"
        try:
            if MODE != "live" or (require_database and not db.DB):
                raise CrawlFailure("config_error")
            try:
                state = json.loads(SESSION.read_text(encoding="utf8"))
                if not isinstance(state, dict) or not isinstance(state.get("cookies"), list):
                    raise ValueError()
                max_pages = int(os.getenv("MAX_PAGES", "100"))
                if max_pages < 1:
                    raise ValueError()
            except (OSError, ValueError):
                raise CrawlFailure("config_error") from None
            # A one-way identifier supports the seven-day comparison without storing cookies.
            detail["session_tag"] = digest(db.dump(state).encode())[:16]
            db.save_crawl(rid, "running", detail)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    headless=os.getenv("CRAWL_HEADLESS", "1") != "0",
                    executable_path=os.getenv("CHROME_BIN") or None,
                )
                try:
                    ctx = browser.new_context(storage_state=state, locale="ko-KR")
                    page = ctx.new_page()

                    def dialog_handler(dialog):
                        page._crawl_dialog_failure = (
                            text_failure(dialog.message) or "structure_changed"
                        )
                        dialog.dismiss()

                    page.on("dialog", dialog_handler)
                    for board, result in detail["boards"].items():
                        result["started"] = db.now()
                        try:
                            collect_board(page, board, result, max_pages, new_only=new_only)
                        except Exception as exc:
                            result["status"] = failure_code(exc, "structure_changed")
                            result["failures"].append(dict(code=result["status"]))
                        result["finished"] = db.now()
                        db.save_crawl(rid, "running", detail)
                    ctx.close()
                finally:
                    browser.close()
            results = list(detail["boards"].values())
            healthy = sum(r["status"] in ("success", "empty", "no_new_posts") for r in results)
            status = (
                "success"
                if healthy == len(results)
                else "partial"
                if healthy or any(r["collected"] for r in results)
                else "failed"
            )
        except KeyboardInterrupt:
            detail["reason"] = "interrupted"
        except Exception as exc:
            detail["reason"] = exc.code if isinstance(exc, CrawlFailure) else "browser_error"
        finally:
            # Persist the crawl before attempting notification delivery.
            db.save_crawl(rid, status, detail, finished=True)
        auth_failed = any(r["status"] == "auth_required" for r in detail["boards"].values())
        try:
            detail["notification"] = auth_incident(auth_failed, status == "success", rid)
        except Exception:
            detail["notification"] = "delivery_failed"
        db.save_crawl(rid, status, detail, finished=True)
        # Fixed codes and counts only: no titles, URLs, cookies or exception messages.
        print(
            json.dumps(
                dict(
                    run_id=rid,
                    status=status,
                    reason=detail["reason"],
                    new_only=new_only,
                    notification=detail["notification"],
                    boards={
                        b: dict(r, failures=[f["code"] for f in r["failures"]])
                        for b, r in detail["boards"].items()
                    },
                ),
                ensure_ascii=False,
            )
        )
        return 0 if status == "success" else 1


def main():
    parser = argparse.ArgumentParser(description="비공개 카페 단일 수집 작업")
    parser.add_argument("action", nargs="?", choices=["login", "verify-login"])
    parser.add_argument(
        "--trigger", choices=["manual", "scheduled", "verification"], default="manual"
    )
    parser.add_argument("--require-database", action="store_true")
    parser.add_argument(
        "--new-only", action="store_true", help="아직 저장되지 않은 게시글만 수집"
    )
    args = parser.parse_args()

    def interrupted(signum, frame):
        raise KeyboardInterrupt()

    signal.signal(signal.SIGTERM, interrupted)
    try:
        if args.action == "verify-login":
            verify_pending_login()
            return 0
        return run(
            args.action == "login", args.trigger, args.require_database, new_only=args.new_only
        )
    except KeyboardInterrupt:
        print(MESSAGES["interrupted"])
    except ReviewError as exc:
        print(str(exc))
    except Exception as exc:
        if args.action == "login":
            print(
                f"네이버 로그인/세션 저장 실패 ({type(exc).__name__}). 브라우저 상태와 파일 권한을 확인하세요."
            )
        else:
            print("수집 시작/기록 실패. DB·세션·Chromium 설정을 확인하세요.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
