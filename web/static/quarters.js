const quarterView = (() => {
  const missing = value => value === null || value === undefined || !Number.isFinite(value);
  const label = end => end.slice(0, 7).replace('-', '.');
  // Amounts in billions of the reporting currency, the same unit as the annual table.
  const amount = value => missing(value) ? '-' : (value / 1e9).toLocaleString('ko-KR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const eps = (value, currency) => missing(value) ? '-' : (value < 0 ? '-' : '') + (currency && currency !== 'USD' ? currency + ' ' : '$') + Math.abs(value).toFixed(2);
  function growth(value) {
    if (missing(value)) return null;
    const rounded = Number((value * 100).toFixed(1));
    return { text: '전년 대비 ' + (rounded > 0 ? '+' : '') + (rounded === 0 ? 0 : rounded).toFixed(1) + '%', sign: rounded > 0 ? 'up' : rounded < 0 ? 'down' : '' };
  }
  return { missing, label, amount, eps, growth };
})();

if (typeof window !== 'undefined') window.showQuarters = data => {
  const { label, amount, eps, growth } = quarterView;
  const section = document.getElementById('quarters-section'), quarters = data.quarters || [];
  const element = (tag, className, content) => { const node = document.createElement(tag); if (className) node.className = className; if (content !== undefined) node.textContent = content; return node; };
  if (!quarters.length) { section.hidden = true; return; }
  const foreign = data.currency && data.currency !== 'USD';
  document.getElementById('quarters-unit').textContent = foreign ? data.currency : '달러';
  document.getElementById('quarters-body').replaceChildren(...[...quarters].reverse().map(quarter => {
    const row = element('tr'), head = element('th', 'plain', label(quarter.end)); head.scope = 'row';
    if (quarter.derived) head.append(element('small', 'quarter-derived', '연간에서 계산'));
    row.append(head);
    for (const [name, format] of [['revenue', amount], ['operating_income', amount], ['net_income', amount], ['eps', value => eps(value, data.currency)]]) {
      const cell = element('td', 'number', format(quarter[name])), change = growth(quarter[name + '_growth']);
      if (change) cell.append(element('small', 'quarter-growth ' + change.sign, change.text));
      row.append(cell);
    }
    return row;
  }));
  section.hidden = false;
};

if (typeof module !== 'undefined') module.exports = quarterView;
