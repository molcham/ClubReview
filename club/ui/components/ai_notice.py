import streamlit as st


def render_ai_notice(settings):
    st.caption(
        f"실행 시 {settings.ai_provider.name}에 제목·작성자·본문과 PDF 추출문 일부를 보냅니다. "
        + ("사진과 PDF 첫 장도 최대 4장 전송합니다. " if settings.ai_mode == "vision" else "")
        + "외부 전송 허용 여부를 확인하세요. 호출 비용이 발생할 수 있습니다."
    )
