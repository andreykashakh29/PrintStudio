// PrintStudio для Android 2.0 — интерфейс. Native (Kotlin) даёт файлы, камеру, сеть, печать и вибрацию; ПК — общую базу и принтер.
const N = window.Native;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const enc = encodeURIComponent;
const hap = k => FX.haptic(k);

const ACTIONS = [
  { id: 'print', label: 'Печать на ПК', go: 'Отправить и напечатать', pc: true },
  { id: 'queue', label: 'В очередь', go: 'Отправить в очередь', pc: true },
  { id: 'base', label: 'Только в базу', go: 'Сохранить в базу', pc: true },
  { id: 'local', label: 'С телефона', go: 'Печать с телефона', pc: false },
];
const TPLS = [
  { id: 'a4', label: 'Целиком на A4' }, { id: '10x15', label: 'Фото 10×15' }, { id: '2a4', label: '2 на A4' },
  { id: '4a4', label: '4 на A4' }, { id: 'scan', label: 'Документ-скан', pcOnly: true },
];
const ACCENTS = [
  { id: 'indigo', a: '#5B5BF6', b: '#A64DF4', name: 'Индиго' }, { id: 'ocean', a: '#0EA5E9', b: '#6366F1', name: 'Океан' },
  { id: 'mint', a: '#10B981', b: '#0EA5E9', name: 'Мята' }, { id: 'sunset', a: '#F97316', b: '#EC4899', name: 'Закат' },
  { id: 'rose', a: '#F43F5E', b: '#A855F7', name: 'Роза' }, { id: 'graphite', a: '#475569', b: '#0F172A', name: 'Графит' },
];
const FROM_PHONE = 'С телефона';
const OLD_PC = 'Обновите PrintStudio на компьютере до версии 8.8 — эта функция появилась там.';

