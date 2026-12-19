/* ==========================================================
   Battery Alert - frontend
   Backend is main.py, reached through pywebview's js_api.
   All user-visible text comes from STRINGS in main.py.
   ========================================================== */

const $ = (id) => document.getElementById(id);

const state = {
  strings: {},      // active language pack, pushed from Python
  lang: 'en',
  theme: 'dark',
  low: 20,
  high: 80,
  percent: null,
  history: [],
  inView: 'main',
};

/* ---------------- i18n ---------------- */

function t(key, vars) {
  let s = state.strings[key];
  if (s === undefined) return key;
  if (vars) {
    for (const k in vars) s = s.split('{' + k + '}').join(vars[k]);
  }
  return s;
}

function applyStrings() {
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  document.title = t('title');
  $('langBtn').textContent = t('lang_btn');
  applyThemeLabel();
  fillIntervals();
  if (state.inView === 'history') renderChart();
}

function applyDirection() {
  const rtl = state.lang === 'ar';
  document.documentElement.dir = rtl ? 'rtl' : 'ltr';
  document.documentElement.lang = state.lang;
  document.body.dir = rtl ? 'rtl' : 'ltr';
}

/* ---------------- theme ---------------- */

function applyTheme() {
  document.documentElement.setAttribute('data-theme', state.theme);
  applyThemeLabel();
  if (state.inView === 'history') renderChart();
}

function applyThemeLabel() {
  const dark = state.theme === 'dark';
  // button offers the OTHER theme, same as the old CustomTkinter behaviour
  $('themeText').textContent = t(dark ? 'theme_to_light' : 'theme_to_dark');
  $('themeIcon').firstElementChild.setAttribute(
    'href', dark ? 'icons.svg#i-sun' : 'icons.svg#i-moon'
  );
}

/* ---------------- interval select ---------------- */

let intervalValues = [];

function fillIntervals() {
  const sel = $('checkInterval');
  const current = sel.value || String(state.interval || 60);
  sel.innerHTML = '';
  intervalValues.forEach((secs) => {
    const o = document.createElement('option');
    o.value = String(secs);
    o.textContent = secs >= 60 && secs % 60 === 0
      ? (secs / 60) + (state.lang === 'ar' ? ' د' : ' min')
      : secs + (state.lang === 'ar' ? ' ث' : 's');
    sel.appendChild(o);
  });
  sel.value = current;
}

/* ---------------- battery display ---------------- */

function batteryIconId(pct, plugged) {
  if (plugged) return 'i-bolt';
  if (pct >= 88) return 'i-battery-full';
  if (pct >= 63) return 'i-battery-three-quarters';
  if (pct >= 38) return 'i-battery-half';
  if (pct >= 13) return 'i-battery-quarter';
  return 'i-battery-empty';
}

// called from Python: window.appBridge.updateBattery(...)
function updateBattery(percent, plugged, timeText) {
  state.percent = percent;

  $('batteryLevel').textContent = percent + '%';
  $('batteryIcon').firstElementChild.setAttribute(
    'href', 'icons.svg#' + batteryIconId(percent, plugged)
  );

  const isLow  = percent <= state.low;
  const isHigh = percent >= state.high;

  const lvl = $('batteryLevel').parentElement;
  lvl.classList.toggle('is-low',  isLow && !plugged);
  lvl.classList.toggle('is-high', isHigh);

  const fill = $('gaugeFill');
  fill.style.width = Math.max(0, Math.min(100, percent)) + '%';
  fill.classList.toggle('is-low',  isLow && !plugged);
  fill.classList.toggle('is-high', isHigh);

  $('plugText').textContent = plugged ? t('plugged') : t('unplugged');
  $('plugIcon').setAttribute('href', plugged ? 'icons.svg#i-plug' : 'icons.svg#i-plug-circle-xmark');
  $('plugStatus').classList.toggle('is-charging', !!plugged);
  $('timeLeft').textContent = timeText;
}

