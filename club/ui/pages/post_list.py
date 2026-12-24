import streamlit as st

from club import config
from club.repositories import storage as db
from club.services import evidence as ev
from club.ui.common import clean_text, render_label
from club.ui.components.ai_notice import render_ai_notice
from club.ui.labels import STAGE


def render_post_list(posts, settings):
    render_label("REVIEW INBOX　 /　 " + config.COHORT)
    st.title("인증 게시글")
    st.caption(
        "읽기 전용 모드입니다. 게시글과 증빙을 열어 확인할 수 있습니다."
        if settings.read_only
        else "게시글을 열어 근거와 대상을 확인하세요. 승인한 기록만 " + settings.destination + "에 반영됩니다."
    )
    for c, (k, title) in zip(
        st.columns(4),
        [
            ("all", "전체 게시글"),
            ("open", "검토 대기"),
            ("hold", "보류 · 전송 대기"),
            ("done", "반영 완료"),
        ],
    ):
        c.metric(
            title,
            sum(
                k == "all" or p["stage"] == k or (k == "hold" and p["stage"] == "pending")
                for p in posts
            ),
            border=True,
        )
    a, b, c = st.columns([1, 1, 1.6])
    board = a.selectbox(
        "게시판", ["all", *config.BOARDS], format_func=lambda x: config.BOARDS.get(x, "전체 게시판")
    )
    state = b.selectbox(
        "진행 상태",
        ["all", "open", "hold", "pending", "done"],
        format_func=lambda x: STAGE.get(x, "전체 상태"),
    )
    term = c.text_input("검색", placeholder="제목, 작성자 또는 본문")
    filtered = [
        p
        for p in posts
        if board in ("all", p["board"])
        and state in ("all", p["stage"])
        and term.lower() in (p["title"] + p["author"] + p["body"]).lower()
    ]
    if settings.ai_ready:
        with st.expander("여러 글의 AI 요약 준비"):
            render_ai_notice(settings)
            targets = [p for p in filtered if not p["ai"] and p["stage"] in ("open", "hold")][
                :20
            ]
            if st.button(f"현재 목록에서 {len(targets)}건 전송 및 분석", disabled=not targets):
                completed = 0
                try:
                    for p in targets:
                        with st.spinner("분석 중"):
                            db.save_ai(p, ev.analyze(p))
                        completed += 1
                except ev.AIAnalysisError as exc:
                    st.error(f"{completed}건 분석 완료. {exc}")
                else:
                    st.rerun()
    if not filtered:
        st.info("해당 게시글이 없습니다.")
    for i, p in enumerate(filtered):
        if i % 2 == 0:
            cols = st.columns(2)
        status = "" if p["stage"] == "open" else "　·　" + STAGE[p["stage"]]
        title = f"*{config.BOARDS[p['board']]}{status}*  \n**{clean_text(p['title'])}**  \n{clean_text(p['author'])}　·　{clean_text(p['date'])}"
        if cols[i % 2].button(title, key="card_" + p["id"], width="stretch"):
            st.session_state.selected = p["id"]
            st.rerun()
