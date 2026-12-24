import streamlit as st

from club import config
from club.integrations import sheets
from club.repositories import storage as db
from club.services import review
from club.ui.common import return_to_list


def render_review_form(s, p, actor, kind, data, settings):
    key = (p["id"] + p["rev"] if p else "manual") + kind
    choices = config.roster(kind)
    if kind == "mentor":
        teams = list(dict.fromkeys(config.TEAM.values()))
        suggested = {config.TEAM[n] for n in data["yes"] + data["no"]}
        team = st.selectbox(
            "멘토멘티 조",
            teams,
            index=teams.index(next(iter(suggested))) if len(suggested) == 1 else None,
            key=key + "team",
        )
        if not team:
            if p and st.button("조 확인 전 보류", disabled=not actor):
                db.hold(p, "조 확인 필요", actor)
                return_to_list("보류했습니다.")
            return
        choices = [n for n in choices if config.TEAM[n] == team]
        key += team
    week = st.selectbox(
        "반영 주차",
        range(1, 8),
        index=data["week"] - 1 if data["week"] else None,
        format_func=lambda w: f"{w}주차",
        key=key + "week",
    )
    marks = {}
    for v, field in [(1, "yes"), (0, "no")]:
        selected = st.multiselect(
            config.STATUS[kind][v] + " 회원",
            choices,
            [n for n in data[field] if n in choices],
            format_func=config.nickname,
            placeholder="회원을 선택하세요",
            key=key + field,
        )
        if set(selected) & marks.keys():
            st.error("같은 사람을 두 번 선택했습니다.")
            return
        marks.update(dict.fromkeys(selected, v))
    st.caption("선택하지 않은 회원의 값은 유지됩니다.")
    note = st.text_input(
        "검토 메모" if p else "직접 입력 근거 (필수)",
        key=key + "note",
        placeholder="예) B조 참여자에게 확인함",
    )
    if p and st.button("보류하고 목록으로", key=key + "hold", disabled=not actor):
        db.hold(p, note or "추가 확인 필요", actor)
        return_to_list("보류했습니다. 시트는 변경되지 않았습니다.")
    if not marks or not week:
        return
    snapshot_key = "seen_" + key
    # 승인 버튼을 누르기 직전에 본 표와 현재 시트 값을 비교해 재확인이 필요한지 판단한다.
    snapshot = st.session_state.get(snapshot_key)
    rows = sheets.plan(s, kind, week, marks)
    st.session_state[snapshot_key] = (week, marks.copy(), rows)
    st.markdown(f"**{settings.destination}　/　{config.TABS[kind]}　/　{week}주차**")
    st.table(
        [
            {
                "회원": n,
                "셀": r["cell"],
                "기존": "빈칸" if r["before"] in ("", None) else str(r["before"]),
                "반영": config.STATUS[kind][r["value"]] + f" ({r['value']})",
            }
            for n, r in rows.items()
        ]
    )
    sheets.check_conflicts(rows)
    blocked = not actor or (not p and not note.strip())
    if data["warnings"]:
        blocked |= not st.checkbox(
            "경고 사유와 원본을 대조해 위 명단을 확인했습니다.",
            key=key + str(week) + str(marks),
        )
    if st.button(
        f"확인 완료 · {len(marks)}명 반영",
        type="primary",
        disabled=blocked,
        width="stretch",
    ):
        if snapshot != (week, marks, rows):
            raise config.ReviewError("표시 이후 대상 또는 값이 달라졌습니다. 표를 재확인하세요.")
        review.approve(s, p, kind, week, marks, actor, note, rows)
        return_to_list(f"{config.TABS[kind]} {week}주차 {len(marks)}명의 값을 확인했습니다.")
