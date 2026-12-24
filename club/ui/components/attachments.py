import streamlit as st

from club.repositories import storage as db
from club.services import evidence as ev


def render_attachments(p):
    for i, a in enumerate(p["assets"]):
        raw = db.blob(a)
        st.divider()
        st.caption(a["name"] + "　·　" + a["quality"])
        try:
            if a["type"] == "image":
                st.image(ev.image_preview(raw), width="stretch")
            if a["type"] == "pdf":
                first, total = ev.pdf_page(raw, 0)
                index = (
                    st.number_input("페이지", 1, total, key=p["id"] + str(i)) - 1
                    if total > 1
                    else 0
                )
                st.image(ev.pdf_page(raw, index)[0] if index else first, width="stretch")
            if a["type"] == "file":
                st.warning("미리보기를 지원하지 않습니다. 출처를 확인한 뒤 여세요.")
        except Exception:
            st.warning("미리보기에 실패했습니다. 원본을 확인하세요.")
        st.download_button(
            "파일 다운로드", raw, file_name=a["name"], key="dl" + p["id"] + str(i)
        )