function updateMarks() {
  $('markLow').style.insetInlineStart  = state.low + '%';
  $('markHigh').style.insetInlineStart = state.high + '%';
}

/* ---------------- inline message ---------------- */

let msgTimer = null;

function showMsg(text, isError) {
  const el = $('inlineMsg');
  el.textContent = text;
  el.classList.toggle('error', !!isError);
  el.classList.add('show');
  clearTimeout(msgTimer);
  msgTimer = setTimeout(() => el.classList.remove('show'), 2600);
}

/* ---------------- history chart (hand-drawn SVG) ---------------- */

const SVG_NS = 'http://www.w3.org/2000/svg';

function svgEl(tag, attrs) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const k in attrs) el.setAttribute(k, attrs[k]);
  return el;
}

function renderChart() {
  const wrap = $('chartWrap');
  const legend = $('chartLegend');
  wrap.innerHTML = '';
  legend.innerHTML = '';

  const hist = state.history;
  if (!hist || hist.length === 0) {
    const d = document.createElement('div');
    d.className = 'chart-empty';
    d.textContent = t('no_history');
    wrap.appendChild(d);
    return;
  }

  const W = wrap.clientWidth  || 600;
  const H = wrap.clientHeight || 300;
  const padL = 34, padR = 10, padT = 10, padB = 34;
  const plotW = Math.max(10, W - padL - padR);
  const plotH = Math.max(10, H - padT - padB);

  const svg = svgEl('svg', { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'none' });

  const n = hist.length;
  const x = (i) => padL + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);
  const y = (p) => padT + (1 - Math.max(0, Math.min(100, p)) / 100) * plotH;

  // horizontal grid + Y labels, 0..100 every 25
  for (let v = 0; v <= 100; v += 25) {
    svg.appendChild(svgEl('line', {
      x1: padL, y1: y(v), x2: W - padR, y2: y(v), class: 'chart-grid',
    }));
    const lbl = svgEl('text', {
      x: padL - 6, y: y(v) + 3, class: 'chart-axis', 'text-anchor': 'end',
    });
    lbl.textContent = v;
    svg.appendChild(lbl);
  }

  // threshold lines - same colours as the old matplotlib chart
  svg.appendChild(svgEl('line', {
    x1: padL, y1: y(state.low), x2: W - padR, y2: y(state.low),
    class: 'chart-thresh', stroke: '#e74c3c',
  }));
  svg.appendChild(svgEl('line', {
    x1: padL, y1: y(state.high), x2: W - padR, y2: y(state.high),
    class: 'chart-thresh', stroke: '#2ecc71',
  }));

  const colorFor = (p) =>
    p < state.low ? '#e74c3c' : (p > state.high ? '#2ecc71' : '#3498db');

  if (n === 1) {
    svg.appendChild(svgEl('circle', {
      cx: x(0), cy: y(hist[0].p), r: 4, fill: colorFor(hist[0].p),
    }));
  } else {
    // one segment per pair, coloured by the left point (matches old behaviour)
    for (let i = 0; i < n - 1; i++) {
      svg.appendChild(svgEl('line', {
        x1: x(i), y1: y(hist[i].p), x2: x(i + 1), y2: y(hist[i + 1].p),
        class: 'chart-line', stroke: colorFor(hist[i].p),
      }));
    }
  }

  // X labels, ~8 ticks
  const step = Math.max(1, Math.floor(n / 8));
  for (let i = 0; i < n; i += step) {
    const lbl = svgEl('text', {
      x: x(i), y: H - padB + 14, class: 'chart-axis', 'text-anchor': 'middle',
    });
    lbl.textContent = hist[i].t;
    svg.appendChild(lbl);
  }

  wrap.appendChild(svg);

  const item = (color, text) => {
    const s = document.createElement('span');
    s.style.color = color;
    const dash = document.createElement('span');
    dash.className = 'legend-dash';
    const txt = document.createElement('span');
    txt.textContent = text;
    s.appendChild(dash);
    s.appendChild(txt);
    legend.appendChild(s);
  };
  item('#e74c3c', t('low_line')  + ' (' + state.low  + '%)');
  item('#2ecc71', t('high_line') + ' (' + state.high + '%)');
}

