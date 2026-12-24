import os

import streamlit as st

from club import config
from club.ui.common import render_label, return_to_list
from club.ui.components.crawl_panel import render_crawl_button, render_crawl_status


def render_sidebar(settings):
    with st.sidebar:
        render_label("MOBI   /   CLUB")
        st.subheader("운영지원팀")
        st.caption(
            f"{config.COHORT}　·　{'가상 게시글' if config.MODE == 'demo' else '네이버 카페'}　·　{settings.destination}"
        )
        menus = ["인증 게시글"] if settings.read_only else ["인증 게시글", "주차별 기록", "반영 이력"]
        page = st.radio(
            "메뉴",
            menus,
            label_visibility="collapsed",
        )
        st.divider()
        render_crawl_status()
        actor = ""
        if settings.read_only:
            st.caption("읽기 전용")
        else:
            actor = st.text_input("검토자 이름", os.getenv("OPERATOR", "운영지원팀"))
        if st.button("목록 새로고침", width="stretch"):
            return_to_list()
        if not settings.read_only and config.MODE == "live":
            render_crawl_button()
        if st.session_state.get("report"):
            st.text(st.session_state.report)
        if settings.ai_error:
            st.warning(f"AI 분석 설정을 확인하세요. {settings.ai_error}")
        st.caption(
            ("PostgreSQL" if config.DB else "SQLite")
            if settings.read_only
            else ("AI " + settings.ai_mode + " 사용 가능" if settings.ai_ready else "규칙으로 주차와 이름 추천")
            + "　·　"
            + ("PostgreSQL" if config.DB else "SQLite")
        )
        if not settings.read_only and config.SINK == "google":
            for k, v in config.IDS.items():
                st.link_button(
                    {"study": "스터디", "members": "활동 인원", "task": "과제"}[k]
                    + " 시트 열기",
                    "https://docs.google.com/spreadsheets/d/" + v + "/edit",
                )
        if st.session_state.get("auth") and st.button("로그아웃"):
            st.session_state.clear()
            st.rerun()
    return page, actor.strip()
