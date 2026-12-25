// One panel at a time under the price chart. Printing shows every panel (style.css).
(() => {
  const tabs = [...document.querySelectorAll('#price-tabs [role=tab]')];
  const panel = tab => document.getElementById(tab.getAttribute('aria-controls'));
  function select(tab, focus) {
    for (const item of tabs) {
      const on = item === tab;
      item.setAttribute('aria-selected', String(on));
      item.tabIndex = on ? 0 : -1;
      panel(item).classList.toggle('panel-off', !on);
    }
    if (focus) tab.focus();
  }
  tabs.forEach((tab, index) => {
    tab.onclick = () => select(tab);
    tab.onkeydown = event => {
      const next = {ArrowRight:index+1, ArrowLeft:index-1, Home:0, End:tabs.length-1}[event.key];
      if (next === undefined) return;
      event.preventDefault();
      select(tabs[(next+tabs.length) % tabs.length], true);
    };
  });
  // The chart's buttons lead to rows that may be in a closed panel.
  window.openPanelOf = node => {
    const tab = tabs.find(item => panel(item).contains(node));
    if (tab) select(tab);
  };
})();
