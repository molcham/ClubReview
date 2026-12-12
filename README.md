# 동아리 과제/스터디 게시물 검사 및 점수 기입 자동화 툴

운영진이 동아리가 운영하는 네이버 카페 글과 증빙을 한 화면에서 보고, 추천된 주차와 회원을 고쳐서 승인합니다. 점수표의 회원 행과 주차 열은 프로그램이 찾습니다. 보류하면 점수표가 그대로 유지됩니다.

### 실제 네이버 카페 게시글

<p>
  <img width="30%" alt="네이버 카페 게시글 1" src="https://github.com/user-attachments/assets/da93f035-7b04-426f-a04d-5399002a37c2" />
  <img width="30%" alt="네이버 카페 게시글 2" src="https://github.com/user-attachments/assets/94bb3011-ee5a-4bde-b5ca-ceb1e766d9ec" />
  <img width="30%" alt="네이버 카페 게시글 3" src="https://github.com/user-attachments/assets/4b6f25d1-d367-41de-a62c-7e0d78df5d7a" />
</p>

### 자동화 도구로 수집한 결과

<img width="35%" alt="자동화 도구에서 확인한 네이버 카페 게시글 수집 결과" src="https://github.com/user-attachments/assets/8cafae22-26d1-4b4c-af1c-68765f75d372" />

#### 결과 확인 후 구글 시트 자동 업데이트

<img height="35%" alt="스크린샷 2026-12-11 오후 2 11 07" src="https://github.com/user-attachments/assets/a39b1545-2f42-4a48-a97b-ef65017e44c5" />

### 운영 대시보드 ( 현재 수정중, 읽기 모드 가능 )

