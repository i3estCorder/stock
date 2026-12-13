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
  function impliedPrice(key, own, target, price) {
    return key === 'fcf_yield' ? price * own / target : price * target / own;
  }
  function presentValue(cash, growth, discount, terminal, years) {
    let total = 0;
    for (let year = 1; year <= years; year++) {
      cash *= 1 + growth;
      total += cash / (1 + discount) ** year;
    }
    return total + cash * (1 + terminal) / (discount - terminal) / (1 + discount) ** years;
  }
  function impliedGrowth(cash, marketCap, discount, terminal, years) {
    const value = growth => presentValue(cash, growth, discount, terminal, years);
    let low = -.5, high = 1;
    if (marketCap < value(low) || marketCap > value(high)) return null;
    for (let i = 0; i < 100; i++) {
      const mid = (low + high) / 2;
      if (value(mid) < marketCap) low = mid;
      else high = mid;
    }
    return (low + high) / 2;
  }
  function scenario(data, factor) {
    if (factor === 1) return data;
    const methods = data.methods.map(item => {
      if (item.price == null) return item;
      const median = item.key === 'fcf_yield' ? item.median / factor : item.median * factor;
      return {...item, median, price:impliedPrice(item.key, item.own, median, data.price)};
    });
    const scaled = value => value == null ? null : value * factor;
    return {...data, methods, low:scaled(data.low), high:scaled(data.high), middle:scaled(data.middle)};
  }
  return { impliedPrice, presentValue, impliedGrowth, scenario, money, gap, percent, multiple, dcfText };
})();

