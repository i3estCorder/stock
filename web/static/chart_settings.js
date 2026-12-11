// The settings panel, built from the registry. The chart owns the values and redraws on change.
(() => {
  window.mountChartSettings = ({prefs, change, reset, pickAnchor}) => {
    const {INDICATORS, OPTIONS} = window.ChartRegistry;
    const $ = id => document.getElementById(id);
    const node = (tag, attributes = {}, ...children) => {
      const element = document.createElement(tag);
      for (const [name, value] of Object.entries(attributes)) element[name] = value;
      element.append(...children);
      return element;
    };
    const inputs = [];
    // Registers a control so that sync() can show the stored value again.
    const bind = (input, read, write) => {
      inputs.push(() => { if (input.type === 'checkbox') input.checked = read(); else input.value = read(); });
      input.onchange = () => write(input);
      return input;
    };
    const toggle = (key, label, hint) => {
      const input = bind(node('input', {type:'checkbox'}), () => prefs[key], el => { prefs[key] = el.checked; change(key); });
      input.setAttribute('role', 'switch'); input.dataset.indicator = key;
      return node('label', {className:'setting'}, node('span', {}, node('strong', {textContent:label}), node('small', {textContent:hint})), input);
    };
    const error = node('p', {className:'setting-error'}); error.setAttribute('role', 'alert');
    function number(label, key, read, write, min, max, step) {
      const input = node('input', {type:'number', min, max, step, inputMode:'decimal'});
      input.dataset.param = key;
      bind(input, read, el => {
        const value = Number(el.value);
        if (el.value === '' || !Number.isFinite(value) || value < min || value > max || (step === 1 && !Number.isInteger(value))) {
          error.textContent = `${label}: ${min}부터 ${max}까지${step === 1 ? ' 정수로' : ''} 입력해 주세요.`; el.after(error); el.value = read(); return;
        }
        error.textContent = ''; write(value); change(key);
      });
      return node('label', {}, label+' ', input);
    }
    function details(item) {
      const body = node('details', {className:'indicator-detail'}, node('summary', {textContent:'상세 설정하기'}));
      if (item.lines) prefs[item.lines].forEach((_, i) => {
        const line = () => prefs[item.lines][i];
        const on = bind(node('input', {type:'checkbox'}), () => line().on, el => { line().on = el.checked; change(item.lines); });
        const color = bind(node('input', {type:'color'}), () => line().color, el => { line().color = el.value; change(item.lines); });
        const period = number('기간', 'period', () => line().period, value => { line().period = value; }, 1, 500, 1);
        const row = node('div', {className:'average-line'}, node('label', {}, on, ' 선 '+(i+1)), period, node('label', {}, '색 ', color));
        row.dataset.average = item.key+i; body.append(row);
      });
      if (item.params?.length) body.append(node('div', {className:'indicator-params'}, ...item.params.map(([key, label, , min, max, step]) =>
        number(label, key, () => prefs.params[item.key][key], value => { prefs.params[item.key][key] = value; }, min, max, step))));
      if (item.anchor) {
        const button = node('button', {type:'button', textContent:'차트에서 시작 지점 고르기'});
        button.onclick = pickAnchor; body.append(button);
      }
      return body;
    }
    for (const place of ['top','bottom']) $('settings-'+place).replaceChildren(...INDICATORS.filter(item => item.place === place).map(item => {
      const block = node('div', {className:'indicator'}, toggle(item.key, item.label, item.hint));
      if (item.lines || item.params?.length || item.anchor) block.append(details(item));
      return block;
    }));
    $('settings-options').replaceChildren(...OPTIONS.map(([key, label, hint]) => toggle(key, label, hint)));

    const dialog = $('chart-settings'), tabs = [...document.querySelectorAll('[data-settings-tab]')];
    function tab(name) {
      tabs.forEach(button => {
        const on = button.dataset.settingsTab === name;
        button.setAttribute('aria-selected', String(on)); button.tabIndex = on ? 0 : -1;
        $('settings-'+button.dataset.settingsTab).hidden = !on;
      });
    }
    tabs.forEach((button, i) => {
      button.onclick = () => tab(button.dataset.settingsTab);
      button.onkeydown = event => {
        if (!['ArrowLeft','ArrowRight'].includes(event.key)) return;
        const next = tabs[(i+(event.key === 'ArrowRight' ? 1 : tabs.length-1))%tabs.length];
        tab(next.dataset.settingsTab); next.focus();
      };
    });
    const sync = () => {
      for (const show of inputs) show();
      // Detail settings are offered for indicators that are switched on.
      for (const input of dialog.querySelectorAll('[data-indicator]')) {
        const detail = input.closest('.indicator')?.querySelector('.indicator-detail');
        if (detail) detail.hidden = !input.checked;
      }
    };
    $('open-settings').onclick = () => { sync(); dialog.showModal(); };
    $('close-settings').onclick = () => dialog.close();
    dialog.onclick = event => { if (event.target === dialog) dialog.close(); };
    $('reset-settings').onclick = () => { error.textContent = ''; reset(); };
    sync();
    return {sync, close:() => dialog.close()};
  };
})();
