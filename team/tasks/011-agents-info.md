# 011 - AGENTS.md 프로젝트 정보와 명령어 채우기
상태: 완료
담당: 잡스
흐름: 잡스 → 탄이
수정 횟수: 2
이전 대화: 비움
목표: AGENTS.md의 "(미작성)" 8칸을 실제 코드와 설정에서 확인한 내용으로 채운다. 모든 세션이 읽는 파일이라 틀린 내용이 들어가면 모두가 틀린다.
대상 파일: AGENTS.md (프로젝트 정보와 명령어 절만)
기준 커밋: 052e2e1
확인할 곳: README.md, requirements.txt, scripts/, web/, tests/, md/README.md, .gitignore. 코드를 직접 열어 확인한다.
채울 칸과 이미 알려진 단서(단서는 확인해서 맞는 것만 쓴다):
- 목적: 개인용 미국과 한국 주식 분석 웹앱(가격 차트, 재무, 적정 주가 참고, 투자 논리 점검, 스크리너). 한 줄로.
- 기술 스택: 서버는 FastAPI(uvicorn), 화면은 Jinja 템플릿과 바닐라 JS, 파이썬 가상환경 .venv. 실제 requirements.txt와 맞는지 확인한다.
- 주요 폴더: scripts(계산과 수집), web(라우트, 템플릿, static), tests(파이썬 unittest와 node용 js 테스트), md(설계 문서와 목록), team(역할, 작업 지시, 조사), data(저장 데이터, git 제외), .cache(캐시, git 제외). 폴더마다 한 줄. 없는 폴더는 쓰지 않는다.
- 데이터 출처: 토스증권 Open API, SEC EDGAR, 네이버 모바일 API, DART. 코드에서 실제로 부르는 곳을 확인한다. API 키 이름이나 값은 적지 않는다(.env에 둔다고만).
- 설치: README.md의 설치 명령과 같게 쓴다.
- 실행: README.md의 실행 명령과 서버 자동 실행 명령(scripts/server.py install, restart, status)을 쓴다.
- 테스트: 파이썬은 `.venv/bin/python -B -m unittest discover -s tests`. tests/ 안의 .js 파일을 어떻게 돌리는지 확인해서 있으면 쓴다. 돌리는 방법을 찾지 못하면 "확인 필요"라고 쓴다.
- 린트: 린트 설정(ruff, flake8, eslint 등)을 찾아 보고 없으면 "없음"이라고 쓴다. 추측하지 않는다.
완료 조건:
- 8칸 모두 채워지고 "(미작성)"이 남지 않는다. 확인하지 못한 칸은 "확인 필요"와 이유 한 줄.
- 적은 명령은 한 번씩 실제로 실행해 확인한다(설치 명령은 실행하지 말고 README와 대조만. 서버 재시작 명령은 실행하지 않는다. status는 실행해도 된다). 테스트 명령은 통과해야 한다.
- 각 칸은 한 줄에서 세 줄 안이다. 파일 전체는 지금보다 20줄 넘게 늘지 않는다.
- 키, 비밀번호, 개인 정보를 적지 않는다. 엠 대시, 가운뎃점, 화살표를 쓰지 않는다.
- 작업 파일 "문서" 칸에 칸마다 무엇을 보고 확인했는지 한 줄씩 적는다.
하지 말 것: AGENTS.md의 다른 절 수정, 코드 수정, 커밋과 푸시.

## 문서 (잡스)
- 목적은 README.md 소개에서 확인해 미국과 한국 주식을 다루는 개인용 웹앱으로 정리
- FastAPI와 uvicorn, Jinja 템플릿, 바닐라 JavaScript는 web/app.py와 requirements.txt에서 확인
- scripts, web, tests, md, team 폴더 역할은 실제 파일 구성에서 확인
- data와 .cache는 .gitignore에서 제외됨을 확인
- Toss Open API, SEC Company Facts와 Submissions, 네이버 API, OpenDART, 위키백과, 위키데이터, Stock Analysis를 수집 코드에서 확인
- 리뷰 반영: 출처에 위키백과의 지수와 섹터 목록, 위키데이터의 SEC 등록 번호 연결, Stock Analysis의 최근 상장과 발행 주식 수를 추가
- 리뷰 반영: API 키 이름을 지우고 `.env`에 둔다고만 기록
- 설치 명령은 README.md 및 requirements.txt와 대조, 실행하지 않음
- uvicorn 실행 형식은 README.md 및 실행 중인 server.py 프로세스와 대조, server status는 정상 확인
- Python unittest 명령과 Python에서 Node.js UI 테스트를 호출하는 방식을 tests/에서 확인, 245개 통과
- 린트 설정 파일과 명령을 찾지 못해 없음으로 기록. 서버 재시작은 실행하지 않음

## 리뷰 (탄이)
판정: 수정 필요

- [보통] AGENTS.md:43 - 데이터 출처에 실제로 부르는 곳 3개가 빠졌다. 위키백과(지수 구성 종목과 섹터 분류, `scripts/fundamentals.py:19-20`), 위키데이터(나스닥 100 종목의 SEC 등록 번호, `scripts/fundamentals.py:22`), Stock Analysis(최근 상장 종목과 주식 수, `scripts/listings.py:9`). - 모든 세션이 이 목록을 전체 출처로 읽으므로, 스크리너 종목이나 섹터, 신규 상장주의 시가총액이 틀렸을 때 원인이 되는 출처를 놓친다. - 세 출처와 쓰는 곳을 짧게 추가한다.
- [보통] AGENTS.md:43 - 작업 지시는 "API 키 이름이나 값은 적지 않는다(.env에 둔다고만)"인데 키 이름 3개를 적었다. 값은 없어서 유출은 아니다. - 지시와 다르고, 코드는 환경 변수를 `.env`보다 먼저 읽으므로(`scripts/toss_api.py:112`, `scripts/dart.py:213`) "`.env`에서 읽는다"만으로는 설명도 모자란다. - 키 이름을 빼고 "API 키는 `.env`에 둔다"로 줄인다.

확인한 것
- 전체 테스트 245개 통과(직접 실행). `server.py status`는 등록됨, 응답 정상.
- `tests/*.js` 14개 모두 Python 테스트 파일에서 이름을 확인했다.
- 설치와 실행 명령은 README.md와 같다. 설치, 서버 실행, install, restart는 직접 실행하지 않았다.
- 적힌 폴더는 모두 있고, `data/`와 `.cache/`는 git에서 제외된다. 린트 설정은 프로젝트 루트에 없다.
- "(미작성)"이 남지 않았고, 7줄 늘었다. 추가된 줄에 금지 기호가 없고, 다른 절은 바뀌지 않았다.

재확인: 통과
- AGENTS.md:43에 빠졌던 출처 3개와 용도가 들어갔고, 코드의 실제 쓰임과 맞다.
- API 키 이름이 사라지고 "API 키는 `.env`에 둔다"만 남았다.
- 다른 줄은 첫 리뷰 때와 같고, 금지 기호가 없다. 문서만 바뀌어 테스트는 다시 돌리지 않았다.
