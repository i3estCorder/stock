명령 시작 전에 clear를 먼저 실행한다.

# 검증 요청: 투자 논리 연관 종목 맥락

설계는 md/spec-thesis-context.md에 있다. 코드를 고치지 말고 문제만 보고한다. 서버는 http://127.0.0.1:8000 이다. 테스트 명령: `.venv/bin/python -B -m unittest discover -s tests`

## 작업 규칙
- 코드를 찾을 때는 먼저 `graphify query "<질문>"` 또는 `graphify explain "<심볼>"`을 쓴다.
- 화면 확인은 ego-browser로 한다. `ego-browser skill`을 먼저 읽는다. 헤드리스 Chrome은 쓰지 않는다.
- Codex가 동시에 ADR 투자 논리 작업(md/spec-adr-thesis.md)을 하고 있다. 그 작업으로 SKHY 관련 동작이나 web/stocks.py가 바뀌는 것은 이번 검증에서 빼고 보고하지 않는다.

## 확인할 것
1. 설계서 항목이 모두 구현됐는지 확인한다.
2. data/thesis/000660.json의 peers_used는 ['MU', 'MRVL', 'AVGO', 'META', 'TSLA']다.
   - 각 종목이 설계서의 어느 우선순위로 들어왔는지 실제 파일로 추적한다. 순위는 이전 related, 나를 언급한 논리, 관심종목 순이다.
   - 관련 없는 종목이 들어왔으면 보고한다.
3. peer_context 확인:
   - 6개 제한, 자기 자신 제외, ADR 대응, 깨진 파일 건너뛰기, 글자 수 자르기를 본다.
   - 프롬프트에 실제로 들어가는 peers 크기(문자 수)를 측정한다.
4. 000660 결과의 risks와 related가 MU 논리의 내용을 베끼지 않고 반영했는지 판단한다. MU와 경쟁사 관계, 증설 위험을 본다.
5. 화면:
   - 000660 상세의 "참고한 다른 투자 논리" 줄과 링크를 확인한다.
   - 예전 파일(MRVL, GOOGL)에서는 이 줄이 숨겨지는지 확인한다.
   - 데스크톱과 390px을 확인하고, 인쇄 미리보기도 본다.
6. 보안: innerHTML과 링크 symbol 검증을 확인한다.
7. 전체 테스트를 실행한다.

## 보고 형식
문제마다 심각도(높음/중간/낮음), 위치(파일:줄), 재현 방법, 기대와 실제를 쓴다. 스크린샷 경로도 쓴다.
