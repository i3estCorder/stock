const sectorRank = (() => {
  // Marker position in percent: the best rank sits at the right end, the worst at the left end.
  const position = (rank, total) => total > 1 ? (total - rank) / (total - 1) * 100 : 100;
  // Dividend yields exist only for payers, so that rank is among dividend payers.
  const basis = key => key === 'dividend_yield' ? '배당주 ' : '';
  const rankText = item => item.rank == null ? item.note || '순위 없음' : `${item.rank}위 / ${basis(item.key)}${item.total}개, 상위 ${item.top}%`;
  return { position, rankText, basis };
})();

if (typeof document !== 'undefined' && document.getElementById('peer-groups')) (() => {
  const { position, rankText, basis } = sectorRank;
  const $ = id => document.getElementById(id);
  const element = (tag, text, className) => {
    const node = document.createElement(tag); if (text !== undefined) node.textContent = text;
    if (className) node.className = className; return node;
  };
  const symbol = $('stock-page').dataset.symbol;
  function row(fields, item) {
    const line = element('li', undefined, 'peer-row'), bar = element('span', undefined, 'peer-bar');
    const format = value => stockFields.format(fields, item.key, value);
    if (item.rank != null) {
      const mark = element('span', undefined, 'peer-marker'); mark.style.left = position(item.rank, item.total) + '%';
      bar.append(mark);
    } else bar.className += ' empty';
    bar.setAttribute('aria-hidden', 'true');
    line.append(element('span', fields[item.key].label, 'peer-label'), element('strong', format(item.value), 'peer-value'), bar,
      element('span', rankText(item), 'peer-rank' + (item.rank == null ? ' muted' : '')),
      element('span', item.median == null ? '' : `섹터 ${basis(item.key)}중앙값 ` + format(item.median), 'peer-median muted'));
    return line;
  }
  async function load() {
    try {
      const response = await fetch('/api/stocks/' + encodeURIComponent(symbol) + '/sector', { cache: 'no-store' }), data = await response.json();
      if (!response.ok) throw new Error(data.detail || '섹터 순위를 가져오지 못했습니다.');
      if (data.message) { $('peer-status').textContent = data.message; return; }
      $('peer-status').textContent = `${data.sector} 섹터 ${data.count}개 종목 기준${data.session ? ', ' + data.session + ' 종가' : ''}. 막대는 오른쪽일수록 섹터 안에서 좋은 값입니다.`;
      $('peer-groups').replaceChildren(...data.groups.map(group => {
        const block = element('div', undefined, 'peer-group'), list = element('ul');
        list.replaceChildren(...group.metrics.map(item => row(data.fields, item)));
        block.append(element('h3', group.label), list); return block;
      }));
      const link = $('peer-link'); link.href = '/screener?' + new URLSearchParams({ sector: data.sector }); link.hidden = false;
    } catch (error) { $('peer-status').textContent = error.message || '섹터 순위를 가져오지 못했습니다.'; }
  }
  load();
})();

if (typeof module !== 'undefined') module.exports = sectorRank;
