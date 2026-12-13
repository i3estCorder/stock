const fairValue = (() => {
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const money = (value, currency) => !finite(value) ? '-' : currency === 'KRW' ?
    Math.round(value).toLocaleString('ko-KR') + '원' :
    '$' + value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const gap = (target, price) => {
    if (!finite(target) || !finite(price) || price <= 0) return '';
    const rounded = Number(((target / price - 1) * 100).toFixed(1));
    return `현재가 대비 ${rounded > 0 ? '+' : ''}${(rounded === 0 ? 0 : rounded).toFixed(1)}%`;
  };
  const percent = value => finite(value) ? (value * 100).toFixed(1) + '%' : '-';
  const multiple = (key, value) => !finite(value) ? '-' : key === 'fcf_yield' ? percent(value) : value.toFixed(2) + '배';
  function dcfText(dcf) {
    if (!dcf) return '';
    const rule = `할인율 ${percent(dcf.discount)}, ${dcf.years}년 뒤 영구 성장률 ${percent(dcf.terminal)}, 최근 회계연도 잉여현금흐름 기준, 순부채를 반영하지 않아 부채가 많은 회사는 필요 성장률이 낮게 나올 수 있음`;
    if (!finite(dcf.growth)) return `역DCF: ${dcf.note} (${rule})`;
    return `역DCF: 지금 주가가 정당하려면 앞으로 ${dcf.years}년간 잉여현금흐름이 연 ${percent(dcf.growth)}씩 늘어야 합니다. (${rule})`;
  }
  return { money, gap, percent, multiple, dcfText };
})();

if (typeof document !== 'undefined' && document.getElementById('value-body')) (() => {
  const { money, gap, multiple, dcfText } = fairValue;
  const $ = id => document.getElementById(id);
  const element = (tag, text, className) => { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; };
  const symbol = $('stock-page').dataset.symbol;
  async function load() {
    try {
      const response = await fetch('/api/stocks/' + encodeURIComponent(symbol) + '/value', { cache: 'no-store' }), data = await response.json();
      if (!response.ok) throw new Error(data.detail || '적정 주가를 계산하지 못했습니다.');
      if (data.pending) setTimeout(load, 5000);
      if (data.message) { $('value-status').textContent = data.message; return; }
      const korean = data.currency === 'KRW';
      const scope = korean ? '업종' : '섹터';
      $('value-status').textContent = `${korean ? '네이버 업종 ' + data.sector : data.sector + ' 섹터'} 기준${data.session ? ', ' + data.session + ' 종가 ' + money(data.price, data.currency) : ''}.`;
      const cards = [[`${scope} 배수 기준 중앙값`, data.middle], ['요약 범위 최저', data.low], ['요약 범위 최고', data.high]];
      $('value-summary').replaceChildren(...cards.map(([label, value]) => {
        const card = element('div', undefined, 'value-card');
        card.append(element('span', label), element('strong', money(value, data.currency)), element('small', gap(value, data.price) || '계산할 수 있는 기준이 없습니다.'));
        return card;
      }));
      $('value-rows').replaceChildren(...data.methods.map(item => {
        const row = element('tr'), head = element('th', item.label, 'plain'); head.scope = 'row';
        const price = element('td', money(item.price, data.currency), 'number');
        const note = korean ? item.note?.replaceAll('섹터', '업종') : item.note;
        price.append(element('small', item.price == null ? note : gap(item.price, data.price)));
        if (item.price != null && note) price.append(element('small', note));
        row.append(head, element('td', multiple(item.key, item.own), 'number'), element('td', multiple(item.key, item.median), 'number'), price);
        return row;
      }));
      $('value-dcf').textContent = dcfText(data.dcf);
      $('value-body').hidden = false;
    } catch (error) { $('value-status').textContent = error.message || '적정 주가를 계산하지 못했습니다.'; }
  }
  load();
})();

if (typeof module !== 'undefined') module.exports = fairValue;
