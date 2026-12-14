// PrintStudio для Android — интерфейс. Native (Kotlin) даёт файлы, камеру, сеть и печать; ПК — общую базу и принтер.
const N = window.Native;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const enc = encodeURIComponent;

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
const FROM_PHONE = 'С телефона';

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
  if (r.status !== 200) throw new Error(j.error || 'Ошибка ' + r.status);
  return j;
}

// ------------------------------------------------------------------ мелочи интерфейса
let toastT;
function toast(t) { const e = $('#toast'); e.textContent = t; e.classList.toggle('high', selecting); e.classList.add('on'); clearTimeout(toastT); toastT = setTimeout(() => e.classList.remove('on'), 2600); }
function busy(text, frac) {
  const b = $('#busy');
  if (text === false) { b.classList.remove('on'); return; }
  b.classList.add('on'); $('#busy-text').textContent = text;
  $('#busy .bar').classList.toggle('on', frac != null); if (frac != null) $('#busy-bar').style.width = (frac * 100) + '%';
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
function choose(title, items) {     // items: [{id, icon, label, sub, danger}]
  return new Promise(res => {
    const b = modal(`<h3>${esc(title)}</h3>` + items.map(i =>
      `<button class="choice ${i.danger ? 'danger' : ''}" data-id="${i.id}">${icon(i.icon)}<div>${esc(i.label)}${i.sub ? `<small>${esc(i.sub)}</small>` : ''}</div></button>`).join(''), () => res(null));
    b.querySelectorAll('.choice').forEach(c => c.onclick = () => { $('#modal')._close = null; closeModal(); res(c.dataset.id); });
  });
}
const fmtSize = n => n < 0 ? '' : n < 1024 ? n + ' Б' : n < 1048576 ? (n / 1024).toFixed(0) + ' КБ' : (n / 1048576).toFixed(1) + ' МБ';
const plural = (n, a, b, c) => { const m = n % 10, h = n % 100; return n + ' ' + (m === 1 && h !== 11 ? a : m >= 2 && m <= 4 && (h < 10 || h >= 20) ? b : c); };

// ------------------------------------------------------------------ вкладки
let tab = 'home';
function go(t) {
  tab = t;
  document.querySelectorAll('.screen').forEach(s => s.classList.toggle('active', s.id === 's-' + t));
  document.querySelectorAll('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === t));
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

function inkBars(ink) {
  const col = { K: '#16181D', C: '#12A4C9', M: '#D1307A', Y: '#E3B400' };
  return `<div class="inks">${['K', 'C', 'M', 'Y'].filter(k => ink && ink[k] != null).map(k =>
    `<div class="ink"><i style="height:${Math.max(4, ink[k])}%;background:${col[k]}"></i><b>${k} ${ink[k]}%</b></div>`).join('')}</div>`;
}
function renderPc() {
  const c = $('#pc-card');
  let h;
  if (state === 'none') {
    h = `<div class="pc-row"><div class="pc-ic off">${icon('pc')}</div><div><div class="pc-name">Компьютер не подключён</div>
      <div class="pc-sub">Подключите PrintStudio на ПК: общая база и печать на принтере. Без него можно печатать прямо с телефона.</div></div></div>
      <button class="btn primary" id="pc-find">${icon('wifi')}Найти компьютер</button>`;
  } else if (state === 'wait') {
    h = `<div class="pc-row"><div class="pc-ic">${icon('pc')}</div><div><div class="pc-name">${esc(pc.name)}</div><div class="pc-sub"><span class="dot wait"></span>Подключаюсь…</div></div></div>`;
  } else if (state === 'on') {
    const q = info.queue ? ` · в очереди ${info.queue}` : '';
    h = `<div class="pc-row"><div class="pc-ic">${icon('pc')}</div><div><div class="pc-name">${esc(info.name || pc.name)}</div>
      <div class="pc-sub"><span class="dot"></span>${esc(info.printer || 'принтер не выбран')}${q}</div></div></div>` + inkBars(info.ink) +
      (info.print ? '' : `<div class="pc-sub">Печать с телефона выключена в программе на ПК — файлы будут только сохраняться в базу.</div>`);
  } else if (state === 'auth') {
    h = `<div class="pc-row"><div class="pc-ic off">${icon('pc')}</div><div><div class="pc-name">${esc(pc.name)}</div>
      <div class="pc-sub"><span class="dot off"></span>Компьютер не узнаёт телефон — подключите заново</div></div></div>
      <button class="btn primary" id="pc-find">${icon('wifi')}Подключить заново</button>`;
  } else {
    h = `<div class="pc-row"><div class="pc-ic off">${icon('pc')}</div><div><div class="pc-name">${esc(pc.name)}</div>
      <div class="pc-sub"><span class="dot off"></span>Не в сети. Проверьте, что телефон в той же сети Wi-Fi, а PrintStudio на компьютере запущена.</div></div></div>
      <div class="btns" style="margin-top:0"><button class="btn" id="pc-retry">${icon('refresh')}Повторить</button><button class="btn" id="pc-find">${icon('wifi')}Найти</button></div>`;
  }
  c.innerHTML = h;
  const f = c.querySelector('#pc-find'); if (f) f.onclick = () => findPc();
  const r = c.querySelector('#pc-retry'); if (r) r.onclick = () => connect();
  const badge = $('#q-badge'); const n = online() ? info.queue : 0;
  badge.textContent = n; badge.classList.toggle('on', !!n);
}

async function findPc() {
  let cancelled = false;
  modal(`<h3>Поиск компьютера</h3><p>Ищу PrintStudio в вашей сети Wi-Fi…</p><div class="spin"></div>`, () => cancelled = true);
  const list = await call('discover');
  if (cancelled) return;
  if (!list || !list.length) {
    const b = modal(`<h3>Компьютер не найден</h3><p>Чаще всего Windows не пускает телефон к программе. На компьютере в PrintStudio откройте
      «Удалённая печать» → <b>«Телефон не находит компьютер?»</b> → «Исправить автоматически».</p>
      <p>Ещё проверьте: телефон в той же сети Wi-Fi (не гостевой), VPN на телефоне выключен.</p>
      <p>Можно ввести адрес компьютера вручную — он показан в том же окне.</p>
      <div class="btns"><button class="btn" id="f-man">Ввести адрес</button><button class="btn primary" id="f-again">Искать ещё</button></div>`);
    b.querySelector('#f-again').onclick = () => findPc();
    b.querySelector('#f-man').onclick = () => { closeModal(); go('set'); };
    return;
  }
  const b = modal(`<h3>Найдены компьютеры</h3><p>Выберите свой — на компьютере появится вопрос, нажмите там «Да».</p>` +
    list.map((x, i) => `<button class="choice" data-i="${i}">${icon('pc')}<div>${esc(x.name)}<small>${esc(x.ip)} · PrintStudio ${esc(x.version || '')}</small></div></button>`).join(''));
  b.querySelectorAll('.choice').forEach(el => el.onclick = () => pairWith(list[+el.dataset.i]));
}

async function pairWith(x) {
  modal(`<h3>Подтвердите на компьютере</h3><p>На экране компьютера «${esc(x.name)}» появилось окно «Подключить телефон» — нажмите <b>«Да»</b>.</p><div class="spin"></div>`);
  const r = await call('http', 'POST', `http://${x.ip}:${x.port}/api/pair`, '', JSON.stringify({ device: N.device() }), 95000);
  let j = {}; try { j = JSON.parse(r.body || '{}'); } catch (e) { }
  if (r.status === 200 && j.token) {
    pc = { host: x.ip, port: x.port, token: j.token, name: j.name || x.name }; setPref('pc', pc);
    closeModal(); toast('Компьютер подключён ✓'); await connect(); refreshHome();
  } else {
    modal(`<h3>Не подключено</h3><p>${esc(j.error || (r.status ? 'Ошибка ' + r.status : 'Нет ответа от компьютера'))}</p><div class="btns"><button class="btn primary" id="p-ok">Понятно</button></div>`)
      .querySelector('#p-ok').onclick = closeModal;
  }
}

async function pairManual(host, port, token) {
  busy('Проверяю…');
  const r = await call('http', 'GET', `http://${host}:${port}/api/info`, token, '', 5000);
  busy(false);
  if (r.status === 200) {
    const j = JSON.parse(r.body);
    pc = { host, port: +port, token, name: j.name }; setPref('pc', pc);
    toast('Компьютер подключён ✓'); await connect(); go('home'); return true;
  }
  toast(r.status === 403 ? 'Неверный код' : 'Компьютер не отвечает по этому адресу');
  return false;
}

// ------------------------------------------------------------------ главная
function refreshHome() { renderRecent(); }
function addRecent(name, n, action, ok) {
  const r = pref('recent', []);
  r.unshift({ name, n, action, ok, t: Date.now() }); setPref('recent', r.slice(0, 8)); renderRecent();
}
function renderRecent() {
  const r = pref('recent', []);
  const what = { print: 'напечатано на ПК', queue: 'в очереди на ПК', base: 'в общей базе', local: 'печать с телефона' };
  $('#recent').innerHTML = r.length ? r.map(x => {
    const d = new Date(x.t), t = d.toLocaleDateString('ru', { day: 'numeric', month: 'short' }) + ', ' + d.toLocaleTimeString('ru', { hour: '2-digit', minute: '2-digit' });
    return `<div class="rec">${icon(x.action === 'local' ? 'phone' : x.action === 'base' ? 'folder' : 'printer')}<div><b>${esc(x.name)}${x.n > 1 ? ` и ещё ${x.n - 1}` : ''}</b>
      <small>${x.ok ? what[x.action] : 'не отправлено'} · ${t}</small></div></div>`;
  }).join('') : `<div class="empty">Здесь появятся отправленные фото и документы.<br>Можно делиться прямо из Галереи: «Поделиться» → PrintStudio.</div>`;
}

async function pickAndSend(kind) {
  const items = await call('pick', kind);
  if (items && items.length) openSend(items, {});
}
async function photoAndSend() {
  const items = await call('camera');
  if (items && items.length) openSend(items, { template: '10x15' });
}

// ------------------------------------------------------------------ лист отправки
let S = null;     // {items | remote, dir, action, template, copies, gray}
function openSend(items, o) {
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
  renderSend(); $('#send').classList.add('on');
}
function closeSend() { $('#send').classList.remove('on'); S = null; }
function renderSend() {
  const box = $('#send-thumbs');
  box.innerHTML = '';
  const list = S.remote || S.items;
  list.forEach((it, i) => {
    const d = document.createElement('div'); d.className = 'th';
    if (S.remote) {
      d.innerHTML = it.kind === 'image' || it.kind === 'pdf' ? `<img src="${thumbUrl(it.path)}" onerror="this.replaceWith(document.createRange().createContextualFragment(icon('doc')))">` : icon('doc');
      d.insertAdjacentHTML('beforeend', `<span class="nm">${esc(it.name)}</span>`);
    } else {
      d.innerHTML = `${icon(it.kind === 'image' ? 'image' : 'doc')}<span class="nm">${esc(it.name)}</span><button class="x">${icon('x')}</button><i class="prog"></i>`;
      if (it.kind !== 'doc') call('thumb', it.id, 240).then(u => { if (u) d.insertAdjacentHTML('afterbegin', `<img src="${u}" class="pg">`); });
      d.querySelector('.x').onclick = () => { S.items.splice(i, 1); N.forget(it.id); if (!S.items.length) closeSend(); else renderSend(); };
    }
    box.appendChild(d);
  });
  if (!S.remote) {
    const a = document.createElement('button'); a.className = 'th add'; a.innerHTML = icon('plus');
    a.onclick = async () => { const more = await call('pick', 'files'); if (more && more.length) { S.items.push(...more); renderSend(); } };
    box.appendChild(a);
  }
  // действия
  const acts = ACTIONS.filter(a => !(S.remote && a.id === 'base'));
  $('#send-action').innerHTML = acts.map(a => `<button data-a="${a.id}" class="${S.action === a.id ? 'on' : ''}" ${a.pc && !online() ? 'disabled' : ''}>${a.label}</button>`).join('');
  $('#send-action').querySelectorAll('button').forEach(b => b.onclick = () => { S.action = b.dataset.a; renderSend(); });
  $('#send-dir').textContent = S.action === 'local' ? 'Откроется печать Android: выберите принтер Canon (через Canon PRINT или встроенную службу печати).'
    : !online() ? 'Компьютер не в сети — доступна только печать с телефона.'
    : S.remote ? '' : `Файлы сохранятся в общую базу, папка «${S.dir}».`;
  $('#send-print-opts').style.display = S.action === 'base' ? 'none' : '';
  const tpls = TPLS.filter(t => !(t.pcOnly && S.action === 'local'));
  if (!tpls.find(t => t.id === S.template)) S.template = 'a4';
  $('#send-tpl').innerHTML = tpls.map(t => `<button data-t="${t.id}" class="${S.template === t.id ? 'on' : ''}">${t.label}</button>`).join('');
  $('#send-tpl').querySelectorAll('button').forEach(b => b.onclick = () => { S.template = b.dataset.t; renderSend(); });
  $('#cp').textContent = S.copies; $('#send-gray').checked = S.gray;
  const n = list.length;
  $('#send-go').textContent = (ACTIONS.find(a => a.id === S.action) || ACTIONS[0]).go + (n > 1 ? ` (${n})` : '');
}
function thumbUrl(path) { return `${base()}/api/thumb?f=${enc(path)}&t=${enc(pc.token)}&s=300`; }

async function sendGo() {
  const s = S;
  const list = s.remote || s.items;
  if (!list.length) return;
  const opts = { template: s.template, copies: s.copies, gray: s.gray };
  const name = list[0].name;
  if (s.action === 'local') {
    let ids = s.items.map(i => i.id);
    if (s.remote) {                                     // из базы: сначала скачать на телефон
      ids = [];
      for (let k = 0; k < s.remote.length; k++) {
        busy(`Скачиваю ${k + 1} из ${s.remote.length}…`);
        const r = await call('download', base(), pc.token, s.remote[k].path, s.remote[k].name);
        if (r.ok) ids.push(r.item.id); else { busy(false); toast('Не удалось скачать: ' + r.error); return; }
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
      if (r.errors.length) toast('Не отправлено: ' + r.errors.join('; '));
      paths = r.paths;
    }
    if (s.action !== 'base') {
      busy('Отправляю на печать…');
      await api('POST', 'print', { files: paths, action: s.action, ...opts });
    }
    busy(false); closeSend();
    toast(s.action === 'print' ? 'Отправлено на печать ✓' : s.action === 'queue' ? 'Добавлено в очередь ✓' : 'Сохранено в общую базу ✓');
    addRecent(name, list.length, s.action, true);
    if (s.action !== 'base') setTimeout(() => connect(true), 1500);
    if (tab === 'base') loadBase(baseDir);
  } catch (e) {
    busy(false);
    if (e.net) { state = 'off'; renderPc(); renderSend(); }
    modal(`<h3>Не получилось</h3><p>${esc(e.message)}</p><div class="btns"><button class="btn primary" id="e-ok">Понятно</button></div>`).querySelector('#e-ok').onclick = closeModal;
  }
}

// ------------------------------------------------------------------ общая база
let baseDir = '', baseData = null, selecting = false;
const selected = new Set();
async function loadBase(dir) {
  const grid = $('#b-grid');
  if (!online()) {
    await connect(true);
    if (!online()) {
      $('#crumbs').innerHTML = '';
      grid.innerHTML = `<div class="empty" style="grid-column:1/-1">${pc ? 'Компьютер не в сети — база недоступна.' : 'Сначала подключите компьютер на «Главной».'}</div>`;
      return;
    }
  }
  try {
    baseData = await api('GET', 'list?dir=' + enc(dir || ''));
    baseDir = baseData.dir;
  } catch (e) {
    if (dir) return loadBase('');
    grid.innerHTML = `<div class="empty" style="grid-column:1/-1">${esc(e.message)}</div>`; return;
  }
  setSelecting(false);
  // хлебные крошки
  const parts = baseDir ? baseDir.split('/') : [];
  $('#crumbs').innerHTML = `<button data-d="">${esc(info?.base || 'База')}</button>` + parts.map((p, i) =>
    `<span>›</span><button data-d="${esc(parts.slice(0, i + 1).join('/'))}">${esc(p)}</button>`).join('');
  $('#crumbs').querySelectorAll('button').forEach(b => b.onclick = () => loadBase(b.dataset.d));
  const cells = [];
  for (const d of baseData.dirs) cells.push(`<div class="cell dir" data-dir="${esc(d.path)}"><div class="pic">${icon('folder')}</div><div class="nm">${esc(d.name)}<span class="sz">${plural(d.count, 'файл', 'файла', 'файлов')}</span></div></div>`);
  baseData.files.forEach((f, i) => cells.push(`<div class="cell" data-f="${i}"><div class="pic">${f.kind === 'image' || f.kind === 'pdf'
    ? `<img loading="lazy" src="${thumbUrl(f.path)}" onerror="this.outerHTML=icon('doc')">` : icon('doc')}</div>
    <div class="nm">${esc(f.name)}<span class="sz">${fmtSize(f.size)}</span></div><i class="tick"></i></div>`));
  grid.innerHTML = cells.length ? cells.join('') : `<div class="empty" style="grid-column:1/-1">Папка пуста.<br>Нажмите «+», чтобы добавить файлы с телефона.</div>`;
  grid.querySelectorAll('.cell').forEach(el => {
    let t = null, long = false;
    el.addEventListener('pointerdown', () => { long = false; t = setTimeout(() => { long = true; if (el.dataset.f != null) { setSelecting(true); toggleSel(el); } }, 480); });
    ['pointerup', 'pointerleave', 'pointercancel'].forEach(ev => el.addEventListener(ev, () => clearTimeout(t)));
    el.addEventListener('contextmenu', e => e.preventDefault());
    el.onclick = () => {
      if (long) return;
      if (el.dataset.dir != null) { loadBase(el.dataset.dir); return; }
      if (selecting) toggleSel(el); else fileMenu(baseData.files[+el.dataset.f]);
    };
  });
}
function setSelecting(on) {
  selecting = on; selected.clear();
  $('#b-grid').classList.toggle('selecting', on);
  document.querySelectorAll('.cell.sel').forEach(c => c.classList.remove('sel'));
  $('#selbar').classList.toggle('on', on); $('#sel-n').textContent = 0;
}
function toggleSel(el) {
  const i = +el.dataset.f;
  if (selected.has(i)) selected.delete(i); else selected.add(i);
  el.classList.toggle('sel', selected.has(i));
  $('#sel-n').textContent = selected.size;
  if (!selected.size) setSelecting(false);
}
async function fileMenu(f) {
  const id = await choose(f.name, [
    { id: 'print', icon: 'printer', label: 'Напечатать на ПК', sub: 'выбрать формат, копии, ч/б' },
    { id: 'local', icon: 'phone', label: 'Печать с телефона', sub: 'через службу печати Android' },
    { id: 'open', icon: 'image', label: 'Открыть на телефоне' },
    { id: 'download', icon: 'download', label: 'Скачать в «Загрузки»' },
    { id: 'delete', icon: 'trash', label: 'Удалить из базы', danger: true },
  ]);
  if (id) selAction(id, [f]);
}
async function selAction(id, files) {
  if (!files.length) return;
  if (id === 'print' || id === 'queue' || id === 'local') {
    openSend(null, { remote: files, action: id, template: files.every(f => f.kind === 'image') ? pref('defTpl', 'a4') : 'a4' });
  } else if (id === 'download' || id === 'open') {
    let last = null;
    for (let k = 0; k < files.length; k++) {
      busy(`Скачиваю ${k + 1} из ${files.length}…`);
      const r = await call('download', base(), pc.token, files[k].path, files[k].name);
      if (!r.ok) { busy(false); toast('Ошибка: ' + r.error); return; }
      last = r.item;
    }
    busy(false);
    if (id === 'open' && last) N.openItem(last.id); else toast(`Сохранено в «Загрузки/PrintStudio»: ${files.length}`);
  } else if (id === 'delete') {
    if (!await ask('Удалить из базы?', files.length === 1 ? files[0].name : plural(files.length, 'файл', 'файла', 'файлов') + ' удалятся с компьютера.', 'Удалить', true)) return;
    try { await api('POST', 'delete', { files: files.map(f => f.path) }); toast('Удалено'); } catch (e) { toast(e.message); }
    loadBase(baseDir);
  }
  setSelecting(false);
}

// ------------------------------------------------------------------ очередь
async function loadQueue() {
  const box = $('#q-list');
  if (!online()) await connect(true);
  if (!online()) { box.innerHTML = `<div class="empty">Компьютер не в сети.</div>`; $('#q-print').disabled = true; return; }
  try {
    const q = await api('GET', 'queue');
    info.queue = q.jobs.length; renderPc();
    $('#q-print').disabled = !q.jobs.some(j => !j.duplex);
    box.innerHTML = q.jobs.length ? q.jobs.map(j => `<div class="job">${icon('file')}<div><b>${esc(j.title)}</b>
      <small>${plural(j.pages, 'лист', 'листа', 'листов')}${j.copies > 1 ? ' × ' + j.copies : ''}</small></div>${j.duplex ? '<span class="tag">двусторонняя</span>' : ''}</div>`).join('')
      : `<div class="empty">Очередь пуста.<br>Отправляйте файлы «В очередь», чтобы напечатать всё разом.</div>`;
  } catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}

// ------------------------------------------------------------------ настройки
function renderSettings() {
  const c = $('#set-pc');
  c.innerHTML = pc ? `<h3>Компьютер</h3><div class="pc-row"><div class="pc-ic">${icon('pc')}</div><div><div class="pc-name">${esc(pc.name)}</div>
    <div class="pc-sub">${esc(pc.host)}:${esc(pc.port)} · ${online() ? '<span class="dot"></span>в сети' : '<span class="dot off"></span>не в сети'}</div></div></div>
    <div class="btns"><button class="btn" id="s-find">${icon('wifi')}Найти заново</button><button class="btn danger" id="s-forget">Отключить</button></div>`
    : `<h3>Компьютер</h3><p class="muted">Не подключён.</p><button class="btn primary wide" id="s-find">${icon('wifi')}Найти компьютер</button>`;
  c.querySelector('#s-find').onclick = () => findPc();
  const fg = c.querySelector('#s-forget');
  if (fg) fg.onclick = async () => { if (await ask('Отключить компьютер?', 'Телефон забудет компьютер. Подключить снова можно в любой момент.', 'Отключить', true)) { pc = null; setPref('pc', null); info = null; state = 'none'; renderPc(); renderSettings(); } };
  if (pc) { $('#m-host').value = pc.host; $('#m-port').value = pc.port; }
}
function initSettings() {
  $('#d-action').innerHTML = ACTIONS.map(a => `<option value="${a.id}">${a.label}</option>`).join('');
  $('#d-tpl').innerHTML = TPLS.filter(t => !t.pcOnly).map(t => `<option value="${t.id}">${t.label}</option>`).join('');
  $('#d-action').value = pref('defAction', 'print'); $('#d-tpl').value = pref('defTpl', 'a4'); $('#d-theme').value = pref('theme', 'auto');
  $('#d-action').onchange = e => setPref('defAction', e.target.value);
  $('#d-tpl').onchange = e => setPref('defTpl', e.target.value);
  $('#d-theme').onchange = e => { setPref('theme', e.target.value); applyTheme(); };
  $('#m-go').onclick = () => {
    const h = $('#m-host').value.trim(), p = $('#m-port').value.trim() || '8765', t = $('#m-code').value.trim();
    if (!h) { toast('Введите адрес компьютера'); return; }
    if (t) pairManual(h, p, t);
    else pairWith({ ip: h, port: +p, name: h });       // без кода — подтверждение на компьютере
  };
  $('#ver').textContent = 'Версия ' + (N.version() || '1.0');
}
function applyTheme() {
  const t = pref('theme', 'auto');
  const pt = (t === 'pc' && info && info.theme) ? info.theme : null;      // тема и цвет — как в PrintStudio на ПК
  const dark = pt ? !!pt.dark : (t === 'dark' || (t !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches));
  const root = document.documentElement;
  root.classList.toggle('dark', dark);
  if (pt && /^#[0-9a-fA-F]{6}$/.test(pt.accent || '')) {
    root.style.setProperty('--acc', pt.accent);
    root.style.setProperty('--acc2', pt.accent + (dark ? '33' : '1f'));
  } else { root.style.removeProperty('--acc'); root.style.removeProperty('--acc2'); }
}

// ------------------------------------------------------------------ документ с камеры
const E = { pages: [], cur: 0, filter: 'bw', view: null };
async function openEditor() {
  E.pages = []; E.cur = 0;
  $('#editor').classList.add('on');
  const ok = await capturePage();
  if (!ok) closeEditor();
}
function closeEditor() { $('#editor').classList.remove('on'); E.pages = []; }
async function capturePage() {
  const items = await call('camera');
  if (!items || !items.length) return false;
  busy('Ищу лист…');
  const url = await call('imageData', items[0].id, 2200);
  N.forget(items[0].id);
  if (!url) { busy(false); toast('Не удалось открыть снимок'); return false; }
  const img = new Image();
  await new Promise(r => { img.onload = r; img.onerror = r; img.src = url; });
  const pg = { img, quad: Scan.detect(img), rot: 0, filter: E.filter, thumb: '' };
  E.pages.push(pg); E.cur = E.pages.length - 1;
  busy(false);
  drawEditor(); updateThumb(pg);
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
  svg.innerHTML = `<path d="M0 0H${W}V${H}H0Z M${P.map(p => p.join(' ')).join(' L')}Z" fill="rgba(0,0,0,.45)" fill-rule="evenodd"/>
    <polygon points="${P.map(p => p.join(',')).join(' ')}" fill="none" stroke="#2F6FED" stroke-width="2.5"/>` +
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
    if (best > 48) h = -1; else st.setPointerCapture(e.pointerId);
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
  if (!online()) await connect(true);
  if (!online()) { toast('Чтобы напечатать страницу, нужен компьютер в сети'); return; }
  if (!await ask('Напечатать веб-страницу?', m[0], 'Напечатать')) return;
  try { await api('POST', 'print', { url: m[0], action: 'print' }); toast('Страница отправлена на печать ✓'); addRecent(m[0], 1, 'print', true); }
  catch (e) { toast(e.message); }
};
App.onPairLink = async o => { if (o.host && o.token) pairManual(o.host, o.port || 8765, o.token); };
App.back = () => {
  if ($('#busy').classList.contains('on')) return true;
  if ($('#modal').classList.contains('on')) { closeModal(); return true; }
  if ($('#editor').classList.contains('on')) { closeEditor(); return true; }
  if ($('#send').classList.contains('on')) { closeSend(); return true; }
  if (selecting) { setSelecting(false); return true; }
  if (tab === 'base' && baseDir) { loadBase(baseDir.split('/').slice(0, -1).join('/')); return true; }
  if (tab !== 'home') { go('home'); return true; }
  return false;
};

// ------------------------------------------------------------------ запуск
function init() {
  applyTheme(); applyIcons(); initSettings();
  document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => go(b.dataset.tab));
  document.querySelectorAll('.tile').forEach(t => t.onclick = () => {
    const a = t.dataset.act;
    if (a === 'gallery') pickAndSend('images'); else if (a === 'files') pickAndSend('files');
    else if (a === 'scan') openEditor(); else if (a === 'photo') photoAndSend();
  });
  $('#h-refresh').onclick = () => connect();
  $('#b-refresh').onclick = () => loadBase(baseDir);
  $('#b-upload').onclick = async () => { const it = await call('pick', 'files'); if (it && it.length) openSend(it, { dir: baseDir || FROM_PHONE, action: 'base' }); };
  $('#q-refresh').onclick = () => loadQueue();
  $('#q-print').onclick = async () => { try { await api('POST', 'queue/print'); toast('Печатаю очередь ✓'); setTimeout(loadQueue, 2500); } catch (e) { toast(e.message); } };
  document.querySelectorAll('[data-close="send"]').forEach(b => b.onclick = closeSend);
  $('#send').onclick = e => { if (e.target.id === 'send') closeSend(); };
  $('#send-go').onclick = sendGo;
  $('#cp-minus').onclick = () => { S.copies = Math.max(1, S.copies - 1); $('#cp').textContent = S.copies; };
  $('#cp-plus').onclick = () => { S.copies = Math.min(50, S.copies + 1); $('#cp').textContent = S.copies; };
  $('#send-gray').onchange = e => { S.gray = e.target.checked; };
  $('#selbar').querySelectorAll('[data-sel]').forEach(b => b.onclick = () => {
    const a = b.dataset.sel;
    if (a === 'cancel') { setSelecting(false); return; }
    selAction(a, [...selected].map(i => baseData.files[i]));
  });
  $('#ed-close').onclick = closeEditor;
  $('#ed-rot').onclick = () => { const p = E.pages[E.cur]; if (p) { p.rot = (p.rot + 90) % 360; updateThumb(p); toast('Поворот: ' + p.rot + '°'); } };
  $('#ed-more').onclick = () => capturePage();
  $('#ed-done').onclick = editorDone;
  document.querySelectorAll('#ed-filter button').forEach(b => b.onclick = () => {
    const p = E.pages[E.cur]; if (!p) return; p.filter = E.filter = b.dataset.f; drawEditor(); updateThumb(p);
  });
  editorDrag();
  window.addEventListener('resize', () => { if ($('#editor').classList.contains('on')) drawEditor(); });
  renderPc(); renderRecent();
  N.ready();
  if (pc) connect(); else setTimeout(findPc, 400);
  setInterval(() => { if (pc && document.visibilityState === 'visible' && !$('#busy').classList.contains('on')) connect(true); }, 60000);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && pc && state !== 'on') connect(true); });
}
init();
