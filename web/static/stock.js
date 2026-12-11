(() => {
  const page = document.getElementById('stock-page'), symbol = page.dataset.symbol, path = encodeURIComponent(symbol);
  const text = (id, value) => { document.getElementById(id).textContent = value; };
  const element = (tag, className, content) => { const node = document.createElement(tag); if (className) node.className = className; if (content !== undefined) node.textContent = content; return node; };
  const missing = value => value === null || value === undefined;
  const billions = value => missing(value) ? '-' : (value / 1e9).toLocaleString('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: Math.abs(value) < 1e9 ? 2 : 1 });
  const dollars = value => '$' + value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: value < 1 ? 4 : 2 });
  const times = value => missing(value) ? '-' : value.toLocaleString('ko-KR', { maximumFractionDigits: 1 }) + '배';

  async function get(url) {
    const response = await fetch(url, { cache: 'no-store' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || '데이터를 가져오지 못했습니다.');
    return data;
  }

  get('/api/quotes?symbols=' + path).then(data => {
    const quote = data.quotes[symbol];
    if (!quote) throw new Error('현재가가 없습니다.');
    text('stock-price', dollars(quote.price));
    text('stock-price-time', new Date(quote.time).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' }) + ' 기준 (한국 시간)');
  }).catch(error => text('stock-price-time', error.message));

  window.addEventListener('stock-chart-loaded', event => {
    const points = event.detail.points;
    text('fact-range', dollars(Math.min(...points.map(p => p.low))) + ' ~ ' + dollars(Math.max(...points.map(p => p.high))));
  });
  window.openStockChart(symbol);

  function showScores(scores) {
    document.getElementById('scores').replaceChildren(...scores.map(score => {
      const card = element('article', 'score'), head = element('div', 'score-head');
      head.append(element('h3', '', score.label), element('strong', '', score.score === null ? '계산 안 함' : score.score + '점'));
      card.append(head);
      if (score.score !== null) {
        const meter = element('div', 'score-meter'), fill = element('i');
        fill.style.width = score.score + '%'; meter.append(fill); card.append(meter);
        const list = element('dl');
        for (const item of score.items) {
          const row = element('div'), name = element('dt', '', item.label), value = element('dd', '', item.value);
          name.append(element('small', '', item.rule)); value.append(element('small', '', item.score + '점')); row.append(name, value); list.append(row);
        }
        card.append(list);
      }
      if (score.note) card.append(element('p', 'score-note', score.note));
      return card;
    }));
  }

  const measures = [['revenue', '매출'], ['operating_income', '영업이익'], ['net_income', '순이익'], ['free_cash', '잉여현금흐름']];
  function showResults(data) {
    const years = data.years, label = year => year.end.slice(0, 7).replace('-', '.');
    text('results-period', `${data.company}, ${label(years[0])} ~ ${label(years.at(-1))} 결산. 그래프마다 눈금이 다릅니다.` + years.slice(1).filter(y => y.revenue_comparable === false).map(y => ` ${label(y)}부터 매출이 새 기준으로 재작성되어 그 이전 매출과 직접 비교할 수 없습니다.`).join(''));
    document.getElementById('results-charts').replaceChildren(...measures.filter(([name]) => years.some(y => !missing(y[name]))).map(([name, title]) => {
      const figure = element('figure', 'result-chart'), caption = element('figcaption', '', title), plot = element('div', 'bars-plot'), readout = element('span');
      const values = years.map(y => y[name] ?? 0), high = Math.max(0, ...values), low = Math.min(0, ...values), span = high - low || 1;
      const latest = years.findLast(y => !missing(y[name]));
      const show = year => { readout.textContent = `${label(year)}  ${missing(year[name]) ? '자료 없음' : (year[name] < 0 ? '-$' : '$') + billions(Math.abs(year[name])) + 'B'}`; };
      for (const year of years) {
        const column = element('button', 'bar-column'), area = element('span', 'bar-area'), bar = element('i'), value = year[name];
        column.type = 'button'; column.setAttribute('aria-label', `${title} ${label(year)} ${missing(value) ? '자료 없음' : billions(value) + '십억 달러'}`);
        if (!missing(value)) { bar.style.top = (high - Math.max(value, 0)) / span * 100 + '%'; bar.style.height = Math.abs(value) / span * 100 + '%'; if (value < 0) bar.className = 'negative'; area.append(bar); }
        const zero = element('b'); zero.style.top = high / span * 100 + '%'; area.append(zero);
        column.append(area, element('small', '', label(year).slice(2)));
        for (const event of ['pointerenter', 'focus', 'click']) column.addEventListener(event, () => show(year));
        plot.append(column);
      }
      plot.addEventListener('pointerleave', () => show(latest)); show(latest);
      caption.append(readout); figure.append(caption, plot); return figure;
    }));
    const head = element('tr'); head.append(element('th', '', '항목'), ...years.map(y => element('th', 'number', label(y))));
    for (const cell of head.children) cell.scope = 'col';
    document.getElementById('results-head').replaceChildren(head);
    document.getElementById('results-body').replaceChildren(...[...measures, ['equity', '자본'], ['liabilities', '부채']].map(([name, title]) => {
      const row = element('tr'), header = element('th', 'plain', title); header.scope = 'row';
      row.append(header, ...years.map(y => element('td', 'number', billions(y[name])))); return row;
    }));
    document.getElementById('sec-link').href = data.source_url;
    document.getElementById('results-section').hidden = false;
  }

  get(`/api/stocks/${path}/fundamentals`).then(data => {
    document.getElementById('fundamentals-status').hidden = true;
    showScores(data.scores); showResults(data);
    const value = data.valuation, cap = value.market_cap, note = document.getElementById('valuation-note');
    text('fact-cap', missing(cap) ? '-' : cap >= 1e12 ? `$${(cap / 1e12).toFixed(2)}T` : `$${billions(cap)}B`);
    text('fact-per', !missing(cap) && missing(value.per) ? '순손실' : times(value.per));
    text('fact-pbr', !missing(cap) && missing(value.pbr) ? '자본 마이너스' : times(value.pbr));
    note.hidden = !value.note; note.textContent = value.note || '';
  }).catch(error => text('fundamentals-status', error.message));

  const button = document.getElementById('watch-button'), status = document.getElementById('watch-status');
  button.addEventListener('click', async () => {
    const add = page.dataset.watched !== 'true'; button.disabled = true; status.hidden = true;
    try {
      const response = await fetch('/api/watchlist/' + path, { method: add ? 'PUT' : 'DELETE' });
      if (!response.ok) throw new Error((await response.json()).detail);
      page.dataset.watched = String(add); button.textContent = add ? '관심종목에서 제거' : '관심종목에 추가';
    } catch (error) { status.hidden = false; status.textContent = error.message || '저장하지 못했습니다. 다시 시도해 주세요.'; }
    button.disabled = false;
  });
})();
