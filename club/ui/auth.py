import hmac
import os

import streamlit as st

from club import config


def authenticate():
    pw = os.getenv("ADMIN_PASSWORD", "")
    if not pw and (
        config.MODE == "live"
        or config.SINK == "google"
        or config.DB
        or st.get_option("server.address") not in ("127.0.0.1", "localhost")
    ):
        st.error("이 환경에서는 .env에 ADMIN_PASSWORD를 설정하고 재시작하세요.")
        st.stop()
    if pw and not st.session_state.get("auth"):
        st.title("운영진 로그인")
        with st.form("login"):
            value = st.text_input("관리자 비밀번호", type="password")
            if st.form_submit_button("로그인"):
                if hmac.compare_digest(value.encode(), pw.encode()):
                    st.session_state.auth = True
                    st.rerun()
                st.error("비밀번호를 확인하세요.")
        st.stop()
