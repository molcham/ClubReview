from club import config

STAGE = {
    "open": "검토 대기",
    "hold": "보류",
    "pending": "전송 대기",
    "done": "반영 완료",
    "released": "대기 해제",
}
HISTORY_LABEL = {**config.LABEL, "buddy": "친바 참여 (이전 기록)"}
HISTORY_STATUS = {**config.STATUS, "buddy": ("불참", "참여")}
