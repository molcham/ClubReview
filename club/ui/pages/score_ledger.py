import streamlit as st

from club import config
from club.integrations import sheets
from club.ui.components.review_form import render_review_form


def render_score_ledger(s, actor, settings):
    st.title("주차별 기록")
    kind = st.selectbox("활동", list(config.LABEL), format_func=config.LABEL.get)
    table = sheets.grid(s, kind)
    st.caption("빈칸은 미확인입니다. 글이 없는 회원은 마감 후 별도로 확인하세요.")
    st.table(
        [
            dict(
                회원=config.nickname(n),
                **{
                    f"{i}주": config.STATUS[kind][int(v)]
                    if str(v) in ("1", "0")
                    else "·"
                    if v in (None, "")
                    else str(v)
                    for i, (_, v) in enumerate(row, 1)
                },
            )
            for n, row in table.items()
        ]
    )
    if config.SINK == "local":
        for col, (k, title) in zip(
            st.columns(3),
            [("task", "과제"), ("study", "스터디"), ("members", "활동 인원")],
        ):
            col.download_button(
                title + " Excel 저장",
                s.path(k).read_bytes(),
                file_name=k + ".xlsx",
                width="stretch",
            )
    with st.expander("미제출 등 게시글이 없는 기록 직접 입력"):
        render_review_form(s, None, actor, kind, dict(week=None, yes=[], no=[], warnings=[]), settings)
