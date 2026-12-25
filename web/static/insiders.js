(() => {
  const kinds = {buy:'매수', sell:'매도'}, SHOWN = 10;
  const money = value => value == null ? '-' : '$' + new Intl.NumberFormat('en-US', {notation:'compact', minimumFractionDigits:2, maximumFractionDigits:2}).format(value);
  const count = value => value == null ? '-' : value.toLocaleString('ko-KR', {maximumFractionDigits:0}) + '주';
  const price = value => value == null ? '-' : '$' + value.toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2});
  const planned = plan => plan == null ? '사전 계획 여부 미확인' : plan ? '사전 계획(10b5-1)' : '사전 계획 아님';
  const people = owners => owners[0].name + (owners.length > 1 ? ' 외 ' + (owners.length-1) + '명' : '');
  const total = part => !part.people ? '없음' : part.people + '명, ' + (part.value == null ? '금액 없음' : money(part.value)) +
    (part.unpriced && part.value != null ? ` (가격 없는 ${part.unpriced}건 제외)` : '');
  function message(data) {
    if (data.pending) return 'SEC 공시를 읽는 중입니다' + (data.total ? ` (${data.done} / ${data.total}건).` : '.');
    if (data.failed) return '내부자 거래를 가져오지 못했습니다. 잠시 후 다시 확인해 주세요.';
    if (!data.total) return '대상 공시가 없습니다. 최근 12개월에 이 회사 주식에 대해 제출된 Form 4가 없습니다.';
    if (!data.read) return `내부자 거래를 가져오지 못했습니다. 공시 ${data.total}건을 모두 읽지 못했습니다.`;
    const partial = data.read < data.total ? `공시 ${data.total}건 중 ${data.read}건만 읽었습니다. ` : '';
    if (!data.trades.length) return partial + (partial ? '읽은 공시에는 장내 매수와 매도가 없습니다.' : '최근 12개월에 공시된 장내 매수와 매도가 없습니다.');
    return partial || `최근 12개월에 제출된 공시 ${data.total}건을 읽었습니다.`;
  }
  // One entry per trade day, for the chart.
  function days(trades) {
    const found = new Map();
    for (const trade of trades) {
      if (!found.has(trade.date)) found.set(trade.date, {date:trade.date, buy:[], sell:[]});
      found.get(trade.date)[trade.kind].push(people(trade.owners) + ' ' + money(trade.value));
    }
    return [...found.values()].map(day => ({date:day.date, buy:day.buy.length > 0, sell:day.sell.length > 0,
      text:['buy', 'sell'].filter(kind => day[kind].length).map(kind => kinds[kind] + ': ' + day[kind].slice(0, 3).join(', ') +
        (day[kind].length > 3 ? ` 외 ${day[kind].length-3}건` : '')).join('\n')}));
  }

  if (typeof module !== 'undefined') module.exports = {money, count, price, planned, people, total, message, days};
  if (typeof document === 'undefined') return;
  const section = document.getElementById('insiders');
  if (!section) return;
  const $ = id => document.getElementById(id);
  const url = '/api/stocks/' + encodeURIComponent($('stock-page').dataset.symbol) + '/insiders';
  const body = $('insiders-body'), more = $('insiders-more');
  let timer, pending = false;

  function node(tag, parent, text, name) {
    const item = document.createElement(tag);
    if (text != null) item.textContent = text;
    if (name) item.className = name;
    parent.append(item);
    return item;
  }
  function filingLink(parent, address, text) {
    const link = node('a', parent, text, 'text-link');
    link.href = address; link.target = '_blank'; link.rel = 'noopener noreferrer';
  }
  function showAll() {
    for (const row of body.children) row.hidden = false;
    more.hidden = $('insiders-printed').hidden = true;
  }
  function draw(data) {
    for (const kind of ['buy', 'sell']) {
      $('insiders-' + kind + '-recent').textContent = total(data.summary[kind].recent);
      $('insiders-' + kind + '-year').textContent = total(data.summary[kind].year);
    }
    $('insiders-buy-year').closest('dl').classList.toggle('insider-none', !data.summary.buy.year.people);
    $('insiders-summary').hidden = $('insiders-table').hidden = !data.trades.length;
    // Purchases are few and say more, so they come before all sales.
    const trades = ['buy', 'sell'].flatMap(kind => data.trades.filter(trade => trade.kind === kind));
    trades.forEach((trade, index) => {
      const row = node('tr', body, null, 'insider-' + trade.kind);
      row.dataset.date = trade.date;
      row.tabIndex = -1;
      row.hidden = index >= SHOWN;
      const day = node('th', row, null, 'plain');
      day.scope = 'row';
      node('span', day, trade.date);
      filingLink(node('small', day), trade.url, trade.filed + ' 공시');
      node('td', row, kinds[trade.kind], 'insider-kind');
      const who = node('td', row, null, 'insider-who');
      for (const owner of trade.owners.slice(0, 3)) { node('strong', who, owner.name); node('small', who, owner.role || '직책 없음'); }
      if (trade.owners.length > 3) node('small', who, `외 ${trade.owners.length-3}명이 함께 보고`);
      node('small', who, [planned(trade.plan), trade.amended && trade.amended + ' 정정 반영',
        /common|ordinary/i.test(trade.security) ? '' : trade.security].filter(Boolean).join(', '));
      node('td', row, count(trade.shares), 'number insider-shares');
      node('td', row, price(trade.price) + (trade.parts > 1 && trade.price != null ? ' 평균' : ''), 'number insider-price');
      node('td', row, money(trade.value), 'number insider-value');
      node('td', row, count(trade.after), 'number insider-after');
    });
    more.hidden = $('insiders-printed').hidden = trades.length <= SHOWN;
    $('insiders-printed').textContent = `거래 ${trades.length}건 중 ${SHOWN}건만 인쇄했습니다.`;
    more.textContent = `거래 ${trades.length}건 모두 보기`;
    $('insiders-amended').hidden = !data.amendments.length;
    for (const item of data.amendments) {
      const line = node('li', $('insiders-amended-list'), item.filed + ' ' + people(item.owners) + ', ' + (item.trades.map(trade =>
        `${trade.date} ${kinds[trade.kind]} ${count(trade.shares)} ${money(trade.value)}`).join(', ') || '장내 매수와 매도 없음') + ' ');
      filingLink(line, item.url, '공시 보기');
    }
    window.setInsiderData?.(days(data.trades), date => {
      showAll();
      return [...body.children].find(row => row.dataset.date === date);
    });
  }
  more.onclick = () => { const next = body.children[SHOWN]; showAll(); next.focus({preventScroll:true}); };

  async function load() {
    clearTimeout(timer);
    pending = false;
    try {
      const response = await fetch(url, {cache:'no-store'}), data = await response.json();
      if (!response.ok) throw new Error();
      $('insiders-status').textContent = message(data);
      pending = data.pending;
      if (!pending && data.trades) draw(data);
    } catch { $('insiders-status').textContent = message({failed:true}); }
    schedule();
  }
  function schedule() {
    clearTimeout(timer);
    if (pending && !document.hidden) timer = setTimeout(load, 2000);
  }
  document.addEventListener('visibilitychange', schedule);
  load();
})();
