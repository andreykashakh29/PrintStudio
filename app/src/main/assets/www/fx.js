// PrintStudio для Android — движение и отклик.
// Вкладки с «жидкой» подсветкой, наклон плиток, обновление жестом вниз, закрытие листа смахиванием,
// подсветка в переключателях, волна от касания, смена темы кругом, конфетти, заставка, вибрация.
// Всё выключается настройкой «Анимации» и системной «уменьшить движение».
const FX = window.FX = (() => {
  'use strict';
  const $ = s => document.querySelector(s);
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const calm = () => reduce.matches || document.documentElement.classList.contains('calm');
  const N = window.Native || {};

  // ------------------------------------------------------------ вибрация
  function haptic(kind) {
    try {
      const p = N.getPref && N.getPref('haptic');
      if (p === 'false') return;
      if (N.haptic) N.haptic(kind || 'tap');
    } catch (e) { }
  }

  // ------------------------------------------------------------ 1. «жидкая» подсветка вкладок
  function tabPill() {
    const tabs = $('#tabs');
    const pill = document.createElement('i');
    pill.className = 'tab-pill';
    tabs.prepend(pill);
    let last = null, raf = 0;
    const place = () => {
      raf = 0;
      const b = tabs.querySelector('button.on:not(.fab) span');
      if (!b) { pill.style.opacity = '0'; return; }
      const r = b.getBoundingClientRect(), t = tabs.getBoundingClientRect();
      const L = r.left - t.left, R = t.right - r.right, top = r.top - t.top;
      if (last == null || calm()) pill.style.transition = 'none';
      else {
        const right = L > last;                       // передний край едет быстрее, задний догоняет — «капля»
        pill.style.transition = right
          ? 'left .5s cubic-bezier(.34,1.3,.64,1) .06s, right .32s cubic-bezier(.2,.8,.2,1), opacity .2s'
          : 'left .32s cubic-bezier(.2,.8,.2,1), right .5s cubic-bezier(.34,1.3,.64,1) .06s, opacity .2s';
      }
      Object.assign(pill.style, { left: L + 'px', right: R + 'px', top: top + 'px', width: 'auto', opacity: '1' });
      if (last == null || calm()) { void pill.offsetHeight; }
      last = L;
    };
    const later = () => { if (!raf) raf = requestAnimationFrame(place); };
    new MutationObserver(later).observe(tabs, { subtree: true, attributes: true, attributeFilter: ['class'] });
    addEventListener('resize', () => { last = null; later(); });
    later();
  }

  // ------------------------------------------------------------ 2. экран въезжает со стороны вкладки
  const ORDER = ['home', 'base', 'queue', 'set'];
  let curTab = 'home';
  function screenDir(t) {
    const d = ORDER.indexOf(t) - ORDER.indexOf(curTab);
    document.documentElement.style.setProperty('--dx', (d > 0 ? 36 : d < 0 ? -36 : 0) + 'px');
    curTab = t;
  }

  // ------------------------------------------------------------ 3. волна от касания
  const TAP = '.btn, .tabs button:not(.fab), .chips button, .seg button, .choice, .rec, .cell, .job, .stepper button, .crumbs button, .icon-btn, .selbar button, .th.add, .quick button, .hcard, .row, .themes button';
  function ripple() {
    document.addEventListener('pointerdown', e => {
      if (calm() || e.button > 0) return;
      const el = e.target.closest && e.target.closest(TAP);
      if (!el || el.disabled) return;
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const cs = getComputedStyle(el);
      const host = document.createElement('div');
      host.className = 'fx-rip-host';
      Object.assign(host.style, { left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px', borderRadius: cs.borderRadius, color: cs.color });
      const px = e.clientX - r.left, py = e.clientY - r.top;
      const d = 2 * Math.hypot(Math.max(px, r.width - px), Math.max(py, r.height - py));
      const dot = document.createElement('span');
      dot.className = 'fx-rip';
      Object.assign(dot.style, { width: d + 'px', height: d + 'px', left: (px - d / 2) + 'px', top: (py - d / 2) + 'px' });
      host.appendChild(dot);
      document.body.appendChild(host);
      setTimeout(() => host.remove(), 650);
    }, { passive: true, capture: true });
  }

  // ------------------------------------------------------------ 4. плитки наклоняются под пальцем
  function tilt() {
    let el = null;
    const off = () => { if (el) { el.classList.remove('pressed'); el.style.setProperty('--rx', '0deg'); el.style.setProperty('--ry', '0deg'); el = null; } };
    document.addEventListener('pointerdown', e => {
      const t = e.target.closest && e.target.closest('.tile');
      if (!t) return;
      el = t; t.classList.add('pressed'); haptic('tick');
      if (calm()) return;
      const r = t.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - .5, y = (e.clientY - r.top) / r.height - .5;
      t.style.setProperty('--rx', (-y * 14).toFixed(1) + 'deg');
      t.style.setProperty('--ry', (x * 14).toFixed(1) + 'deg');
    }, { passive: true });
    ['pointerup', 'pointercancel', 'pointerleave'].forEach(ev => document.addEventListener(ev, off, { passive: true }));
    addEventListener('scroll', off, true);
  }

  // ------------------------------------------------------------ 5. шапка «стекленеет» при прокрутке
  function headers() {
    document.querySelectorAll('.screen').forEach(s => {
      const top = s.querySelector('.top');
      if (!top) return;
      s.addEventListener('scroll', () => top.classList.toggle('scrolled', s.scrollTop > 8), { passive: true });
    });
  }

  // ------------------------------------------------------------ 6. потянуть вниз — обновить
  function pullToRefresh() {
    const ptr = $('#ptr'), dot = ptr.querySelector('i');
    let sy = 0, dy = 0, scr = null, busy = false, armed = false;
    document.addEventListener('touchstart', e => {
      scr = e.target.closest && e.target.closest('.screen.active[data-ptr]');
      if (!scr || busy || scr.scrollTop > 0 || e.target.closest('.selbar,.sheet,.modal,.carousel,.quick')) { scr = null; return; }
      sy = e.touches[0].clientY; dy = 0; armed = false;
    }, { passive: true });
    document.addEventListener('touchmove', e => {
      if (!scr) return;
      dy = e.touches[0].clientY - sy;
      if (dy <= 0 || scr.scrollTop > 0) { if (dy < -4) scr = null; return; }
      const d = Math.min(130, dy * .5);
      ptr.classList.remove('go');
      ptr.style.opacity = Math.min(1, d / 50);
      ptr.style.transform = `translateY(${d - 60}px)`;
      dot.style.setProperty('--a', (d * 4) + 'deg');
      if (d > 74 && !armed) { armed = true; haptic('tick'); }
      if (d <= 74) armed = false;
    }, { passive: true });
    document.addEventListener('touchend', async () => {
      if (!scr) return;
      const s = scr; scr = null;
      ptr.classList.add('go');
      if (!armed) { ptr.style.transform = 'translateY(-70px)'; ptr.style.opacity = 0; return; }
      busy = true; ptr.classList.add('spin'); ptr.style.transform = 'translateY(18px)';
      try { if (window.App && App.refresh) await App.refresh(s.dataset.ptr); } catch (e) { }
      await new Promise(r => setTimeout(r, 350));
      ptr.classList.remove('spin'); ptr.style.transform = 'translateY(-70px)'; ptr.style.opacity = 0; busy = false;
    });
  }

  // ------------------------------------------------------------ 7. лист отправки закрывается смахиванием вниз
  function sheetDrag() {
    const body = $('#send .sheet-body');
    let sy = 0, dy = 0, on = false;
    body.addEventListener('touchstart', e => {
      if (body.scrollTop > 0 || e.target.closest('.thumbs,.chips,input')) return;
      on = true; sy = e.touches[0].clientY; dy = 0; body.classList.add('drag');
    }, { passive: true });
    body.addEventListener('touchmove', e => {
      if (!on) return;
      dy = Math.max(0, e.touches[0].clientY - sy);
      body.style.transform = `translateY(${dy}px)`;
    }, { passive: true });
    body.addEventListener('touchend', () => {
      if (!on) return;
      on = false; body.classList.remove('drag');
      if (dy > 120 && window.App && App.closeSend) { haptic('tick'); App.closeSend(); }
      body.style.transform = '';
    });
  }

  // ------------------------------------------------------------ 8. подсветка в переключателях (.seg) плавно едет
  function segPills() {
    const fix = seg => {
      const on = seg.querySelector('button.on');
      let pill = seg.querySelector('.seg-pill');
      if (!on) { if (pill) pill.style.opacity = 0; return; }
      const fresh = !pill;
      if (fresh) { pill = document.createElement('i'); pill.className = 'seg-pill'; seg.prepend(pill); seg.classList.add('has-pill'); }
      const x = on.offsetLeft, w = on.offsetWidth;
      if (!w) return;
      const prev = seg._px;
      if (fresh && prev != null && !calm()) {             // перерисовали содержимое — начинаем с прежнего места
        pill.style.transition = 'none'; pill.style.transform = `translateX(${prev.x}px)`; pill.style.width = prev.w + 'px';
        void pill.offsetWidth; pill.style.transition = '';
      } else if (fresh) pill.style.transition = 'none';
      pill.style.opacity = 1; pill.style.transform = `translateX(${x}px)`; pill.style.width = w + 'px';
      if (fresh && prev == null) { void pill.offsetWidth; pill.style.transition = ''; }
      seg._px = { x, w };
    };
    const all = () => document.querySelectorAll('.seg').forEach(fix);
    document.querySelectorAll('.seg').forEach(seg => new MutationObserver(() => requestAnimationFrame(() => fix(seg)))
      .observe(seg, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] }));
    addEventListener('resize', all);
    return all;
  }

  // ------------------------------------------------------------ 9. смена темы кругом
  function reveal(x, y, change) {
    if (!document.startViewTransition || calm()) { change(); return; }
    const rad = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    const t = document.startViewTransition(change);
    t.ready.then(() => document.documentElement.animate(
      { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${rad}px at ${x}px ${y}px)`] },
      { duration: 650, easing: 'cubic-bezier(.2,.8,.2,1)', pseudoElement: '::view-transition-new(root)' })).catch(() => { });
  }

  // ------------------------------------------------------------ 10. конфетти и экран «Готово»
  function confetti(cv) {
    const g = cv.getContext('2d'), dpr = Math.min(2, devicePixelRatio || 1);
    const W = cv.width = innerWidth * dpr, H = cv.height = innerHeight * dpr;
    const cs = getComputedStyle(document.documentElement);
    const cols = [cs.getPropertyValue('--acc').trim() || '#5B5BF6', cs.getPropertyValue('--acc-b').trim() || '#A64DF4', '#FFC75A', '#3BE0AE', '#FF7A93', '#4CC3FF'];
    const P = [];
    for (let i = 0; i < 120; i++) {
      const a = -Math.PI / 2 + (Math.random() - .5) * 1.9, v = (9 + Math.random() * 11) * dpr;
      P.push({ x: W / 2, y: H * .42, vx: Math.cos(a) * v, vy: Math.sin(a) * v, r: (3 + Math.random() * 4) * dpr, c: cols[i % cols.length],
        rot: Math.random() * 6, vr: (Math.random() - .5) * .4, sh: i % 3, life: 0 });
    }
    let t0 = performance.now(), id = 0;
    const step = now => {
      const dt = Math.min(2, (now - t0) / 16.7); t0 = now;
      g.clearRect(0, 0, W, H);
      let alive = 0;
      for (const p of P) {
        p.life += dt; p.vy += .35 * dpr * dt; p.vx *= Math.pow(.985, dt); p.vy *= Math.pow(.985, dt);
        p.x += p.vx * dt; p.y += p.vy * dt; p.rot += p.vr * dt;
        const a = Math.max(0, 1 - p.life / 110);
        if (a <= 0 || p.y > H + 20) continue;
        alive++;
        g.save(); g.globalAlpha = a; g.translate(p.x, p.y); g.rotate(p.rot); g.fillStyle = p.c;
        if (p.sh === 0) g.fillRect(-p.r, -p.r * .45, p.r * 2, p.r * .9);
        else if (p.sh === 1) { g.beginPath(); g.arc(0, 0, p.r * .6, 0, 6.3); g.fill(); }
        else { g.beginPath(); g.moveTo(0, -p.r); g.lineTo(p.r, p.r); g.lineTo(-p.r, p.r); g.fill(); }
        g.restore();
      }
      if (alive) id = requestAnimationFrame(step); else g.clearRect(0, 0, W, H);
    };
    id = requestAnimationFrame(step);
    return () => { cancelAnimationFrame(id); g.clearRect(0, 0, W, H); };
  }
  function celebrate(kind, title, sub) {
    return new Promise(res => {
      const d = $('#done');
      $('#done-art').innerHTML = ART.done(kind);
      $('#done-title').textContent = title; $('#done-sub').textContent = sub || '';
      d.classList.remove('out'); d.classList.add('on');
      haptic('success');
      const stop = calm() ? () => { } : confetti($('#confetti'));
      let closed = false;
      const close = () => {
        if (closed) return; closed = true;
        d.classList.add('out');
        setTimeout(() => { d.classList.remove('on', 'out'); stop(); res(); }, 330);
      };
      d.onclick = close;
      setTimeout(close, calm() ? 1100 : 2000);
    });
  }

  // ------------------------------------------------------------ 11. числа «добегают» до значения
  function countUp(el, to) {
    if (!el) return;
    const from = +(el.dataset.v || 0);
    el.dataset.v = to;
    if (calm() || from === to) { el.textContent = to; return; }
    const t0 = performance.now(), dur = 700;
    const step = now => {
      const k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = Math.round(from + (to - from) * e);
      if (k < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  // ------------------------------------------------------------ 12. заставка
  function splash() {
    const s = $('#splash');
    s.querySelector('.splash-logo').innerHTML = ART.logo(96);
    const wait = calm() ? 150 : 1100;
    return new Promise(res => setTimeout(() => {
      s.classList.add('out');
      setTimeout(() => { s.remove(); res(); }, calm() ? 10 : 520);
    }, wait));
  }

  // ------------------------------------------------------------ запуск
  let segFix = () => { };
  function start() {
    for (const f of [tabPill, ripple, tilt, headers, pullToRefresh, sheetDrag]) {
      try { f(); } catch (err) { console.warn('fx:', err); }
    }
    try { segFix = segPills(); } catch (err) { console.warn('fx seg:', err); }
  }
  start();
  return { haptic, screenDir, reveal, celebrate, countUp, splash, calm, segFix: () => segFix() };
})();
