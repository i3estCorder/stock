명령 시작 전에 clear를 먼저 실행한다.

# 국내 2단계 검증 후속 수정

1. 중간: 국내 상세 화면의 바닥글 문장이 세 조각으로 갈라져 양끝과 가운데로 벌어진다.
   - 원인: footer가 display:flex, justify-content:space-between인데, 안에 span을 직계 자식으로 여러 개 두었다. 위치는 web/static/style.css:31, web/templates/stock.html:54.
   - 바닥글 문장을 하나의 요소로 감싸서 한 줄 문장으로 보이게 한다.
   - 미국 화면의 바닥글 모양은 그대로 둔다.
2. 낮음: scripts/thesis.py:190 국내 AI 투자 논리 프롬프트의 peers 호출이 기본 GROUPS를 쓴다. 그래서 성장 순위가 빠진다.
   - 국내 종목이면 KOREA_GROUPS를 쓴다.
   - 테스트를 추가한다.

전체 테스트를 통과시키고 CSS 캐시 버전을 올린다. 끝나면 서버를 재시작한다.
- 명령: `.venv/bin/python scripts/server.py restart`
- 재시작 후 005930과 MU의 바닥글을 헤드리스로 찍어 경로를 보고한다.
