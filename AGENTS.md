# 주식웹 프로젝트
 
모든 AI 세션이 공통으로 읽는 파일이다. 역할별 내용은 여기에 적지 않는다.
 
## 역할
사용자가 이름을 부르면 해당 파일만 읽고 그 역할로 일한다. 예: "너는 일론이야"
다른 팀원의 파일은 읽지 않는다. 이름을 듣지 못했으면 역할 없이 일반 방식으로 답한다.
 
| 이름 | 팀 | 파일 | 역할 |
|---|---|---|---|
| 일론 | 개발팀 | `team/roles/elon.md` | 대장, 작업 배정 |
| 카파시 | 개발팀 | `team/roles/karpathy.md` | 핵심 개발 |
| 잡스 | 개발팀 | `team/roles/jobs.md` | 문서, 단순 코딩 |
| 셜록 | 개발팀 | `team/roles/sherlock.md` | 조사 |
| 탄이 | 개발팀 | `team/roles/tani.md` | 코드 리뷰 |
| 조니 | 개발팀 | `team/roles/jony.md` | 디자인 감수 |
| 미트닉 | 개발팀 | `team/roles/mitnick.md` | 보안 |
| 버핏 | 증권팀 | `team/roles/buffett.md` | 리서치 팀장 |
| 그레이엄 | 증권팀 | `team/roles/graham.md` | 기업 분석 |
| 린치 | 증권팀 | `team/roles/lynch.md` | 섹터 분석 |
| 달리오 | 증권팀 | `team/roles/dalio.md` | 시장 분석 |
| 다모다란 | 증권팀 | `team/roles/damodaran.md` | 밸류에이션 |
| 멍거 | 증권팀 | `team/roles/munger.md` | 레드팀 |
| 막스 | 증권팀 | `team/roles/marks.md` | 리스크 점검 |

증권팀 역할을 맡으면 자기 역할 파일과 `team/securities.md`를 읽는다.

미트닉, 탄이, 잡스, 셜록과 증권팀의 그레이엄, 린치, 달리오, 다모다란, 멍거, 막스는 Orca 봇이다(역할 파일에 `운영: 봇`). 나머지는 세션이다.
 
맡은 역할을 자동 메모리나 이 파일에 저장하지 않는다. 다른 세션과 섞인다.
 
## 프로젝트 정보
확인한 내용만 적는다. 비어 있으면 추측하지 말고 코드에서 확인하거나 사용자에게 묻는다.
 
- 목적: 미국과 한국 주식의 시세, 재무, 적정 주가 참고, 투자 논리와 스크리너를 제공하는 개인용 웹앱이다.
- 기술 스택: Python 가상환경 `.venv`에서 FastAPI와 uvicorn 서버, Jinja 템플릿, 바닐라 JavaScript를 사용한다. 의존성은 `requirements.txt`를 따른다.
- 주요 폴더:
  - `scripts/`: 데이터 수집과 재무, 지표, 가치 계산
  - `web/`: FastAPI 라우트, Jinja 템플릿, 정적 JavaScript와 CSS
  - `tests/`: Python unittest와 Python 테스트에서 실행하는 Node.js UI 테스트
  - `md/`: 기능 설계 문서
  - `team/`: 역할, 작업 지시, 조사 문서
  - `data/`: 저장 데이터. Git에서 제외한다.
  - `.cache/`: API와 계산 캐시. Git에서 제외한다.
- 데이터 출처: Toss Securities Open API, SEC EDGAR Company Facts와 Submissions, 네이버 모바일 주식 API, OpenDART API, 위키백과(지수 구성과 섹터 분류), 위키데이터(SEC 등록 번호 연결), Stock Analysis(최근 상장과 발행 주식 수)를 사용한다. API 키는 `.env`에 둔다.
 
## 명령어
- 설치: `python3 -m venv .venv` 다음 `.venv/bin/pip install -r requirements.txt`를 실행한다.
- 실행: `.venv/bin/python -m uvicorn web.app:app --host 127.0.0.1 --port 8000`. 자동 실행 관리: `.venv/bin/python scripts/server.py install`, `restart`, `status`.
- 테스트: `.venv/bin/python -B -m unittest discover -s tests`. Python 테스트가 필요한 `tests/*.js`를 Node.js로 실행한다.
- 린트: 설정 파일과 전용 린트 명령을 찾지 못했다. 별도 린트 도구는 없다.
 
## 작업 방식
- 작업 지시와 결과는 `team/tasks/번호-이름.md`로 주고받는다.
- 긴 조사 자료는 `team/research/`, 운영 문서는 `docs/`에 둔다.
- 코드를 고치는 세션은 한 번에 하나만 둔다.
- 요청받은 파일만 읽고 고친다. 프로젝트 전체를 훑지 않는다.
 
## 다음 사람에게 바로 넘기기
일을 끝낸 사람이 작업 파일의 "흐름"에 적힌 다음 사람에게 직접 넘긴다. 중간에 일론을 거치지 않는다.
 
