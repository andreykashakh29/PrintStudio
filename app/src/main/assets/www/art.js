// PrintStudio — иллюстрации (SVG): объёмные значки, анимированный принтер, картинки знакомства, логотип.
// Цвета берутся из CSS-переменных, поэтому всё само подстраивается под светлую/тёмную тему и цвет акцента.
const ART = (() => {
  let uid = 0;                       // у каждого рисунка свои id градиентов — иначе скрытая копия «гасит» видимую
  const CLAY = {
    image: ['#FF9A6B', '#F0487C', '<rect x="14" y="15" width="20" height="18" rx="3.5"/><circle cx="20" cy="21" r="2.2" fill="#fff" stroke="none"/><path d="M15 31l6-6 4 4 3-3 6 6"/>'],
    file: ['#4CC3FF', '#4A5CF6', '<path d="M27 13h-8a3 3 0 0 0-3 3v16a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3V18z"/><path d="M27 13v5h5M20 25h8M20 29h5"/>'],
    scan: ['#3BE0AE', '#0E9F94', '<path d="M14 19v-2a3 3 0 0 1 3-3h2M29 14h2a3 3 0 0 1 3 3v2M34 29v2a3 3 0 0 1-3 3h-2M19 34h-2a3 3 0 0 1-3-3v-2"/><path d="M17 24h14"/>'],
    camera: ['#C98BFF', '#7646F3', '<path d="M35 31a2 2 0 0 1-2 2H15a2 2 0 0 1-2-2V20a2 2 0 0 1 2-2h3.5l2-3h7l2 3H33a2 2 0 0 1 2 2z"/><circle cx="24" cy="25" r="4"/>'],
    pc: ['#7C8CFF', '#5B3CF0', '<rect x="13" y="15" width="22" height="15" rx="2.5"/><path d="M20 34h8M24 30v4"/>'],
    queue: ['#FFC75A', '#F2841F', '<path d="M16 18h16M16 24h16M16 30h10"/>'],
  };
  function clay(kind, size) {
    const c = CLAY[kind] || CLAY.file, id = 'cl' + kind + (++uid);
    return `<svg class="clay-svg" viewBox="0 0 48 48" width="${size || 48}" height="${size || 48}" aria-hidden="true">
      <defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${c[0]}"/><stop offset="1" stop-color="${c[1]}"/></linearGradient>
      <radialGradient id="${id}h" cx=".3" cy=".18" r=".75"><stop offset="0" stop-color="#fff" stop-opacity=".62"/><stop offset=".55" stop-color="#fff" stop-opacity="0"/></radialGradient>
      <linearGradient id="${id}s" x1="0" y1="0" x2="0" y2="1"><stop offset=".55" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".22"/></linearGradient></defs>
      <rect x="3" y="5" width="42" height="40" rx="14" fill="${c[1]}" opacity=".35" transform="translate(0 3)" filter="blur(0)"/>
      <rect x="3" y="3" width="42" height="40" rx="14" fill="url(#${id})"/>
      <rect x="3" y="3" width="42" height="40" rx="14" fill="url(#${id}s)"/>
      <rect x="3" y="3" width="42" height="40" rx="14" fill="url(#${id}h)"/>
      <rect x="3.6" y="3.6" width="40.8" height="38.8" rx="13.4" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="1.2"/>
      <g fill="none" stroke="#000" stroke-opacity=".16" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" transform="translate(0 1.4)">${c[2]}</g>
      <g fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">${c[2]}</g></svg>`;
  }

  // Принтер для главной. Состояние задаётся классом у .hero: st-on / st-off / st-wait / printing
  function printer() {
    return `<svg class="printer" viewBox="0 0 150 120" aria-hidden="true">
      <defs>
        <linearGradient id="pb" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--pr-top)"/><stop offset="1" stop-color="var(--pr-bot)"/></linearGradient>
        <linearGradient id="pf" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="var(--acc)"/><stop offset="1" stop-color="var(--acc-b)"/></linearGradient>
        <clipPath id="pslot"><rect x="20" y="70" width="110" height="60"/></clipPath>
      </defs>
      <ellipse class="p-shadow" cx="75" cy="111" rx="52" ry="5"/>
      <g class="p-in"><rect x="44" y="6" width="62" height="40" rx="3" fill="#fff" stroke="var(--pr-line)"/>
        <path d="M52 16h30M52 23h42M52 30h22" stroke="var(--pr-line)" stroke-width="3" stroke-linecap="round"/></g>
      <rect x="16" y="36" width="118" height="52" rx="16" fill="url(#pb)" stroke="var(--pr-line)"/>
      <rect x="16" y="36" width="118" height="20" rx="16" fill="#fff" opacity=".35"/>
      <rect class="p-screen" x="88" y="46" width="32" height="14" rx="4" fill="url(#pf)"/>
      <circle class="p-led" cx="30" cy="53" r="4"/>
      <rect x="30" y="73" width="90" height="7" rx="3.5" fill="var(--pr-slot)"/>
      <g clip-path="url(#pslot)"><g class="p-out"><rect x="40" y="58" width="70" height="44" rx="3" fill="#fff" stroke="var(--pr-line)"/>
        <rect x="48" y="66" width="24" height="18" rx="2" fill="url(#pf)" opacity=".85"/><path d="M78 68h24M78 75h18M48 92h54" stroke="var(--pr-line)" stroke-width="3" stroke-linecap="round"/></g></g>
      <rect x="22" y="80" width="106" height="8" rx="4" fill="var(--pr-bot)" stroke="var(--pr-line)"/>
      <g class="p-zz" fill="var(--muted)" font-weight="800"><text x="118" y="30" font-size="13">z</text><text x="128" y="18" font-size="10">z</text></g>
      <g class="p-spark" fill="var(--acc)"><path d="M136 46l2 5 5 2-5 2-2 5-2-5-5-2 5-2z"/><path d="M10 30l1.4 3.6 3.6 1.4-3.6 1.4L10 40l-1.4-3.6L5 35l3.6-1.4z"/></g>
    </svg>`;
  }

  // Флакон чернил с «живой» волной сверху
  function vial(k, v, color) {
    const h = 54, top = 4 + (h - 4) * (1 - Math.max(0, Math.min(100, v)) / 100);
    const low = v <= 15 ? ' low' : '', cid = 'vc' + k + (++uid);
    return `<div class="vial${low}" style="--c:${color}"><svg viewBox="0 0 30 62" aria-hidden="true">
      <defs><clipPath id="${cid}"><rect x="3" y="4" width="24" height="54" rx="9"/></clipPath></defs>
      <rect x="3" y="4" width="24" height="54" rx="9" class="v-glass"/>
      <g clip-path="url(#${cid})"><g class="v-liq" style="--y:${top}px">
        <path class="v-wave" d="M-30 0 Q-22.5 -3 -15 0 T0 0 T15 0 T30 0 T45 0 T60 0 V80 H-30Z" fill="${color}"/>
        <path class="v-wave b" d="M-30 1 Q-22.5 4 -15 1 T0 1 T15 1 T30 1 T45 1 T60 1 V80 H-30Z" fill="${color}" opacity=".55"/></g>
        <rect x="6" y="8" width="4" height="42" rx="2" fill="#fff" opacity=".35"/></g>
      <rect x="3" y="4" width="24" height="54" rx="9" fill="none" class="v-rim"/></svg><b>${k}</b><small>${v}%</small></div>`;
  }

  function logo(size) {
    const g = 'lg' + (++uid), h = 'lh' + uid;
    return `<svg viewBox="0 0 64 64" width="${size}" height="${size}" aria-hidden="true">
      <defs><linearGradient id="${g}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="var(--acc)"/><stop offset="1" stop-color="var(--acc-b)"/></linearGradient>
      <radialGradient id="${h}" cx=".3" cy=".15" r=".8"><stop offset="0" stop-color="#fff" stop-opacity=".5"/><stop offset=".6" stop-color="#fff" stop-opacity="0"/></radialGradient></defs>
      <rect x="2" y="2" width="60" height="60" rx="18" fill="url(#${g})"/><rect x="2" y="2" width="60" height="60" rx="18" fill="url(#${h})"/>
      <g class="lg-paper"><rect x="22" y="12" width="20" height="14" rx="2" fill="#fff"/></g>
      <rect x="13" y="24" width="38" height="18" rx="6" fill="#fff"/>
      <rect x="20" y="36" width="24" height="16" rx="2" fill="#fff" stroke="url(#${g})" stroke-width="2"/>
      <path d="M25 42h14M25 47h9" stroke="url(#${g})" stroke-width="2.4" stroke-linecap="round"/>
      <circle cx="45" cy="30" r="2.4" fill="url(#${g})"/></svg>`;
  }

  const ONB = {
    print: `<svg viewBox="0 0 240 180"><defs><linearGradient id="og1" x1="0" x2="1"><stop offset="0" stop-color="var(--acc)"/><stop offset="1" stop-color="var(--acc-b)"/></linearGradient></defs>
      <circle cx="120" cy="92" r="78" fill="var(--acc)" opacity=".08"/>
      <g class="o-float"><rect x="28" y="48" width="58" height="104" rx="12" fill="var(--panel)" stroke="var(--line)" stroke-width="2"/>
        <rect x="36" y="62" width="42" height="56" rx="6" fill="url(#og1)" opacity=".9"/><circle cx="48" cy="78" r="5" fill="#fff"/><path d="M38 112l14-14 10 10 6-6 10 10" stroke="#fff" stroke-width="3" fill="none" stroke-linejoin="round"/></g>
      <path class="o-dash" d="M92 88 C120 50 150 50 168 78" stroke="url(#og1)" stroke-width="3" fill="none" stroke-dasharray="6 8" stroke-linecap="round"/>
      <g class="o-fly"><rect x="0" y="0" width="22" height="28" rx="3" fill="#fff" stroke="var(--line)"/><rect x="4" y="5" width="14" height="10" rx="2" fill="url(#og1)"/></g>
      <g transform="translate(140 78)"><rect x="0" y="22" width="88" height="44" rx="14" fill="var(--panel)" stroke="var(--line)" stroke-width="2"/>
        <rect x="18" y="4" width="52" height="24" rx="3" fill="#fff" stroke="var(--line)"/><rect x="58" y="32" width="20" height="9" rx="3" fill="url(#og1)"/>
        <g class="o-out"><rect x="18" y="52" width="52" height="34" rx="3" fill="#fff" stroke="var(--line)"/><rect x="25" y="58" width="18" height="13" rx="2" fill="url(#og1)"/></g></g></svg>`,
    base: `<svg viewBox="0 0 240 180"><defs><linearGradient id="og2" x1="0" x2="1"><stop offset="0" stop-color="var(--acc)"/><stop offset="1" stop-color="var(--acc-b)"/></linearGradient></defs>
      <circle cx="120" cy="92" r="78" fill="var(--acc)" opacity=".08"/>
      <g transform="translate(120 90)"><g class="o-spin"><path d="M-46 -8 A47 47 0 0 1 30 -36" stroke="url(#og2)" stroke-width="4" fill="none" stroke-linecap="round"/><path d="M30 -36 l-2 -10 M30 -36 l-10 2" stroke="url(#og2)" stroke-width="4" stroke-linecap="round"/>
        <path d="M46 8 A47 47 0 0 1 -30 36" stroke="url(#og2)" stroke-width="4" fill="none" stroke-linecap="round"/><path d="M-30 36 l2 10 M-30 36 l10 -2" stroke="url(#og2)" stroke-width="4" stroke-linecap="round"/></g></g>
      <g class="o-float"><rect x="22" y="70" width="40" height="72" rx="9" fill="var(--panel)" stroke="var(--line)" stroke-width="2"/><rect x="28" y="80" width="28" height="44" rx="4" fill="url(#og2)" opacity=".85"/></g>
      <g class="o-float d2"><rect x="150" y="54" width="76" height="52" rx="7" fill="var(--panel)" stroke="var(--line)" stroke-width="2"/><rect x="156" y="60" width="64" height="38" rx="3" fill="url(#og2)" opacity=".85"/><path d="M170 112h36M188 106v6" stroke="var(--line)" stroke-width="4" stroke-linecap="round"/></g>
      <g class="o-pop"><path d="M96 78a6 6 0 0 1 6-6h12l6 6h18a6 6 0 0 1 6 6v26a6 6 0 0 1-6 6h-36a6 6 0 0 1-6-6z" fill="url(#og2)"/><path d="M96 90h48" stroke="#fff" stroke-opacity=".4" stroke-width="2"/></g></svg>`,
    scan: `<svg viewBox="0 0 240 180"><defs><linearGradient id="og3" x1="0" x2="1"><stop offset="0" stop-color="var(--acc)"/><stop offset="1" stop-color="var(--acc-b)"/></linearGradient></defs>
      <circle cx="120" cy="92" r="78" fill="var(--acc)" opacity=".08"/>
      <g transform="rotate(-6 120 92)"><rect x="78" y="34" width="84" height="112" rx="5" fill="#fff" stroke="var(--line)" stroke-width="2"/>
        <path d="M90 52h50M90 62h60M90 72h40M90 90h60M90 100h52M90 110h30" stroke="var(--line)" stroke-width="4" stroke-linecap="round"/>
        <rect class="o-scan" x="72" y="34" width="96" height="4" rx="2" fill="url(#og3)"/>
        <g fill="var(--panel)" stroke="url(#og3)" stroke-width="3"><circle class="o-h" cx="78" cy="34" r="7"/><circle class="o-h" cx="162" cy="34" r="7"/><circle class="o-h" cx="162" cy="146" r="7"/><circle class="o-h" cx="78" cy="146" r="7"/></g></g>
      <g class="o-pop" transform="translate(176 120)"><circle r="16" fill="url(#og3)"/><path d="M-7 0l5 5 9-10" stroke="#fff" stroke-width="3.5" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g></svg>`,
  };

  function done(kind) {      // kind: print | queue | base | local
    const g = 'dg' + (++uid);
    const glyph = kind === 'base' ? '<path d="M-12 -4a4 4 0 0 1 4-4h7l4 4h10a4 4 0 0 1 4 4v12a4 4 0 0 1-4 4h-21a4 4 0 0 1-4-4z" fill="#fff"/>'
      : kind === 'queue' ? '<path d="M-10 -7h20M-10 0h20M-10 7h13" stroke="#fff" stroke-width="3.6" stroke-linecap="round"/>'
      : '<path class="d-check" d="M-10 0l7 7 13-14" stroke="#fff" stroke-width="4.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>';
    return `<svg viewBox="0 0 200 160" class="done-svg"><defs><linearGradient id="${g}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="var(--acc)"/><stop offset="1" stop-color="var(--acc-b)"/></linearGradient></defs>
      <circle class="d-ring" cx="100" cy="80" r="58" fill="none" stroke="url(#${g})" stroke-width="3"/>
      <circle class="d-ring r2" cx="100" cy="80" r="58" fill="none" stroke="url(#${g})" stroke-width="2"/>
      <g class="d-sheet"><rect x="70" y="36" width="60" height="78" rx="5" fill="#fff" stroke="var(--line)" stroke-width="1.5"/>
        <rect x="78" y="46" width="22" height="16" rx="2" fill="url(#${g})" opacity=".85"/><path d="M106 48h16M106 56h12M78 72h44M78 81h38M78 90h44M78 99h24" stroke="var(--line)" stroke-width="3" stroke-linecap="round"/></g>
      <g class="d-badge" transform="translate(128 108)"><circle r="20" fill="url(#${g})"/><g>${glyph}</g></g></svg>`;
  }

  const EMPTY = {
    recent: `<svg viewBox="0 0 120 80"><g class="o-float"><rect x="34" y="12" width="40" height="52" rx="4" fill="var(--panel)" stroke="var(--line)" stroke-width="2"/><path d="M42 26h24M42 34h18M42 42h22" stroke="var(--line)" stroke-width="3" stroke-linecap="round"/></g><g class="o-float d2"><rect x="52" y="22" width="40" height="52" rx="4" fill="var(--panel)" stroke="var(--acc)" stroke-opacity=".5" stroke-width="2"/><circle cx="72" cy="44" r="9" fill="var(--acc)" opacity=".18"/><path d="M68 44l3 3 6-6" stroke="var(--acc)" stroke-width="2.5" fill="none" stroke-linecap="round"/></g></svg>`,
    folder: `<svg viewBox="0 0 120 80"><g class="o-float"><path d="M30 24a6 6 0 0 1 6-6h14l6 6h28a6 6 0 0 1 6 6v30a6 6 0 0 1-6 6H36a6 6 0 0 1-6-6z" fill="var(--acc)" opacity=".16"/><path d="M30 34h60" stroke="var(--acc)" stroke-opacity=".35" stroke-width="2"/></g><circle class="o-pop" cx="88" cy="58" r="10" fill="var(--acc)"/><path class="o-pop" d="M88 53v10M83 58h10" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/></svg>`,
    queue: `<svg viewBox="0 0 120 80"><g class="o-float"><rect x="28" y="16" width="64" height="14" rx="7" fill="var(--panel)" stroke="var(--line)" stroke-width="2"/><rect x="28" y="36" width="64" height="14" rx="7" fill="var(--panel)" stroke="var(--line)" stroke-width="2"/><rect x="28" y="56" width="44" height="14" rx="7" fill="var(--panel)" stroke="var(--line)" stroke-width="2"/></g><circle class="o-pop" cx="88" cy="62" r="11" fill="var(--ok)"/><path class="o-pop" d="M83 62l3.5 3.5 6.5-7" stroke="#fff" stroke-width="2.6" fill="none" stroke-linecap="round"/></svg>`,
    off: `<svg viewBox="0 0 120 80"><g class="o-float"><rect x="30" y="16" width="60" height="40" rx="5" fill="var(--panel)" stroke="var(--line)" stroke-width="2"/><path d="M50 66h20M60 56v10" stroke="var(--line)" stroke-width="3" stroke-linecap="round"/></g><path d="M48 28l24 16M72 28L48 44" stroke="var(--err)" stroke-width="3" stroke-linecap="round" opacity=".7"/></svg>`,
  };

  return { clay, printer, vial, logo, ONB, done, EMPTY };
})();

function applyArt(root) {
  (root || document).querySelectorAll('[data-c]').forEach(el => { if (!el.dataset.cDone) { el.dataset.cDone = 1; el.innerHTML = ART.clay(el.dataset.c); } });
  (root || document).querySelectorAll('[data-art]').forEach(el => { if (!el.dataset.aDone) { el.dataset.aDone = 1; el.innerHTML = ART.ONB[el.dataset.art] || ''; } });
}
