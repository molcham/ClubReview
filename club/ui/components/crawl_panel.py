import streamlit as st

from club import config
from club.crawler.command import crawl_setup_message, run_new_only_crawl
from club.crawler.status import MESSAGES as CRAWL_MESSAGES
from club.repositories import storage as db
from club.ui.common import return_to_list


def render_crawl_status():
    summary = db.crawl_summary()
    attempt, success = summary["last_attempt"], summary["last_success"]
    st.caption("마지막 수집 시도: " + (attempt["started"] if attempt else "기록 없음"))
    st.caption("마지막 전체 성공: " + (success["finished"] if success else "기록 없음"))
    if not attempt:
        return
    st.caption("수집 결과: " + CRAWL_MESSAGES.get(attempt["status"], attempt["status"]))
    if attempt.get("reason"):
        st.warning(CRAWL_MESSAGES.get(attempt["reason"], "실행 설정 확인 필요"))
    if attempt.get("notification") in ("delivery_failed", "config_error", "disabled"):
        st.caption("로그인 알림: " + attempt["notification"])
    with st.expander("게시판별 수집 결과 · 최근 실행"):
        for run in db.crawl_runs(10):
            st.caption(
                run["started"]
                + " · "
                + CRAWL_MESSAGES.get(run["status"], run["status"])
                + (" · 새 글만 수집" if run.get("new_only") else "")
                + " · "
                + run["id"]
            )
            st.table(
                [
                    {
                        "게시판": config.BOARDS[b],
                        "상태": CRAWL_MESSAGES.get(r["status"], r["status"]),
                        "목록 발견": r["discovered"],
                        "수집": r["collected"],
                        "신규·변경": r["changed"],
                        "동일": r["unchanged"],
                        "기존 글 제외": r.get("skipped_existing", 0),
                        "사진": r["images"],
                        "PDF": r["pdfs"],
                        "실패 글": r["failed"],
                        "사유": ", ".join(
                            dict.fromkeys(
                                CRAWL_MESSAGES.get(f["code"], f["code"]) for f in r["failures"]
                            )
                        ),
                    }
                    for b, r in run.get("boards", {}).items()
                ]
            )


def render_crawl_button():
    setup = crawl_setup_message()
    clicked = st.button("새 카페 글 수집", width="stretch", disabled=bool(setup))
    if setup:
        st.caption(setup)
    if not clicked:
        return
    with st.spinner("세 게시판에서 새 글을 찾는 중입니다."):
        st.session_state.report = run_new_only_crawl()
    return_to_list()
