// Every indicator and option of the chart settings, in the order they are listed.
// draw() returns the series of one indicator; titles, settings and storage are built from this list.
(() => {
  const I = typeof module !== 'undefined' ? require('./chart_indicators.js') : window.ChartIndicators;
  const BLUE = '#2f9bf4', ORANGE = '#f5801f', PURPLE = '#a540d9', GREEN = '#1b9c67', RED = '#f04452', TEAL = '#26a69a', GREY = '#8b8b94';
  const line = (name, values, color, extra = {}) => ({name, values, color, ...extra});
  const closes = points => points.map(p => p.close);
  const volumes = points => points.map(p => p.volume);
  const period = (value, key = 'period', label = '기간') => [key, label, value, 1, 500, 1];
  const factor = (value, key, label, max = 20) => [key, label, value, 0.01, max, 'any'];
  // US trading day of a minute candle; the overnight session from 20:00 belongs to the next day.
  let formatter;
  function sessionKey(time) {
    formatter ||= new Intl.DateTimeFormat('en-CA', {timeZone:'America/New_York', year:'numeric', month:'2-digit', day:'2-digit'});
    return formatter.format(new Date((time-32400-1+4*3600)*1000));
  }
  const milliseconds = time => typeof time === 'number' ? (time-32400)*1000 : Date.parse(time);

  const band = (key, label, hint, params, calculate, color) => ({key, label, hint, params, place:'top',
    draw: (points, p) => {
      const v = calculate(points, p);
      return {series:[line('upper', v.upper, color), line('lower', v.lower, color), line('middle', v.middle, GREY)], fill:['upper','lower',color+'14']};
    }});
  const single = (key, label, hint, params, calculate, {format, ...extra} = {}) => ({key, label, hint, params, format, place:'bottom',
    draw: (points, p) => ({series:[line('line', calculate(points, p), PURPLE, {axis:true})], ...extra})});
  const pair = (key, label, hint, params, calculate, levels) => ({key, label, hint, params, place:'bottom',
    draw: (points, p) => { const v = calculate(points, p); return {series:[line('k', v.k, BLUE, {axis:true}), line('d', v.d, ORANGE)], levels}; }});

  const INDICATORS = [
    {key:'ma', place:'top', on:true, label:'이동평균선', hint:'지난 n개 봉의 종가 평균을 이은 선', lines:'lines',
      draw: (points, p, ctx) => ({series: ctx.prefs.lines.map((item, i) => item.on ? line('line'+i, I.sma(closes(points), item.period), item.color) : null).filter(Boolean)})},
    {key:'ichimoku', place:'top', label:'일목균형표', hint:'최근 주가의 움직임을 나타내는 선과 구름 모양의 지표',
      params:[period(9,'turn','전환선'), period(26,'base','기준선'), period(52,'span','선행스팬2')],
      draw: (points, p) => {
        const v = I.ichimoku(points, p.turn, p.base, p.span);
        return {ahead:p.base-1, fill:['leading1','leading2','#f0445226','#3182f626'], series:[line('turn', v.turn, BLUE, {legend:'전환'}), line('standard', v.standard, '#d9534f', {legend:'기준'}),
          line('lagging', v.lagging, GREEN, {legend:'후행'}), line('leading1', v.leading1, '#f58a8f', {legend:'선행1'}), line('leading2', v.leading2, '#7fb2f9', {legend:'선행2'})]};
      }},
    band('bollinger', '볼린저 밴드', '주가 변동성의 추이를 파악할 수 있는 밴드 모양의 지표', [period(20), factor(2,'width','표준편차 배수')],
      (points, p) => I.bollinger(closes(points), p.period, p.width), TEAL),
    {key:'supertrend', place:'top', label:'슈퍼트렌드', hint:'ATR(실질 가격 변동폭)을 바탕으로 추세를 판단하는 지표',
      params:[period(10), factor(3,'multiple','배수')],
      draw: (points, p) => {
        const v = I.supertrend(points, p.period, p.multiple);
        // A bar's color covers the piece of line up to the next bar; hide the jump when the trend flips.
        const colors = v.direction.map((d, i) => i+1 < v.direction.length && d !== v.direction[i+1] ? 'transparent' : d > 0 ? RED : '#3182f6');
        return {series:[line('trend', v.line, RED, {width:2, colors})]};
      }},
    {key:'profile', place:'top', label:'매물대분석', hint:'거래량을 가격대별로 비교할 수 있는 막대그래프', params:[['rows','가격대 수',12,4,50,1]],
      draw: () => ({series:[]})},
    band('envelope', '엔벨로프', '이동평균선을 중심으로 상한선과 하한선을 표시한 밴드 모양의 지표', [period(20), factor(10,'percent','간격(%)',50)],
      (points, p) => I.envelope(closes(points), p.period, p.percent), BLUE),
    {key:'fractal', place:'top', label:'윌리엄스 프랙탈', hint:'일정 기간의 최고점과 최저점을 표시해주는 지표', params:[['side','좌우 봉 수',2,1,20,1]],
      draw: (points, p) => {
        const v = I.fractals(points, p.side), markers = [];
        points.forEach((point, i) => {
          if (v.top[i]) markers.push({time:point.time, position:'aboveBar', shape:'arrowDown', color:GREEN, size:0.6});
          if (v.bottom[i]) markers.push({time:point.time, position:'belowBar', shape:'arrowUp', color:ORANGE, size:0.6});
        });
        return {series:[], markers};
      }},
    {key:'ema', place:'top', label:'지수이동평균선', hint:'주가의 평균 가격 중 최근 가격에 더 높은 가중치를 부여한 이동평균선', lines:'emaLines',
      draw: (points, p, ctx) => ({series: ctx.prefs.emaLines.map((item, i) => item.on ? line('line'+i, I.ema(closes(points), item.period), item.color) : null).filter(Boolean)})},
    {key:'sar', place:'top', label:'파라볼릭 SAR', hint:'주가의 상승, 하락 흐름과 그 흐름이 바뀔 가능성을 점으로 보여주는 지표',
      params:[factor(0.02,'start','시작',1), factor(0.02,'step','증가',1), factor(0.2,'maximum','최대',1)],
      draw: (points, p) => ({series:[line('sar', I.sar(points, p.start, p.step, p.maximum), '#5ac8fa', {dots:true})]})},
    band('channel', '프라이스 채널', '최고가와 최저가의 차이를 이용해 주가의 변동 범위를 나타내는 지표', [period(20)],
      (points, p) => I.priceChannel(points, p.period), ORANGE),
    {key:'vwap', place:'top', label:'VWAP', hint:'거래량 가중 평균가격. 분봉에서 거래일마다 새로 계산', params:[],
      draw: (points, p, ctx) => {
        if (!ctx.minute) return {series:[]};
        const keys = points.map(point => ctx.korean ? new Date((point.time-1)*1000).toISOString().slice(0,10) : sessionKey(point.time));
        // The oldest loaded session may be incomplete.
        const values = I.vwap(points, ctx.more ? keys.map(key => key === keys[0] ? null : key) : keys);
        return {series:[line('vwap', values, '#ffd54f')]};
      }},
    {key:'avwap', place:'top', label:'고정된 VWAP', hint:'특정 시점에서 시작하는 거래량 가중 평균가격', params:[], anchor:true,
      draw: (points, p, ctx) => {
        if (ctx.anchor == null || !points.length || (ctx.more && milliseconds(points[0].time) > ctx.anchor)) return {series:[]};
        return {series:[line('avwap', I.vwap(points, points.map(point => milliseconds(point.time) >= ctx.anchor ? 1 : null)), '#ff8a65', {width:2})]};
      }},

    {key:'volume', place:'bottom', on:true, label:'거래량', hint:'시장에서 주식이 거래된 양을 막대그래프로 표시한 지표', params:[period(20,'period','평균 기간')], format:'volume',
      draw: (points, p, ctx) => ({series:[line('volume', volumes(points), ctx.up, {histogram:true, axis:true, colors:points.map(point => point.close >= point.open ? ctx.up : ctx.down)}),
        line('average', I.sma(volumes(points), p.period), GREEN)]})},
    single('mass', '매스 인덱스', '고가와 저가의 변동폭을 측정해 주가의 변동성을 나타내는 지표', [period(9,'smooth','평균 기간'), period(25,'period','합산 기간')],
      (points, p) => I.massIndex(points, p.smooth, p.period)),
    single('momentum', '모멘텀', '현재 가격과 이전 가격을 비교해 추세의 전환점을 파악하는 지표', [period(10)],
      (points, p) => I.momentum(closes(points), p.period), {levels:[0]}),
    single('volumeOsc', '볼륨 오실레이터', '단기와 장기 거래량 이동평균의 차이를 통해 추세를 분석하는 지표', [period(5,'fast','단기'), period(10,'slow','장기')],
      (points, p) => I.oscillator(volumes(points), p.fast, p.slow), {levels:[0]}),
    single('percentB', '볼린저 밴드 %B', '볼린저 밴드를 응용한 오실레이터 지표', [period(20), factor(2,'width','표준편차 배수')],
      (points, p) => I.percentB(closes(points), p.period, p.width), {levels:[0,1]}),
    single('bandwidth', '볼린저 밴드폭', '볼린저 밴드의 폭으로 주가의 변동성을 예측하는 지표', [period(20), factor(2,'width','표준편차 배수')],
      (points, p) => I.bandwidth(closes(points), p.period, p.width)),
    pair('stochastic', '스토캐스틱', '현재 주가가 최고가 최저가 사이 어느 지점에 위치하고 있는지를 %로 나타내는 지표',
      [period(14,'period','%K'), period(1,'smooth','%K 평활'), period(3,'signal','%D')],
      (points, p) => I.stochastic(points, p.period, p.smooth, p.signal), [20,80]),
    pair('stochRsi', '스토캐스틱 RSI', 'RSI 지표에 스토캐스틱 개념을 적용한 오실레이터 지표',
      [period(14,'rsi','RSI'), period(14,'period','스토캐스틱'), period(3,'smooth','%K'), period(3,'signal','%D')],
      (points, p) => I.stochRsi(closes(points), p.rsi, p.period, p.smooth, p.signal), [20,80]),
    single('williams', '윌리엄스 R', '설정한 기간 동안의 최저가와 최고가 사이에서 현재 주가가 어디에 위치하는지 나타내는 지표', [period(14)],
      (points, p) => I.williamsR(points, p.period), {levels:[-80,-20]}),
    single('disparity', '이격도', '현재 주가가 이동평균선에서 얼마나 떨어져 있는지 백분율로 보여주는 지표', [period(20)],
      (points, p) => I.disparity(closes(points), p.period), {levels:[100]}),
    single('intensity', '일중 강도 지수', '일일 가격과 거래량의 상관관계를 측정하는 지표', [period(21)],
      (points, p) => I.intradayIntensity(points, p.period), {levels:[0]}),
    single('chaikin', '체이킨 오실레이터', 'A/D의 장기 이동평균과 단기 이동평균 차이로 계산하는 거래량 지표', [period(3,'fast','단기'), period(10,'slow','장기')],
      (points, p) => I.chaikin(points, p.fast, p.slow), {levels:[0], format:'volume'}),
    single('trix', '트릭스', '지수 이동평균을 세 번 계산한 값의 변화를 통해 가격 추세를 확인하는 지표', [period(18)],
      (points, p) => I.trix(closes(points), p.period), {levels:[0]}),
    single('priceOsc', '프라이스 오실레이터', '단기와 장기 주가 이동평균의 차이를 통해 추세를 분석하는 지표', [period(12,'fast','단기'), period(26,'slow','장기')],
      (points, p) => I.oscillator(closes(points), p.fast, p.slow), {levels:[0]}),
    single('ad', 'AD 라인', '가격과 거래량의 변화를 나타낸 지표', [], points => I.adLine(points), {format:'volume'}),
    single('adx', 'ADX', '주가 흐름의 추세를 분석하는 지표', [period(14,'period','DI 기간'), period(14,'smooth','ADX 평활')],
      (points, p) => I.dmi(points, p.period, p.smooth).adx),
    single('atr', 'ATR', '설정한 기간을 기준으로 주가의 평균적인 변동 폭을 보여주는 지표', [period(14)], (points, p) => I.atr(points, p.period)),
    single('cci', 'CCI', '평균 가격과 이동평균 가격 차이의 정도를 표시하여 추세의 강도와 방향을 나타내는 지표', [period(20)],
      (points, p) => I.cci(points, p.period), {levels:[-100,100]}),
    {key:'dmi', place:'bottom', label:'DMI', hint:'현재의 시장 추세와 강도를 함께 나타내는 지표로 단기보다는 중장기 추세 분석에 유리한 지표',
      params:[period(14,'period','DI 기간'), period(14,'smooth','ADX 평활')],
      draw: (points, p) => { const v = I.dmi(points, p.period, p.smooth); return {series:[line('plus', v.plus, RED, {legend:'+DI', axis:true}), line('minus', v.minus, '#3182f6', {legend:'-DI'}), line('adx', v.adx, ORANGE, {legend:'ADX'})]}; }},
    {key:'macd', place:'bottom', on:true, label:'MACD', hint:'단기 이평선과 장기 이평선의 차이의 정도를 나타내는 지표', precision:4,
      params:[period(12,'fast','단기'), period(26,'slow','장기'), period(9,'signal','시그널')],
      draw: (points, p, ctx) => {
        const v = I.macd(closes(points), p.fast, p.slow, p.signal);
        return {series:[line('histogram', v.histogram, RED, {histogram:true, axis:true, colors:v.histogram.map((value, i) => ctx.histogramColor(value, v.histogram[i-1] ?? 0))}),
          line('macd', v.macd, BLUE), line('signal', v.signal, ORANGE)]};
      }},
    single('mfi', 'MFI', '가격과 거래량을 종합하여 현재 시장의 매수/매도가 과도한지를 측정해 %로 표시한 지표', [period(14)],
      (points, p) => I.mfi(points, p.period), {levels:[20,80]}),
    single('obv', 'OBV', '주가가 상승한 날의 거래량에서 하락한 날의 거래량을 뺀 값', [], points => I.obv(points), {format:'volume'}),
    single('roc', 'ROC', '설정한 기간 전과 비교해 주가가 몇 % 변했는지 보여주는 지표', [period(9)],
      (points, p) => I.roc(closes(points), p.period), {levels:[0]}),
    {key:'rsi', place:'bottom', on:true, label:'RSI', hint:'현재 시장의 매수/매도가 과도한지를 측정해 %로 표시한 지표',
      params:[period(14), period(14,'signal','신호선')],
      draw: (points, p) => { const v = I.rsi(closes(points), p.period); return {series:[line('rsi', v, PURPLE, {axis:true}), line('signal', I.sma(v, p.signal), '#3182f6')], levels:[30,70]}; }},
    single('rmi', 'RMI', 'RSI와 비슷하지만 가격 대신 모멘텀 변화를 보는 지표', [period(14), period(5,'back','모멘텀 기간')],
      (points, p) => I.rmi(closes(points), p.period, p.back), {levels:[30,70]}),
  ];

  // [key, label, hint, initially on]
  const OPTIONS = [
    ['adjusted', '수정주가 적용', '분할 이후 주가로 차트 보기', true],
    ['extremes', '최고/최저 가격', '화면에 보이는 구간의 최고가와 최저가 표시', true],
    ['logScale', '로그 스케일', '변화율 기준으로 차트 보기', false],
    ['filings', '실적 공시 표시', '일봉과 주봉에 분기 공시일 표시', true],
    ['moves', '급변일 표시', '일봉에 평소보다 크게 움직인 날의 등락률 표시', true],
    ['insiders', '내부자 거래 표시', '미국 종목의 일봉과 주봉에 임원, 이사, 주요 주주의 장내 매수와 매도 표시', true],
    ['countdown', '봉 카운트다운', '분봉에서 다음 봉까지 남은 시간 표시', false],
    ['controlBar', '차트 하단 컨트롤바', '이동, 확대, 축소 버튼 표시', false],
    ['dayLines', '날짜 구분선', '분봉에서 날짜가 바뀔 때 구분 표시', false],
    ['greenRed', '캔들 색상 변경', '상승은 초록, 하락은 빨강으로 표시', false],
  ];

  const api = {INDICATORS, OPTIONS, milliseconds};
  if (typeof module !== 'undefined') module.exports = api; else window.ChartRegistry = api;
})();
