# 투자 논리 섹션 검증 요청

설계서 `md/spec-thesis.md` 대로 구현됐는지 검증한다. 코드를 고치지 말고 결과만 보고한다.

## 대상 파일

scripts/checkup.py, scripts/thesis.py, web/stocks.py, web/templates/stock.html, web/static/thesis.js, web/static/style.css, tests/test_checkup.py, tests/test_thesis.py, tests/thesis_ui.js, README.md (`git diff`와 신규 파일)

## 확인할 것

1. 설계서의 각 요구사항이 구현됐는지 항목별로 대조 (점검 5항목 경계값, 분기 간격 70~110일, 상태 문구, 라우트 응답 형식과 상태 코드, same_origin, 동시 실행 409, 저장 원자성, 스키마 검증, 엠 대시/가운뎃점 치환, claude 경로 탐색 순서, cwd가 임시 폴더, timeout 600초, textContent만 사용, document.hidden 시 폴링 중지).
2. 버그: 예외 처리 누락, 스레드 경쟁, 경로 조작(symbol로 data/thesis 밖 파일 접근 가능 여부), 잘못된 계산.
3. 테스트 실행: `.venv/bin/python -m unittest discover tests` 결과.
4. 엠 대시(U+2014), 가운뎃점(U+00B7)이 대상 파일에 있는지 `rg` 로 확인.
5. 실제 데이터 확인: 서버는 http://127.0.0.1:8000 에서 실행 중이다. 코드 반영이 안 됐으면 `.venv/bin/python scripts/server.py restart` 후 `curl -s http://127.0.0.1:8000/api/stocks/MU/checkup` 과 `/api/stocks/MU/thesis` 응답을 보고하고, 값이 MU 분기 실적과 맞는지 계산해 본다. POST(실제 claude 실행)는 하지 않는다.

## 보고 형식

발견 사항마다 `파일:줄`, 심각도(높음/중간/낮음), 문제, 근거. 문제가 없으면 없다고 쓴다. 엠 대시와 가운뎃점을 보고서에 쓰지 않는다.
