// PrintStudio для Android — визуальные эффекты: «пилюля» вкладок, переходы экранов по направлению,
// волна от касания, смена темы «кругом». Работает поверх app.js, ничего в нём не меняя.
// Уважает системную настройку «уменьшить движение».
(() => {
  'use strict';
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const calm = () => reduce.matches;
  const $ = s => document.querySelector(s);

  // 1. Подсветка активной вкладки плавно переезжает к новой
  function tabPill() {
    const tabs = $('#tabs');
    if (!tabs) return;
    const pill = document.createElement('i');
    pill.className = 'tab-pill';
    tabs.prepend(pill);
    document.documentElement.classList.add('fx-tabs');
    let first = true, raf = 0;
    const place = () => {
      raf = 0;
      const b = tabs.querySelector('button.on span');
      if (!b) { pill.style.opacity = '0'; return; }
      const r = b.getBoundingClientRect(), t = tabs.getBoundingClientRect();
      if (first) pill.style.transition = 'none';
      pill.style.transform = `translate3d(${r.left - t.left}px, ${r.top - t.top}px, 0)`;
      pill.style.width = r.width + 'px'; pill.style.height = r.height + 'px';
      pill.style.opacity = '1';
      if (first) { void pill.offsetHeight; pill.style.transition = ''; first = false; }
    };
    const later = () => { if (!raf) raf = requestAnimationFrame(place); };
    new MutationObserver(later).observe(tabs, { subtree: true, attributes: true, attributeFilter: ['class'] });
    addEventListener('resize', later);
    later();
  }

  // 2. Экран въезжает с той стороны, куда переключили вкладку
  function screenDir() {
    const order = ['home', 'base', 'queue', 'set'];
    let cur = 'home';
    document.addEventListener('click', e => {
      const b = e.target.closest && e.target.closest('.tabs button[data-tab]');
      if (!b) return;
      const t = b.dataset.tab, d = order.indexOf(t) - order.indexOf(cur);
      if (d) document.documentElement.style.setProperty('--dx', (d > 0 ? 28 : -28) + 'px');
      cur = t;
    }, true);
  }

  // 3. Волна от касания (поверх элемента, его вёрстку не трогаем)
  const TAP = '.btn, .tile, .tabs button, .chips button, .seg button, .choice, .rec, .cell, .job, .stepper button, .crumbs button, .icon-btn, .selbar button, .th.add';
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

  // 4. Смена темы в настройках: новая тема расходится кругом от списка
  function themeReveal() {
    document.addEventListener('change', e => {
      const sel = e.target;
      if (sel.id !== 'd-theme' || !document.startViewTransition || calm() || typeof sel.onchange !== 'function') return;
      e.stopPropagation();
      const r = sel.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
      const rad = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
      const t = document.startViewTransition(() => sel.onchange({ target: sel }));
      t.ready.then(() => document.documentElement.animate(
        { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${rad}px at ${x}px ${y}px)`] },
        { duration: 700, easing: 'cubic-bezier(.2,.8,.2,1)', pseudoElement: '::view-transition-new(root)' }
      )).catch(() => {});
    }, true);
  }

  const start = () => {
    for (const f of [tabPill, screenDir, ripple, themeReveal]) {
      try { f(); } catch (err) { console.warn('fx:', err); }
    }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
