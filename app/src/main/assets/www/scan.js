// Документ с камеры: поиск листа на снимке, выпрямление по 4 углам, обработка «как скан».
const Scan = (() => {
  // ---- поиск листа: светлая область вокруг центра → крайние точки
  function detect(img) {
    const S = 320, k = S / Math.max(img.width, img.height);
    const w = Math.max(8, Math.round(img.width * k)), h = Math.max(8, Math.round(img.height * k));
    const c = document.createElement('canvas'); c.width = w; c.height = h;
    const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(img, 0, 0, w, h);
    const d = g.getImageData(0, 0, w, h).data;
    const gray = new Uint8Array(w * h), hist = new Array(256).fill(0);
    for (let i = 0; i < w * h; i++) { const v = (d[i*4] * 3 + d[i*4+1] * 6 + d[i*4+2]) / 10 | 0; gray[i] = v; hist[v]++; }
    // порог Оцу
    let sum = 0; for (let t = 0; t < 256; t++) sum += t * hist[t];
    let sB = 0, wB = 0, best = 0, thr = 128;
    for (let t = 0; t < 256; t++) {
      wB += hist[t]; if (!wB) continue; const wF = w * h - wB; if (!wF) break;
      sB += t * hist[t]; const mB = sB / wB, mF = (sum - sB) / wF, v = wB * wF * (mB - mF) ** 2;
      if (v > best) { best = v; thr = t; }
    }
    const mask = new Uint8Array(w * h); for (let i = 0; i < w * h; i++) mask[i] = gray[i] > thr ? 1 : 0;
    // область, связанная с центром (если центр тёмный — ищем ближайший светлый пиксель)
    let start = -1; const cx = w >> 1, cy = h >> 1;
    for (let r = 0; r < Math.min(w, h) / 4 && start < 0; r++)
      for (let dy = -r; dy <= r && start < 0; dy++) for (let dx = -r; dx <= r; dx++) {
        const x = cx + dx, y = cy + dy; if (x >= 0 && y >= 0 && x < w && y < h && mask[y*w+x]) { start = y*w+x; break; }
      }
    const fb = fallback(img);
    if (start < 0) return fb;
    const seen = new Uint8Array(w * h), st = [start]; seen[start] = 1; let n = 0;
    let tl = [0,0,1e9], tr = [0,0,-1e9], br = [0,0,-1e9], bl = [0,0,1e9];
    while (st.length) {
      const i = st.pop(), x = i % w, y = (i / w) | 0; n++;
      if (x + y < tl[2]) tl = [x, y, x + y]; if (x + y > br[2]) br = [x, y, x + y];
      if (x - y > tr[2]) tr = [x, y, x - y]; if (x - y < bl[2]) bl = [x, y, x - y];
      if (x > 0 && mask[i-1] && !seen[i-1]) { seen[i-1] = 1; st.push(i-1); }
      if (x < w-1 && mask[i+1] && !seen[i+1]) { seen[i+1] = 1; st.push(i+1); }
      if (y > 0 && mask[i-w] && !seen[i-w]) { seen[i-w] = 1; st.push(i-w); }
      if (y < h-1 && mask[i+w] && !seen[i+w]) { seen[i+w] = 1; st.push(i+w); }
    }
    const q = [tl, tr, br, bl].map(p => [p[0] / k, p[1] / k]);
    const area = Math.abs(polyArea(q)) / (img.width * img.height);
    if (n < w * h * 0.15 || area < 0.15 || area > 0.985) return fb;
    return q;
  }
  function fallback(img) {
    const mx = img.width * 0.06, my = img.height * 0.06;
    return [[mx, my], [img.width - mx, my], [img.width - mx, img.height - my], [mx, img.height - my]];
  }
  function polyArea(q) { let a = 0; for (let i = 0; i < 4; i++) { const p = q[i], r = q[(i+1)%4]; a += p[0]*r[1] - r[0]*p[1]; } return a / 2; }
  const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);

  // ---- гомография: квадрат 0..1 → четырёхугольник
  function homography(q) {
    const [[x0,y0],[x1,y1],[x2,y2],[x3,y3]] = q;
    const dx1 = x1 - x2, dx2 = x3 - x2, dy1 = y1 - y2, dy2 = y3 - y2;
    const sx = x0 - x1 + x2 - x3, sy = y0 - y1 + y2 - y3;
    let g = 0, hh = 0;
    if (Math.abs(sx) > 1e-9 || Math.abs(sy) > 1e-9) {
      const den = dx1 * dy2 - dx2 * dy1;
      g = (sx * dy2 - dx2 * sy) / den; hh = (dx1 * sy - sx * dy1) / den;
    }
    return [x1 - x0 + g * x1, x3 - x0 + hh * x3, x0, y1 - y0 + g * y1, y3 - y0 + hh * y3, y0, g, hh];
  }

  function outSize(q, long) {
    const wq = (dist(q[0], q[1]) + dist(q[3], q[2])) / 2, hq = (dist(q[0], q[3]) + dist(q[1], q[2])) / 2;
    let ar = hq / wq;                                   // высота / ширина
    if (ar > 1.2 && ar < 1.7) ar = Math.SQRT2;          // похоже на A4 — ровно A4
    else if (ar < 1 / 1.2 && ar > 1 / 1.7) ar = 1 / Math.SQRT2;
    return ar >= 1 ? [Math.round(long / ar), long] : [long, Math.round(long * ar)];
  }

  // ---- выпрямление + обработка
  function render(img, q, filter, rot, long) {
    long = long || 2000;
    const [W, H] = outSize(q, long);
    const src = document.createElement('canvas'); src.width = img.width; src.height = img.height;
    const sg = src.getContext('2d', { willReadFrequently: true }); sg.drawImage(img, 0, 0);
    const sd = sg.getImageData(0, 0, img.width, img.height).data, sw = img.width, sh = img.height;
    const out = document.createElement('canvas'); out.width = W; out.height = H;
    const og = out.getContext('2d'); const od = og.createImageData(W, H), o = od.data;
    const [a, b, c, d, e, f, g, hh] = homography(q);
    for (let y = 0; y < H; y++) {
      const v = (y + 0.5) / H;
      for (let x = 0; x < W; x++) {
        const u = (x + 0.5) / W, z = g * u + hh * v + 1;
        let px = (a * u + b * v + c) / z - 0.5, py = (d * u + e * v + f) / z - 0.5;
        if (px < 0) px = 0; if (py < 0) py = 0; if (px > sw - 1.001) px = sw - 1.001; if (py > sh - 1.001) py = sh - 1.001;
        const ix = px | 0, iy = py | 0, fx = px - ix, fy = py - iy, i0 = (iy * sw + ix) * 4, i1 = i0 + sw * 4, j = (y * W + x) * 4;
        for (let ch = 0; ch < 3; ch++) {
          const t = sd[i0+ch] + (sd[i0+4+ch] - sd[i0+ch]) * fx, bt = sd[i1+ch] + (sd[i1+4+ch] - sd[i1+ch]) * fx;
          o[j+ch] = t + (bt - t) * fy;
        }
        o[j+3] = 255;
      }
    }
    if (filter !== 'orig') enhance(o, W, H, filter);
    og.putImageData(od, 0, 0);
    return rotate(out, rot || 0);
  }

  // фон листа (размытая яркость) → выравниваем освещение, убираем тени
  function enhance(o, W, H, filter) {
    const s = 24, bw = Math.ceil(W / s), bh = Math.ceil(H / s), bg = new Float32Array(bw * bh);
    for (let by = 0; by < bh; by++) for (let bx = 0; bx < bw; bx++) {      // «светлый максимум» блока
      let m = 0;
      for (let y = by * s; y < Math.min(H, by * s + s); y += 3) for (let x = bx * s; x < Math.min(W, bx * s + s); x += 3) {
        const i = (y * W + x) * 4, l = o[i] * .3 + o[i+1] * .59 + o[i+2] * .11; if (l > m) m = l;
      }
      bg[by * bw + bx] = m;
    }
    const sm = new Float32Array(bw * bh);                                  // сглаживаем
    for (let by = 0; by < bh; by++) for (let bx = 0; bx < bw; bx++) {
      let t = 0, n = 0;
      for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
        const x = bx + dx, y = by + dy; if (x >= 0 && y >= 0 && x < bw && y < bh) { t += bg[y * bw + x]; n++; }
      }
      sm[by * bw + bx] = Math.max(60, t / n);
    }
    for (let y = 0; y < H; y++) {
      const fy = Math.min(bh - 1.001, Math.max(0, y / s - 0.5)), y0 = fy | 0, ty = fy - y0;
      for (let x = 0; x < W; x++) {
        const fx = Math.min(bw - 1.001, Math.max(0, x / s - 0.5)), x0 = fx | 0, tx = fx - x0;
        const q0 = sm[y0*bw+x0] + (sm[y0*bw+x0+1] - sm[y0*bw+x0]) * tx, q1 = sm[(y0+1)*bw+x0] + (sm[(y0+1)*bw+x0+1] - sm[(y0+1)*bw+x0]) * tx;
        const bgv = q0 + (q1 - q0) * ty, i = (y * W + x) * 4;
        if (filter === 'color') {
          for (let ch = 0; ch < 3; ch++) o[i+ch] = Math.min(255, o[i+ch] * 245 / bgv);
        } else {
          let n = (o[i] * .3 + o[i+1] * .59 + o[i+2] * .11) / bgv;               // 1 — бумага
          let v;
          if (filter === 'bw') v = n > 0.86 ? 255 : n < 0.55 ? 0 : (n - 0.55) / 0.31 * 255;
          else v = Math.min(255, Math.pow(Math.min(1, n * 1.04), 1.6) * 255);
          o[i] = o[i+1] = o[i+2] = v;
        }
      }
    }
  }

  function rotate(c, rot) {
    rot = ((rot % 360) + 360) % 360; if (!rot) return c;
    const r = document.createElement('canvas'), sw = rot % 180 !== 0;
    r.width = sw ? c.height : c.width; r.height = sw ? c.width : c.height;
    const g = r.getContext('2d'); g.translate(r.width / 2, r.height / 2); g.rotate(rot * Math.PI / 180); g.drawImage(c, -c.width / 2, -c.height / 2);
    return r;
  }

  return { detect, render, fallback };
})();
