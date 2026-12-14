"""Объёмные «глиняные» иконки: линейный значок превращается в мягкий 3D-предмет с бликом и тенью.
Высота рельефа считается из размытой маски, свет — сверху слева (Фонг). Результат кэшируется на диске."""
import os, hashlib

import numpy as np
from PIL import Image, ImageFilter
from PySide6.QtCore import Qt, QByteArray, QRectF
from PySide6.QtGui import QPixmap, QPainter, QImage, QColor, QIcon

from . import core

# цвет предмета для каждого значка (раздел → свой цвет)
COLORS = {
    "home": "#4C7DFF", "quick": "#FF8A3D", "photo": "#FF5C8A", "collage": "#B46CFF", "docs": "#3D8BFF",
    "edit": "#6C7BFF", "scan": "#19B6A4", "copy": "#8A63F5", "study": "#2FB35A", "art": "#E5559B",
    "draw": "#F08A24", "ai": "#9B5CFF", "remote": "#21A9E1", "phone": "#2DBE7E", "archive": "#C0873C",
    "queue": "#FF7A45", "printer": "#5A6B85", "settings": "#7A8597", "clip": "#F2B01E", "web": "#1FA3C7",
    "tools": "#7D8AA0", "search": "#4C7DFF", "star": "#F5B400", "leaf": "#2FB35A", "open": "#F2A93B",
    "save": "#3D8BFF", "mail": "#E8683A", "trash": "#E5484D", "add": "#2DBE7E",
}


def color_for(name):
    return COLORS.get(name, core.palette()["accent"])


def _cache_dir():
    d = os.path.join(core.data_dir(), "icons3d")
    os.makedirs(d, exist_ok=True)
    return d


def _mask(name, px, stroke=3.2):
    """Альфа-маска значка (линии потолще) размером px×px, float 0..1."""
    from PySide6.QtSvg import QSvgRenderer
    body = core.ICONS.get(name, core.ICONS.get("star", ""))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-1 -1 26 26" fill="none" stroke="#fff" '
           f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    img = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p)
    p.end()
    img = img.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(px, px, 4)[:, :, 3].astype(np.float32) / 255.0
    return a


def _blur(a, r):
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(r))
    return np.asarray(im, np.float32) / 255.0


