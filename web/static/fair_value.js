const fairValue = (() => {
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const money = (value, currency) => !finite(value) ? '-' : currency === 'KRW' ?
    Math.round(value).toLocaleString('ko-KR') + '원' :
    (value < 0 ? '-' : '') + '$' + Math.abs(value).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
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
  function residualValue({equity, roe, cost, years, payout}) {
    let book = equity, value = equity;
    for (let t = 1; t <= years; t++) {
      const rate = roe + (cost - roe) * t / years;
      value += (rate - cost) * book / (1 + cost) ** t;
      book *= 1 + rate * (1 - payout);
    }
    return value;
  }
  function residualIncome(model) {
    return residualValue(model) / model.shares;
  }
  function impliedCost(model) {
    const cap = model.market_cap;
    if (!(cap > 0)) return null;
    const error = cost => residualValue({...model, cost}) - cap;
    let low = .01, high = .4, mid;
    const left = error(low), right = error(high);
    if (left === 0 || right === 0) return left === 0 ? low : high;
    if ((left > 0) === (right > 0)) return null;
    for (let i = 0; i < 100; i++) {
      mid = (low + high) / 2;
      const delta = error(mid);
      if (Math.abs(delta) <= cap * 1e-10) break;
      if ((delta > 0) === (left > 0)) low = mid;
      else high = mid;
    }
    return mid;
  }
  function costText(model) {
    if (!finite(model.implied_cost)) return model.implied_note || '1%에서 40% 사이에 지금 주가를 맞추는 자본비용이 없습니다.';
    return `지금 주가는 자본비용 ${percent(model.implied_cost)}를 뜻합니다. 가정한 자본비용 ${percent(model.cost)}보다 높으면 잔여이익 기준으로 주가가 싸다는 뜻입니다.`;
  }
  function regressionText(model, industry) {
    if (!model?.predicted) return '';
    const scope = industry ? '네이버 업종 ' + industry : 'S&P 500과 나스닥 100 중';
    const warning = model.h_ii > 3 * (model.variables.length + 1) / model.n ?
      ' 표본에서 회계 수치가 특이한 종목이라 회귀 값이 불안정합니다.' : '';
    const fields = '자본, 순이익, 적자 여부, 부채비율' + (industry ? '' : ', 섹터');
    return `${scope} ${model.n}개 종목에서 이 종목을 제외하고 로그 시가총액을 ${fields}에 회귀한 예측값입니다. 제외 예측 설명력 R² ${model.r2.toFixed(2)}(로그 기준). 이 종목은 표본에서 괴리율 상위 ${percent(model.top)}입니다.${warning}`;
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
  function rangeScale(prices, current) {
    const sorted = [...prices].sort((a,b) => a-b), i = Math.floor(sorted.length/2);
    const median = sorted.length % 2 ? sorted[i] : (sorted[i-1]+sorted[i])/2;
    const clamp = price => median > 0 ? Math.min(3*median, Math.max(median/3, price)) : price;
    const points = [current, ...prices.map(clamp)];
    const low = Math.min(...points), high = Math.max(...points);
    const position = value => low === high ? 50 : 2 + 96*(value-low)/(high-low);
    return {current:position(current), at:price => price < clamp(price) ? 2 : price > clamp(price) ? 98 : position(price)};
  }
  return { rangeScale, residualIncome, impliedCost, costText, regressionText, impliedPrice, presentValue, impliedGrowth, scenario, money, gap, percent, multiple, dcfText };
})();

if (typeof document !== 'undefined' && document.getElementById('value-body')) (() => {
  const { money, gap, multiple, dcfText } = fairValue;
  const $ = id => document.getElementById(id);
  const element = (tag, text, className) => { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; };
  const symbol = $('stock-page').dataset.symbol;
  const changed = new Map();   // 자료를 다시 받아도 사용자가 바꾼 가정을 유지한다
  let refresh = () => {}, shown = false;
  const currentPrice = data => Number($('stock-price').dataset.price) || data.price;
  function render(data, scope) {
    const korean = data.currency === 'KRW';
    const cards = [[`${scope} 배수 기준 중앙값`, data.middle], ['요약 범위 최저', data.low], ['요약 범위 최고', data.high]];
    $('value-summary').replaceChildren(...cards.map(([label, value]) => {
      const card = element('div', undefined, 'value-card');
      card.append(element('span', label), element('strong', money(value, data.currency)), element('small', gap(value, currentPrice(data)) || '계산할 수 있는 기준이 없습니다.'));
      return card;
    }));
    const methods = [...data.methods];
    const r = data.residual, g = data.regression;
    const cap = v => !Number.isFinite(v) ? '-' : korean ? quarterView.won(v) :
      '$' + (v / 1e9).toLocaleString('en-US', {minimumFractionDigits:1, maximumFractionDigits:1}) + 'B';
    if (r) methods.push({...r, label:'잔여이익', cells:['ROE ' + fairValue.percent(r.roe), '자본비용 ' + fairValue.percent(r.cost)]});
    if (g) methods.push({...g, label:'회계 회귀', cells:[cap(g.market_cap), cap(g.predicted)]});
    $('value-rows').replaceChildren(...methods.map(item => {
      const row = element('tr'), head = element('th', item.label, 'plain'); head.scope = 'row';
      const price = element('td', money(item.price, data.currency), 'number');
      const note = korean ? item.note?.replaceAll('섹터', '업종') : item.note;
      price.append(element('small', item.price == null ? note : gap(item.price, currentPrice(data))));
      if (item.price != null && note) price.append(element('small', note));
      const cells = item.cells || [multiple(item.key, item.own), multiple(item.key, item.median)];
      row.append(head, ...cells.map(text => element('td', text, 'number')), price);
      return row;
    }));
  }
  function controls(data, scope) {
    const root = $('value-controls'), dcf = data.dcf;
    const hasDCF = dcf?.cash > 0 && dcf.market_cap > 0 && Number.isFinite(dcf.growth);
    const residual = data.residual, regression = data.regression;
    const hasResidual = Number.isFinite(residual?.price);
    const lines = new Map();
    function plot(adjusted, value, rate, impliedGrowth) {
      const r = adjusted.residual;
      const items = adjusted.methods.map(item => ({...item, label:scope + ' ' + item.label}));
      items.push({key:'dcf', label:'DCF', price:value, note:dcf?.note || '성장률 자료 없음'},
        {key:'residual', label:'잔여이익', ...r}, {key:'regression', label:'회계 회귀', ...regression});
      const rows = items.filter(item => Number.isFinite(item.price)).sort((a,b) => a.price-b.price);
      const current = currentPrice(data);
      const scale = fairValue.rangeScale(rows.map(item => item.price), current);
      const list = $('range-rows');
      list.style.setProperty('--current', scale.current + '%');
      const cash = v => money(v, data.currency);
      $('range-current').textContent = '현재가 ' + cash(current) + ' 기준선';
      const reason = note => note.replaceAll('섹터', scope)
        .replace(/금융사는 .*계산하지 않습니다[.]/, '금융사 제외')
        .replace(/(업종|섹터)에 비교할 값이 5개보다 적어 계산하지 않습니다[.]/, '$1 비교값 부족')
        .replace('금융 종목은 회계 회귀를 계산하지 않습니다.', '금융사 제외')
        .replace('다음 수집 뒤에 계산합니다.', '다음 수집 뒤 계산');
      $('range-missing').textContent = items.filter(item => item.price == null && item.note)
        .map(item => item.label + '(' + reason(item.note) + ')').join(', ');
      if ($('range-missing').textContent) $('range-missing').textContent = '계산하지 않은 방법: ' + $('range-missing').textContent;
      const nodes = rows.map(item => {
        if (!lines.has(item.key)) {
          const row = element('div', '', 'range-row');
          const label = element('span'), track = element('div', '', 'range-track');
          const dot = element('i'), amount = element('strong'), change = element('span'), detail = element('small');
          const band = element('span', '', 'range-band');
          track.append(band, dot);
          const number = element('div', '', 'range-number');
          number.append(amount, change, detail);
          row.append(label, track, number);
          lines.set(item.key, {row, label, dot, amount, change, detail, band});
        }
        const {row, label, dot, amount, change, detail, band} = lines.get(item.key);
        label.textContent = item.key === 'dcf' ? 'DCF (성장 ' + fairValue.percent(rate) + ')' : item.label;
        amount.textContent = cash(item.price);
        change.textContent = gap(item.price, current).replace('현재가 대비 ', '');
        const implied = item.key === 'dcf' ? impliedGrowth : item.key === 'residual' ? r.implied_cost : null;
        detail.hidden = !Number.isFinite(implied);
        if (!detail.hidden) {
          const label = item.key === 'dcf' ? '성장률' : '자본비용';
          detail.textContent = '주가가 뜻하는 ' + label + ' ' + fairValue.percent(implied);
        }
        dot.style.left = scale.at(item.price) + '%';
        band.hidden = adjusted.low == null || !data.methods.some(m => m.key === item.key);
        if (!band.hidden) {
          band.style.left = scale.at(adjusted.low) + '%';
          band.style.width = scale.at(adjusted.high)-scale.at(adjusted.low) + '%';
        }
        return row;
      });
      if (nodes.some((el,i) => list.children[i] !== el) || nodes.length !== list.children.length) list.replaceChildren(...nodes);
      $('value-range').hidden = false;
    }
    const panel = element('details');
    panel.open = true;
    panel.append(element('summary', '가정 바꿔 보기'));
    const inputs = [];
    function slider(name, min, max, step, initial, unit = '%') {
      const input = element('input'), output = element('output'), label = element('label', name);
      input.type = 'range';
      input.id = 'assumption-' + inputs.length;
      label.htmlFor = input.id;
      input.changed = changed.has(name);
      Object.assign(input, {min, max, step, value:input.changed ? changed.get(name) : initial});
      const row = element('div', undefined, 'assumption');
      row.append(label, input, output);
      panel.append(row);
      inputs.push({input, output, initial, unit});
      input.oninput = () => { input.changed = true; changed.set(name, input.value); update(); };
      return () => (input.changed ? Number(input.value) : initial) / (unit === '%' ? 100 : 1);
    }
    const factor = slider(scope + ' 배수', 50, 150, 5, 100);
    const growth = hasDCF && slider('성장률', -20, 40, .5, dcf.growth * 100);
    const discount = hasDCF && slider('할인율', 6, 14, .5, 9);
    const terminal = hasDCF && slider('영구성장률', 0, 4, .25, 2.5);
    const start = residual?.roe * 100;
    const roe = hasResidual && slider('시작 ROE', Math.min(-20, Math.floor(start)), Math.max(60, Math.ceil(start)), .5, start);
    const cost = hasResidual && slider('자본비용', 6, 14, .5, residual.cost * 100);
    const years = hasResidual && slider('초과이익 기간', 3, 20, 1, residual.years, '년');
    const reset = element('button', '기본값으로', 'secondary');
    reset.type = 'button';
    const result = $('value-results');
    result.setAttribute('aria-live', 'polite');
    panel.append(reset);
    root.replaceChildren(panel);
    function update(printing = false) {
      let adjusted = fairValue.scenario(data, printing ? 1 : factor());
      if (hasResidual && !printing) {
        const model = {...residual, roe:roe(), cost:cost(), years:years()};
        adjusted = {...adjusted, residual:{...model, price:fairValue.residualIncome(model), implied_cost:fairValue.impliedCost(model)}};
      }
      render(adjusted, scope);
      result.replaceChildren();
      const header = $('value-target');
      header.textContent = printing || factor() === 1 ? '비교 기준' : '가정값 / 기준';
      inputs.forEach(({input, output, initial, unit}) => {
        output.textContent = Number((input.changed ? Number(input.value) : initial).toFixed(2)) + unit;
      });
      const startGrowth = hasDCF && (printing ? dcf.growth : growth());
      let value = null, implied = null;
      if (hasDCF) {
        const rate = printing ? dcf.discount : discount();
        const perpetual = printing ? dcf.terminal : Math.min(terminal(), rate - .01);
        value = data.price * fairValue.presentValue(dcf.cash, startGrowth, rate, perpetual, dcf.years) / dcf.market_cap;
        implied = fairValue.impliedGrowth(dcf.cash, dcf.market_cap, rate, perpetual, dcf.years);
        result.append(element('p', 'DCF ' + money(value, data.currency) + ', ' + gap(value, currentPrice(data)) +
          ', 할인율 ' + fairValue.percent(rate) + ', 영구성장 ' + fairValue.percent(perpetual) +
          '에서 필요한 성장률 연 ' + fairValue.percent(implied)));
      } else if (dcf?.note) result.append(element('p', '역DCF: ' + dcf.note));
      if (hasResidual) {
        const model = adjusted.residual;
        result.append(element('p', '잔여이익 가정의 주당 가치 ' + money(model.price, data.currency) + ', ' + gap(model.price, currentPrice(data))),
          element('p', fairValue.costText(model)));
      }
      plot(adjusted, value, startGrowth, implied);
    }
    reset.onclick = () => {
      changed.clear();
      inputs.forEach(({input, initial}) => { input.changed = false; input.value = initial; });
      update();
    };
    refresh = update;
    update();
  }
  async function load() {
    try {
      const response = await fetch('/api/stocks/' + encodeURIComponent(symbol) + '/value', { cache: 'no-store' }), data = await response.json();
      if (!response.ok) throw new Error(data.detail || '적정 주가를 계산하지 못했습니다.');
      if (data.pending) {
        setTimeout(load, 5000);
        if (shown) return;
      }
      if (data.message) { $('value-status').textContent = [data.message, data.residual?.note].filter((s,i) => s && (!i || s !== data.message)).join(' '); return; }
      const korean = data.currency === 'KRW';
      const scope = korean ? '업종' : '섹터';
      $('value-status').textContent = `${korean ? '네이버 업종 ' + data.sector : data.sector + ' 섹터'} 기준${data.session ? ', ' + data.session + ' 종가 ' + money(data.price, data.currency) : ''}.`;
      controls(data, scope);
      $('value-regression').textContent = fairValue.regressionText(data.regression, korean && data.sector);
      $('value-dcf').textContent = dcfText(data.dcf);
      $('value-body').hidden = false;
      shown = true;
    } catch (error) { $('value-status').textContent = error.message || '적정 주가를 계산하지 못했습니다.'; }
  }
  if (window.MutationObserver) new MutationObserver(() => refresh()).observe($('stock-price'), {attributes:true, attributeFilter:['data-price']});
  window.addEventListener('beforeprint', () => refresh(true));
  window.addEventListener('afterprint', () => refresh());
  load();
})();

if (typeof module !== 'undefined') module.exports = fairValue;