// ------------------------------------------------------------------ связь с Kotlin
let cbSeq = 0;
const cbs = {}, progs = {};
const App = window.App = {
  _cb(id, data) { const f = cbs[id]; delete cbs[id]; f && f(data); },
  _progress(id, k, f) { progs[id] && progs[id](k, f); },
};
function call(fn, ...args) {
  return new Promise(res => { const id = 'c' + (++cbSeq); cbs[id] = res; N[fn](...args, id); });
}
const pref = (k, d) => { try { const v = N.getPref(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } };
const setPref = (k, v) => N.setPref(k, JSON.stringify(v));

// ------------------------------------------------------------------ состояние
let pc = pref('pc', null);              // {host, port, token, name}
let info = null, state = pc ? 'wait' : 'none';
const base = () => `http://${pc.host}:${pc.port}`;

async function api(method, path, body, timeout) {
  if (!pc) throw Object.assign(new Error('Компьютер не подключён'), { net: true });
  const r = await call('http', method, base() + '/api/' + path, pc.token, body ? JSON.stringify(body) : '', timeout || 10000);
  if (!r.status) throw Object.assign(new Error('Нет связи с компьютером'), { net: true });
  let j = {};
  try { j = JSON.parse(r.body || '{}'); } catch (e) { }
  if (r.status === 403 && /подключите/.test(j.error || '')) throw Object.assign(new Error(j.error), { auth: true });
  if (r.status === 404 && /неизвестная команда/.test(j.error || '')) throw Object.assign(new Error(OLD_PC), { old: true });
  if (r.status !== 200) throw new Error(j.error || 'Ошибка ' + r.status);
  return j;
}

// ------------------------------------------------------------------ мелочи интерфейса
let toastT;
function toast(t, kind) {
  const e = $('#toast');
  const ic = kind === 'ok' ? 'check' : kind === 'err' ? 'x' : '';
  e.className = 'toast' + (kind ? ' ' + kind : '');
  e.innerHTML = (ic ? icon(ic) : '') + `<span>${esc(t)}</span>`;
  e.classList.toggle('high', selecting);
  void e.offsetWidth; e.classList.add('on');
  if (kind === 'err') hap('error');
  clearTimeout(toastT); toastT = setTimeout(() => e.classList.remove('on'), 2800);
}
function busy(text, frac) {
  const b = $('#busy');
  if (text === false) { b.classList.remove('on'); return; }
  b.classList.add('on'); $('#busy-text').textContent = text;
  const ring = $('#busy-ring'), v = ring.querySelector('.v');
  ring.classList.toggle('ind', frac == null);
  v.style.strokeDashoffset = frac == null ? 94 : 125.7 * (1 - Math.max(0, Math.min(1, frac)));
  $('#busy-pct').textContent = frac == null ? '' : Math.round(frac * 100) + '%';
}
function modal(html, onClose) {
  const m = $('#modal');
  $('#modal-box').innerHTML = html; applyIcons($('#modal-box'));
  m.classList.add('on'); m._close = onClose;
  m.onclick = e => { if (e.target === m) closeModal(); };
  return $('#modal-box');
}
function closeModal() { const m = $('#modal'); if (!m.classList.contains('on')) return; m.classList.remove('on'); m._close && m._close(); m._close = null; }
function ask(title, text, yes, danger) {
  return new Promise(res => {
    const b = modal(`<h3>${esc(title)}</h3><p>${esc(text)}</p><div class="btns"><button class="btn" id="a-no">Отмена</button><button class="btn ${danger ? 'danger' : 'primary'}" id="a-yes">${esc(yes)}</button></div>`, () => res(false));
    b.querySelector('#a-no').onclick = () => closeModal();
    b.querySelector('#a-yes').onclick = () => { $('#modal')._close = null; closeModal(); res(true); };
  });
}
function prompt2(title, text, ph, yes, val) {
  return new Promise(res => {
    const b = modal(`<h3>${esc(title)}</h3><p>${esc(text)}</p><input id="p-in" placeholder="${esc(ph)}" value="${esc(val || '')}" autocapitalize="off" autocomplete="off" spellcheck="false">
      <div class="btns"><button class="btn" id="a-no">Отмена</button><button class="btn primary" id="a-yes">${esc(yes)}</button></div>`, () => res(null));
    const inp = b.querySelector('#p-in');
    setTimeout(() => inp.focus(), 250);
    b.querySelector('#a-no').onclick = () => closeModal();
    const ok = () => { const v = inp.value.trim(); $('#modal')._close = null; closeModal(); res(v || null); };
    b.querySelector('#a-yes').onclick = ok;
    inp.onkeydown = e => { if (e.key === 'Enter') ok(); };
  });
}
function choose(title, items, sub) {     // items: [{id, icon, label, sub, danger}]
  return new Promise(res => {
    const b = modal(`<h3>${esc(title)}</h3>${sub ? `<p>${esc(sub)}</p>` : ''}` + items.map(i =>
      `<button class="choice ${i.danger ? 'danger' : ''}" data-id="${i.id}">${icon(i.icon)}<div>${esc(i.label)}${i.sub ? `<small>${esc(i.sub)}</small>` : ''}</div></button>`).join(''), () => res(null));
    b.querySelectorAll('.choice').forEach(c => c.onclick = () => { hap('tap'); $('#modal')._close = null; closeModal(); res(c.dataset.id); });
  });
}
const fmtSize = n => n == null || n < 0 ? '' : n < 1024 ? n + ' Б' : n < 1048576 ? (n / 1024).toFixed(0) + ' КБ' : (n / 1048576).toFixed(1) + ' МБ';
const plural = (n, a, b, c) => { const m = n % 10, h = n % 100; return n + ' ' + (m === 1 && h !== 11 ? a : m >= 2 && m <= 4 && (h < 10 || h >= 20) ? b : c); };
function when(t) {
  const d = new Date(t), now = new Date();
  const hm = d.toLocaleTimeString('ru', { hour: '2-digit', minute: '2-digit' });
  if (d.toDateString() === now.toDateString()) return 'сегодня, ' + hm;
  const y = new Date(now); y.setDate(now.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return 'вчера, ' + hm;
  return d.toLocaleDateString('ru', { day: 'numeric', month: 'short' }) + ', ' + hm;
}
const emptyArt = (k, text) => `<div class="empty">${ART.EMPTY[k] || ''}${text}</div>`;

// ------------------------------------------------------------------ вкладки
let tab = 'home';
function go(t) {
  if (t !== tab) { FX.screenDir(t); hap('tick'); }
  tab = t;
  closeFab(true);
  document.querySelectorAll('.screen').forEach(s => s.classList.toggle('active', s.id === 's-' + t));
  document.querySelectorAll('.tabs button[data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
  if (t === 'base') loadBase(baseDir);
  if (t === 'queue') loadQueue();
  if (t === 'set') renderSettings();
  if (t === 'home') refreshHome();
}

// ------------------------------------------------------------------ подключение к ПК
async function connect(quiet) {
  if (!pc) { state = 'none'; renderPc(); return false; }
  if (!quiet || state !== 'on') { state = 'wait'; renderPc(); }
  try {
    info = await api('GET', 'info', null, 4000);
    state = 'on';
    applyTheme();
  } catch (e) {
    if (e.auth) { state = 'auth'; }
    else {
      // адрес мог смениться (роутер выдал другой) — ищем компьютер с тем же именем
      const list = await call('discover');
      const m = (list || []).find(x => x.name === pc.name) || ((list || []).length === 1 ? list[0] : null);
      if (m && (m.ip !== pc.host || String(m.port) !== String(pc.port))) {
        pc.host = m.ip; pc.port = m.port; setPref('pc', pc);
        try { info = await api('GET', 'info', null, 4000); state = 'on'; } catch (e2) { state = e2.auth ? 'auth' : 'off'; }
      } else state = 'off';
    }
  }
  renderPc();
  return state === 'on';
}
const online = () => state === 'on';

// ------------------------------------------------------------------ главная: карточка принтера
const INK = { K: ['Чёрные', '#1E2030'], C: ['Голубые', '#12A4C9'], M: ['Пурпурные', '#D6307C'], Y: ['Жёлтые', '#E8B800'] };
function vials(ink) {
  const ks = ['K', 'C', 'M', 'Y'].filter(k => ink && ink[k] != null);
  return ks.length ? `<div class="vials">${ks.map(k => ART.vial(k, Math.round(ink[k]), k === 'K' && document.documentElement.classList.contains('dark') ? '#8C93AD' : INK[k][1])).join('')}</div>` : '';
}
let heroKey = '';
function renderPc() {
  const c = $('#pc-card');
  if (!c.querySelector('.hero-art')) {
    c.innerHTML = `<div class="hero-row"><div class="hero-art">${ART.printer()}</div><div class="hero-txt"></div></div><div class="hero-foot"></div>`;
  }
  c.classList.remove('st-on', 'st-off', 'st-wait', 'st-none', 'st-auth');
  c.classList.add('st-' + (state === 'auth' ? 'off' : state));
  const key = JSON.stringify([state, pc && pc.name, info && [info.name, info.printer, info.ink, info.queue, info.today, info.print]]);
  const badge = $('#q-badge'); const n = online() ? (info.queue || 0) : 0;
  badge.textContent = n; badge.classList.toggle('on', !!n);
  renderHistory();
  if (key === heroKey) return;
  heroKey = key;
  const txt = c.querySelector('.hero-txt'), foot = c.querySelector('.hero-foot');
  let t = '', f = '';
  if (state === 'none') {
    t = `<div class="hero-name">Компьютер не подключён</div><span class="chip none"><i class="dot"></i>Только телефон</span>
      <div class="hero-sub">Подключите PrintStudio на ПК — общая база, очередь и печать на Canon.</div>`;
    f = `<button class="btn primary wide" id="pc-find">${icon('wifi')}Найти компьютер</button>`;
  } else if (state === 'wait') {
    t = `<div class="hero-name">${esc(pc.name)}</div><span class="chip wait"><i class="dot"></i>Подключаюсь…</span>`;
  } else if (state === 'on') {
    t = `<div class="hero-name">${esc(info.name || pc.name)}</div><span class="chip"><i class="dot"></i>В сети</span>
      <div class="hero-sub">${esc(info.printer || 'принтер не выбран')}</div>` +
      (info.print ? '' : `<div class="hero-sub">Печать с телефона выключена в программе на ПК — файлы будут только сохраняться в базу.</div>`);
    const stats = info.today != null ? `<div class="hero-stats"><span>Сегодня напечатано</span><b id="h-today">0</b><span>${plural(info.today, 'страница', 'страницы', 'страниц').replace(/^\d+ /, '')}</span></div>`
      : `<div class="hero-stats"><span>В очереди</span><b id="h-today">0</b><span>${plural(info.queue || 0, 'задание', 'задания', 'заданий').replace(/^\d+ /, '')}</span></div>`;
    f = stats + vials(info.ink);
  } else if (state === 'auth') {
    t = `<div class="hero-name">${esc(pc.name)}</div><span class="chip off"><i class="dot"></i>Не узнаёт телефон</span>
      <div class="hero-sub">Подключите заново и подтвердите на компьютере.</div>`;
    f = `<button class="btn primary wide" id="pc-find">${icon('wifi')}Подключить заново</button>`;
  } else {
    t = `<div class="hero-name">${esc(pc.name)}</div><span class="chip off"><i class="dot"></i>Не в сети</span>
      <div class="hero-sub">Проверьте Wi-Fi и что PrintStudio на компьютере запущена.</div>`;
    f = `<div class="btns" style="width:100%"><button class="btn" id="pc-retry">${icon('refresh')}Повторить</button><button class="btn" id="pc-find">${icon('wifi')}Найти</button></div>`;
  }
  txt.innerHTML = t; foot.innerHTML = f;
  const fb = c.querySelector('#pc-find'); if (fb) fb.onclick = () => findPc();
  const r = c.querySelector('#pc-retry'); if (r) r.onclick = () => connect();
  if (state === 'on') FX.countUp(c.querySelector('#h-today'), info.today != null ? info.today : (info.queue || 0));
  const low = state === 'on' && info.ink && Object.entries(info.ink).filter(([k, v]) => v != null && v <= 15).map(([k]) => INK[k] ? INK[k][0].toLowerCase() : k);
  if (low && low.length && !lowWarned) { lowWarned = true; setTimeout(() => toast(`Заканчиваются чернила: ${low.join(', ')}`, 'err'), 1600); }
}
let lowWarned = false;
function printingPulse() {
  const c = $('#pc-card'); c.classList.add('printing');
  clearTimeout(printingPulse.t); printingPulse.t = setTimeout(() => c.classList.remove('printing'), 9000);
}

// история печати на ПК (нужна версия 8.8+)
function renderHistory() {
  const wrap = $('#pc-hist-wrap'), list = online() && info && info.history;
  if (!list || !list.length) { wrap.hidden = true; return; }
  wrap.hidden = false;
  const key = JSON.stringify(list.map(h => h.id));
  if (wrap.dataset.k === key) return;
  wrap.dataset.k = key;
  const kind = { print: 'печать', scan: 'скан', save: 'файл' };
  $('#pc-hist').innerHTML = list.map((h, i) => `<button class="hcard" data-n="${i}"><div class="pic">${icon('doc')}<img loading="lazy" src="${base()}/api/athumb?id=${enc(h.id)}&t=${enc(pc.token)}&s=280" onerror="this.remove()"><span class="k">${kind[h.kind] || ''}</span></div>
    <div class="t"><b>${esc(h.title)}</b><small>${when(h.time * 1000)}${h.pages ? ' · ' + plural(h.pages, 'стр.', 'стр.', 'стр.') : ''}</small></div></button>`).join('');
  $('#pc-hist').querySelectorAll('.hcard').forEach(b => b.onclick = () => historyMenu(list[+b.dataset.n]));
}
async function historyMenu(h) {
  const id = await choose(h.title, [
    { id: '1', icon: 'repeat', label: 'Напечатать снова', sub: '1 копия, прежние настройки' },
    { id: 'n', icon: 'printer', label: 'Напечатать несколько копий' },
  ], when(h.time * 1000));
  if (!id) return;
  let copies = 1;
  if (id === 'n') { const v = await prompt2('Сколько копий?', h.title, '2', 'Печать', '2'); if (!v) return; copies = Math.max(1, Math.min(50, parseInt(v) || 1)); }
  try { await api('POST', 'reprint', { id: h.id, copies }); printingPulse(); FX.celebrate('print', 'Печатаю снова', `${h.title}${copies > 1 ? ' × ' + copies : ''}`); }
  catch (e) { toast(e.message, 'err'); }
}

async function findPc() {
  let cancelled = false;
  modal(`<h3>Поиск компьютера</h3><p>Ищу PrintStudio в вашей сети Wi-Fi…</p><div class="spin"></div>`, () => cancelled = true);
  const list = await call('discover');
  if (cancelled) return;
  if (!list || !list.length) {
    hap('error');
    const b = modal(`<div class="empty" style="padding:0">${ART.EMPTY.off}</div><h3>Компьютер не найден</h3><p>Чаще всего Windows не пускает телефон к программе. На компьютере в PrintStudio откройте
      «Удалённая печать» → <b>«Телефон не находит компьютер?»</b> → «Исправить автоматически».</p>
      <p>Проверьте, что телефон в той же сети Wi-Fi (не гостевой) и VPN выключен. Или отсканируйте QR-код с экрана компьютера.</p>
      <button class="btn primary wide" id="f-qr">${icon('qr')}Сканировать QR-код</button>
      <div class="btns"><button class="btn" id="f-man">Ввести адрес</button><button class="btn" id="f-again">Искать ещё</button></div>`);
    b.querySelector('#f-again').onclick = () => findPc();
    b.querySelector('#f-qr').onclick = () => { closeModal(); scanQr(); };
    b.querySelector('#f-man').onclick = () => { closeModal(); go('set'); setTimeout(() => $('#m-host').scrollIntoView({ behavior: 'smooth', block: 'center' }), 300); };
    return;
  }
  hap('success');
  const b = modal(`<h3>Найдены компьютеры</h3><p>Выберите свой — на компьютере появится вопрос, нажмите там «Да».</p>` +
    list.map((x, i) => `<button class="choice" data-n="${i}">${icon('pc')}<div>${esc(x.name)}<small>${esc(x.ip)} · PrintStudio ${esc(x.version || '')}</small></div></button>`).join(''));
  b.querySelectorAll('.choice').forEach(el => el.onclick = () => pairWith(list[+el.dataset.n]));
}

async function pairWith(x) {
  modal(`<h3>Подтвердите на компьютере</h3><p>На экране компьютера «${esc(x.name)}» появилось окно «Подключить телефон» — нажмите <b>«Да»</b>.</p><div class="spin"></div>`);
  const r = await call('http', 'POST', `http://${x.ip}:${x.port}/api/pair`, '', JSON.stringify({ device: N.device() }), 95000);
  let j = {}; try { j = JSON.parse(r.body || '{}'); } catch (e) { }
  if (r.status === 200 && j.token) {
    pc = { host: x.ip, port: x.port, token: j.token, name: j.name || x.name }; setPref('pc', pc);
    closeModal(); hap('success'); toast('Компьютер подключён', 'ok'); await connect(); refreshHome();
  } else {
    hap('error');
    modal(`<h3>Не подключено</h3><p>${esc(j.error || (r.status ? 'Ошибка ' + r.status : 'Нет ответа от компьютера'))}</p><div class="btns"><button class="btn primary" id="p-ok">Понятно</button></div>`)
      .querySelector('#p-ok').onclick = closeModal;
  }
}

async function pairManual(host, port, token) {
  busy('Проверяю…');
  const r = await call('http', 'GET', `http://${host}:${port}/api/info`, token, '', 5000);
  busy(false);
  if (r.status === 200) {
    let j = {}; try { j = JSON.parse(r.body); } catch (e) { }
    pc = { host, port: +port, token, name: j.name || host }; setPref('pc', pc);
    hap('success'); toast('Компьютер подключён', 'ok'); await connect(); go('home'); return true;
  }
  toast(r.status === 403 ? 'Неверный код' : 'Компьютер не отвечает по этому адресу', 'err');
  return false;
}

// ------------------------------------------------------------------ QR-код с экрана компьютера
async function decodeQr(img) {
  if ('BarcodeDetector' in window) {
    try { const r = await new BarcodeDetector({ formats: ['qr_code'] }).detect(img); if (r && r[0]) return r[0].rawValue; } catch (e) { }
  }
  if (!window.jsQR) return null;
  for (const max of [900, 1400, 600]) {
    const k = Math.min(1, max / Math.max(img.width, img.height));
    const w = Math.round(img.width * k), h = Math.round(img.height * k);
    const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
    const g = cv.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0, w, h);
    try {
      const d = g.getImageData(0, 0, w, h);
      const r = jsQR(d.data, w, h, { inversionAttempts: 'attemptBoth' });
      if (r && r.data) return r.data;
    } catch (e) { return null; }
    await new Promise(z => setTimeout(z, 0));
  }
  return null;
}
async function scanQr() {
  closeFab(true);
  const items = await call('camera');
  if (!items || !items.length) return;
  busy('Читаю QR-код…');
  const url = await call('imageData', items[0].id, 1800);
  N.forget(items[0].id);
  let text = null;
  if (url) {
    const img = new Image();
    await new Promise(r => { img.onload = r; img.onerror = r; img.src = url; });
    if (img.width) text = await decodeQr(img);
  }
  busy(false);
  if (!text) {
    hap('error');
    const b = modal(`<h3>QR-код не найден</h3><p>На компьютере откройте «Удалённая печать» → «Подключить телефон» и снимите QR-код так, чтобы он был целиком в кадре и без бликов.</p>
      <div class="btns"><button class="btn" id="q-no">Закрыть</button><button class="btn primary" id="q-again">Ещё раз</button></div>`);
    b.querySelector('#q-no').onclick = closeModal; b.querySelector('#q-again').onclick = () => { closeModal(); scanQr(); };
    return;
  }
  const m = text.match(/^printstudio:\/\/pair\?(.+)$/i);
  if (m) {
    const q = new URLSearchParams(m[1]);
    if (q.get('h') && q.get('t')) { pairManual(q.get('h'), q.get('p') || '8765', q.get('t')); return; }
  }
  if (/^https?:\/\//i.test(text)) { printLink(text); return; }
  modal(`<h3>Это не код PrintStudio</h3><p>${esc(text.slice(0, 300))}</p><div class="btns"><button class="btn primary" id="q-ok">Понятно</button></div>`).querySelector('#q-ok').onclick = closeModal;
}

// ------------------------------------------------------------------ главная
function refreshHome() { renderRecent(); greet(); }
function greet() {
  const h = new Date().getHours();
  const hi = h < 5 ? 'Доброй ночи' : h < 12 ? 'Доброе утро' : h < 18 ? 'Добрый день' : 'Добрый вечер';
  $('#hello').textContent = hi + ' · ' + new Date().toLocaleDateString('ru', { weekday: 'long', day: 'numeric', month: 'long' });
}
function addRecent(name, n, action, ok) {
  const r = pref('recent', []);
  r.unshift({ name, n, action, ok, t: Date.now() }); setPref('recent', r.slice(0, 12)); renderRecent();
}
function renderRecent() {
  const r = pref('recent', []);
  const what = { print: 'напечатано на ПК', queue: 'в очереди на ПК', base: 'в общей базе', local: 'печать с телефона' };
  $('#rec-clear').hidden = !r.length;
  $('#recent').innerHTML = r.length ? r.map(x => `<div class="rec${x.ok ? '' : ' fail'}">${icon(x.action === 'local' ? 'phone' : x.action === 'base' ? 'folder' : x.action === 'queue' ? 'queue' : 'printer')}<div><b>${esc(x.name)}${x.n > 1 ? ` и ещё ${x.n - 1}` : ''}</b>
      <small>${x.ok ? what[x.action] : 'не отправлено'} · ${when(x.t)}</small></div></div>`).join('')
    : emptyArt('recent', 'Здесь появятся отправленные фото и документы.<br>Можно делиться прямо из Галереи: «Поделиться» → PrintStudio.');
}

async function pickAndSend(kind) {
  const items = await call('pick', kind);
  if (items && items.length) openSend(items, {});
}
async function photoAndSend() {
  const items = await call('camera');
  if (items && items.length) openSend(items, { template: '10x15' });
}
async function printLink(url) {
  if (!url) url = await prompt2('Напечатать веб-страницу', 'Компьютер откроет страницу, сохранит в PDF и напечатает.', 'https://…', 'Напечатать');
  if (!url) return;
  if (!/^https?:\/\//i.test(url)) url = 'https://' + url;
  if (!online()) await connect(true);
  if (!online()) { toast('Чтобы напечатать страницу, нужен компьютер в сети', 'err'); return; }
  try {
    await api('POST', 'print', { url, action: 'print' });
    printingPulse(); addRecent(url.replace(/^https?:\/\//, ''), 1, 'print', true);
    FX.celebrate('print', 'Страница отправлена', 'Компьютер напечатает её через несколько секунд');
  } catch (e) { toast(e.message, 'err'); }
}
async function printQueue() {
  if (!online()) await connect(true);
  if (!online()) { toast('Компьютер не в сети', 'err'); return; }
  try { await api('POST', 'queue/print'); printingPulse(); FX.celebrate('print', 'Печатаю очередь', 'Задания уходят на принтер'); setTimeout(() => { if (tab === 'queue') loadQueue(); connect(true); }, 2500); }
  catch (e) { toast(e.message, 'err'); }
}

// ------------------------------------------------------------------ кнопка «+»
function openFab() {
  const m = $('#fab-menu');
  if (m.classList.contains('on')) { closeFab(); return; }
  hap('tap');
  m.classList.remove('out'); m.classList.add('on'); document.documentElement.classList.add('fab-open');
}
function closeFab(now) {
  const m = $('#fab-menu');
  if (!m.classList.contains('on')) return;
  document.documentElement.classList.remove('fab-open');
  if (now || FX.calm()) { m.classList.remove('on', 'out'); return; }
  m.classList.add('out');
  setTimeout(() => m.classList.remove('on', 'out'), 260);
}
function doAction(a) {
  if (a === 'gallery') pickAndSend('images'); else if (a === 'files') pickAndSend('files');
  else if (a === 'scan') openEditor(); else if (a === 'photo') photoAndSend();
}

// ------------------------------------------------------------------ лист отправки
let S = null;     // {items | remote, dir, action, template, copies, gray}
function openSend(items, o) {
  closeFab(true);
  const remote = o.remote || null;
  const defA = pref('defAction', 'print');
  S = {
    items: remote ? [] : items, remote, dir: o.dir || FROM_PHONE,
    action: o.action || (online() ? (remote && defA === 'base' ? 'print' : defA) : 'local'),
    template: o.template || pref('defTpl', 'a4'), copies: 1, gray: !!o.gray,
  };
  if (!online() && S.action !== 'local') S.action = 'local';
  if (remote && S.action === 'base') S.action = 'print';
  $('#send-title').textContent = o.title || (remote ? 'Файлы из базы' : 'Отправить');
  $('#send .sheet-body').style.transform = '';
  renderSend(); $('#send').classList.remove('out'); $('#send').classList.add('on');
  hap('tap');
}
function closeSend() {
  const s = $('#send');
  if (!s.classList.contains('on')) return;
  S = null;
  if (FX.calm()) { s.classList.remove('on'); return; }
  s.classList.add('out');
  setTimeout(() => { s.classList.remove('on', 'out'); $('#send .sheet-body').style.transform = ''; }, 300);
}
App.closeSend = closeSend;
function renderSend() {
  const box = $('#send-thumbs');
  box.innerHTML = '';
  const list = S.remote || S.items;
  list.forEach((it, i) => {
    const d = document.createElement('div'); d.className = 'th';
    if (S.remote) {
      d.innerHTML = it.kind === 'image' || it.kind === 'pdf' ? `${icon('doc')}<img class="pg" src="${thumbUrl(it.path)}" onerror="this.remove()">` : icon('doc');
      d.insertAdjacentHTML('beforeend', `<span class="nm">${esc(it.name)}</span>`);
    } else {
      d.innerHTML = `${icon(it.kind === 'image' ? 'image' : 'doc')}<span class="nm">${esc(it.name)}</span><button class="x">${icon('x')}</button><i class="prog"></i>`;
      if (it.kind !== 'doc') call('thumb', it.id, 240).then(u => { if (u) d.insertAdjacentHTML('afterbegin', `<img src="${u}" class="pg">`); });
      d.querySelector('.x').onclick = () => { hap('tick'); S.items.splice(i, 1); N.forget(it.id); if (!S.items.length) closeSend(); else renderSend(); };
    }
    box.appendChild(d);
  });
  if (!S.remote) {
    const a = document.createElement('button'); a.className = 'th add'; a.innerHTML = icon('plus');
    a.onclick = async () => { const more = await call('pick', 'files'); if (more && more.length && S) { S.items.push(...more); renderSend(); } };
    box.appendChild(a);
  }
  // действия
  const acts = ACTIONS.filter(a => !(S.remote && a.id === 'base'));
  $('#send-action').innerHTML = acts.map(a => `<button data-a="${a.id}" class="${S.action === a.id ? 'on' : ''}" ${a.pc && !online() ? 'disabled' : ''}>${a.label}</button>`).join('');
  $('#send-action').querySelectorAll('button').forEach(b => b.onclick = () => { hap('tick'); S.action = b.dataset.a; renderSend(); });
  $('#send-dir').textContent = S.action === 'local' ? 'Откроется печать Android: выберите принтер Canon (через Canon PRINT или встроенную службу печати).'
    : !online() ? 'Компьютер не в сети — доступна только печать с телефона.'
    : S.remote ? '' : `Файлы сохранятся в общую базу, папка «${S.dir}».`;
  $('#send-dir').style.marginTop = $('#send-dir').textContent ? '10px' : '0';
  $('#send-print-opts').style.display = S.action === 'base' ? 'none' : '';
  const tpls = TPLS.filter(t => !(t.pcOnly && S.action === 'local'));
  if (!tpls.find(t => t.id === S.template)) S.template = 'a4';
  $('#send-tpl').innerHTML = tpls.map(t => `<button data-t="${t.id}" class="${S.template === t.id ? 'on' : ''}">${t.label}</button>`).join('');
  $('#send-tpl').querySelectorAll('button').forEach(b => b.onclick = () => { hap('tick'); S.template = b.dataset.t; renderSend(); });
  $('#cp').textContent = S.copies; $('#send-gray').checked = S.gray;
  const n = list.length;
  $('#send-go').textContent = (ACTIONS.find(a => a.id === S.action) || ACTIONS[0]).go + (n > 1 ? ` (${n})` : '');
}
function thumbUrl(path) { return `${base()}/api/thumb?f=${enc(path)}&t=${enc(pc.token)}&s=300`; }

async function sendGo() {
  const s = S;
  if (!s) return;
  const list = s.remote || s.items;
  if (!list.length) return;
  hap('tap');
  const opts = { template: s.template, copies: s.copies, gray: s.gray };
  const name = list[0].name;
  if (s.action === 'local') {
    let ids = s.items.map(i => i.id);
    if (s.remote) {                                     // из базы: сначала скачать на телефон
      ids = [];
      for (let k = 0; k < s.remote.length; k++) {
        busy(`Скачиваю ${k + 1} из ${s.remote.length}…`, k / s.remote.length);
        const r = await call('download', base(), pc.token, s.remote[k].path, s.remote[k].name);
        if (r.ok) ids.push(r.item.id); else { busy(false); toast('Не удалось скачать: ' + r.error, 'err'); return; }
      }
      busy(false);
    }
    closeSend();
    N.printLocal(JSON.stringify(ids), JSON.stringify({ ...opts, template: opts.template === 'scan' ? 'a4' : opts.template }));
    addRecent(name, list.length, 'local', true);
    return;
  }
  try {
    let paths;
    if (s.remote) paths = s.remote.map(r => r.path);
    else {
      const cb = 'u' + (++cbSeq), n = s.items.length;
      progs[cb] = (k, f) => {
        busy(`Отправка ${k + 1} из ${n}…`, (k + f) / n);
        const p = $('#send-thumbs').children[k]?.querySelector('.prog'); if (p) p.style.width = (f * 100) + '%';
      };
      busy(`Отправка 1 из ${n}…`, 0);
      const r = await new Promise(res => { cbs[cb] = res; N.upload(JSON.stringify(s.items.map(i => i.id)), base(), pc.token, s.dir, cb); });
      delete progs[cb];
      if (r.errors.length && !r.paths.length) throw new Error(r.errors[0]);
      if (r.errors.length) toast('Не отправлено: ' + r.errors.join('; '), 'err');
      paths = r.paths;
    }
    if (s.action !== 'base') {
      busy('Отправляю на печать…');
      await api('POST', 'print', { files: paths, action: s.action, ...opts });
    }
    busy(false); closeSend();
    addRecent(name, list.length, s.action, true);
    const cnt = plural(list.length, 'файл', 'файла', 'файлов') + (s.copies > 1 ? ` × ${s.copies}` : '');
    if (s.action === 'print') { printingPulse(); FX.celebrate('print', 'Отправлено на печать', cnt + ' · принтер уже начинает'); }
    else if (s.action === 'queue') FX.celebrate('queue', 'Добавлено в очередь', cnt + ' · напечатайте всё разом');
    else FX.celebrate('base', 'Сохранено в базу', `${cnt} · папка «${s.dir}»`);
    if (s.action !== 'base') setTimeout(() => connect(true), 1500);
    if (tab === 'base') loadBase(baseDir);
  } catch (e) {
    busy(false);
    if (e.net) { state = 'off'; renderPc(); if (S) renderSend(); }
    hap('error');
    modal(`<h3>Не получилось</h3><p>${esc(e.message)}</p><div class="btns"><button class="btn primary" id="e-ok">Понятно</button></div>`).querySelector('#e-ok').onclick = closeModal;
  }
}

// ------------------------------------------------------------------ общая база
let baseDir = '', baseData = null, selecting = false;
const selected = new Set();
const SORTS = { date: 'Сначала новые', name: 'По имени', size: 'По размеру', type: 'По типу' };
function skeleton(box, n, cls, list) {
  box.innerHTML = Array.from({ length: n }, () => `<div class="sk ${cls}"></div>`).join('');
}
async function loadBase(dir) {
  const grid = $('#b-grid');
  grid.classList.toggle('as-list', pref('baseView', 'grid') === 'list');
  if (!baseData || dir !== baseDir) skeleton(grid, 9, grid.classList.contains('as-list') ? 'sk-row' : 'sk-cell');
  if (!online()) {
    await connect(true);
    if (!online()) {
      $('#crumbs').innerHTML = '';
      grid.innerHTML = `<div style="grid-column:1/-1">${emptyArt('off', pc ? 'Компьютер не в сети — база недоступна.' : 'Сначала подключите компьютер на «Главной».')}</div>`;
      return;
    }
  }
  try {
    baseData = await api('GET', 'list?dir=' + enc(dir || ''));
    baseDir = baseData.dir;
  } catch (e) {
    if (dir) return loadBase('');
    grid.innerHTML = `<div style="grid-column:1/-1">${emptyArt('off', esc(e.message))}</div>`; return;
  }
  setSelecting(false);
  // хлебные крошки
  const parts = baseDir ? baseDir.split('/') : [];
  $('#crumbs').innerHTML = `<button data-d="">${esc(info?.base || 'База')}</button>` + parts.map((p, i) =>
    `<span>›</span><button data-d="${esc(parts.slice(0, i + 1).join('/'))}">${esc(p)}</button>`).join('');
  $('#crumbs').querySelectorAll('button').forEach(b => b.onclick = () => { hap('tick'); $('#b-search').value = ''; loadBase(b.dataset.d); });
  const cr = $('#crumbs'); cr.scrollLeft = cr.scrollWidth;
  renderBase();
}
function renderBase() {
  const grid = $('#b-grid');
  if (!baseData) return;
  const q = $('#b-search').value.trim().toLowerCase();
  const so = pref('baseSort', 'date');
  const fs = baseData.files.map((f, i) => ({ f, i })).filter(x => !q || x.f.name.toLowerCase().includes(q));
  const ext = n => (n.split('.').pop() || '').toLowerCase();
  fs.sort((a, b) => so === 'name' ? a.f.name.localeCompare(b.f.name, 'ru', { numeric: true })
    : so === 'size' ? (b.f.size || 0) - (a.f.size || 0) : so === 'type' ? ext(a.f.name).localeCompare(ext(b.f.name)) || b.f.mtime - a.f.mtime
    : (b.f.mtime || 0) - (a.f.mtime || 0));
  const ds = baseData.dirs.filter(d => !q || d.name.toLowerCase().includes(q));
  const cells = [];
  for (const d of ds) cells.push(`<div class="cell dir" data-dir="${esc(d.path)}"><div class="pic">${icon('folder')}</div><div class="nm">${esc(d.name)}<span class="sz">${plural(d.count, 'файл', 'файла', 'файлов')}</span></div></div>`);
  fs.forEach(({ f, i }) => cells.push(`<div class="cell" data-f="${i}"><div class="pic">${f.kind === 'image' || f.kind === 'pdf'
    ? `<img loading="lazy" src="${thumbUrl(f.path)}" onerror="this.outerHTML=icon('doc')">` : icon('doc')}</div>
    <div class="nm">${esc(f.name)}<span class="sz">${fmtSize(f.size)}${f.mtime ? ' · ' + when(f.mtime * 1000) : ''}</span></div><i class="tick"></i></div>`));
  grid.innerHTML = cells.length ? cells.join('')
    : `<div style="grid-column:1/-1">${q ? emptyArt('folder', `Ничего не найдено по «${esc(q)}».`) : emptyArt('folder', 'Папка пуста.<br>Нажмите «+», чтобы добавить файлы с телефона.')}</div>`;
  grid.querySelectorAll('.cell').forEach(el => {
    let t = null, long = false, sx = 0, sy = 0;
    el.addEventListener('pointerdown', e => {
      long = false; sx = e.clientX; sy = e.clientY;
      t = setTimeout(() => { long = true; if (el.dataset.f != null) { hap('long'); if (!selecting) setSelecting(true); toggleSel(el); } }, 450);
    });
    el.addEventListener('pointermove', e => { if (Math.hypot(e.clientX - sx, e.clientY - sy) > 10) clearTimeout(t); });
    ['pointerup', 'pointerleave', 'pointercancel'].forEach(ev => el.addEventListener(ev, () => clearTimeout(t)));
    el.addEventListener('contextmenu', e => e.preventDefault());
    el.onclick = () => {
      if (long) return;
      if (el.dataset.dir != null) { hap('tick'); $('#b-search').value = ''; loadBase(el.dataset.dir); return; }
      if (selecting) { hap('tick'); toggleSel(el); } else fileMenu(baseData.files[+el.dataset.f]);
    };
  });
}
function setSelecting(on) {
  selecting = on; selected.clear();
  $('#b-grid').classList.toggle('selecting', on);
  document.querySelectorAll('.cell.sel').forEach(c => c.classList.remove('sel'));
  $('#selbar').classList.toggle('on', on); $('#sel-n').textContent = 0;
  $('#tabs').classList.toggle('hide', on);
}
function toggleSel(el) {
  const i = +el.dataset.f;
  if (selected.has(i)) selected.delete(i); else selected.add(i);
  el.classList.toggle('sel', selected.has(i));
  FX.countUp($('#sel-n'), selected.size);
  if (!selected.size) setSelecting(false);
}
async function fileMenu(f) {
  hap('tap');
  const id = await choose(f.name, [
    { id: 'print', icon: 'printer', label: 'Напечатать на ПК', sub: 'выбрать формат, копии, ч/б' },
    { id: 'queue', icon: 'queue', label: 'В очередь на ПК' },
    { id: 'local', icon: 'phone', label: 'Печать с телефона', sub: 'через службу печати Android' },
    { id: 'open', icon: 'image', label: 'Открыть на телефоне' },
    { id: 'download', icon: 'download', label: 'Скачать в «Загрузки»' },
    { id: 'delete', icon: 'trash', label: 'Удалить из базы', danger: true },
  ], fmtSize(f.size) + (f.mtime ? ' · ' + when(f.mtime * 1000) : ''));
  if (id) selAction(id, [f]);
}
async function selAction(id, files) {
  if (!files.length) return;
  if (id === 'print' || id === 'queue' || id === 'local') {
    openSend(null, { remote: files, action: id, template: files.every(f => f.kind === 'image') ? pref('defTpl', 'a4') : 'a4' });
  } else if (id === 'download' || id === 'open') {
    let last = null;
    for (let k = 0; k < files.length; k++) {
      busy(`Скачиваю ${k + 1} из ${files.length}…`, k / files.length);
      const r = await call('download', base(), pc.token, files[k].path, files[k].name);
      if (!r.ok) { busy(false); toast('Ошибка: ' + r.error, 'err'); return; }
      last = r.item;
    }
    busy(false);
    if (id === 'open' && last) N.openItem(last.id); else toast(`Сохранено в «Загрузки/PrintStudio»: ${files.length}`, 'ok');
  } else if (id === 'delete') {
    if (!await ask('Удалить из базы?', files.length === 1 ? files[0].name : plural(files.length, 'файл', 'файла', 'файлов') + ' удалятся с компьютера.', 'Удалить', true)) return;
    try { await api('POST', 'delete', { files: files.map(f => f.path) }); hap('success'); toast('Удалено', 'ok'); } catch (e) { toast(e.message, 'err'); }
    loadBase(baseDir);
  }
  setSelecting(false);
}
async function sortMenu() {
  const cur = pref('baseSort', 'date');
  const id = await choose('Порядок файлов', Object.entries(SORTS).map(([k, v]) => ({ id: k, icon: k === cur ? 'check' : 'sort', label: v })));
  if (id) { setPref('baseSort', id); renderBase(); }
}

// ------------------------------------------------------------------ очередь
let qJobs = [];
async function loadQueue() {
  const box = $('#q-list');
  if (!qJobs.length) skeleton(box, 3, 'sk-row');
  if (!online()) await connect(true);
  if (!online()) { box.innerHTML = emptyArt('off', 'Компьютер не в сети.'); $('#q-sum').innerHTML = ''; $('#q-print').disabled = true; return; }
  try {
    const q = await api('GET', 'queue');
    qJobs = q.jobs;
    info.queue = q.jobs.length; renderPc();
    renderQueue();
  } catch (e) { box.innerHTML = emptyArt('off', esc(e.message)); }
}
function renderQueue() {
  const box = $('#q-list');
  $('#q-print').disabled = !qJobs.some(j => !j.duplex);
  const sheets = qJobs.reduce((a, j) => a + (j.pages || 1) * (j.copies || 1), 0);
  $('#q-sum').innerHTML = qJobs.length ? `<div><b id="qs-j">0</b><small>${plural(qJobs.length, 'задание', 'задания', 'заданий').replace(/^\d+ /, '')}</small></div><div><b id="qs-s">0</b><small>${plural(sheets, 'лист', 'листа', 'листов').replace(/^\d+ /, '')} к печати</small></div>` : '';
  FX.countUp($('#qs-j'), qJobs.length); FX.countUp($('#qs-s'), sheets);
  box.innerHTML = qJobs.length ? qJobs.map((j, i) => `<div class="jobw" data-n="${i}"><div class="del">${icon('trash')}Убрать</div><div class="job">${icon('file')}<div><b>${esc(j.title)}</b>
      <small>${plural(j.pages, 'лист', 'листа', 'листов')}${j.copies > 1 ? ' × ' + j.copies : ''}</small></div>${j.duplex ? '<span class="tag">двусторонняя</span>' : ''}</div></div>`).join('')
    : emptyArt('queue', 'Очередь пуста.<br>Отправляйте файлы «В очередь», чтобы напечатать всё разом.');
  box.querySelectorAll('.jobw').forEach(swipeJob);
}
function swipeJob(w) {
  const el = w.querySelector('.job');
  let sx = 0, sy = 0, dx = 0, on = false, lock = null;
  el.addEventListener('touchstart', e => { sx = e.touches[0].clientX; sy = e.touches[0].clientY; dx = 0; on = true; lock = null; }, { passive: true });
  el.addEventListener('touchmove', e => {
    if (!on) return;
    const x = e.touches[0].clientX - sx, y = e.touches[0].clientY - sy;
    if (lock == null && Math.hypot(x, y) > 8) lock = Math.abs(x) > Math.abs(y) ? 'x' : 'y';
    if (lock !== 'x') return;
    dx = Math.min(0, x); el.classList.add('drag'); el.style.transform = `translateX(${dx}px)`;
    if (dx < -100 && !el._armed) { el._armed = true; hap('tick'); } else if (dx > -100) el._armed = false;
  }, { passive: true });
  el.addEventListener('touchend', () => {
    if (!on) return; on = false; el.classList.remove('drag');
    if (dx < -100) { el.style.transform = 'translateX(-110%)'; removeJob(+w.dataset.n, w); }
    else el.style.transform = '';
  });
  el.onclick = async () => {
    if (Math.abs(dx) > 5) return;
    const j = qJobs[+w.dataset.n]; if (!j) return;
    const id = await choose(j.title, [{ id: 'del', icon: 'trash', label: 'Убрать из очереди', danger: true }], plural(j.pages, 'лист', 'листа', 'листов'));
    if (id === 'del') removeJob(+w.dataset.n, w);
  };
}
async function removeJob(i, w) {
  const j = qJobs[i]; if (!j) return;
  try {
    await api('POST', 'queue/remove', { ids: [j.id] });
    hap('success'); w.classList.add('gone');
    setTimeout(() => { qJobs = qJobs.filter(x => x.id !== j.id); if (info) info.queue = qJobs.length; renderQueue(); renderPc(); }, 380);
    toast('Задание убрано', 'ok');
  } catch (e) { w.querySelector('.job').style.transform = ''; toast(e.message, 'err'); }
}

// ------------------------------------------------------------------ настройки
function renderSettings() {
  const c = $('#set-pc');
  c.innerHTML = pc ? `<div class="pc-row"><div class="pc-ic">${ART.clay('pc', 46)}</div><div style="flex:1;min-width:0"><div class="pc-name">${esc(pc.name)}</div>
    <div class="pc-sub">${online() ? '<i class="dot"></i>в сети' : '<i class="dot off"></i>не в сети'} · ${esc(pc.host)}:${esc(pc.port)}</div></div></div>
    <div class="btns"><button class="btn" id="s-find">${icon('wifi')}Найти заново</button><button class="btn danger" id="s-forget">Отключить</button></div>`
    : `<div class="pc-row"><div class="pc-ic">${ART.clay('pc', 46)}</div><div><div class="pc-name">Компьютер</div><div class="pc-sub">не подключён</div></div></div>
       <button class="btn primary wide" id="s-find">${icon('wifi')}Найти компьютер</button>`;
  c.querySelector('#s-find').onclick = () => findPc();
  const fg = c.querySelector('#s-forget');
  if (fg) fg.onclick = async () => { if (await ask('Отключить компьютер?', 'Телефон забудет компьютер. Подключить снова можно в любой момент.', 'Отключить', true)) { pc = null; setPref('pc', null); info = null; state = 'none'; renderPc(); renderSettings(); } };
  if (pc) { $('#m-host').value = pc.host; $('#m-port').value = pc.port; }
  const th = pref('theme', 'auto');
  document.querySelectorAll('#d-theme button').forEach(b => b.classList.toggle('on', b.dataset.t === th));
  const ac = pref('accent', 'indigo');
  document.querySelectorAll('#d-accent button').forEach(b => b.classList.toggle('on', b.dataset.a === ac));
  $('#d-accent').style.opacity = th === 'pc' && info && info.theme ? .45 : 1;
  $('#d-motion').checked = pref('motion', true);
  $('#d-haptic').checked = pref('haptic', true);
}
function initSettings() {
  $('#d-action').innerHTML = ACTIONS.map(a => `<option value="${a.id}">${a.label}</option>`).join('');
  $('#d-tpl').innerHTML = TPLS.filter(t => !t.pcOnly).map(t => `<option value="${t.id}">${t.label}</option>`).join('');
  $('#d-action').value = pref('defAction', 'print'); $('#d-tpl').value = pref('defTpl', 'a4');
  $('#d-action').onchange = e => setPref('defAction', e.target.value);
  $('#d-tpl').onchange = e => setPref('defTpl', e.target.value);
  document.querySelectorAll('#d-theme button').forEach(b => b.onclick = e => {
    hap('tap');
    const r = b.getBoundingClientRect();
    FX.reveal(r.left + r.width / 2, r.top + r.height / 2, () => { setPref('theme', b.dataset.t); applyTheme(); renderSettings(); });
  });
  $('#d-accent').innerHTML = ACCENTS.map(a => `<button data-a="${a.id}" style="--a:${a.a};--b:${a.b}" aria-label="${a.name}"></button>`).join('');
  document.querySelectorAll('#d-accent button').forEach(b => b.onclick = () => {
    hap('tap');
    const r = b.getBoundingClientRect();
    FX.reveal(r.left + r.width / 2, r.top + r.height / 2, () => { setPref('accent', b.dataset.a); applyTheme(); renderSettings(); });
  });
  $('#d-motion').onchange = e => { setPref('motion', e.target.checked); applyMotion(); };
  $('#d-haptic').onchange = e => { setPref('haptic', e.target.checked); if (e.target.checked) hap('success'); };
  $('#m-go').onclick = () => {
    const h = $('#m-host').value.trim(), p = $('#m-port').value.trim() || '8765', t = $('#m-code').value.trim();
    if (!h) { toast('Введите адрес компьютера', 'err'); return; }
    if (t) pairManual(h, p, t);
    else pairWith({ ip: h, port: +p, name: h });       // без кода — подтверждение на компьютере
  };
  $('#m-qr').onclick = () => scanQr();
  $('#s-intro').onclick = () => showOnboarding();
  $('#s-clear').onclick = async () => { if (await ask('Очистить историю?', 'Список отправленных на главной станет пустым. Файлы в базе не удалятся.', 'Очистить', true)) { setPref('recent', []); renderRecent(); toast('История очищена', 'ok'); } };
  $('#s-src').onclick = () => N.openUrl('https://github.com/andreykashakh29/PrintStudio');
  $('#ver').textContent = 'Версия ' + (N.version() || '2.0');
  document.querySelector('.about .logo-sm').innerHTML = ART.logo(64);
}
function applyMotion() {
  document.documentElement.classList.toggle('calm', !pref('motion', true));
}
function sysDark() {
  try { if (N.sysDark) return !!N.sysDark(); } catch (e) { }
  return matchMedia('(prefers-color-scheme: dark)').matches;
}
App.onSysTheme = () => { if (pref('theme', 'auto') === 'auto') applyTheme(); };
function applyTheme() {
  const t = pref('theme', 'auto');
  const pt = (t === 'pc' && info && info.theme) ? info.theme : null;      // тема и цвет — как в PrintStudio на ПК
  const dark = pt ? !!pt.dark : (t === 'dark' || (t !== 'light' && sysDark()));
  const root = document.documentElement;
  root.classList.toggle('dark', dark);
  const acc = ACCENTS.find(a => a.id === pref('accent', 'indigo')) || ACCENTS[0];
  if (pt && /^#[0-9a-fA-F]{6}$/.test(pt.accent || '')) {
    root.style.setProperty('--acc', pt.accent);
    root.style.setProperty('--acc-b', `color-mix(in oklab, ${pt.accent} 55%, #A855F7)`);
  } else {
    root.style.setProperty('--acc', acc.a);
    root.style.setProperty('--acc-b', acc.b);
  }
  if (dark && acc.id === 'graphite' && !pt) { root.style.setProperty('--acc', '#94A3B8'); root.style.setProperty('--acc-b', '#475569'); }
  try { N.setBars && N.setBars(dark ? '#0A0B12' : '#F3F4FA', dark); } catch (e) { }
  if (state === 'on') { heroKey = ''; renderPc(); }
}

// ------------------------------------------------------------------ знакомство
function showOnboarding() {
  const o = $('#onb'), tr = $('#onb-track'), slides = [...tr.children], dots = [...$('#onb-dots').children];
  applyArt(o);
  let i = 0;
  const set = k => {
    i = Math.max(0, Math.min(slides.length - 1, k));
    tr.style.transform = `translateX(${-i * 100}%)`;
    slides.forEach((s, n) => s.classList.toggle('cur', n === i));
    dots.forEach((d, n) => d.classList.toggle('on', n === i));
    $('#onb-next').textContent = i === slides.length - 1 ? 'Начать' : 'Дальше';
  };
  const finish = () => {
    setPref('onb', true); hap('success');
    o.classList.add('out');
    setTimeout(() => { o.classList.remove('on', 'out'); if (!pc) findPc(); }, 340);
  };
  $('#onb-next').onclick = () => { hap('tap'); if (i === slides.length - 1) finish(); else set(i + 1); };
  $('#onb-skip').onclick = finish;
  let sx = 0, dx = 0, on = false;
  tr.ontouchstart = e => { sx = e.touches[0].clientX; dx = 0; on = true; tr.classList.add('drag'); };
  tr.ontouchmove = e => { if (!on) return; dx = e.touches[0].clientX - sx; tr.style.transform = `translateX(calc(${-i * 100}% + ${dx}px))`; };
  tr.ontouchend = () => { on = false; tr.classList.remove('drag'); if (dx < -60) set(i + 1); else if (dx > 60) set(i - 1); else set(i); if (Math.abs(dx) > 60) hap('tick'); };
  o.classList.remove('out'); o.classList.add('on');
  set(0);
  App._onb = finish;
}

// ------------------------------------------------------------------ документ с камеры
const E = { pages: [], cur: 0, filter: 'bw', view: null };
async function openEditor() {
  closeFab(true);
  E.pages = []; E.cur = 0;
  $('#editor').classList.add('on');
  const ok = await capturePage();
  if (!ok) closeEditor();
}
function closeEditor() { $('#editor').classList.remove('on'); E.pages = []; }
async function capturePage() {
  const items = await call('camera');
  if (!items || !items.length) return false;
  const st = $('#ed-stage');
  st.insertAdjacentHTML('beforeend', '<i class="scanline"></i>');
  busy('Ищу края листа…');
  const url = await call('imageData', items[0].id, 2200);
  N.forget(items[0].id);
  if (!url) { busy(false); st.querySelector('.scanline')?.remove(); toast('Не удалось открыть снимок', 'err'); return false; }
  const img = new Image();
  await new Promise(r => { img.onload = r; img.onerror = r; img.src = url; });
  const pg = { img, quad: Scan.detect(img), rot: 0, filter: E.filter, thumb: '' };
  E.pages.push(pg); E.cur = E.pages.length - 1;
  busy(false);
  drawEditor(); updateThumb(pg);
  setTimeout(() => st.querySelector('.scanline')?.remove(), 900);
  hap('success');
  return true;
}
function drawEditor() {
  const pg = E.pages[E.cur]; if (!pg) return;
  const st = $('#ed-stage'), W = st.clientWidth, H = st.clientHeight;
  const k = Math.min((W - 40) / pg.img.width, (H - 40) / pg.img.height);
  const w = pg.img.width * k, h = pg.img.height * k, ox = (W - w) / 2, oy = (H - h) / 2;
  E.view = { k, ox, oy };
  const cv = $('#ed-canvas'), dpr = window.devicePixelRatio || 1;
  cv.width = W * dpr; cv.height = H * dpr; cv.style.width = W + 'px'; cv.style.height = H + 'px';
  const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H); g.drawImage(pg.img, ox, oy, w, h);
  const svg = $('#ed-svg'); svg.setAttribute('width', W); svg.setAttribute('height', H);
  const P = pg.quad.map(p => [ox + p[0] * k, oy + p[1] * k]);
  const acc = getComputedStyle(document.documentElement).getPropertyValue('--acc').trim() || '#5B5BF6';
  svg.innerHTML = `<path d="M0 0H${W}V${H}H0Z M${P.map(p => p.join(' ')).join(' L')}Z" fill="rgba(0,0,0,.5)" fill-rule="evenodd"/>
    <polygon points="${P.map(p => p.join(',')).join(' ')}" fill="none" stroke="${acc}" stroke-width="2.5"/>` +
    P.map((p, i) => `<circle class="handle" data-h="${i}" cx="${p[0]}" cy="${p[1]}" r="16"/>`).join('');
  $('#ed-title').textContent = `Страница ${E.cur + 1} из ${E.pages.length}`;
  document.querySelectorAll('#ed-filter button').forEach(b => b.classList.toggle('on', b.dataset.f === pg.filter));
  renderEdPages();
}
function renderEdPages() {
  $('#ed-pages').innerHTML = E.pages.map((p, i) => `<img src="${p.thumb || ''}" class="${i === E.cur ? 'on' : ''}" data-p="${i}">`).join('');
  $('#ed-pages').querySelectorAll('img').forEach(im => im.onclick = async () => {
    const i = +im.dataset.p;
    if (i === E.cur && E.pages.length > 1) {
      if (await ask('Удалить страницу?', `Страница ${i + 1} не попадёт в документ.`, 'Удалить', true)) { E.pages.splice(i, 1); E.cur = Math.max(0, i - 1); drawEditor(); }
      return;
    }
    E.cur = i; drawEditor();
  });
}
let thumbT;
function updateThumb(pg) {
  clearTimeout(thumbT);
  thumbT = setTimeout(() => { pg.thumb = Scan.render(pg.img, pg.quad, pg.filter, pg.rot, 260).toDataURL('image/jpeg', 0.7); renderEdPages(); }, 120);
}
function editorDrag() {
  const st = $('#ed-stage');
  let h = -1;
  st.addEventListener('pointerdown', e => {
    const pg = E.pages[E.cur]; if (!pg) return;
    const r = st.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top, v = E.view;
    let best = 1e9;
    pg.quad.forEach((p, i) => { const d = Math.hypot(v.ox + p[0] * v.k - x, v.oy + p[1] * v.k - y); if (d < best) { best = d; h = i; } });
    if (best > 48) h = -1; else { st.setPointerCapture(e.pointerId); hap('tick'); }
  });
  st.addEventListener('pointermove', e => {
    if (h < 0) return;
    const pg = E.pages[E.cur], r = st.getBoundingClientRect(), v = E.view;
    const x = Math.max(0, Math.min(pg.img.width, (e.clientX - r.left - v.ox) / v.k)), y = Math.max(0, Math.min(pg.img.height, (e.clientY - r.top - v.oy) / v.k));
    pg.quad[h] = [x, y]; drawEditor();
  });
  const up = () => { if (h >= 0) { updateThumb(E.pages[E.cur]); h = -1; } };
  st.addEventListener('pointerup', up); st.addEventListener('pointercancel', up);
}
async function editorDone() {
  if (!E.pages.length) return;
  const items = [], ts = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, '');
  for (let i = 0; i < E.pages.length; i++) {
    busy(`Обработка страницы ${i + 1} из ${E.pages.length}…`, i / E.pages.length);
    await new Promise(r => setTimeout(r, 30));
    const p = E.pages[i];
    const url = Scan.render(p.img, p.quad, p.filter, p.rot, 2000).toDataURL('image/jpeg', 0.9);
    items.push(JSON.parse(N.saveData(url, `Документ_${ts}_${i + 1}.jpg`)));
  }
  busy(false);
  const gray = E.pages.every(p => p.filter === 'bw' || p.filter === 'gray');
  closeEditor();
  openSend(items, { title: 'Документ', template: 'a4', gray, action: online() ? pref('defAction', 'print') : 'local' });
}

// ------------------------------------------------------------------ события от системы
App.onShared = items => { if (items && items.length) openSend(items, { title: 'Поделились с PrintStudio' }); };
App.onSharedText = async text => {
  const m = String(text).match(/https?:\/\/\S+/);
  if (!m) { toast('Можно отправлять фото, PDF, документы и ссылки на страницы'); return; }
  if (!await ask('Напечатать веб-страницу?', m[0], 'Напечатать')) return;
  printLink(m[0]);
};
App.onPairLink = async o => { if (o.host && o.token) pairManual(o.host, o.port || 8765, o.token); };
App.refresh = async name => {
  hap('tick');
  if (name === 'home') { await connect(); refreshHome(); }
  else if (name === 'base') await loadBase(baseDir);
  else if (name === 'queue') await loadQueue();
};
App.back = () => {
  if ($('#busy').classList.contains('on')) return true;
  if ($('#done').classList.contains('on')) { $('#done').click(); return true; }
  if ($('#onb').classList.contains('on')) { App._onb && App._onb(); return true; }
  if ($('#modal').classList.contains('on')) { closeModal(); return true; }
  if ($('#fab-menu').classList.contains('on')) { closeFab(); return true; }
  if ($('#editor').classList.contains('on')) { closeEditor(); return true; }
  if ($('#send').classList.contains('on')) { closeSend(); return true; }
  if (selecting) { setSelecting(false); return true; }
  if (tab === 'base' && $('#b-search').value) { $('#b-search').value = ''; renderBase(); return true; }
  if (tab === 'base' && baseDir) { loadBase(baseDir.split('/').slice(0, -1).join('/')); return true; }
  if (tab !== 'home') { go('home'); return true; }
  return false;
};

// ------------------------------------------------------------------ запуск
function init() {
  applyMotion(); applyTheme(); applyIcons(); applyArt(); initSettings(); greet();
  document.querySelectorAll('.tabs button[data-tab]').forEach(b => b.onclick = () => go(b.dataset.tab));
  $('#fab').onclick = openFab;
  $('#fab-menu').onclick = e => { if (e.target.id === 'fab-menu' || e.target.classList.contains('fab-items')) closeFab(); };
  document.querySelectorAll('#fab-menu [data-act]').forEach(b => b.onclick = () => { hap('tap'); closeFab(true); doAction(b.dataset.act); });
  document.querySelectorAll('.tile').forEach(t => t.onclick = () => doAction(t.dataset.act));
  document.querySelectorAll('#quick [data-q]').forEach(b => b.onclick = () => {
    hap('tap'); const q = b.dataset.q;
    if (q === 'link') printLink(); else if (q === 'qr') scanQr(); else if (q === 'queue') printQueue();
  });
  $('#rec-clear').onclick = async () => { if (await ask('Очистить историю?', 'Список отправленных станет пустым.', 'Очистить', true)) { setPref('recent', []); renderRecent(); } };
  $('#h-refresh').onclick = async () => { const b = $('#h-refresh'); b.classList.add('spin'); hap('tap'); await connect(); b.classList.remove('spin'); };
  $('#b-upload').onclick = async () => { hap('tap'); const it = await call('pick', 'files'); if (it && it.length) openSend(it, { dir: baseDir || FROM_PHONE, action: 'base' }); };
  $('#b-view').onclick = () => {
    hap('tick');
    const v = pref('baseView', 'grid') === 'grid' ? 'list' : 'grid'; setPref('baseView', v);
    $('#b-view').innerHTML = icon(v === 'grid' ? 'list' : 'grid');
    $('#b-grid').classList.toggle('as-list', v === 'list'); renderBase();
  };
  $('#b-view').innerHTML = icon(pref('baseView', 'grid') === 'grid' ? 'list' : 'grid');
  $('#b-search').oninput = () => renderBase();
  $('#b-sort').onclick = sortMenu;
  $('#q-refresh').onclick = () => { hap('tap'); loadQueue(); };
  $('#q-print').onclick = printQueue;
  document.querySelectorAll('[data-close="send"]').forEach(b => b.onclick = closeSend);
  $('#send').onclick = e => { if (e.target.id === 'send') closeSend(); };
  $('#send-go').onclick = sendGo;
  const bump = () => { const e = $('#cp'); e.textContent = S.copies; e.classList.remove('bump'); void e.offsetWidth; e.classList.add('bump'); hap('tick'); };
  $('#cp-minus').onclick = () => { if (!S) return; S.copies = Math.max(1, S.copies - 1); bump(); };
  $('#cp-plus').onclick = () => { if (!S) return; S.copies = Math.min(50, S.copies + 1); bump(); };
  $('#send-gray').onchange = e => { if (S) S.gray = e.target.checked; hap('tick'); };
  $('#selbar').querySelectorAll('[data-sel]').forEach(b => b.onclick = () => {
    hap('tap');
    const a = b.dataset.sel;
    if (a === 'cancel') { setSelecting(false); return; }
    selAction(a, [...selected].map(i => baseData.files[i]));
  });
  $('#ed-close').onclick = closeEditor;
  $('#ed-rot').onclick = () => { const p = E.pages[E.cur]; if (p) { hap('tick'); p.rot = (p.rot + 90) % 360; updateThumb(p); toast('Поворот: ' + p.rot + '°'); } };
  $('#ed-more').onclick = () => capturePage();
  $('#ed-done').onclick = editorDone;
  document.querySelectorAll('#ed-filter button').forEach(b => b.onclick = () => {
    const p = E.pages[E.cur]; if (!p) return; hap('tick'); p.filter = E.filter = b.dataset.f; drawEditor(); updateThumb(p);
  });
  editorDrag();
  window.addEventListener('resize', () => { if ($('#editor').classList.contains('on')) drawEditor(); FX.segFix(); });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if (pref('theme', 'auto') === 'auto') applyTheme(); });
  renderPc(); renderRecent();
  N.ready();
  FX.splash().then(() => {
    if (!pref('onb', false)) showOnboarding();
    else if (!pc) setTimeout(findPc, 300);
  });
  if (pc) connect();
  setInterval(() => { if (pc && document.visibilityState === 'visible' && !$('#busy').classList.contains('on')) connect(true); }, 60000);
  setInterval(greet, 60000);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && pc && state !== 'on') connect(true); });
}
init();