def _shade(alpha, rgb, px, bump=1.0, light=(-0.5, -0.65, 0.58), spec=0.55, rim=True):
    """Рельеф по маске → RGBA float (px, px, 4)."""
    h = _blur(alpha, px * 0.018) * 0.55 + _blur(alpha, px * 0.035) * 0.45
    h = np.sqrt(np.clip(h, 0, 1))                         # «надутая» форма
    gy, gx = np.gradient(h * px * 0.06 * bump)
    n = np.dstack([-gx, -gy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    L = np.array(light, np.float32)
    L /= np.linalg.norm(L)
    diff = np.clip((n * L).sum(2), 0, 1)
    H = L + np.array([0, 0, 1.0], np.float32)
    H /= np.linalg.norm(H)
    sp = np.clip((n * H).sum(2), 0, 1) ** 28 * spec
    base = np.array(rgb, np.float32) / 255.0
    col = base[None, None, :] * (0.48 + 0.62 * diff[..., None])
    # мягкое «подповерхностное» осветление глины
    col += (1 - col) * (0.10 * diff[..., None])
    col += sp[..., None]
    if rim:   # тёмный край снизу справа — ощущение толщины
        edge = np.clip(_blur(alpha, px * 0.01) - alpha * 0.0, 0, 1)
        shadow_side = np.clip((n[..., 0] * 0.6 + n[..., 1] * 0.8), 0, 1)
        col *= (1 - 0.22 * shadow_side[..., None] * (1 - edge[..., None] * 0.2))
    out = np.dstack([np.clip(col, 0, 1), alpha])
    return out


def _drop_shadow(alpha, px, dx, dy, blur, strength):
    a = np.roll(np.roll(alpha, int(dy), 0), int(dx), 1)
    return _blur(a, blur) * strength


def _compose(layers):
    """Наложение RGBA float слоёв (снизу вверх)."""
    out = np.zeros_like(layers[0])
    for L in layers:
        a = L[..., 3:4]
        out[..., :3] = L[..., :3] * a + out[..., :3] * (1 - a)
        out[..., 3:4] = a + out[..., 3:4] * (1 - a)
    return out


def _to_pixmap(arr, size, dpr):
    px = arr.shape[0]
    rgba = (np.clip(arr, 0, 1) * 255).astype(np.uint8)
    im = Image.fromarray(rgba, "RGBA").resize((int(size * dpr), int(size * dpr)), Image.LANCZOS)
    return im


def _rounded_rect_mask(px, inset, radius):
    from PIL import ImageDraw
    m = Image.new("L", (px, px), 0)
    ImageDraw.Draw(m).rounded_rectangle([inset, inset, px - inset, px - inset], radius=radius, fill=255)
    return np.asarray(m, np.float32) / 255.0


def _render(kind, name, color, size, dpr):
    px = 256
    rgb = QColor(color)
    rgb = (rgb.red(), rgb.green(), rgb.blue())
    if kind == "badge":
        # цветная «подушка» + белый глиняный значок на ней
        plate = _rounded_rect_mask(px, 22, 62)
        top = tuple(min(255, int(c * 1.0 + 40)) for c in rgb)
        p = _shade(plate, rgb, px, bump=0.55, spec=0.35, light=(-0.45, -0.75, 0.75))
        # вертикальный градиент цвета подушки
        g = np.linspace(1.12, 0.86, px, dtype=np.float32)[:, None, None]
        p[..., :3] = np.clip(p[..., :3] * g, 0, 1)
        sh = np.zeros_like(p)
        sh[..., 3] = _drop_shadow(plate, px, 0, 12, 12, 0.35)
        sh[..., :3] = (np.array(rgb, np.float32) / 255.0 * 0.35)[None, None, :]
        m = _mask(name, px, 3.0)
        m = np.pad(m, 0)
        # уменьшаем значок до 56% и центрируем
        im = Image.fromarray((m * 255).astype(np.uint8), "L").resize((int(px * 0.56),) * 2, Image.LANCZOS)
        mm = np.zeros((px, px), np.float32)
        o = (px - im.size[0]) // 2
        mm[o:o + im.size[1], o:o + im.size[0]] = np.asarray(im, np.float32) / 255.0
        ic = _shade(mm, (250, 251, 255), px, bump=1.1, spec=0.45)
        ish = np.zeros_like(ic)
        ish[..., 3] = _drop_shadow(mm, px, 3, 7, 5, 0.45)
        ish[..., :3] = (np.array(rgb, np.float32) / 255.0 * 0.45)[None, None, :]
        arr = _compose([sh, p, ish, ic])
    else:
        m = _mask(name, px, 3.4)
        ic = _shade(m, rgb, px)
        sh = np.zeros_like(ic)
        sh[..., 3] = _drop_shadow(m, px, 4, 9, 7, 0.32)
        arr = _compose([sh, ic])
    return _to_pixmap(arr, size, dpr)


_mem = {}


def pixmap(name, size=24, kind="icon", color=None, dpr=2.0):
    """QPixmap объёмного значка. kind: icon — цветной предмет, badge — белый значок на цветной подушке."""
    color = color or color_for(name)
    key = f"v1|{kind}|{name}|{color}|{size}|{dpr}"
    if key in _mem:
        return _mem[key]
    fn = os.path.join(_cache_dir(), hashlib.md5(key.encode()).hexdigest() + ".png")
    pm = QPixmap()
    if not (os.path.exists(fn) and pm.load(fn)):
        try:
            im = _render(kind, name, color, size, dpr)
            im.save(fn)
            pm.load(fn)
        except Exception:
            core.log_error("icons3d")
            pm = core.icon(name, color, size).pixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    _mem[key] = pm
    return pm


def qicon(name, size=20, color=None):
    if not core.settings().get("icons3d", True):
        return core.icon(name, color, size)
    return QIcon(pixmap(name, size, "icon", color))
