// Заглушка Native для снимков экрана в браузере (только для CI дизайн-веток).
(() => {
  const prefs = {
    pc: JSON.stringify({ host: '192.168.1.20', port: 8765, token: 'demo', name: 'Домашний ПК' }),
    theme: JSON.stringify(window.__theme || 'light'),
    recent: JSON.stringify([
      { name: 'Договор аренды.pdf', n: 1, action: 'print', ok: true, t: Date.now() - 36e5 },
      { name: 'IMG_2041.jpg', n: 4, action: 'queue', ok: true, t: Date.now() - 864e5 },
      { name: 'Реферат по истории.docx', n: 1, action: 'base', ok: true, t: Date.now() - 2 * 864e5 },
    ]),
  };
  const svg = (a, b) => 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="240" height="240"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs><rect width="240" height="240" fill="url(#g)"/><circle cx="170" cy="70" r="28" fill="#fff8"/><path d="M0 200 L80 120 L140 180 L180 140 L240 200 V240 H0Z" fill="#0004"/></svg>`);
  const api = {
    info: { name: 'Домашний ПК', printer: 'Canon G3470 series', queue: 2, ink: { K: 72, C: 45, M: 18, Y: 63 }, print: true, base: 'База' },
    list: { dir: '', dirs: [{ name: 'Школа', path: 'Школа', count: 12 }, { name: 'Фото', path: 'Фото', count: 48 }, { name: 'Документы', path: 'Документы', count: 7 }],
      files: [{ name: 'Счёт.pdf', path: 'Счёт.pdf', size: 182000, kind: 'doc' }, { name: 'Паспорт скан.pdf', path: 'p.pdf', size: 920000, kind: 'doc' },
        { name: 'Открытка.png', path: 'o.png', size: 2400000, kind: 'doc' }] },
    queue: { jobs: [{ title: 'Договор аренды.pdf', pages: 3, copies: 2 }, { title: 'Реферат.docx', pages: 12, copies: 1, duplex: true }] },
  };
  const later = (id, v) => setTimeout(() => window.App._cb(id, v), 120);
  const fns = {
    getPref: k => prefs[k] || '', setPref: (k, v) => { prefs[k] = v; }, version: () => '1.0 (демо)', device: () => 'Pixel',
    ready() {}, forget() {},
    http(m, url, tok, body, t, id) {
      const p = url.split('/api/')[1].split('?')[0];
      later(id, { status: 200, body: JSON.stringify(api[p] || {}) });
    },
    pick(kind, id) { later(id, [{ id: 'a', name: 'IMG_2041.jpg', kind: 'image' }, { id: 'b', name: 'IMG_2042.jpg', kind: 'image' }, { id: 'c', name: 'Договор.pdf', kind: 'doc' }]); },
    thumb(iid, s, id) { later(id, iid === 'a' ? svg('#ff9a62', '#7b4bff') : svg('#2bc0e4', '#eaecc6')); },
    discover(id) { later(id, []); },
  };
  window.Native = new Proxy(fns, { get: (o, k) => o[k] || ((...a) => { const id = a[a.length - 1]; if (typeof id === 'string' && /^c\d+$/.test(id)) later(id, null); return ''; }) });
})();