[ClubReview 운영 대시보드 열기](https://clubreview.onrender.com/)

- **대시보드 패스워드=lYt1B28-MCRo0-q9C_NuHP6iqr5VE3pt**

## 1. 먼저 실행하기

Python 3.11 또는 3.12를 권장합니다. 압축을 전부 풀고 해당 폴더에서 실행하세요. 첫 설치에는 인터넷이 필요합니다.

- macOS에서는 터미널에 `bash start.command`를 입력합니다. 터미널에 `cd `를 입력한 후 폴더를 끌어다 놓으면 해당 위치로 이동할 수 있습니다.
- Windows에서는 `start.bat`을 실행합니다.
- 브라우저가 열리지 않으면 [로컬 대시보드](http://localhost:8501)를 엽니다. 종료할 때는 터미널에서 Ctrl+C를 누릅니다.
  - **대시보드 패스워드=lYt1B28-MCRo0-q9C_NuHP6iqr5VE3pt**

직접 실행하는 경우 다음 명령을 사용합니다.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

이후의 Python 명령은 위 가상환경에서 실행합니다. Windows PowerShell에서는 `.venv\Scripts\python.exe`를 python 대신 사용할 수 있습니다.

기본값은 가상 게시글, SQLite, 로컬 Excel, AI 꺼짐입니다. 로그인이 필요 없습니다. 승인한 실제 작업 파일은 private 아래에 저장됩니다. **주차별 기록**에서 내려받아 Excel로 열면 수식이 다시 계산됩니다. templates 폴더는 초기 양식입니다.



## 2. Google Sheets 연결

서비스 계정 키 생성이 조직 정책으로 제한되면 [사용자 OAuth 로컬 로그인 안내](docs/사용설명서.md)를 사용합니다. 로컬 `.env`는 `GOOGLE_AUTH_MODE=oauth`로 설정되어 있으며, 아래 서비스 계정 방식은 승인된 키가 있는 환경에만 적용합니다.

운영팀 원본은 Excel 파일입니다. 아래의 새 Google 문서에 36기용 양식을 만들어 두었습니다. 문서 ID는 .env.example에 들어 있습니다. **원본 ID로 바꾸지 마세요.** 행, 열, 기수와 탭이 다른 운영 양식은 별도 매핑이 필요합니다.

- [스터디 및 친바](https://docs.google.com/spreadsheets/d/117rUQm5_IBJL5eJPfg8v9hF56sfUtX39owEn-vkDzz4/edit?usp=drivesdk)
- [BASE 과제](https://docs.google.com/spreadsheets/d/1KQ-rQu9hF0WmiZgEQlUGQYztudBWvBNA31g-psZwnao/edit?usp=drivesdk)
- [활동 인원](https://docs.google.com/spreadsheets/d/1SjxIjMxB4EbnU88vLmwbf9NyfZWA7VBhab7dO54ATAE/edit?usp=drivesdk)

1. 프로젝트 폴더에서 `cp .env.example .env`를 실행합니다. Windows에서는 `copy .env.example .env`를 사용합니다.
2. Google Cloud 프로젝트에서 Google Sheets API를 사용 설정하고, 서비스 계정을 하나 만듭니다. JSON 키를 프로젝트의 `private/service.json`으로 저장합니다. 키는 채팅이나 저장소에 올리지 마세요.
3. JSON의 client_email 주소에 새 스터디·과제 문서의 편집 권한과 활동 인원 문서의 보기 권한을 부여합니다. 공개 링크는 필요 없습니다.
4. .env에서 SINK=google로 바꾸고 ADMIN_PASSWORD에 긴 임의 문자열을 지정합니다. 우선 MODE=demo를 유지한 채 앱을 재시작합니다.
5. 터미널에서 `python -m club.sheets`를 실행하면 쓰기 없이 명단과 네 탭의 구조를 확인할 수 있습니다. 과제 한 건을 승인하고 엔지 탭의 해당 셀과 반영 이력을 비교합니다. 원하면 템플릿을 Google Sheets로 가져오거나 세 문서의 사본을 만든 뒤 .env의 ID 세 개를 교체해 별도 시연 환경을 만들 수 있습니다.

Python이 Sheets API로 한 글의 선택 셀을 한 번에 기록합니다. Apps Script 설치가 필요 없습니다. 매번 실제 행·주차·명단을 검사합니다. 동일한 값은 다시 쓰지 않으며, 다른 값이나 수식이 있는 셀은 일괄 반영을 중지합니다. 네트워크 오류가 나면 **반영 이력 → 시트 확인 및 재시도**를 누르세요. 전송 전 요청을 먼저 저장하고 성공 여부를 시트에서 다시 읽습니다. 행 변경 등으로 재시도가 어렵다면 실제 값을 확인하고 사유와 함께 대기를 해제하세요. 대기 해제는 시트 값을 취소하지 않습니다.

한 연결 환경 안에서는 앱의 쓰기를 순차 처리합니다. Google 문서의 외부 편집은 잠글 수 없어 읽기와 쓰기 사이에 수동으로 같은 셀을 수정하거나 행을 이동하면 충돌할 수 있습니다. 운영 시간에는 점수 입력을 앱으로 통일하세요. 확정 값 정정은 이력과 원문을 대조한 뒤 시트에서 직접 처리하고 사유를 남기세요. 과거 승인 이력은 당시의 기록입니다.

## 3. 비공개 네이버 카페 연결

- [네이버 카페 주소](https://cafe.naver.com/crazyinax)

읽기 및 자동 수집 허가를 받은 게시판만 사용합니다. PC 웹에서 게시판을 연 뒤 **목록 URL**을 club.json의 boards에 넣습니다. task는 과제, tech는 기술, mentor는 멘토멘티입니다. 새 데모 카페 게시판 개설과 게시글 등록은 운영 계정에서 진행합니다.

1. .env에서 MODE=live, ADMIN_PASSWORD를 설정합니다. Google을 쓰면 시연 값이 남지 않은 별도 양식의 ID를 사용하세요. 모드 변경은 외부 시트를 초기화하지 않습니다.
2. 로컬 PC에서 다음 명령을 실행합니다.

```sh
python -m playwright install chromium
python -m club.crawl login
python -m club.crawl
python -m streamlit run app.py
```

로그인 창에서 직접 인증을 완료한 뒤 터미널에서 Enter를 누릅니다. 카페 비밀번호를 코드에 저장하지 않습니다. private/naver.json은 계정 접근이 가능한 세션이므로 외부 공유를 금지합니다. 만료 시 login을 다시 실행하세요. 이후 대시보드에서 **카페 글 수집**으로 갱신할 수 있습니다. 기본 최대 100페이지를 확인하고 이미 저장된 오래된 글도 다시 확인합니다. 페이지 한도에 도달하면 부분 실패로 기록합니다. 무한 스크롤, 공지 혼입, 페이지 이동 실패 등으로 누락이 생길 수 있으니 초기에는 게시판별 건수와 대조하세요. 같은 URL 설정에서 글 번호와 수집 내용이 같으면 기존 검토 상태를 유지합니다. 원문 변경 시 다시 검토하며 이전 점수를 자동 취소하지 않습니다.

본문 사진은 원본 링크를 우선 사용하며 표시용만 확보한 경우 경고합니다. PDF는 페이지별 미리보기와 원본 다운로드를 제공합니다. 다른 형식은 확보한 파일을 내려받아 확인합니다. 첨부당 저장 한도는 18 MiB입니다. 원본을 확보하지 못하면 카페 원문에서 확인하세요. 네이버 화면 버전이나 파일 저장 메뉴가 다르면 club/crawl.py의 선택자와 collect_files를 조정해야 합니다. 실제 게시판에서는 글·사진·PDF 한 건씩 먼저 검증하세요.

## 4. 선택 사항

### AI

.env에 OPENAI_API_KEY를 로컬로 넣고 AI_MODE=text 또는 vision을 선택해 재시작합니다. 모델은 OPENAI_MODEL로 교체할 수 있습니다. 이미지 및 구조화 출력 지원 여부를 확인하세요. 외부 전송이 허용된 글만 상세 화면에서 분석합니다. 목록에서는 필터로 대상을 좁힌 후 최대 20건을 분석할 수 있습니다.

- text는 제목, 작성자, 본문 최대 5,000자와 PDF 앞 10쪽의 추출문 중 총 6,000자까지 전송합니다.
- vision은 축소 사진과 PDF 첫 장을 합해 최대 4장 더 보냅니다. 신발, 온라인 모임 캡처, 가려진 인물, 스캔 문서는 직접 확인해야 합니다.
- API 응답은 요약과 비교용입니다. 사진 속 개인을 식별하지 않습니다. 잘못된 응답이 점수를 결정하지 않도록 기본 선택은 명시적 작성자·명단·주차 규칙에서 가져옵니다. 명단 충돌, 판단 불가, 증빙 누락에는 추가 확인을 요구합니다. 경고가 없는 글도 운영진이 승인해야 합니다.
- 기본 모드는 외부 AI 비용이 없습니다. 분석 시 모델의 입력·이미지·출력 사용량에 따라 과금됩니다. 저장된 결과는 다시 열 때 재사용합니다. 외부 전송이 어렵다면 AI_MODE=off를 유지하세요.

### Supabase와 배포

Supabase의 PostgreSQL에 글·검토 이력·첨부 바이트를 저장할 수 있습니다. 작은 PoC에서 저장소를 하나로 유지했습니다. 파일이 많아지면 비공개 객체 저장소로 옮기고 보존 기간을 정하세요.

1. 전용 Supabase 프로젝트를 만들고 서버용 PostgreSQL 연결 URI를 DATABASE_URL로 지정합니다. TLS를 사용하고 비밀번호의 특수문자는 URL 인코딩합니다. 연결 환경에 맞는 직접 연결 또는 세션 풀러를 사용하세요. 최초 계정에는 스키마 생성 권한이 필요합니다. 클라이언트용 API 키는 사용하지 않습니다.
2. 앱 또는 수집기를 실행하면 club_private 스키마에 posts, files, events를 만듭니다. 이 스키마를 공개 API에 노출하지 마세요. 운영용 DB 권한은 필요한 범위로 제한하세요.
3. 로컬 운영이면 여기까지입니다. 웹 서버를 별도로 띄울 경우 로컬 수집기와 서버에 같은 MODE, SINK=google, 문서 ID 세 개, DATABASE_URL을 설정합니다. 네이버 로그인 세션은 수집 작업에만 런타임 시크릿 파일로 주입합니다. 서버에는 Google 키를 GOOGLE_SERVICE_JSON 환경 변수로 주입하거나 JSON을 읽기 전용 마운트합니다.
4. Docker 실행 예시는 아래와 같습니다. 이미지는 Python·Playwright Chromium을 포함하며 기본 명령은 대시보드입니다. 클라우드 예약 작업은 동일 이미지에서 `python -m club.crawl`을 실행하고 종료합니다. 웹에서는 목록을 새로고침합니다. Supabase는 DB를 담당하고 Streamlit은 별도 Python 서버에서 실행됩니다.

```sh
docker build -t club-review .
docker run --rm --env-file .env -p 127.0.0.1:8501:8501 -v "$PWD/private/service.json:/app/private/service.json:ro" club-review
```

공유 비밀번호와 자기기입 검토자명은 소규모 시연용입니다. 실데이터는 내부망 또는 접근 제어된 HTTPS 환경에서만 사용하세요. 외부에 열려면 개인별 인증, 권한 통제, 접근 로그, 파일 검사, 백업 및 파기 절차를 추가하세요. 비밀번호나 키를 이미지에 넣지 마세요. 무료 요금제 범위와 호스팅 비용은 배포 전 확인하세요. 모드·문서 ID·DB 변경 시 이전 로컬 검토 내역이 자동 이전되지 않습니다.

### 주간 자동 수집

게시판과 DB 호스트를 확보했다면 [첫 실환경 실행 안내](docs/사용설명서.md)의 순서로 `.env`, 직접 로그인, Google 서비스 계정과 승인 후 반영을 설정합니다.

[수집 스케줄러 운영 가이드](docs/사용설명서.md)에 배포, 수동 실행, 알림, 세션 교체 및 7일 비교 절차가 있습니다. 기본 일정은 일요일 20:10 Asia/Seoul이며 `render.yaml`은 Render의 UTC cron `10 11 * * 0`을 사용합니다. 클라우드 배포 후에는 맥북·Streamlit이 꺼져 있어도 실행됩니다. 대시보드는 마지막 수집 시도와 마지막 전체 성공을 구분해 표시합니다. 실제 배포 및 7일 검증은 아직 완료하지 않았습니다.

## 5. 점수 기준과 가정

| 항목 | 입력 | 집계 |
|---|---|---|
| 과제 | 엔지 C~I, 제출 1 / 미제출 0 | 미제출당 −0.5점 |
| 기술 스터디 | 기술 스터디 C~I, 출석 1 / 결석 0 | 7회 +3점, 5~6회 +1점, 4회 이하 −5점 |
| 멘토멘티 | 멘토멘티 C~I, 조별 3명 | 기술 스터디와 같은 출결 산식 |
| 친바 | 친바 기록 C~I, 참여 1 / 불참 0 | 주당 1회, 회당 +0.5점. 멘토멘티 K~L열로 연결 |

9명 모두 엔지 BASE로 가정했습니다. A·B·C조는 김·이·손 순이며 기술 스터디는 김모비, 김광고, 이개발, 손모비입니다. 명단 변경 시 club.json과 각 시트 양식을 함께 수정하세요. 활동 인원 문서는 쓰기 직전 명단 확인에 사용합니다. 원본 열 구성을 참고하되 미사용 부문과 과거 기수, 개인 연락처 등은 제외했습니다.

원본과 달리 7주를 모두 확인한 후 스터디 점수를 확정합니다. 팀장 가산점은 해당 탭의 팀장 열에 직접 1을 기입합니다. 집계의 실점수는 스터디 합계와 같다고 가정했고 친바는 별도입니다. 다른 상한이나 예외 규정이 있다면 운영 전 수식을 조정하세요. 미확인은 빈칸입니다. 7명이 과제를 냈더라도 나머지 2명은 마감 확인 후 **주차별 기록 → 직접 입력**에서 미제출 처리하세요.

한 글당 한 종류의 기록을 승인합니다. 멘토멘티 게시판에서 출결과 친바 중 선택합니다. 한 글로 두 기록이 모두 필요하면 두 번째 기록은 직접 입력하고 근거에 원문 주소를 적으세요. 출결의 지각·조퇴 구분, ADV 전용 게시판, 자동 연락 및 저점자 알림은 이번 범위에서 제외했습니다.

## 6. 검증과 유지보수

```sh
python -m pip install pytest
python -m pytest -q
python -m playwright install chromium
TEST_BROWSER=1 python -m pytest -q
```

TEST_DATABASE_URL은 격리된 테스트용 PostgreSQL에만 지정합니다. 테스트 데이터가 남습니다. 브라우저 검사는 로컬 모의 카페의 iframe과 파일 내용을 대조합니다. Google 및 AI 요청은 모의 응답으로 검증합니다. 실제 계정 연동 검증을 대신하지 않습니다.

| 파일 | 수정할 때 |
|---|---|
| app.py | 카드, 검토, 이력 화면 |
| club/config.py, club.json | 명단, 게시판, 탭 연결 |
| club/crawl.py | 카페 화면 변경 |
| club/evidence.py | 이름·주차 추출, PDF, AI 분석 |
| club/review.py | 승인, 보류 후 재시도, 기록 검증 |
| club/sheets.py | 회원 행, 주차 열, Google·Excel 기록 |
| club/storage.py | SQLite·PostgreSQL 저장 및 잠금 |