/* ---------------- views ---------------- */

async function openHistory() {
  state.history = await window.pywebview.api.get_history();
  state.inView = 'history';
  $('mainView').hidden = true;
  $('historyView').hidden = false;
  await window.pywebview.api.resize_for_history(true);
  // wait for the window resize to land before measuring the chart box
  setTimeout(renderChart, 120);
}

async function closeHistory() {
  state.inView = 'main';
  $('historyView').hidden = true;
  $('mainView').hidden = false;
  await window.pywebview.api.resize_for_history(false);
}

/* ---------------- actions ---------------- */

async function saveSettings() {
  const low  = $('lowBattery').value;
  const high = $('highBattery').value;
  const res = await window.pywebview.api.save_settings(
    low, high, $('checkInterval').value
  );
  $('lowBattery').classList.toggle('invalid', !res.ok);
  $('highBattery').classList.toggle('invalid', !res.ok);
  if (res.ok) {
    state.low  = res.low;
    state.high = res.high;
    updateMarks();
    if (state.percent !== null) {
      // re-colour against the new thresholds right away
      updateBattery(state.percent, $('plugStatus').classList.contains('is-charging'), $('timeLeft').textContent);
    }
  }
  showMsg(res.msg, !res.ok);
}

async function toggleTheme() {
  state.theme = state.theme === 'dark' ? 'light' : 'dark';
  applyTheme();
  await window.pywebview.api.set_theme(state.theme);
}

async function toggleLanguage() {
  state.lang = state.lang === 'en' ? 'ar' : 'en';
  state.strings = await window.pywebview.api.set_lang(state.lang);
  applyDirection();
  applyStrings();
}

function bindToggle(id, name) {
  $(id).addEventListener('change', (e) => {
    window.pywebview.api.set_toggle(name, e.target.checked);
  });
}

/* ---------------- boot ---------------- */

async function init() {
  const data = await window.pywebview.api.get_init();

  state.strings = data.strings;
  state.lang    = data.language;
  state.theme   = data.theme;
  state.low     = data.low;
  state.high    = data.high;
  state.interval = data.interval;
  intervalValues = data.intervals;

  applyDirection();
  applyTheme();
  applyStrings();

  $('lowBattery').value  = data.low;
  $('highBattery').value = data.high;
  $('checkInterval').value = String(data.interval);
  $('batterySaver').checked  = data.saver;
  $('alertSound').checked    = data.sound;
  $('startupToggle').checked = data.startup;
  updateMarks();

  bindToggle('batterySaver', 'saver');
  bindToggle('alertSound', 'sound');
  bindToggle('startupToggle', 'startup');

  $('saveBtn').addEventListener('click', saveSettings);
  $('themeBtn').addEventListener('click', toggleTheme);
  $('langBtn').addEventListener('click', toggleLanguage);
  $('historyBtn').addEventListener('click', openHistory);
  $('backBtn').addEventListener('click', closeHistory);
  $('minBtn').addEventListener('click', () => window.pywebview.api.minimize());
  $('closeBtn').addEventListener('click', () => window.pywebview.api.hide_window());

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      state.inView === 'history' ? closeHistory() : window.pywebview.api.hide_window();
    }
  });

  window.addEventListener('resize', () => {
    if (state.inView === 'history') renderChart();
  });

  // let Python push updates in
  window.appBridge = { updateBattery, refreshHistory: (h) => { state.history = h; } };

  await window.pywebview.api.frontend_ready();
}

window.addEventListener('pywebviewready', init);
