window.stockRelations = {
  labels: {customer: '고객사', supplier: '공급사', competitor: '경쟁사', partner: '협력사', target: '인수 대상', acquirer: '인수자'},
  name(parent, symbol, text) {
    const valid = /^[A-Z0-9.-]{1,30}$/.test(symbol);
    const el = document.createElement(valid ? 'a' : 'span');
    if (valid) el.href = '/stocks/' + encodeURIComponent(symbol);
    el.textContent = text;
    parent.append(el);
    return el;
  }
};
