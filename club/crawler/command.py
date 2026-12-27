import json
import os
import subprocess
import sys

from club import config
from club.crawler.status import ALREADY_RUNNING_EXIT
from club.crawler.status import MESSAGES as CRAWL_MESSAGES


def crawl_setup_message():
    remote = os.getenv("REMOTE_UI") == "1"
    setup = ""

    if remote and not config.DB:
        setup = "수동 수집을 사용하려면 Supabase 연결을 설정하세요."
    elif not config.NAVER_SESSION.is_file():
        setup = "수동 수집을 사용하려면 배포 담당자가 네이버 세션을 설정해야 합니다."
    return setup


def run_new_only_crawl():
    remote = os.getenv("REMOTE_UI") == "1"
    command = [sys.executable, "-m", "club.crawl", "--new-only"]
    if remote:
        command.append("--require-database")
        if os.getenv("CRAWL_HEADLESS", "1") == "0":
            command = ["xvfb-run", "-a", *command]
    try:
        result = subprocess.run(
            command,
            check=False,
            cwd=config.ROOT,
            capture_output=True,
            text=True,
            timeout=600,
        )
    except subprocess.TimeoutExpired:
        message = "시간이 초과되었습니다. 게시판별 수집 결과를 확인하세요."
    else:
        if result.returncode == 0:
            message = "새 글 확인 완료. 게시판별 수집 결과를 확인하세요."
        elif result.returncode == ALREADY_RUNNING_EXIT:
            message = "이미 수집 중입니다. 완료 후 목록을 새로고침하세요."
        else:
            try:
                report = json.loads(result.stdout)
            except ValueError:
                message = "수집을 시작하거나 기록하지 못했습니다. 서버 연결을 확인하세요."
            else:
                failures = [
                    f"{config.BOARDS[b]} · {CRAWL_MESSAGES[code]}"
                    for b, r in report["boards"].items()
                    for code in dict.fromkeys(r["failures"])
                ]
                if report["reason"]:
                    failures.append(CRAWL_MESSAGES[report["reason"]])
                message = (
                    "\n".join(failures)
                    or "수집에 실패했습니다. 게시판별 결과를 확인하세요."
                )
    return message
