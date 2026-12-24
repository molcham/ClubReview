import streamlit as st


def configure_page():
    st.set_page_config(page_title="모비클럽 · 인증 관리", page_icon="📘", layout="wide")
    st.markdown(
        """<style>
    .block-container{max-width:1250px;padding:3.2rem 2.6rem 5rem}
    [data-testid=stSidebar]{background:#eaf1f0}
    h1,h2,h3{letter-spacing:-.04em;word-break:keep-all}
    .kicker{font:700 12px system-ui;letter-spacing:.11em;color:#18756b;margin-bottom:6px}
    .paper{white-space:pre-wrap;overflow-wrap:anywhere;font-size:16px;line-height:1.8}
    div[class*="st-key-card_"] button{width:100%;min-height:148px;justify-content:flex-start;text-align:left;background:white;border:1px solid #dae5e5;border-radius:16px;padding:20px;box-shadow:0 2px 3px #173f4306}
    div[class*="st-key-card_"] button:hover{border-color:#14766c;box-shadow:0 3px 14px #15374710}
    div[class*="st-key-card_"] button > div{width:100%}
    div[class*="st-key-card_"] button p{text-align:left;font-size:14px;color:#536974;line-height:2}
    div[class*="st-key-card_"] button strong{font-size:19px;color:#152e38;line-height:1.7}
    div[class*="st-key-card_"] button em{font-style:normal;color:#107368;font-weight:650;font-size:13px}
    [data-testid=stMetricValue]{font-weight:640}
    @media(max-width:650px){.block-container{padding:3rem 1rem}}
    </style>""",
        unsafe_allow_html=True,
    )
