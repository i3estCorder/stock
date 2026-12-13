const quarterView = (() => {
  const missing = value => value === null || value === undefined || !Number.isFinite(value);
  const label = end => end.slice(0, 7).replace('-', '.');
  // Amounts in billions of the reporting currency, the same unit as the annual table.
  const amount = value => missing(value) ? '-' : (value / 1e9).toLocaleString('ko-KR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const won = value => missing(value) ? '-' : Math.abs(value) >= 1e12 ?
    (value / 1e12).toLocaleString('ko-KR', { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + '조원' :
    Math.round(value / 1e8).toLocaleString('ko-KR') + '억원';
  const eps = (value, currency) => missing(value) ? '-' : currency === 'KRW' ? Math.round(value).toLocaleString('ko-KR') + '원' : (value < 0 ? '-' : '') + (currency && currency !== 'USD' ? currency + ' ' : '$') + Math.abs(value).toFixed(2);
  function growth(value) {
    if (missing(value)) return null;
    const rounded = Number((value * 100).toFixed(1));
    return { text: '전년 대비 ' + (rounded > 0 ? '+' : '') + (rounded === 0 ? 0 : rounded).toFixed(1) + '%', sign: rounded > 0 ? 'up' : rounded < 0 ? 'down' : '' };
  }
  const domesticDescription = (count, hasDart) => {
    const source = hasDart ? 'DART 공시를 우선 사용하고 빠진 값은 네이버 증권 자료로 보완했습니다.' : '네이버 증권 자료를 사용했습니다.';
    return `최근 실적 ${count}개 분기를 표시합니다. ${source} “(예상)” 열은 네이버 증권의 전망치이며 확정 실적이 아닙니다. 전년 대비는 비교 가능한 같은 분기가 있을 때만 표시합니다.`;
  };
  return { missing, label, amount, won, eps, growth, domesticDescription };
})();

if (typeof window !== 'undefined') window.showQuarters = data => {
  const { label, amount, won, eps, growth } = quarterView;
  const section = document.getElementById('quarters-section'), quarters = data.quarters || [];
  const element = (tag, className, content) => { const node = document.createElement(tag); if (className) node.className = className; if (content !== undefined) node.textContent = content; return node; };
  if (!quarters.length) { section.hidden = true; return; }
  window.setFilingData?.(data);
  function bindFiling(row, quarter) {
    if (!quarter.filed) return;
    row.id = 'quarter-' + quarter.end;
    row.tabIndex = 0;
    row.onmouseenter = row.onfocus = () => window.highlightFiling(quarter.end);
    row.onmouseleave = row.onblur = () => window.highlightFiling(null);
  }
  const foreign = data.currency && data.currency !== 'USD';
  const korean = data.currency === 'KRW';
  document.getElementById('quarters-unit').textContent = korean ? '조원 또는 억원' : '10억 ' + (foreign ? data.currency : '달러');
  const formatAmount = korean ? won : amount;
  if (korean) {
    document.getElementById('quarters-description').textContent =
      quarterView.domesticDescription(quarters.length, quarters.some(period => period.source === 'DART'));
    const periods = [...quarters, ...(data.consensus?.quarters || [])];
    const table = document.getElementById('quarters-body').closest('table');
    const header = element('tr');
    header.append(element('th', '', '항목'));
    periods.forEach(period => header.append(element('th', period.estimated ? 'number estimated' : 'number',
      label(period.end) + (period.estimated ? ' (예상)' : ''))));
    Array.from(header.children).forEach(cell => cell.scope = 'col');
    periods.forEach((q, index) => bindFiling(header.children[index + 1], q));
    table.tHead.replaceChildren(header);
    document.getElementById('quarters-body').replaceChildren(...[
      ['revenue', '매출', won], ['operating_income', '영업이익', won], ['net_income', '순이익', won],
      ['eps', 'EPS', value => eps(value, 'KRW')],
    ].map(([key, title, format]) => {
      const row = element('tr'), head = element('th', 'plain', title);
      head.scope = 'row'; row.append(head);
      periods.forEach(period => {
        const cell = element('td', period.estimated ? 'number estimated' : 'number', format(period[key]));
        const change = !period.estimated && growth(period[key + '_growth']);
        if (change) cell.append(element('small', 'quarter-growth ' + change.sign, change.text));
        row.append(cell);
      });
      return row;
    }));
    section.hidden = false;
    return;
  }
  document.getElementById('quarters-body').replaceChildren(...[...quarters].reverse().map(quarter => {
    const row = element('tr'), head = element('th', 'plain', label(quarter.end)); head.scope = 'row';
    bindFiling(row, quarter);
    if (quarter.derived) head.append(element('small', 'quarter-derived', '연간에서 계산'));
    row.append(head);
    for (const [name, format] of [['revenue', formatAmount], ['operating_income', formatAmount], ['net_income', formatAmount], ['eps', value => eps(value, data.currency)]]) {
      const cell = element('td', 'number', format(quarter[name])), change = growth(quarter[name + '_growth']);
      if (change) cell.append(element('small', 'quarter-growth ' + change.sign, change.text));
      row.append(cell);
    }
    return row;
  }));
  section.hidden = false;
};

if (typeof module !== 'undefined') module.exports = quarterView;