if (typeof document !== 'undefined' && document.getElementById('value-body')) (() => {
  const { money, gap, multiple, dcfText } = fairValue;
  const $ = id => document.getElementById(id);
  const element = (tag, text, className) => { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; };
  const symbol = $('stock-page').dataset.symbol;
  function render(data, scope) {
    const korean = data.currency === 'KRW';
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
  }
  function controls(data, scope) {
    const root = $('value-controls'), dcf = data.dcf;
    const hasDCF = dcf?.cash > 0 && dcf.market_cap > 0 && Number.isFinite(dcf.growth);
    const ruler = element('div', undefined, 'price-ruler');
    const band = element('div', undefined, 'price-band');
    const tick = element('div', undefined, 'price-tick');
    const current = element('span', '현재가 ' + money(data.price, data.currency), 'price-current');
    const estimate = element('span', '', 'price-estimate');
    ruler.append(band, tick, current);
    if (hasDCF) ruler.append(estimate);
    const axis = ['low', 'middle', 'high'].map(key => {
      const label = element('span', '', 'price-axis');
      ruler.append(label);
      return {label, key};
    });
    function layoutAxis() {
      const right = [];
      const width = ruler.clientWidth;
      for (const {label} of axis) {
        if (label.hidden) continue;
        const left = (width - label.offsetWidth) * label.position / 100;
        let lane = right.findIndex(edge => edge + 6 <= left);
        if (lane < 0) lane = right.length;
        right[lane] = left + label.offsetWidth;
        label.style.left = left + 'px';
        label.style.top = 51 + lane * 17 + 'px';
      }
      ruler.style.setProperty('--extra', Math.max(0, right.length - 1) * 17 + 'px');
    }
    const panel = element('details');
    panel.open = true;
    panel.append(element('summary', '가정 바꿔 보기'));
    const inputs = [];
    function slider(name, min, max, step, initial) {
      const input = element('input'), output = element('output'), label = element('label', name);
      input.type = 'range';
      input.id = 'assumption-' + inputs.length;
      label.htmlFor = input.id;
      Object.assign(input, {min, max, step, value:initial});
      const row = element('div', undefined, 'assumption');
      row.append(label, input, output);
      panel.append(row);
      inputs.push({input, output, initial});
      input.oninput = () => { input.changed = true; update(); };
      return () => (input.changed ? Number(input.value) : initial) / 100;
    }
    const factor = slider(scope + ' 배수', 50, 150, 5, 100);
    const growth = hasDCF && slider('성장률', -20, 40, .5, dcf.growth * 100);
    const discount = hasDCF && slider('할인율', 6, 14, .5, 9);
    const terminal = hasDCF && slider('영구성장률', 0, 4, .25, 2.5);
    const reset = element('button', '기본값으로', 'secondary');
    reset.type = 'button';
    const result = element('div');
    result.setAttribute('aria-live', 'polite');
    panel.append(reset, result);
    root.replaceChildren(ruler, panel);
    function update(printing = false) {
      const adjusted = fairValue.scenario(data, printing ? 1 : factor());
      render(adjusted, scope);
      const header = $('value-target');
      header.textContent = scope + (printing || factor() === 1 ? ' 중앙값' : ' 가정값');
      inputs.forEach(({input, output, initial}) => {
        output.textContent = Number((input.changed ? Number(input.value) : initial).toFixed(2)) + '%';
      });
      let value = null;
      if (hasDCF) {
        const rate = discount(), perpetual = Math.min(terminal(), rate - .01);
        value = data.price * fairValue.presentValue(dcf.cash, growth(), rate, perpetual, dcf.years) / dcf.market_cap;
        const implied = fairValue.impliedGrowth(dcf.cash, dcf.market_cap, rate, perpetual, dcf.years);
        estimate.textContent = 'DCF 가정 가치 ' + money(value, data.currency);
        result.replaceChildren(element('p', '이 가정의 주당 가치 ' + money(value, data.currency) + ', ' + gap(value, data.price)),
          element('p', '할인율 ' + fairValue.percent(rate) + ', 영구성장 ' + Number((perpetual * 100).toFixed(2)) +
            '%에서 지금 주가가 필요로 하는 성장률 연 ' + fairValue.percent(implied)));
      }
      const values = [adjusted.low, adjusted.high, data.price, value].filter(Number.isFinite);
      const low = Math.min(...values), span = Math.max(...values) - low;
      const position = price => span ? 5 + 90 * (price - low) / span : 50;
      for (const {label, key} of axis) {
        label.hidden = adjusted[key] == null;
        label.textContent = money(adjusted[key], data.currency);
        label.position = position(adjusted[key]);
      }
      layoutAxis();
      band.hidden = tick.hidden = adjusted.low == null;
      band.style.left = position(adjusted.low) + '%';
      band.style.width = position(adjusted.high) - position(adjusted.low) + '%';
      tick.style.left = position(adjusted.middle) + '%';
      for (const [marker, price] of [[current, data.price], [estimate, value]]) {
        marker.style.left = position(price) + '%';
        marker.style.setProperty('--offset', -position(price) + '%');
      }
    }
    reset.onclick = () => {
      inputs.forEach(({input, initial}) => { input.changed = false; input.value = initial; });
      update();
    };
    update();
    if (typeof ResizeObserver !== 'undefined') new ResizeObserver(layoutAxis).observe(ruler);
    window.addEventListener('beforeprint', () => update(true));
    window.addEventListener('afterprint', () => update());
  }
  async function load() {
    try {
      const response = await fetch('/api/stocks/' + encodeURIComponent(symbol) + '/value', { cache: 'no-store' }), data = await response.json();
      if (!response.ok) throw new Error(data.detail || '적정 주가를 계산하지 못했습니다.');
      if (data.pending) setTimeout(load, 5000);
      if (data.message) { $('value-status').textContent = data.message; return; }
      const korean = data.currency === 'KRW';
      const scope = korean ? '업종' : '섹터';
      $('value-status').textContent = `${korean ? '네이버 업종 ' + data.sector : data.sector + ' 섹터'} 기준${data.session ? ', ' + data.session + ' 종가 ' + money(data.price, data.currency) : ''}.`;
      controls(data, scope);
      $('value-dcf').textContent = dcfText(data.dcf);
      $('value-body').hidden = false;
    } catch (error) { $('value-status').textContent = error.message || '적정 주가를 계산하지 못했습니다.'; }
  }
  load();
})();

if (typeof module !== 'undefined') module.exports = fairValue;
