명령 시작 전에 clear를 먼저 실행한다.

# 연관 종목 맥락 검증 후속 수정

## 작업 규칙
- 코드를 찾을 때는 먼저 graphify query 또는 graphify explain을 쓴다.
- 작업이 끝나면 `graphify update .`를 실행한다.
- 화면 확인은 ego-browser로 한다.

## 1. peers_used를 실제로 반영된 종목만 남기기
- 문제: 000660의 "참고한 다른 투자 논리"에 TSLA처럼 관련 없는 관심종목이 표시된다. 지금은 프롬프트에 넘긴 peers 전체를 peers_used로 저장하기 때문이다.
- 프롬프트로 넘기는 peers는 지금처럼 유지한다. 관련 여부는 AI가 판단한다.
- 저장하는 peers_used는 결과에 실제로 반영된 종목만 남긴다. 반영됐다고 보는 경우는 다음과 같다:
  - 결과의 related에 그 종목이 있다. symbol 또는 ADR 대응으로 같은 회사인 경우를 포함한다.
  - 결과의 statement, pillars, risks, exits, changes 문장에 그 종목의 symbol이나 회사 이름이 나온다.
- 하나도 없으면 빈 목록으로 저장해 줄을 숨긴다.
- 이미 저장된 data/thesis/000660.json의 peers_used도 같은 규칙으로 한 번 다시 계산해 고친다. 논리를 다시 쓰지는 않는다.
- 테스트를 추가한다.

## 2. UI 테스트
tests/thesis_ui.js에서 peers_used가 있을 때 "참고한 다른 투자 논리" 링크가 렌더링되는지, 없을 때 숨겨지는지 검증한다.

전체 테스트를 통과시키고, 필요하면 캐시 버전을 올리고, 서버를 재시작한다. 고친 뒤의 000660 peers_used 값을 보고한다.
