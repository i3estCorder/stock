// How stretched the price is on four indicators, and what followed earlier days like it.
(() => {
  const I = typeof module !== 'undefined' ? require('./chart_indicators.js') : window.ChartIndicators;
  // The first load brings 1,000 bars and one of them can be today's unfinished bar.
  // Using one fewer keeps the result the same after the chart loads older bars.
  const DAYS = 999;
  const HORIZONS = [20, 60];
  const GAP = 20;       // trading days after a counted day that are not counted again
  const FEWEST = 5;     // below this, only the count is shown
  const ENOUGH = 10;    // below this, the result is marked as resting on few days
  // Periods are the chart defaults, fixed here so chart settings do not change this card.
  const ITEMS = [
    {label:'RSI', note:'14일', low:30, high:70, digits:2, values: points => I.rsi(points.map(p => p.close), 14)},
    {label:'스토캐스틱 %K', note:'14일, 평활 1', low:20, high:80, digits:2, values: points => I.stochastic(points, 14, 1, 3).k},
    {label:'CCI', note:'20일', low:-100, high:100, digits:2, values: points => I.cci(points, 20)},
    {label:'볼린저 %B', note:'20일, 표준편차 2배', low:0, high:1, digits:3, values: points => I.percentB(points.map(p => p.close), 20, 2)},
  ];
  const SIDES = {low:'침체', high:'과열'};

  function state(item, value) {
    if (value == null) return null;
    // Running sums leave tiny errors, so a stochastic of exactly 20 can come out as 20.0000000000002.
    const exact = Number(value.toFixed(9));
    return exact <= item.low ? 'low' : exact >= item.high ? 'high' : 'normal';
  }
  const count = (states, side) => states.filter(value => value === side).length;

  function median(values) {
    const sorted = [...values].sort((a, b) => a-b), half = sorted.length >> 1;
    return sorted.length % 2 ? sorted[half] : (sorted[half-1]+sorted[half])/2;
  }

  // Returns after `ahead` trading days; days without a later close yet are left out.
  function outcome(closes, days, ahead) {
    const returns = days.filter(i => i+ahead < closes.length).map(i => closes[i+ahead]/closes[i]-1);
    return returns.length < FEWEST ? {count:returns.length} :
      {count:returns.length, median:median(returns), rose:returns.filter(value => value > 0).length/returns.length, few:returns.length < ENOUGH};
  }

  // Oldest first, skipping days within GAP of the last counted one.
  function spaced(days) {
    let last = -Infinity;
    return days.filter(i => i-last > GAP && (last = i, true));
  }

  function past(closes, states) {
    const now = states.at(-1), days = states.map((_, i) => i).filter(i => !states[i].includes(null));
    const groups = now.includes(null) ? [] : Object.keys(SIDES).filter(side => count(now, side)).map(side => {
      const least = count(now, side);
      return {label:`${SIDES[side]} ${least}개${least < ITEMS.length ? ' 이상' : ''}이던 날`, days:spaced(days.filter(i => count(states[i], side) >= least))};
    });
    return groups.length ? HORIZONS.map(ahead => ({ahead, rows:[...groups, {label:'평소 (모든 날)', days}]
      .map(({label, days}) => ({label, ...outcome(closes, days, ahead)}))})) : [];
  }

  function summary(states) {
    const known = states.filter(value => value !== null);
    if (!known.length) return '없음';
    return Object.keys(SIDES).filter(side => count(known, side))
      .map(side => `${SIDES[side]} ${count(known, side)}/${known.length}`).join(', ') || '보통';
  }

  // `completed` is the market's last finished trading day; later bars can still change.
  function analyze(all, completed) {
    const points = all.filter(p => p.time <= completed).slice(-DAYS);
    if (!points.length) return null;
    const closes = points.map(p => p.close), series = ITEMS.map(item => item.values(points));
    const states = points.map((_, i) => ITEMS.map((item, k) => state(item, series[k][i])));
    const average = I.sma(closes, 200).at(-1);
    return {from:points[0].time, to:points.at(-1).time, days:points.length, summary:summary(states.at(-1)),
      items:ITEMS.map((item, k) => ({...item, value:series[k].at(-1), state:states.at(-1)[k]})),
      gap:average ? closes.at(-1)/average-1 : null, missing:states.at(-1).includes(null), past:past(closes, states)};
  }

  const percent = value => (value > 0 ? '+' : '') + (value*100).toFixed(1) + '%';
  // Rounding must not make a normal value look like it reached a limit.
  function shown(item) {
    if (item.value == null) return '없음';
    let digits = item.digits;
    while (digits < 9 && state(item, Number(item.value.toFixed(digits))) !== item.state) digits++;
    return item.value.toFixed(digits);
  }
  const trend = gap => gap === null ? '200일선: 없음 (일봉 200개 미만)' :
    `200일선: ${gap > 0 ? '위' : gap < 0 ? '아래' : '같음'} (${percent(gap)})`;

  if (typeof module !== 'undefined') module.exports = {DAYS, ITEMS, state, outcome, spaced, past, summary, analyze, percent, shown, trend};
  if (typeof document === 'undefined') return;
  const $ = id => document.getElementById(id);
  if (!$('overheat')) return;

  function node(tag, parent, text, name) {
    const item = document.createElement(tag);
    if (text != null) item.textContent = text;
    if (name) item.className = name;
    parent.append(item);
    return item;
  }

  function render(result, partial) {
    const status = $('overheat-status');
    status.textContent = '';
    node('span', status, result.to, 'overheat-date');
    node('span', status, ' 거래일까지의 완료된 일봉 기준입니다. ');
    node('span', status, result.from, 'overheat-date');
    node('span', status, `부터 ${result.days.toLocaleString('ko-KR')}거래일을 봤습니다.` + (partial ? ' 가격 자료를 일부만 받아 과거 비교 기간이 짧습니다.' : ''));
    $('overheat-summary').textContent = result.summary;
    $('overheat-trend').textContent = trend(result.gap);
    for (const item of result.items) {
      const row = node('tr', $('overheat-items'));
      const name = node('th', row, item.label, 'plain');
      name.scope = 'row';
      node('small', name, item.note);
      node('td', row, shown(item), 'number');
      node('td', row, `${item.low} 이하`, 'number');
      node('td', row, `${item.high} 이상`, 'number');
      node('span', node('td', row), item.state === null ? '없음' : SIDES[item.state] || '보통', 'thesis-badge overheat-' + item.state);
    }
    $('overheat-now').hidden = false;
    $('overheat-past-note').textContent = result.missing ? '지금 계산할 수 없는 지표가 있어 과거와 비교하지 않습니다.' :
      result.past.length ? '과거 비슷한 날 이후의 종가 변화입니다. 앞으로의 주가를 예측하지 않습니다.' :
      '지금은 과열이나 침체인 지표가 없어 과거와 비교하지 않습니다.';
    for (const {ahead, rows} of result.past) {
      const body = node('tbody', $('overheat-past'));
      const title = node('th', node('tr', body), `${ahead}거래일 뒤`, 'plain overheat-ahead');
      title.colSpan = 4;
      title.scope = 'rowgroup';
      for (const item of rows) {
        const row = node('tr', body);
        node('th', row, item.label, 'plain').scope = 'row';
        const times = node('td', row, item.count.toLocaleString('ko-KR') + (item.few ? '회 ' : '회'), 'number');
        if (item.median === undefined) {
          node('td', row, '횟수가 적어 계산하지 않음', 'overheat-few').colSpan = 2;
          continue;
        }
        if (item.few) node('span', times, '횟수 적음', 'thesis-badge watch');
        const name = item.few ? 'number overheat-few' : 'number';
        node('td', row, percent(item.median), name);
        node('td', row, (item.rose*100).toFixed(0) + '%', name);
      }
    }
    $('overheat-past').hidden = !result.past.length;
  }

  (async () => {
    try {
      const response = await fetch('/api/stocks/' + encodeURIComponent($('stock-page').dataset.symbol) + '/candles?interval=1d', {cache:'no-store'});
      if (!response.ok) throw Error();
      const data = await response.json(), result = analyze(data.points, data.completed);
      if (!result) throw Error();
      render(result, data.more && result.days < DAYS);
    } catch {
      $('overheat-status').textContent = '가격 자료를 가져오지 못했습니다. 잠시 후 화면을 다시 열어 주세요.';
    }
  })();
})();
