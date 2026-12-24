import re
from html import escape

import streamlit as st

from club import config


def render_text(text):
    st.markdown('<div class="paper">' + escape(str(text)) + "</div>", unsafe_allow_html=True)


def render_label(text):
    st.markdown('<div class="kicker">' + escape(text) + "</div>", unsafe_allow_html=True)


def clean_text(text):
    text = text.replace("[", "［").replace("]", "］")
    return re.sub(r"[\\*_\[\]`<>!$~|]", " ", text).replace("\n", " ").strip()


def show_error(e):
    st.error(
        str(e)
        if isinstance(e, config.ReviewError)
        else f"처리하지 못했습니다 ({type(e).__name__}). 연결, 권한, 양식을 확인하세요. 승인 직후라면 반영 이력도 확인하세요."
    )


def return_to_list(msg=""):
    st.session_state.pop("selected", None)
    st.session_state.flash = msg
    st.rerun()
