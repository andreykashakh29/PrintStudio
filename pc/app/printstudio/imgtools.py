"""Обработка картинок без интернета: удаление фона, увеличение, контур, тональные зоны, сетка."""
import os, threading, urllib.request

import numpy as np
from PIL import Image, ImageFilter, ImageOps, ImageEnhance, ImageDraw, ImageFont

from . import core

MODEL_FAST = "u2netp.onnx"                 # входит в программу (4,5 МБ)
MODEL_HQ = "isnet-general-use.onnx"        # скачивается по кнопке (170 МБ), точнее по волосам и краям
HQ_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx"
_sessions = {}
_lock = threading.Lock()


def models_dir():
    d = os.path.join(core.data_dir(), "models")
    os.makedirs(d, exist_ok=True)
    return d


def model_path(name):
    if name == MODEL_FAST:
        return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "models", MODEL_FAST))
    return os.path.join(models_dir(), name)


def hq_installed():
    p = model_path(MODEL_HQ)
    return os.path.exists(p) and os.path.getsize(p) > 100_000_000


def download_hq(progress=None):
    tmp = model_path(MODEL_HQ) + ".part"
    req = urllib.request.Request(HQ_URL, headers={"User-Agent": "PrintStudio"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        got = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            got += len(b)
            if progress and total:
                progress(got, total)
    os.replace(tmp, model_path(MODEL_HQ))
    return True


def _session(name):
    with _lock:
        if name not in _sessions:
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.log_severity_level = 3
            _sessions[name] = ort.InferenceSession(model_path(name), so, providers=["CPUExecutionProvider"])
        return _sessions[name]


def bg_mask(pil, hq=None):
    """Маска переднего плана 0..255 (L) того же размера."""
    if hq is None:
        hq = hq_installed()
    name = MODEL_HQ if hq and hq_installed() else MODEL_FAST
    s = _session(name)
    size = 1024 if name == MODEL_HQ else 320
    im = pil.convert("RGB").resize((size, size), Image.BILINEAR)
    a = np.asarray(im).astype(np.float32)
    a = a / max(1.0, a.max())
    if name == MODEL_HQ:
        a = (a - 0.5) / 1.0
    else:
        a = (a - np.array([0.485, 0.456, 0.406])) / np.array([0.229, 0.224, 0.225])
    a = a.transpose(2, 0, 1)[None].astype(np.float32)
    out = s.run(None, {s.get_inputs()[0].name: a})[0][0, 0]
    out = (out - out.min()) / max(1e-6, out.max() - out.min())
    m = Image.fromarray((out * 255).astype(np.uint8)).resize(pil.size, Image.BILINEAR)
    return m


def remove_bg(pil, hq=None, soft=True):
    """RGBA с прозрачным фоном."""
    m = bg_mask(pil, hq)
    if not soft:
        m = m.point(lambda v: 255 if v > 128 else 0)
    else:
        # чуть поджимаем полупрозрачный край
        m = m.point(lambda v: 0 if v < 20 else (255 if v > 235 else v))
    out = pil.convert("RGBA")
    out.putalpha(m)
    return out


def on_background(rgba, color=(255, 255, 255)):
    bg = Image.new("RGB", rgba.size, color)
    bg.paste(rgba, mask=rgba.split()[-1])
    return bg


def upscale(pil, factor=2, sharpen=True):
    """Увеличение для печати: Lanczos в несколько шагов + аккуратная резкость по краям."""
    im = pil.convert("RGBA") if pil.mode == "RGBA" else pil.convert("RGB")
    w, h = im.size
    tw, th = int(w * factor), int(h * factor)
    while im.width * 1.5 < tw:
        im = im.resize((int(im.width * 1.5), int(im.height * 1.5)), Image.LANCZOS)
    im = im.resize((tw, th), Image.LANCZOS)
    if sharpen:
        im = im.filter(ImageFilter.UnsharpMask(radius=1.2 * factor ** 0.5, percent=70, threshold=2))
    return im


def needed_factor(px, mm, dpi=300):
    """Во сколько раз увеличить, чтобы получить dpi на печати."""
    return max(1.0, dpi * mm / 25.4 / max(1, px))


# ------------------------------------------------------------------ контур и тон
def _gray(pil):
    return np.asarray(ImageOps.grayscale(pil.convert("RGB"))).astype(np.float32)


def sketch(pil, detail=50, darkness=50):
    """Карандашный набросок (осветление основы)."""
    g = _gray(pil)
    r = 2 + (100 - detail) / 8
    blur = np.asarray(Image.fromarray(255 - g.astype(np.uint8)).filter(ImageFilter.GaussianBlur(r))).astype(np.float32)
    out = np.clip(g * 255 / np.maximum(1, 255 - blur), 0, 255)
    gamma = 0.6 + darkness / 50
    out = 255 * (out / 255) ** gamma
    return Image.fromarray(out.astype(np.uint8))


def sobel(g):
    gx = np.zeros_like(g)
    gy = np.zeros_like(g)
    gx[1:-1, 1:-1] = (g[:-2, 2:] + 2 * g[1:-1, 2:] + g[2:, 2:]) - (g[:-2, :-2] + 2 * g[1:-1, :-2] + g[2:, :-2])
    gy[1:-1, 1:-1] = (g[2:, :-2] + 2 * g[2:, 1:-1] + g[2:, 2:]) - (g[:-2, :-2] + 2 * g[:-2, 1:-1] + g[:-2, 2:])
    return np.hypot(gx, gy)


def lines(pil, detail=50, thickness=1, max_side=2400):
    """Чистые линии для обводки/перевода на холст."""
    im = pil.convert("RGB")
    if max(im.size) > max_side:
        im.thumbnail((max_side, max_side), Image.LANCZOS)
    k = max(im.size) / 1200
    blur = (1.0 + (100 - detail) / 25) * k
    g = np.asarray(ImageOps.grayscale(im).filter(ImageFilter.GaussianBlur(blur))).astype(np.float32)
    mag = sobel(g)
    thr = np.percentile(mag, 97 - detail * 0.12)
    edge = mag > thr
    e = Image.fromarray((edge * 255).astype(np.uint8))
    e = e.filter(ImageFilter.MedianFilter(3))       # убрать «пыль»
    t = int(thickness * max(1, round(k)))
    if t > 1:
        e = e.filter(ImageFilter.MaxFilter(t * 2 - 1 if t * 2 - 1 >= 3 else 3))
    out = ImageOps.invert(e)
    return out.resize(pil.size, Image.LANCZOS).point(lambda v: 255 if v > 160 else 0)


def coloring(pil, colors=10, detail=50, thickness=2):
    """Раскраска: границы цветовых зон."""
    im = pil.convert("RGB")
    im.thumbnail((1400, 1400), Image.LANCZOS)
    im = im.filter(ImageFilter.MedianFilter(5 if detail < 60 else 3))
    q = im.quantize(colors=int(colors), method=Image.Quantize.MEDIANCUT)
    a = np.asarray(q).astype(np.int32)
    edge = np.zeros(a.shape, bool)
    edge[:-1, :] |= a[:-1, :] != a[1:, :]
    edge[:, :-1] |= a[:, :-1] != a[:, 1:]
    e = Image.fromarray((edge * 255).astype(np.uint8))
    # убрать мелкие крапинки
    e = e.filter(ImageFilter.MaxFilter(3)) if thickness >= 2 else e
    if thickness >= 3:
        e = e.filter(ImageFilter.MaxFilter(3))
    out = ImageOps.invert(e).resize(pil.size, Image.LANCZOS).point(lambda v: 255 if v > 150 else 0)
    return out, q.convert("RGB").resize(pil.size, Image.NEAREST)


def notan(pil, levels=3, smooth=50):
    """Тональные зоны: 2–5 тонов (нотан). Помогает увидеть композицию светотени."""
    g = ImageOps.grayscale(pil.convert("RGB"))
    r = max(0.5, smooth / 12 * max(g.size) / 1500)
    g = g.filter(ImageFilter.GaussianBlur(r))
    a = np.asarray(g).astype(np.float32)
    # пороги по квантилям, чтобы зоны были осмысленными на любом фото
    qs = np.percentile(a, [100 * i / levels for i in range(1, levels)])
    idx = np.digitize(a, qs)
    tones = np.linspace(20, 250, levels)
    return Image.fromarray(tones[idx].astype(np.uint8))


def value_steps(pil, steps=5):
    return notan(pil, steps, 20)


def grid_overlay(pil, cells=6, color=(220, 40, 40), labels=True, diagonals=False):
    """Сетка для перерисовки по клеткам."""
    im = pil.convert("RGB").copy()
    d = ImageDraw.Draw(im)
    w, h = im.size
    cs = max(w, h) / cells
    cols = max(1, round(w / cs))
    rows = max(1, round(h / cs))
    lw = max(1, int(max(w, h) / 900))
    for i in range(cols + 1):
        x = int(i * w / cols)
        d.line([(x, 0), (x, h)], fill=color, width=lw)
    for j in range(rows + 1):
        y = int(j * h / rows)
        d.line([(0, y), (w, y)], fill=color, width=lw)
    if diagonals:
        for i in range(cols):
            for j in range(rows):
                x0, y0, x1, y1 = i * w / cols, j * h / rows, (i + 1) * w / cols, (j + 1) * h / rows
                d.line([(x0, y0), (x1, y1)], fill=color + (90,), width=max(1, lw // 2))
                d.line([(x1, y0), (x0, y1)], fill=color + (90,), width=max(1, lw // 2))
    if labels:
        try:
            f = ImageFont.truetype(core.font_file("Arial", True), max(12, int(min(w / cols, h / rows) / 6)))
        except Exception:
            f = ImageFont.load_default()
        for i in range(cols):
            for j in range(rows):
                d.text((i * w / cols + 4 * lw, j * h / rows + 2 * lw), f"{chr(1040 + j) if j < 32 else j}{i + 1}",
                       fill=color, font=f)
    return im, cols, rows


# ------------------------------------------------------------------ несколько фото на стекле
def _label(mask):
    """Связные области (4-соседство) на небольшой маске. Возвращает список массивов координат."""
    h, w = mask.shape
    seen = np.zeros_like(mask, bool)
    comps = []
    for y0 in range(h):
        row = mask[y0]
        for x0 in np.nonzero(row & ~seen[y0])[0]:
            if seen[y0, x0]:
                continue
            stack = [(y0, x0)]
            seen[y0, x0] = True
            pts = []
            while stack:
                y, x = stack.pop()
                pts.append((y, x))
                for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
            comps.append(np.array(pts))
    return comps


def _min_area_angle(pts):
    """Угол (градусы), при котором прямоугольник вокруг точек минимален."""
    best = (1e18, 0.0)
    c = pts.mean(axis=0)
    p = pts - c
    for a in np.arange(-20, 20.01, 0.25):
        r = np.radians(a)
        x = p[:, 1] * np.cos(r) - p[:, 0] * np.sin(r)
        y = p[:, 1] * np.sin(r) + p[:, 0] * np.cos(r)
        area = (x.max() - x.min()) * (y.max() - y.min())
        if area < best[0]:
            best = (area, a)
    return best[1]


def split_photos(pil, min_frac=0.02):
    """Находит отдельные фото на скане стекла, выравнивает наклон. Возвращает список PIL."""
    im = pil.convert("RGB")
    W, H = im.size
    k = 600 / max(W, H)
    small = im.resize((max(1, int(W * k)), max(1, int(H * k))), Image.BILINEAR)
    a = np.asarray(small).astype(np.int16)
    # фон — по краям скана (крышка сканера)
    border = np.concatenate([a[:3].reshape(-1, 3), a[-3:].reshape(-1, 3), a[:, :3].reshape(-1, 3),
                             a[:, -3:].reshape(-1, 3)])
    bg = np.median(border, axis=0)
    diff = np.abs(a - bg).max(axis=2)
    mask = diff > 28
    m = Image.fromarray((mask * 255).astype(np.uint8))
    m = m.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.MaxFilter(3))
    mask = np.asarray(m) > 128
    out = []
    for pts in _label(mask):
        if len(pts) < min_frac * mask.size:
            continue
        ang = _min_area_angle(pts)
        y0, x0 = pts.min(axis=0)
        y1, x1 = pts.max(axis=0)
        pad = 4
        box = (max(0, int((x0 - pad) / k)), max(0, int((y0 - pad) / k)),
               min(W, int((x1 + pad + 1) / k)), min(H, int((y1 + pad + 1) / k)))
        crop = im.crop(box)
        if abs(ang) > 0.3:
            crop = crop.rotate(-ang, Image.BICUBIC, expand=True, fillcolor=tuple(int(v) for v in bg))
        crop = trim_bg(crop, bg)
        out.append((pts[:, 0].mean(), pts[:, 1].mean(), crop))
    out.sort(key=lambda t: (round(t[0] / 60), t[1]))
    return [c for _, _, c in out]


def trim_bg(im, bg, thr=30, inset=0.006):
    a = np.asarray(im).astype(np.int16)
    d = np.abs(a - np.array(bg)).max(axis=2) > thr
    rows = np.where(d.mean(axis=1) > 0.5)[0]
    cols = np.where(d.mean(axis=0) > 0.5)[0]
    if len(rows) < 10 or len(cols) < 10:
        return im
    i = int(max(im.size) * inset)
    return im.crop((cols[0] + i, rows[0] + i, cols[-1] + 1 - i, rows[-1] + 1 - i))


# ------------------------------------------------------------------ реставрация
def remove_dust(pil, strength=50):
    """Пыль и мелкие царапины: точки, резко отличающиеся от окружения, заменяются медианой."""
    im = pil.convert("RGB")
    size = 5 if strength < 60 else 7
    med = im.filter(ImageFilter.MedianFilter(size))
    a = np.asarray(im).astype(np.int16)
    m = np.asarray(med).astype(np.int16)
    d = np.abs(a - m).max(axis=2)
    thr = 70 - strength * 0.45
    spots = d > thr
    sp = Image.fromarray((spots * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
    spots = np.asarray(sp) > 0
    out = a.copy()
    out[spots] = m[spots]
    return Image.fromarray(out.astype(np.uint8))


def auto_levels(pil, clip=0.6):
    a = np.asarray(pil.convert("RGB")).astype(np.float32)
    out = np.empty_like(a)
    for c in range(3):
        lo, hi = np.percentile(a[:, :, c], [clip, 100 - clip])
        out[:, :, c] = (a[:, :, c] - lo) * 255 / max(1, hi - lo)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def fix_cast(pil):
    """Убирает общий оттенок (пожелтение/покраснение) — «серый мир»."""
    a = np.asarray(pil.convert("RGB")).astype(np.float32)
    mean = a.reshape(-1, 3).mean(axis=0)
    g = mean.mean()
    a = a * (g / np.maximum(1, mean))
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def restore(pil, dust=50, color=True, faded=50, denoise=30, sharp=40, bw=False):
    """Реставрация старого фото без интернета."""
    im = pil.convert("RGB")
    if dust:
        im = remove_dust(im, dust)
    if denoise:
        im = Image.blend(im, im.filter(ImageFilter.MedianFilter(3)), min(1.0, denoise / 60))
    if bw:
        im = ImageOps.grayscale(im)
        im = ImageOps.autocontrast(im, cutoff=0.5).convert("RGB")
    else:
        if color:
            im = fix_cast(im)
        im = auto_levels(im)
        if faded:
            from PIL import ImageEnhance
            im = ImageEnhance.Color(im).enhance(1 + faded / 70)
            im = ImageEnhance.Contrast(im).enhance(1 + faded / 250)
    if sharp:
        im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=int(sharp * 1.6), threshold=3))
    return im


# ------------------------------------------------------------------ документ с фото телефона
def find_document(pil):
    """Четыре угла листа на фото: [(x,y) TL, TR, BR, BL] в пикселях исходника, или None."""
    im = pil.convert("L")
    W, H = im.size
    k = 500 / max(W, H)
    s = im.resize((max(1, int(W * k)), max(1, int(H * k)))).filter(ImageFilter.GaussianBlur(2))
    a = np.asarray(s).astype(np.float32)
    # лист обычно светлее фона: порог Оцу
    hist = np.bincount(a.astype(np.uint8).ravel(), minlength=256).astype(np.float64)
    p = hist / hist.sum()
    w0 = np.cumsum(p)
    mu = np.cumsum(p * np.arange(256))
    with np.errstate(divide="ignore", invalid="ignore"):
        sb = (mu[-1] * w0 - mu) ** 2 / (w0 * (1 - w0))
    t = int(np.nanargmax(sb))
    mask = a > t
    m = Image.fromarray((mask * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))
    mask = np.asarray(m) > 128
    comps = _label(mask)
    if not comps:
        return None
    pts = max(comps, key=len)
    if len(pts) < 0.12 * mask.size:
        return None
    y, x = pts[:, 0].astype(np.float64), pts[:, 1].astype(np.float64)
    tl = pts[np.argmin(x + y)]
    br = pts[np.argmax(x + y)]
    tr = pts[np.argmax(x - y)]
    bl = pts[np.argmin(x - y)]
    return [(float(c[1] / k), float(c[0] / k)) for c in (tl, tr, br, bl)]


def _perspective_coeffs(src, dst):
    """Коэффициенты для Image.transform(PERSPECTIVE): dst-точки → src-точки."""
    A, B = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        B += [u, v]
    return np.linalg.solve(np.array(A, np.float64), np.array(B, np.float64)).tolist()


def warp_document(pil, corners, paper_ratio=None):
    tl, tr, br, bl = corners
    wa = np.hypot(tr[0] - tl[0], tr[1] - tl[1])
    wb = np.hypot(br[0] - bl[0], br[1] - bl[1])
    ha = np.hypot(bl[0] - tl[0], bl[1] - tl[1])
    hb = np.hypot(br[0] - tr[0], br[1] - tr[1])
    w, h = max(wa, wb), max(ha, hb)
    if paper_ratio:                     # подогнать под A4 (1.414)
        if h >= w:
            h = w * paper_ratio
        else:
            w = h * paper_ratio
    w, h = int(w), int(h)
    c = _perspective_coeffs([tl, tr, br, bl], [(0, 0), (w, 0), (w, h), (0, h)])
    return pil.convert("RGB").transform((w, h), Image.PERSPECTIVE, c, Image.BICUBIC)


def scan_look(pil, mode="gray", strength=60):
    """Ровный белый фон, чёткий текст. mode: color | gray | bw."""
    im = pil.convert("RGB")
    W, H = im.size
    r = max(W, H) / 40
    bgimg = im.resize((max(1, W // 8), max(1, H // 8))).filter(ImageFilter.MaxFilter(5)) \
        .filter(ImageFilter.GaussianBlur(r / 8)).resize((W, H), Image.BILINEAR)
    a = np.asarray(im).astype(np.float32)
    b = np.asarray(bgimg).astype(np.float32)
    n = np.clip(a / np.maximum(1, b) * 255, 0, 255)
    if mode == "color":
        n = 255 - (255 - n) * (1 + strength / 150)
        return Image.fromarray(np.clip(n, 0, 255).astype(np.uint8)).filter(ImageFilter.UnsharpMask(1.2, 60, 2))
    g = n.mean(axis=2)
    g = 255 - (255 - g) * (1 + strength / 100)
    g = np.clip(g, 0, 255)
    if mode == "bw":
        g = np.where(g > 150 + strength * 0.4, 255, np.where(g < 110, 0, g * 0.6))
    return Image.fromarray(g.astype(np.uint8)).filter(ImageFilter.UnsharpMask(1.0, 50, 2)).convert("RGB")