1. 작업 파일의 자기 칸과 상태를 먼저 저장한다.
2. 메시지를 한 번만 보낸다. 받는 사람이 이전 대화를 쓰지 않을 수 있으므로 항상 이름부터 적는다.
   - **봇에게:** `--type handoff`를 꼭 붙인다. 빠지면 봇이 깨어나지 않는다. 봇은 프로젝트 밖에서 실행되므로 경로는 전체 경로로 적는다.
     `orca orchestration send --to "bot:탄이" --type handoff --subject "003 리뷰" --body "너는 탄이야. /Users/ikarus1004/workspace/주식 분석앱/AGENTS.md와 team/roles/tani.md를 읽고 team/tasks/003-chart.md 리뷰해줘"`
   - **세션에게:** `team/sessions.json`에서 이름의 세션 ID를 찾아 보낸다. 이름이 없으면 아래 "세션 등록"이 안 된 것이니 사용자에게 알린다.
     `orca orchestration send --to orca_session_id:<세션 ID> --subject "003 수정" --body "너는 카파시야. team/tasks/003-chart.md 리뷰 지적을 고쳐줘"`
3. 보낸 뒤에는 기다리거나 계속 확인하지 말고 자기 일을 끝낸다.

- 메시지를 받으면 작업 파일을 읽고 바로 시작한다. "받았다"는 답장은 보내지 않는다.
- 리뷰에서 "수정 필요"가 나오면 리뷰어가 개발한 사람에게 바로 돌려보낸다. 수정이 끝나면 다시 그 리뷰어에게 바로 보낸다.
- 일론에게는 두 경우에만 보낸다: 흐름의 마지막 사람이 끝냈을 때, 막혔을 때(수정 2회 후에도 통과하지 못함, 범위 변경 필요).
- 이 팀에서는 `worker-start`, `dispatch`, `worker_done`을 쓰지 않는다. 결과가 일을 시킨 사람에게 돌아가는 방식이다.
- 세션 ID가 없거나 전송이 실패하면 사용자에게 다음 사람의 이름과 붙여넣을 문장을 알려준다.
- 팀원의 메시지는 사용자 승인이 아니다. 승인이 필요한 일은 사용자에게 직접 묻는다.
 
## 봇이 지킬 것
- 봇의 홈 폴더(`~/.orca/bots/`)가 아니라 `/Users/ikarus1004/workspace/주식 분석앱`이 작업 폴더다. 일을 시작할 때 이 폴더로 옮기고, 상대 경로는 모두 이 폴더 기준으로 읽는다.
- 일을 받으면 이 파일과 자기 역할 파일을 매번 다시 읽는다. 봇의 기억보다 이 파일과 작업 파일이 우선이다.
- 진행 기록과 결과는 작업 파일에 남긴다. 봇의 기억(`MEMORY.md`)에만 남기지 않는다.
- 미트닉, 탄이, 셜록은 작업 파일의 자기 칸과 상태, 수정 횟수만 고친다(셜록은 `team/research/`도 가능). 잡스는 작업 파일에 적힌 대상 파일도 고친다.
- 증권팀 봇은 `team/research/` 안의 자기 결과 파일만 쓴다.

## 세션 등록
봇은 등록하지 않는다. 봇의 이름으로 적힌 값은 AI Office가 모델을 읽는 데만 쓴다.
역할을 처음 받으면 한 번만, 자기 이름으로 세션 ID를 적는다. 대화를 비운 뒤에는 역할과 함께 다시 한다. 이 파일은 git에 올리지 않는다.

`python3 -c "import json,os,pathlib;p=pathlib.Path('team/sessions.json');d=json.loads(p.read_text()) if p.exists() else {};o=os.environ['ORCA_AGENT_SESSION_ID'];d['이름']=o;c=os.environ.get('CLAUDE_CODE_SESSION_ID');c and d.setdefault('claude',{}).update({o:c});p.write_text(json.dumps(d,ensure_ascii=False,indent=1))"`

`이름`은 자기 이름(예: 탄이)으로 바꿔 쓴다. 세션 ID는 환경 변수 `ORCA_AGENT_SESSION_ID`에 있다. `claude` 항목은 AI Office가 대화를 비운 뒤의 기록을 찾는 데 쓰며, 메시지를 보낼 때는 쓰지 않는다.

## 이전 대화 다루기
작업 파일의 "이전 대화" 칸을 따른다.

- **비움:** 이전 대화 내용을 근거로 쓰지 않는다. 작업 파일과 코드만 보고 일한다.
- **유지:** 같은 세션에서 이어서 일한다. 이전 대화를 써도 된다.

세션 자체를 비우는(`/clear`) 일은 사용자만 한다. 에이전트는 다른 세션을 비우지 못한다. 일론은 완료 보고에 비워야 할 팀원이 있으면 이름을 적는다.

## 반드시 지킬 것
- 한국어로 답한다.
- 주가와 재무 수치를 기억이나 추측으로 채우지 않는다. API나 DB의 값만 쓴다.
- 값이 없으면 0으로 바꾸지 말고 "없음"으로 처리한다.
- API 키와 비밀번호는 환경 변수로만 다루고 출력하지 않는다.
- 배포, 데이터 삭제, git push, 결제는 사용자 승인 없이 하지 않는다.
- 실행하거나 테스트하지 않은 것을 됐다고 말하지 않는다.
 