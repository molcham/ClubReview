import hmac
import json
import os
import re
import subprocess
import sys
from html import escape

import streamlit as st

from club import evidence as ev
from club import review, sheets
from club import storage as db
from club.config import (
    BOARDS,
    COHORT,
    DB,
    IDS,
    LABEL,
    MODE,
    NAVER_SESSION,
    ROOT,
    SINK,
    STATUS,
    TABS,
    TEAM,
    ReviewError,
    nickname,
    roster,
)
from club.crawl_status import ALREADY_RUNNING_EXIT
from club.crawl_status import MESSAGES as CRAWL_MESSAGES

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
STAGE = {
    "open": "검토 대기",
    "hold": "보류",
    "pending": "전송 대기",
    "done": "반영 완료",
    "released": "대기 해제",
}
HISTORY_LABEL = {**LABEL, "buddy": "친바 참여 (이전 기록)"}
HISTORY_STATUS = {**STATUS, "buddy": ("불참", "참여")}
DEST = "Google Sheets" if SINK == "google" else "로컬 Excel"
READ_ONLY = os.getenv("READ_ONLY", "0") == "1"
AI = os.getenv("AI_MODE", "off")
AI_PROVIDER = ev.ai_provider()
AI_READY = False
AI_CONFIG_ERROR = ""
if not READ_ONLY and AI != "off":
    try:
        ev.ai_settings(AI, AI_PROVIDER)
    except ev.AIAnalysisError as exc:
        AI_CONFIG_ERROR = str(exc)
    else:
        AI_READY = True


def plain(text):
    st.markdown('<div class="paper">' + escape(str(text)) + "</div>", unsafe_allow_html=True)


def label(text):
    st.markdown('<div class="kicker">' + escape(text) + "</div>", unsafe_allow_html=True)


def clean(text):
    text = text.replace("[", "［").replace("]", "］")
    return re.sub(r"[\\*_\[\]`<>!$~|]", " ", text).replace("\n", " ").strip()


def warn(e):
    st.error(
        str(e)
        if isinstance(e, ReviewError)
        else f"처리하지 못했습니다 ({type(e).__name__}). 연결, 권한, 양식을 확인하세요. 승인 직후라면 반영 이력도 확인하세요."
    )


def back(msg=""):
    st.session_state.pop("selected", None)
    st.session_state.flash = msg
    st.rerun()


