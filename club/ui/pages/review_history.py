import streamlit as st

from club import config
from club.repositories import storage as db
from club.services import review
from club.ui.common import clean_text, render_text
from club.ui.labels import HISTORY_LABEL, HISTORY_STATUS, STAGE


def render_review_history(s, actor):
    st.title("반영 이력")
    items = db.history()
    if not items:
        st.info("처리한 기록이 없습니다.")
    for d in items:
        pending = d["stage"] == "pending"
        with st.expander(STAGE[d["stage"]] + "　·　" + clean_text(d["title"]), expanded=pending):
            render_text(
                d["date"][:19].replace("T", " ") + "　" + d["actor"] + "　" + d.get("note", "")
            )
            if d.get("url"):
                st.link_button("원문", d["url"], key="link" + d["id"])
            if "kind" in d:
                st.write(HISTORY_LABEL[d["kind"]], d["week"], "주차")
                st.table(
                    [
                        {
                            "회원": n,
                            "셀": r["cell"],
                            "기존": "빈칸" if r["before"] in ("", None) else str(r["before"]),
                            "요청": HISTORY_STATUS[d["kind"]][r["value"]],
                        }
                        for n, r in d["rows"].items()
                    ]
                )
            if d.get("verified"):
                st.caption("시트 확인 완료　" + d["verified"][:19].replace("T", " ") + " KST")
            if d.get("reason"):
                render_text(d["reason"])
            if pending:
                if d["kind"] in config.TABS:
                    if st.button("시트 확인 및 재시도", key=d["id"]):
                        review.retry(s, d["id"])
                        st.rerun()
                else:
                    st.info("이전 활동의 전송 대기 건입니다. 시트를 확인한 뒤 아래에서 대기를 해제하세요.")
                reason = st.text_input(
                    "시트를 직접 확인한 경우 해제 사유 입력", key="reason" + d["id"]
                )
                if st.button(
                    "전송 대기 해제 (시트 값은 유지)",
                    key="release" + d["id"],
                    disabled=not reason.strip(),
                ):
                    review.release(d["id"], actor, reason)
                    st.rerun()
