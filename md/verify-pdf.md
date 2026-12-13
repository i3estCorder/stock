# PDF 내보내기와 AI 투자 논리 글자 정리 검증 요청

코드를 고치지 말고 결과만 보고한다. 엠 대시와 가운뎃점을 보고서에 쓰지 않는다.

## 대상

- PDF 내보내기: 설계서 `md/spec-pdf.md`. 변경 파일은 `git diff` 기준 web/templates/stock.html, web/static/stock.js, web/static/stock_chart.js, web/static/style.css, README.md, tests/.
- 글자 정리: web/static/style.css 의 `.thesis` 규칙. 목표는 핵심 논리 15px 본문색 굵기 500, AI 영역 소제목 14px 굵게, 목록 14px 본문색, ul 여백 0과 padding-left 18px, 메타 13px 회색.

## 확인할 것

1. 설계서 항목별 대조: 버튼 위치와 문구, beforeprint/afterprint 제목 변경과 복원(Cmd+P 포함), 인쇄 시 숨김 목록, 1열 배치, print-color-adjust, break-inside, 표 가로 스크롤 해제, @page A4 12mm, 출처 문구 유지, 차트 재그리기.
2. 버그: afterprint 뒤 차트가 화면 폭으로 돌아오는지, 인쇄를 취소해도 제목과 차트가 복원되는지, 이벤트 중복 등록.
3. 실제 PDF: 서버(http://127.0.0.1:8000)에서 헤드리스 Chrome으로 GOOGL과 MU PDF를 만들어 쪽수, 쪽 중간에 섹션이나 표 행이 잘리는지, 차트가 흐리거나 잘리는지 페이지 이미지를 보고 확인한다. 필요하면 `.venv/bin/python scripts/server.py restart`.
4. 글자 정리: 헤드리스 Chrome 1440px 스크린샷으로 GOOGL 화면의 AI 투자 논리 영역 글자 크기와 색이 자동 점검표, 오른쪽 섹터 위치와 어울리는지. getComputedStyle 값으로 목표 값과 대조.
5. 테스트 `.venv/bin/python -m unittest discover tests` 결과, `rg` 로 대상 파일의 엠 대시와 가운뎃점 검사.

## 보고 형식

발견 사항마다 `파일:줄`, 심각도(높음/중간/낮음), 문제, 근거. 만든 PDF와 스크린샷 경로를 적는다.
