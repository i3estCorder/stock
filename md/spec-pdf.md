# 종목 화면 PDF 내보내기 설계서

명령 시작 전에 clear를 먼저 실행한다.

## 목표

종목 상세 화면(`/stocks/{symbol}`, 예: GOOGL)에 "PDF로 저장" 버튼을 추가한다. 누르면 브라우저 인쇄 창이 열리고, 사용자는 "PDF로 저장"을 골라 지금 화면 내용을 PDF로 받는다.

## 방식

- 서버 PDF 생성이나 새 라이브러리는 쓰지 않는다. `window.print()`와 `@media print` CSS만 쓴다.
- 이유: 화면 데이터가 이미 브라우저에 그려져 있고, 차트 캔버스도 그대로 인쇄된다. 의존성 추가 금지 원칙을 지킨다.

## 규칙

- 엠 대시(U+2014), 가운뎃점(U+00B7), 화살표 같은 특수 기호를 코드, 주석, 문구 어디에도 쓰지 않는다.
- 수정 가능한 파일: `web/templates/stock.html`, `web/static/stock.js`, `web/static/style.css`, `tests/`(관련 테스트), `README.md`.
- 커밋하지 않는다.

## 버튼

- 위치: 종목 제목 영역 오른쪽, "관심종목에 추가/제거" 버튼 왼쪽. 같은 `.secondary` 스타일.
- 문구: "PDF로 저장". `type="button"`, id `export-pdf`.
- 동작:
  1. 화면의 비동기 섹션(분기 실적, 연간 실적, 적정 주가, 섹터 위치, 요약 점수, 투자 논리)이 아직 "불러오는 중"이어도 그대로 인쇄한다. 기다리는 로직은 넣지 않는다.
  2. `beforeprint`에서 `document.title`을 `"{SYMBOL} {종목명} {YYYY-MM-DD}"`로 바꾸고 `afterprint`에서 원래대로 돌린다. 브라우저가 이 제목을 PDF 기본 파일명으로 쓴다. 날짜는 사용자 로컬 날짜. 버튼이 아닌 Cmd+P로 인쇄해도 같은 제목이 되도록 이벤트로 처리한다.
  3. 버튼 클릭은 `window.print()`만 호출한다.

## 인쇄용 CSS (`@media print`)

- 숨김: 상단 내비게이션(topbar), "종목 검색으로" 링크, PDF/관심종목 버튼, 차트 툴바와 주기 버튼, 차트 이동/확대 버튼, 지표 설정 dialog, 투자 논리의 "다시 쓰기" 버튼, 스크리너 링크, footer.
- 배치: 2열(`.stock-layout`)을 1열로. 오른쪽 rail은 본문 아래로. 페이지 폭 전체 사용.
- 배경: body 배경 흰색. 카드 그림자 제거, 테두리는 유지. `print-color-adjust: exact`(와 `-webkit-` 접두어)로 상태 배지 색, 차트 배경, 막대 그래프 색을 살린다.
- 쪽 나눔: `.stock-section`, 표 행, 점검 행, 점수 카드에 `break-inside: avoid`. 섹션 제목 뒤에서 끊기지 않게 `break-after: avoid`.
- 표: `.table-scroll` 가로 스크롤을 풀어(`overflow: visible`) 잘리지 않게. 글자 크기 한 단계 줄여도 된다.
- `@page { size: A4; margin: 12mm; }`
- 링크: 밑줄 유지, URL 덧붙이지 않는다.
- 맨 아래 출처 문구(토스증권, SEC, 투자 권유 아님)는 남긴다.

## 차트

- lightweight-charts 캔버스는 인쇄 시점 크기로 그려진다. 1열로 바뀌며 폭이 변하면 캔버스가 늘어나 흐려질 수 있다. `beforeprint`에서 차트를 인쇄 폭에 맞게 다시 그릴 수 있으면 하고(`stock_chart.js`에 이미 resize 처리가 있으면 그 경로 재사용, 수정 가능 파일에 `web/static/stock_chart.js` 추가 허용), 어려우면 차트 영역 폭을 화면 폭 그대로 두지 말고 `max-width:100%` 와 `height:auto`로 비율만 유지한다. 어느 쪽을 택했는지 보고한다.

## 테스트와 완료 증거

- 기존 UI 테스트 방식(node + vm)으로: 버튼 클릭 시 `print` 호출, `beforeprint` 후 제목 형식, `afterprint` 후 원래 제목 복원.
- 템플릿에 `export-pdf` 버튼이 있는지 python 테스트.
- 헤드리스 Chrome으로 실제 PDF 생성 확인: `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --print-to-pdf=<scratch>/GOOGL.pdf --virtual-time-budget=15000 http://127.0.0.1:8000/stocks/GOOGL` (서버 코드 반영은 `.venv/bin/python scripts/server.py restart`). 쪽수와 파일 크기를 보고하고, 버튼과 내비게이션이 빠졌는지 `pdftotext`가 있으면 텍스트로 확인한다.
- 전체 테스트 `.venv/bin/python -m unittest discover tests` 결과 보고.
- README의 종목 화면 설명에 한 줄 추가.
