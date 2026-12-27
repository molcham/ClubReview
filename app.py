import streamlit as st

from club import config
from club.integrations import sheets
from club.repositories import storage as db
from club.services import evidence
from club.ui.auth import authenticate
from club.ui.common import show_error
from club.ui.pages.post_detail import render_post_detail
from club.ui.pages.post_list import render_post_list
from club.ui.pages.review_history import render_review_history
from club.ui.pages.score_ledger import render_score_ledger
from club.ui.settings import load_ui_settings
from club.ui.sidebar import render_sidebar
from club.ui.styles import configure_page


def main():
    configure_page()
    settings = load_ui_settings()
    authenticate()
    if not settings.read_only and not st.session_state.get("ready"):
        db.init()
        if config.MODE == "demo":
            evidence.load_demo()
        st.session_state.ready = True

    page, actor = render_sidebar(settings)
    if msg := st.session_state.pop("flash", ""):
        st.success(msg)

    sheet_client = None if settings.read_only else sheets.client()
    if page == "주차별 기록" and not settings.read_only:
        render_score_ledger(sheet_client, actor, settings)
    elif page == "반영 이력" and not settings.read_only:
        render_review_history(sheet_client, actor)
    else:
        posts = db.posts()
        selected = st.session_state.get("selected")
        post = next((p for p in posts if p["id"] == selected), None)
        if post:
            render_post_detail(sheet_client, post, actor, settings)
        else:
            render_post_list(posts, settings)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        show_error(exc)
