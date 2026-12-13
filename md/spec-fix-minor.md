명령 시작 전에 clear를 먼저 실행한다.

# 작은 문제 2개 수정

## 1. 모바일 390px 가로 넘침
- 종목 상세 화면(/stocks/MRVL, /stocks/GOOGL)을 폭 390px로 열면 오른쪽으로 가로 스크롤이 생긴다.
- 원인으로 의심되는 곳은 차트 영역이다(차트 캔버스, 차트 도구 막대, #plot-labels). 넘치는 요소를 실제로 측정해서 찾는다. 예: scrollWidth > clientWidth인 요소를 찾는다.
- 기대 결과: 390px에서 document.documentElement.scrollWidth <= 390. 데스크톱 레이아웃은 바뀌지 않는다.

## 2. PDF에서 제목만 쪽 끝에 남음
- MRVL PDF 6쪽 맨 아래에 "요약 점수" 제목만 남고, 내용은 다음 쪽에서 시작한다.
- @media print 안에서 섹션 제목(h2, h3 등)에 break-after: avoid를 준다. 필요하면 제목과 첫 내용을 묶는다.
- 기대 결과: 어느 쪽에서도 섹션 제목이 쪽 끝에 혼자 남지 않는다.

## 공통
- style.css를 고치면 base.html의 캐시 버전을 chart77로 올린다. JS를 고치면 해당 ?v= 값도 올린다.
- 단위 테스트를 모두 통과시킨다. 헤드리스로 390px 스크린샷을 찍고, MRVL과 GOOGL의 인쇄 PDF를 만들어 확인한다.
- 결과 파일 경로를 보고한다.
