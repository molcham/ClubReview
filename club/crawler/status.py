"""Stable public status codes. Never persist browser/HTTP exception text."""

from club.config import ReviewError

ALREADY_RUNNING_EXIT = 3

MESSAGES = {
    "success": "정상 수집",
    "empty": "빈 게시판",
    "no_new_posts": "새 글 없음",
    "article_unavailable": "네이버에서 글 본문을 불러오지 못했습니다.",
    "partial": "일부 수집 실패",
    "failed": "수집 실패",
    "running": "수집 중 (종료 기록이 없으면 실행 중단 여부 확인)",
    "not_run": "아직 확인하지 않음",
    "auth_required": "로그인 만료 또는 추가 인증 필요. 운영자 직접 로그인 후 세션 교체",
    "permission_denied": "게시판 읽기 권한 또는 가입 상태 확인 필요",
    "structure_changed": "목록·본문 구조 또는 페이지 이동 확인 필요",
    "network_error": "네트워크·HTTP 응답 오류",
    "config_error": "MODE, 게시판 URL, 페이지 수 또는 세션 파일 설정 확인 필요",
    "storage_error": "DB 저장 실패 또는 검토 전송 대기 중 원문 변경",
    "browser_error": "Chromium 시작 또는 실행 실패",
    "asset_error": "일부 사진·첨부 원본 수집 실패",
    "scan_limit": "최대 페이지 수에 도달해 전체 새 글 확인을 완료하지 못함. MAX_PAGES 증가 필요",
    "interrupted": "실행이 중단됨",
    "already_running": "동일한 수집 작업이 실행 중임",
}


class CrawlFailure(ReviewError):
    def __init__(self, code):
        self.code = code
        super().__init__(MESSAGES[code])
