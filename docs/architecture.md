# 코드 구조

| 위치 | 역할 |
|---|---|
| `app.py`, `club/ui/` | Streamlit 진입점, 화면 및 사용자 입력 |
| `club/crawler/` | 네이버 수집 실행, 수동 실행 명령, 상태 코드 |
| `club/services/` | 증빙 정보 추출·검증, AI 분석, 승인 및 보류 |
| `club/repositories/` | PostgreSQL/SQLite 저장 및 트랜잭션 |
| `club/integrations/` | Sheets/Excel 접근과 Google 인증 |
| `club/operations/` | 주간 수집 일정, 로그인 장애 알림 |
| `club/config.py`, `club/setup_env.py` | 설정 로딩 및 환경 점검 |

기존 운영 명령은 유지한다. 루트의 `club/crawl.py`, `club/sheets.py`,
`club/google_auth.py`, `club/schedule.py`는 해당 패키지의 CLI를 호출하는 진입점이다.
내부 Python import는 새 패키지 경로를 사용한다. Render 및 Docker 설정은 변경하지 않는다.

## 증빙 검증

`club/services/evidence.py`는 기존 규칙 기반 정보 추출, PDF·사진 처리, AI 분석 및 증빙 검증을 담당한다. DB 스키마, 검토 상태, 반환 필드와 경고 문구는 유지한다.

## 테스트

`python -m pytest -q`로 실행한다. 기존 전체 테스트는 합성 `demo/`, `templates/` 자료가 필요하다.
운영 회원 자료나 실제 점수표는 테스트용으로 사용하지 않는다.
