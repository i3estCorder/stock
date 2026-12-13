(() => {
  const byId = name => document.getElementById('compare-' + name);
  const query = byId('query'), options = byId('options'), status = byId('status');
  const colors = ['#2457c5', '#c64438', '#00836e', '#8051bc', '#b36a00'];
  let symbols = [], stocks = [], chart, period = 21, revision = 0, retryTimer, searchTimer;
  function node(tag, text, style) {
    const item = document.createElement(tag);
    if (text != null) item.textContent = text;
    if (style) item.className = style;
    return item;
  }
  function button(text, action) {
    const item = node('button', text); item.type = 'button';
    item.addEventListener('click', action);
    return item;
  }
  function marker(index) {
    const mark = node('span', '', 'compare-marker');
    mark.style.backgroundColor = colors[index];
    return mark;
  }
  function table(label) {
    const result = node('table', null, 'matches-table compare-table'), row = result.createTHead().insertRow();
    row.append(node('th', label));
    stocks.forEach((stock, index) => {
      const head = node('th', null, 'number'), link = node('a');
      link.href = '/stocks/' + encodeURIComponent(stock.symbol);
      link.append(marker(index), node('strong', stock.name), node('small', stock.symbol));
      head.scope = 'col'; head.append(link); row.append(head);
    });
    return result;
  }
  function figures(data) {
    const result = table('항목'), seen = new Set();
    for (const group of data.groups) {
      const keys = group.fields.filter(key => !seen.has(key));
      if (!keys.length) continue;
      const body = result.createTBody(), title = node('th', group.label);
      title.colSpan = stocks.length + 1; title.scope = 'rowgroup'; body.insertRow().append(title);
      for (const key of keys) {
        seen.add(key);
        const row = body.insertRow(), header = node('th', data.fields[key].label);
        header.scope = 'row'; header.title = data.fields[key].hint; row.append(header);
        const values = stocks.map(stock => stock.values[key]), best = stockFields.best(key, values);
        values.forEach((value, index) => {
          const cell = node('td', stockFields.format(data.fields, key, value), 'number');
          if (best != null && value === best) {
            cell.className += ' best'; cell.append(node('span', ' (가장 좋음)', 'sr-only'));
          }
          const place = stocks[index].ranks?.[key];
          if (place) {
            const note = node('small', `섹터 ${place.rank}/${place.total}위`, 'sector-place');
            note.title = `${stocks[index].sector} 섹터에서 ${key === 'dividend_yield' ? '배당주' : '값이 있는 종목'} ${place.total}개 중 ${place.rank}위`;
            cell.append(note);
          }
          row.append(cell);
        });
      }
    }
    byId('fields').replaceChildren(result);
  }
  function annual() {
    const ends = [...new Set(stocks.flatMap(stock => stock.years.map(year => year.end)))].sort().reverse();
    const area = byId('years'); area.replaceChildren();
    if (!ends.length) { area.textContent = '연간 실적 자료가 없습니다.'; return; }
    for (const [key, label] of [['revenue', '매출'], ['net_income', '순이익']]) {
      const wrap = node('div', null, 'table-scroll'), result = table('결산일'), body = result.createTBody();
      for (const end of ends) {
        const row = body.insertRow(), header = node('th', end);
        header.scope = 'row'; row.append(header);
        for (const stock of stocks) {
          const amount = stock.years.find(year => year.end === end)?.[key];
          const prefix = stock.currency === 'USD' ? '$' : stock.currency + ' ';
          row.append(node('td', amount == null ? '-' : (amount < 0 ? '-' : '') + prefix + (Math.abs(amount) / 1e9).toFixed(2) + 'B', 'number'));
        }
      }
      wrap.append(result); area.append(node('h3', label + ' (10억 단위)'), wrap);
    }
  }
  function draw() {
    const legend = byId('legend'), host = byId('chart'), insufficient = [];
    if (chart) chart.remove();
    chart = null; legend.replaceChildren();
    for (const item of byId('periods').children) item.setAttribute('aria-pressed', String(Number(item.dataset.days) === period));
    const eligible = stocks.filter(stock => stock.closes.length > period);
    const dates = eligible.map(stock => new Set(stock.closes.map(([date]) => date)));
    const end = dates.length && [...dates[0]].reverse().find(date => dates.every(set => set.has(date)));
    stocks.forEach((stock, index) => {
      const history = stock.closes.filter(([date]) => date <= end).slice(-period - 1);
      if (history.length <= period) { insufficient.push(stock.symbol + ': 기간 자료 부족'); return; }
      if (!chart) {
        host.hidden = false;
        chart = LightweightCharts.createChart(host, { autoSize: true, layout: { attributionLogo: true },
          localization: { priceFormatter: value => value.toFixed(2) + '%' } });
      }
      const line = chart.addSeries(LightweightCharts.LineSeries, { color: colors[index], lineWidth: 2, priceLineVisible: false });
      const points = history.map(([time, close]) => ({ time, value: (close / history[0][1] - 1) * 100 }));
      line.setData(points);
      const change = points.at(-1).value, item = node('span');
      item.append(marker(index), stock.symbol + ' ' + (change > 0 ? '+' : '') + change.toFixed(2) + '%');
      legend.append(item);
    });
    host.hidden = !chart;
    if (chart) chart.timeScale().fitContent();
    byId('short').textContent = insufficient.join(' / ');
  }
  for (const [days, label] of [[21,'1개월'], [63,'3개월'], [126,'6개월'], [252,'1년']]) {
    const item = button(label, () => { period = days; draw(); });
    item.dataset.days = days; byId('periods').append(item);
  }
  function chips() {
    byId('chips').replaceChildren(...symbols.map((symbol, index) => {
      const name = stocks.find(stock => stock.symbol === symbol)?.name || symbol;
      const item = button(name + ' 빼기', () => update(symbols.filter(value => value !== symbol)));
      item.prepend(marker(index)); return item;
    }));
    query.disabled = byId('add').disabled = symbols.length >= 5;
  }
  async function update(next, retry = false) {
    clearTimeout(retryTimer); clearTimeout(searchTimer);
    const token = ++revision;
    symbols = [...new Set(next.map(value => value.trim().toUpperCase()).filter(Boolean))].slice(0, 5);
    const search = '?symbols=' + symbols.map(encodeURIComponent).join(',');
    history.replaceState(null, '', '/compare' + (symbols.length ? search : ''));
    if (!retry) { query.value = ''; options.hidden = true; }
    chips();
    byId('empty').hidden = !!symbols.length;
    byId('peers').hidden = true; byId('results').hidden = true;
    status.textContent = symbols.length ? '비교 자료를 불러오는 중입니다.' : '';
    if (!symbols.length) {
      if (chart) chart.remove();
      chart = null; stocks = []; return;
    }
    try {
      const response = await fetch('/api/compare' + search, { cache: 'no-store' }), data = await response.json();
      if (token !== revision) return;
      if (!response.ok) throw new Error(data.detail);
      stocks = data.stocks; chips();
      status.textContent = [symbols.length === 5 ? '비교는 5개 종목까지 할 수 있습니다.' : '', data.quote_error].filter(Boolean).join(' ');
      const peers = byId('peers');
      peers.hidden = !data.suggestions.length || symbols.length === 5;
      peers.replaceChildren(node('span', '같은 산업 종목'), ...data.suggestions.map(stock => button(stock.name, () => add(stock.symbol))));
      byId('results').hidden = false;
      byId('date').textContent = (data.session ? '스크리너 기준 거래일 ' + data.session + '. ' : '') +
        (stocks.some(stock => stock.ranks && Object.keys(stock.ranks).length) ? '값 아래 "섹터 n/m위"는 같은 섹터 스크리너 종목 중 순위입니다.' : '');
      byId('notes').replaceChildren(...stocks.filter(stock => stock.note).map(stock => node('p', stock.symbol + ': ' + stock.note)));
      figures(data); annual(); draw();
      if (!retry && stocks.some(stock => stock.pending)) retryTimer = setTimeout(() => update(symbols, true), 10000);
    } catch (error) { if (token === revision) status.textContent = error.message; }
  }
  function add(symbol) {
    if (symbols.includes(symbol)) { status.textContent = '이미 선택한 종목입니다.'; return; }
    if (symbols.length < 5) update([...symbols, symbol]);
  }
  byId('watch').addEventListener('click', () => {
    const list = byId('watch').dataset.symbols;
    if (list) update(list.split(','));
    else status.textContent = '저장한 관심종목이 없습니다.';
  });
  async function search(submit) {
    const text = query.value.trim();
    if (!text) return;
    try {
      const response = await fetch('/api/stocks/search?q=' + encodeURIComponent(text) + '&us_only=true', { cache: 'no-store' });
      const data = await response.json();
      if (text !== query.value.trim()) return;
      if (!response.ok) throw new Error(data.error);
      if (!data.stocks.length) { status.textContent = '검색 결과가 없습니다.'; return; }
      if (submit) { add(data.stocks[0].symbol); return; }
      options.replaceChildren(...data.stocks.map(stock => {
        const li = node('li'); li.append(button(stock.name + ' ' + stock.symbol, () => add(stock.symbol))); return li;
      }));
      options.hidden = false; status.textContent = '';
    } catch (error) { status.textContent = error.message; }
  }
  query.addEventListener('input', () => {
    clearTimeout(searchTimer); options.hidden = true;
    searchTimer = setTimeout(() => search(false), 300);
  });
  byId('search').addEventListener('submit', event => { event.preventDefault(); clearTimeout(searchTimer); search(true); });
  byId('search').addEventListener('keydown', event => {
    if (options.hidden) return;
    const buttons = [...options.querySelectorAll('button')], index = buttons.indexOf(event.target);
    if (event.key === 'Escape') { options.hidden = true; query.focus(); }
    if (event.key === 'ArrowDown') { event.preventDefault(); buttons[Math.min(index + 1, buttons.length - 1)].focus(); }
    if (event.key === 'ArrowUp') { event.preventDefault(); (buttons[index - 1] || query).focus(); }
  });
  update((new URLSearchParams(location.search).get('symbols') || '').split(','));
})();
