# 종목 화면 PDF 저장

종목 상세 화면의 "PDF로 저장" 버튼으로 브라우저 인쇄 창을 열어, 지금 화면을 PDF로 받는다. 서버 PDF 생성이나 새 라이브러리 없이 `window.print()`와 `@media print`만 쓴다. 공통 규칙은 [README.md](README.md)에 있다.

관련 파일: `web/templates/stock.html`, `web/static/stock.js`, `web/static/stock_chart.js`, `web/static/style.css`.

## 버튼과 파일 이름

- 버튼 `#export-pdf`("PDF로 저장", `.secondary`)는 제목 영역에서 관심종목 버튼 왼쪽에 둔다. 클릭하면 `window.print()`만 호출한다.
- 비동기 섹션이 아직 "불러오는 중"이어도 기다리지 않고 인쇄한다.
- PDF 기본 파일 이름:
  - `beforeprint`에서 `document.title`을 "{SYMBOL} {종목명} {YYYY-MM-DD}"(로컬 날짜)로 바꾼다.
  - `afterprint`에서 원래대로 돌린다.
  - 이벤트로 처리하므로 Cmd+P로 인쇄해도 같다. 인쇄를 취소해도 복원된다.

## 인쇄 CSS

- 숨김: topbar, footer, "종목 검색으로" 링크, 제목 영역 버튼, 차트 도구와 주기 버튼, 지표 설정, 투자 논리 작성 버튼, 스크리너 링크, 이전 논리 목록(details).
- 배치:
  - 2열을 1열로 바꾸고, 오른쪽 rail은 본문 아래로 보낸다.
  - 배경은 흰색이다. 그림자는 지우고 테두리는 남긴다.
- `print-color-adjust: exact`(와 `-webkit-` 접두어)로 상태 배지, 차트, 막대 색을 살린다.
- 쪽 나눔:
  - 섹션, 표 행, 점검 행, 점수 카드에 `break-inside: avoid`를 준다.
  - 제목(h1~h4)과 섹션 첫 설명 문단에는 `break-after: avoid`를 준다. 제목만 쪽 끝에 남으면 안 된다.
- 표는 `.table-scroll`의 가로 스크롤을 풀어 잘리지 않게 한다.
- `@page { size: A4; margin: 12mm; }`. 링크는 밑줄을 두고 URL을 덧붙이지 않는다.
- 본문 아래 출처 문구는 남긴다.

## 차트

- 인쇄 중에 캔버스를 다시 그리지 않는다. 화면에서 차트가 바뀔 때마다 0.3초 뒤 `chart.takeScreenshot()`으로 이미지(`.print-plot`)를 미리 만들어 둔다.
- 인쇄할 때는 캔버스 대신 이 이미지와 지표 라벨을 보여 준다.
- 이미지는 A4 폭(186mm)에 맞게 `--print-chart-scale`로 줄인다.

## 모바일

종목 상세는 390px 폭에서 `document.documentElement.scrollWidth <= 390`이어야 한다. 차트 영역(캔버스, 도구 막대, `#plot-labels`)이 넘치지 않게 한다. 데스크톱 배치는 그대로다.

## 검증 포인트

- GOOGL, MU, MRVL로 PDF를 만들어 확인한다:
  - 쪽 중간에 섹션이나 표 행이 잘리지 않는다.
  - 제목만 쪽 끝에 남지 않는다.
  - 차트가 흐리거나 잘리지 않는다.
  - 버튼과 내비게이션이 빠졌다.
- 국내 종목 PDF에서 원화 표시와 차트가 나온다.
- 관련 회사는 인쇄에 나오고 이전 논리 목록은 숨겨진다.

## 검증에서 고친 것

- 390px에서 종목 상세가 오른쪽으로 넘쳤다. 넘치는 차트 요소를 측정해 고쳤다.
- MRVL PDF에서 "요약 점수" 제목만 쪽 끝에 남았다. 제목에 break-after를 주고 rail 점수 블록의 쪽 나눔을 조정했다.
