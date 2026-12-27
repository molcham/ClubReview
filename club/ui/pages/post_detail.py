import streamlit as st

from club import config
from club.repositories import storage as db
from club.services import evidence as ev
from club.ui.common import clean_text, render_label, render_text, return_to_list
from club.ui.components.ai_notice import render_ai_notice
from club.ui.components.attachments import render_attachments
from club.ui.components.review_form import render_review_form
from club.ui.labels import HISTORY_LABEL, STAGE


def render_post_detail(s, p, actor, settings):
    if st.button("← 게시글 목록"):
        return_to_list()
    render_label(config.BOARDS[p["board"]] + "　 /　 " + STAGE[p["stage"]])
    st.title(clean_text(p["title"]))
    st.caption(clean_text(p["author"]) + "　·　" + p["date"] + "　·　한국 시간")
    if p["url"]:
        st.link_button("네이버 카페 원문 열기 ↗", p["url"])
    left, right = st.columns([1.16, 1], gap="large")
    with left, st.container(border=True):
        st.subheader("게시글 원문")
        render_text(p["body"])
        render_attachments(p)
        if config.MODE == "demo":
            st.caption("시연용 가상 자료입니다. 스터디 사진은 생성 이미지입니다.")
    with right:
        if settings.read_only:
            st.info("읽기 전용 모드입니다. 점수 반영은 Google Sheets 인증 연결 후 사용할 수 있습니다.")
            return
        with st.container(border=True):
            st.subheader("검토 및 반영")
            if p["note"]:
                render_text(p["note"])
            if p["stage"] in ("pending", "done"):
                st.info("반영 이력에서 세부 기록을 확인하세요.")
                for d in db.history():
                    if d["post"] == p["id"] and d.get("marks"):
                        st.write(HISTORY_LABEL[d["kind"]], d["week"], "주차", d["marks"])
                return
            kind = p["board"]
            data = ev.extract(p, kind)
            if p["ai"]:
                a = p["ai"]
                st.markdown("**AI 검토 참고**")
                render_text(a["summary"])
                render_text(
                    f"주차 추정 {a['week'] or '미상'} · 이름 {', '.join(a['names']) or '미상'} · 사진 인원 {a['people'] if a['people'] is not None else '판독 안 됨'}"
                )
            if settings.ai_ready:
                render_ai_notice(settings)
                if st.button("이 글 AI 분석"):
                    try:
                        db.save_ai(p, ev.analyze(p))
                    except ev.AIAnalysisError as exc:
                        st.error(str(exc))
                    else:
                        st.rerun()
            for w in data["warnings"]:
                st.warning(clean_text(w))
            if data["papers"]:
                st.caption(
                    "PDF에서 찾은 회원　"
                    + (", ".join(sorted(ev.names_in(" ".join(data["papers"])))) or "확인 불가")
                )
            st.caption(
                "기본 선택은 작성자 또는 본문 명단과 주차를 기준으로 합니다. 원문과 다른 항목을 수정하세요."
            )
            render_review_form(s, p, actor, kind, data, settings)
