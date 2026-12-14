import hashlib
import json
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
CFG = json.loads((ROOT / "club.json").read_text(encoding="utf8"))
COHORT = CFG["cohort"]
TEAM = {n: t for t, names in CFG["teams"].items() for n in names}
NAMES = list(TEAM)
BOARDS = {"task": "과제", "tech": "기술 스터디", "mentor": "멘토멘티 스터디"}
TABS = {
    "task": "엔지",
    "tech": "기술 스터디",
    "mentor": "멘토멘티",
}
LABEL = {
    "task": "과제 제출",
    "tech": "기술 스터디",
    "mentor": "멘토멘티 출결",
}
STATUS = {
    "task": ("미제출", "제출"),
    "tech": ("결석", "출석"),
    "mentor": ("결석", "출석"),
}
MODE = os.getenv("MODE", "demo")
SINK = os.getenv("SINK", "local")
IDS = {k: os.getenv(k.upper() + "_ID", "") for k in ("task", "study", "members")}
DB = os.getenv("DATABASE_URL", "")
PRIVATE = Path(os.getenv("CLUB_HOME", ROOT / "private"))
NAVER_SESSION = Path(os.getenv("NAVER_SESSION_FILE", PRIVATE / "naver.json"))
if MODE not in ("demo", "live") or SINK not in ("local", "google"):
    raise ValueError("MODE / SINK 설정 오류")


def digest(data):
    return hashlib.sha256(data).hexdigest()


SPACE = (
    MODE + "_" + SINK + "_" + digest(str(IDS if SINK == "google" else PRIVATE).encode())[:12]
)
HOME = PRIVATE / SPACE
HOME.mkdir(parents=True, exist_ok=True, mode=0o700)


def roster(kind):
    return CFG["tech"] if kind == "tech" else NAMES


def nickname(n):
    return COHORT + " " + n


def book(kind):
    return "task" if kind == "task" else "study"


class ReviewError(ValueError):
    pass