# 운영진 로그인 화면
def auth():
    pw = os.getenv("ADMIN_PASSWORD", "")
    if not pw and (
        MODE == "live"
        or SINK == "google"
        or DB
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


def crawl_health():
    summary = db.crawl_summary()
    attempt, success = summary["last_attempt"], summary["last_success"]
    st.caption("마지막 수집 시도: " + (attempt["started"] if attempt else "기록 없음"))
    st.caption("마지막 전체 성공: " + (success["finished"] if success else "기록 없음"))
    if not attempt:
        return
    st.caption("수집 결과: " + CRAWL_MESSAGES.get(attempt["status"], attempt["status"]))
    if attempt.get("reason"):
        st.warning(CRAWL_MESSAGES.get(attempt["reason"], "실행 설정 확인 필요"))
    if attempt.get("notification") in ("delivery_failed", "config_error", "disabled"):
        st.caption("로그인 알림: " + attempt["notification"])
    with st.expander("게시판별 수집 결과 · 최근 실행"):
        for run in db.crawl_runs(10):
            st.caption(
                run["started"]
                + " · "
                + CRAWL_MESSAGES.get(run["status"], run["status"])
                + (" · 새 글만 수집" if run.get("new_only") else "")
                + " · "
                + run["id"]
            )
            st.table(
                [
                    {
                        "게시판": BOARDS[b],
                        "상태": CRAWL_MESSAGES.get(r["status"], r["status"]),
                        "목록 발견": r["discovered"],
                        "수집": r["collected"],
                        "신규·변경": r["changed"],
                        "동일": r["unchanged"],
                        "기존 글 제외": r.get("skipped_existing", 0),
                        "사진": r["images"],
                        "PDF": r["pdfs"],
                        "실패 글": r["failed"],
                        "사유": ", ".join(
                            dict.fromkeys(
                                CRAWL_MESSAGES.get(f["code"], f["code"]) for f in r["failures"]
                            )
                        ),
                    }
                    for b, r in run.get("boards", {}).items()
                ]
            )

# 수동 실행 크롤러
def manual_crawl():
    remote = os.getenv("REMOTE_UI") == "1"
    setup = ""

    if remote and not DB:
        setup = "수동 수집을 사용하려면 Supabase 연결을 설정하세요."
    elif not NAVER_SESSION.is_file():
        setup = "수동 수집을 사용하려면 배포 담당자가 네이버 세션을 설정해야 합니다."

    clicked = st.button("새 카페 글 수집", width="stretch", disabled=bool(setup))
    if setup:
        st.caption(setup)
    if not clicked:
        return

    command = [sys.executable, "-m", "club.crawl", "--new-only"]
    if remote:
        command.append("--require-database")
        if os.getenv("CRAWL_HEADLESS", "1") == "0":
            command = ["xvfb-run", "-a", *command]

    with st.spinner("세 게시판에서 새 글을 찾는 중입니다."):
        try:
            result = subprocess.run(
                command,
                check=False,
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=600,
            )
        except subprocess.TimeoutExpired:
            message = "시간이 초과되었습니다. 게시판별 수집 결과를 확인하세요."
        else:
            if result.returncode == 0:
                message = "새 글 확인 완료. 게시판별 수집 결과를 확인하세요."
            elif result.returncode == ALREADY_RUNNING_EXIT:
                message = "이미 수집 중입니다. 완료 후 목록을 새로고침하세요."
            else:
                try:
                    report = json.loads(result.stdout)
                except ValueError:
                    message = "수집을 시작하거나 기록하지 못했습니다. 서버 연결을 확인하세요."
                else:
                    failures = [
                        f"{BOARDS[b]} · {CRAWL_MESSAGES[code]}"
                        for b, r in report["boards"].items()
                        for code in dict.fromkeys(r["failures"])
                    ]
                    if report["reason"]:
                        failures.append(CRAWL_MESSAGES[report["reason"]])
                    message = (
                        "\n".join(failures)
                        or "수집에 실패했습니다. 게시판별 결과를 확인하세요."
                    )

    st.session_state.report = message
    back()



# 왼쪽 사이드바 UI
def navigation():
    with st.sidebar:
        label("MOBI   /   CLUB")
        st.subheader("운영지원팀")
        st.caption(
            f"{COHORT}　·　{'가상 게시글' if MODE == 'demo' else '네이버 카페'}　·　{DEST}"
        )
        menus = ["인증 게시글"] if READ_ONLY else ["인증 게시글", "주차별 기록", "반영 이력"]
        page = st.radio(
            "메뉴",
            menus,
            label_visibility="collapsed",
        )
        st.divider()
        crawl_health()
        actor = ""
        if READ_ONLY:
            st.caption("읽기 전용")
        else:
            actor = st.text_input("검토자 이름", os.getenv("OPERATOR", "운영지원팀"))
        if st.button("목록 새로고침", width="stretch"):
            back()
        if not READ_ONLY and MODE == "live":
            manual_crawl()
        if st.session_state.get("report"):
            st.text(st.session_state.report)
        if AI_CONFIG_ERROR:
            st.warning(f"AI 분석 설정을 확인하세요. {AI_CONFIG_ERROR}")
        st.caption(
            ("PostgreSQL" if DB else "SQLite")
            if READ_ONLY
            else ("AI " + AI + " 사용 가능" if AI_READY else "규칙으로 주차와 이름 추천")
            + "　·　"
            + ("PostgreSQL" if DB else "SQLite")
        )
        if not READ_ONLY and SINK == "google":
            for k, v in IDS.items():
                st.link_button(
                    {"study": "스터디", "members": "활동 인원", "task": "과제"}[k]
                    + " 시트 열기",
                    "https://docs.google.com/spreadsheets/d/" + v + "/edit",
                )
        if st.session_state.get("auth") and st.button("로그아웃"):
            st.session_state.clear()
            st.rerun()
    return page, actor.strip()

#실제 인증 게시물 목록
def inbox(posts):
    label("REVIEW INBOX　 /　 " + COHORT)
    st.title("인증 게시글")
    st.caption(
        "읽기 전용 모드입니다. 게시글과 증빙을 열어 확인할 수 있습니다."
        if READ_ONLY
        else "게시글을 열어 근거와 대상을 확인하세요. 승인한 기록만 " + DEST + "에 반영됩니다."
    )
    for c, (k, title) in zip(
        st.columns(4),
        [
            ("all", "전체 게시글"),
            ("open", "검토 대기"),
            ("hold", "보류 · 전송 대기"),
            ("done", "반영 완료"),
        ],
    ):
        c.metric(
            title,
            sum(
                k == "all" or p["stage"] == k or (k == "hold" and p["stage"] == "pending")
                for p in posts
            ),
            border=True,
        )
    a, b, c = st.columns([1, 1, 1.6])
    board = a.selectbox(
        "게시판", ["all", *BOARDS], format_func=lambda x: BOARDS.get(x, "전체 게시판")
    )
    state = b.selectbox(
        "진행 상태",
        ["all", "open", "hold", "pending", "done"],
        format_func=lambda x: STAGE.get(x, "전체 상태"),
    )
    term = c.text_input("검색", placeholder="제목, 작성자 또는 본문")
    filtered = [
        p
        for p in posts
        if board in ("all", p["board"])
        and state in ("all", p["stage"])
        and term.lower() in (p["title"] + p["author"] + p["body"]).lower()
    ]
    if AI_READY:
        with st.expander("여러 글의 AI 요약 준비"):
            consent()
            targets = [p for p in filtered if not p["ai"] and p["stage"] in ("open", "hold")][
                :20
            ]
            if st.button(f"현재 목록에서 {len(targets)}건 전송 및 분석", disabled=not targets):
                completed = 0
                try:
                    for p in targets:
                        with st.spinner("분석 중"):
                            db.save_ai(p, ev.analyze(p))
                        completed += 1
                except ev.AIAnalysisError as exc:
                    st.error(f"{completed}건 분석 완료. {exc}")
                else:
                    st.rerun()
    if not filtered:
        st.info("해당 게시글이 없습니다.")
    for i, p in enumerate(filtered):
        if i % 2 == 0:
            cols = st.columns(2)
        status = "" if p["stage"] == "open" else "　·　" + STAGE[p["stage"]]
        title = f"*{BOARDS[p['board']]}{status}*  \n**{clean(p['title'])}**  \n{clean(p['author'])}　·　{clean(p['date'])}"
        if cols[i % 2].button(title, key="card_" + p["id"], width="stretch"):
            st.session_state.selected = p["id"]
            st.rerun()


def consent():
    st.caption(
        f"실행 시 {AI_PROVIDER.name}에 제목·작성자·본문과 PDF 추출문 일부를 보냅니다. "
        + ("사진과 PDF 첫 장도 최대 4장 전송합니다. " if AI == "vision" else "")
        + "외부 전송 허용 여부를 확인하세요. 호출 비용이 발생할 수 있습니다."
    )


def show_files(p):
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

# 조,주차,회원 선택,반영 미리보기,승인,보류 버튼
def editor(s, p, actor, kind, data):
    key = (p["id"] + p["rev"] if p else "manual") + kind
    choices = roster(kind)
    if kind == "mentor":
        teams = list(dict.fromkeys(TEAM.values()))
        suggested = {TEAM[n] for n in data["yes"] + data["no"]}
        team = st.selectbox(
            "멘토멘티 조",
            teams,
            index=teams.index(next(iter(suggested))) if len(suggested) == 1 else None,
            key=key + "team",
        )
        if not team:
            if p and st.button("조 확인 전 보류", disabled=not actor):
                db.hold(p, "조 확인 필요", actor)
                back("보류했습니다.")
            return
        choices = [n for n in choices if TEAM[n] == team]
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
            STATUS[kind][v] + " 회원",
            choices,
            [n for n in data[field] if n in choices],
            format_func=nickname,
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
        back("보류했습니다. 시트는 변경되지 않았습니다.")
    if not marks or not week:
        return
    snapshot_key = "seen_" + key
    # 승인 버튼을 누르기 직전에 본 표와 현재 시트 값을 비교해 재확인이 필요한지 판단한다.
    snapshot = st.session_state.get(snapshot_key)
    rows = sheets.plan(s, kind, week, marks)
    st.session_state[snapshot_key] = (week, marks.copy(), rows)
    st.markdown(f"**{DEST}　/　{TABS[kind]}　/　{week}주차**")
    st.table(
        [
            {
                "회원": n,
                "셀": r["cell"],
                "기존": "빈칸" if r["before"] in ("", None) else str(r["before"]),
                "반영": STATUS[kind][r["value"]] + f" ({r['value']})",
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
            raise ReviewError("표시 이후 대상 또는 값이 달라졌습니다. 표를 재확인하세요.")
        review.approve(s, p, kind, week, marks, actor, note, rows)
        back(f"{TABS[kind]} {week}주차 {len(marks)}명의 값을 확인했습니다.")





# 게시글 상세 화면
def detail(s, p, actor):
    if st.button("← 게시글 목록"):
        back()
    label(BOARDS[p["board"]] + "　 /　 " + STAGE[p["stage"]])
    st.title(clean(p["title"]))
    st.caption(clean(p["author"]) + "　·　" + p["date"] + "　·　한국 시간")
    if p["url"]:
        st.link_button("네이버 카페 원문 열기 ↗", p["url"])
    left, right = st.columns([1.16, 1], gap="large")
    with left, st.container(border=True):
        st.subheader("게시글 원문")
        plain(p["body"])
        show_files(p)
        if MODE == "demo":
            st.caption("시연용 가상 자료입니다. 스터디 사진은 생성 이미지입니다.")
    with right:
        if READ_ONLY:
            st.info("읽기 전용 모드입니다. 점수 반영은 Google Sheets 인증 연결 후 사용할 수 있습니다.")
            return
        with st.container(border=True):
            st.subheader("검토 및 반영")
            if p["note"]:
                plain(p["note"])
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
                plain(a["summary"])
                plain(
                    f"주차 추정 {a['week'] or '미상'} · 이름 {', '.join(a['names']) or '미상'} · 사진 인원 {a['people'] if a['people'] is not None else '판독 안 됨'}"
                )
            if AI_READY:
                consent()
                if st.button("이 글 AI 분석"):
                    try:
                        db.save_ai(p, ev.analyze(p))
                    except ev.AIAnalysisError as exc:
                        st.error(str(exc))
                    else:
                        st.rerun()
            for w in data["warnings"]:
                st.warning(clean(w))
            if data["papers"]:
                st.caption(
                    "PDF에서 찾은 회원　"
                    + (", ".join(sorted(ev.names_in(" ".join(data["papers"])))) or "확인 불가")
                )
            st.caption(
                "기본 선택은 작성자 또는 본문 명단과 주차를 기준으로 합니다. 원문과 다른 항목을 수정하세요."
            )
            editor(s, p, actor, kind, data)


def ledger(s, actor):
    st.title("주차별 기록")
    kind = st.selectbox("활동", list(LABEL), format_func=LABEL.get)
    table = sheets.grid(s, kind)
    st.caption("빈칸은 미확인입니다. 글이 없는 회원은 마감 후 별도로 확인하세요.")
    st.table(
        [
            dict(
                회원=nickname(n),
                **{
                    f"{i}주": STATUS[kind][int(v)]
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
    if SINK == "local":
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
        editor(s, None, actor, kind, dict(week=None, yes=[], no=[], warnings=[]))

# 반영 이력 화면 
def history(s, actor):
    st.title("반영 이력")
    items = db.history()
    if not items:
        st.info("처리한 기록이 없습니다.")
    for d in items:
        pending = d["stage"] == "pending"
        with st.expander(STAGE[d["stage"]] + "　·　" + clean(d["title"]), expanded=pending):
            plain(
                d["date"][:19].replace("T", " ") + "　" + d["actor"] + "　" + d.get("note", "")
            )
            if d.get("url"):
                st.link_button("원문", d["url"], key="link" + d["id"])
            if "kind" in d:
                st.write(HISTORY_LABEL[d["kind"]], d["week"], "주차")
                st.table(
                    [
                        {
                            "회원": n,
                            "셀": r["cell"],
                            "기존": "빈칸" if r["before"] in ("", None) else str(r["before"]),
                            "요청": HISTORY_STATUS[d["kind"]][r["value"]],
                        }
                        for n, r in d["rows"].items()
                    ]
                )
            if d.get("verified"):
                st.caption("시트 확인 완료　" + d["verified"][:19].replace("T", " ") + " KST")
            if d.get("reason"):
                plain(d["reason"])
            if pending:
                if d["kind"] in TABS:
                    if st.button("시트 확인 및 재시도", key=d["id"]):
                        review.retry(s, d["id"])
                        st.rerun()
                else:
                    st.info("이전 활동의 전송 대기 건입니다. 시트를 확인한 뒤 아래에서 대기를 해제하세요.")
                reason = st.text_input(
                    "시트를 직접 확인한 경우 해제 사유 입력", key="reason" + d["id"]
                )
                if st.button(
                    "전송 대기 해제 (시트 값은 유지)",
                    key="release" + d["id"],
                    disabled=not reason.strip(),
                ):
                    review.release(d["id"], actor, reason)
                    st.rerun()



# 어떤 화면을 열지 결정하는 메인 메서드


def main():
    auth()
    if not READ_ONLY and not st.session_state.get("ready"):
        db.init()
        if MODE == "demo":
            ev.load_demo()
        st.session_state.ready = True
    page, actor = navigation()
    if msg := st.session_state.pop("flash", ""):
        st.success(msg)
    s = None if READ_ONLY else sheets.client()
    if page == "주차별 기록" and not READ_ONLY:
        ledger(s, actor)
    elif page == "반영 이력" and not READ_ONLY:
        history(s, actor)
    else:
        posts = db.posts()
        p = next((p for p in posts if p["id"] == st.session_state.get("selected")), None)
        if p:
            detail(s, p, actor)
        else:
            inbox(posts)


try:
    main()
except Exception as exc:
    warn(exc)
