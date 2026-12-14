"""Принты и открытки: паспарту, подпись и год, несколько копий на листе с метками реза,
оборот открытки. И предпросмотр работы в раме на стене."""
import datetime
import math
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QImage, QLinearGradient, QFont, QRadialGradient

from . import core

FORMATS = [("10x15", "Открытка 10×15", 100, 150), ("A6", "Открытка A6", 105, 148), ("13x18", "Принт 13×18", 127, 178),
           ("A5", "Принт A5", 148, 210), ("A4", "Принт A4", 210, 297), ("sq", "Квадрат 15×15", 150, 150),
           ("custom", "Свой размер", 0, 0)]


def item_size(fmt, cw=0, ch=0, land=False):
    for k, _, w, h in FORMATS:
        if k == fmt:
            if k == "custom":
                w, h = cw, ch
            if land:
                w, h = max(w, h), min(w, h)
            else:
                w, h = min(w, h), max(w, h)
            return w, h
    return 100, 150


def draw_item(p, rect, img, k, mat=8.0, bottom=0.0, caption=("", ""), fill=True, line=False):
    """Одна работа в прямоугольнике rect (px): паспарту mat мм, снизу добавочно bottom мм, подписи."""
    mx = mat * k
    win = QRectF(rect.x() + mx, rect.y() + mx, rect.width() - 2 * mx, rect.height() - 2 * mx - bottom * k)
    p.save()
    p.setClipRect(rect)
    if img is not None and win.width() > 2 and win.height() > 2:
        core.draw_image_in(p, img, win, "fill" if fill else "fit")
    p.restore()
    if line and mat > 0:
        p.setPen(QPen(QColor("#9a9a9a"), max(1, 0.15 * k)))
        p.setBrush(Qt.NoBrush)
        g = 1.2 * k
        p.drawRect(win.adjusted(-g, -g, g, g))
    left, right = caption
    if (left or right) and (mat > 2 or bottom > 2):
        f = QFont("Segoe UI")
        f.setPixelSize(max(6, int(min(3.2, max(2.2, (mat + bottom) * 0.16)) * k)))
        f.setItalic(True)
        p.setFont(f)
        p.setPen(QColor("#555"))
        y0 = win.bottom() + 1.2 * k
        hh = rect.bottom() - y0
        if left:
            p.drawText(QRectF(win.x(), y0, win.width() * 0.62, hh), Qt.AlignLeft | Qt.AlignVCenter, left)
        if right:
            p.drawText(QRectF(win.x() + win.width() * 0.38, y0, win.width() * 0.62, hh),
                       Qt.AlignRight | Qt.AlignVCenter, right)


def crop_marks(p, rect, k):
    p.setPen(QPen(QColor("#777"), max(1, 0.12 * k)))
    L, g = 4 * k, 1 * k
    for x in (rect.left(), rect.right()):
        for y in (rect.top(), rect.bottom()):
            dx = -1 if x == rect.left() else 1
            dy = -1 if y == rect.top() else 1
            p.drawLine(QPointF(x + dx * g, y), QPointF(x + dx * (g + L), y))
            p.drawLine(QPointF(x, y + dy * g), QPointF(x, y + dy * (g + L)))


def layout(sheet_w, sheet_h, w, h, gap=8, margin=6):
    """Сетка копий размера w×h (мм) на листе. Возвращает [(x,y)] в мм и признак поворота."""
    best = ([], False)
    for rot in (False, True):
        a, b = (h, w) if rot else (w, h)
        cols = int((sheet_w - 2 * margin + gap) // (a + gap))
        rows = int((sheet_h - 2 * margin + gap) // (b + gap))
        if cols * rows > len(best[0]):
            bw, bh = cols * a + (cols - 1) * gap, rows * b + (rows - 1) * gap
            x0, y0 = (sheet_w - bw) / 2, (sheet_h - bh) / 2
            best = ([(x0 + c * (a + gap), y0 + r * (b + gap)) for r in range(rows) for c in range(cols)], rot)
    return best


def postcard_back(p, rect, k, author=""):
    """Оборот открытки: линии для адреса, место для марки, текст слева."""
    W, H = rect.width(), rect.height()
    land = W > H
    p.setPen(QPen(QColor("#999"), max(1, 0.2 * k)))
    if land:
        mid = rect.x() + W / 2
        p.drawLine(QPointF(mid, rect.y() + 8 * k), QPointF(mid, rect.bottom() - 8 * k))
        sx, sy = rect.right() - 6 * k - 22 * k, rect.y() + 6 * k
        p.drawRect(QRectF(sx, sy, 22 * k, 26 * k))
        y = rect.y() + H * 0.45
        while y < rect.bottom() - 8 * k:
            p.drawLine(QPointF(mid + 5 * k, y), QPointF(rect.right() - 6 * k, y))
            y += 9 * k
    else:
        mid = rect.y() + H / 2
        p.drawLine(QPointF(rect.x() + 8 * k, mid), QPointF(rect.right() - 8 * k, mid))
        sx, sy = rect.right() - 6 * k - 22 * k, mid + 5 * k
        p.drawRect(QRectF(sx, sy, 22 * k, 26 * k))
        y = mid + 38 * k
        while y < rect.bottom() - 8 * k:
            p.drawLine(QPointF(rect.x() + 6 * k, y), QPointF(rect.right() - 6 * k, y))
            y += 9 * k
    if author:
        f = QFont("Segoe UI")
        f.setPixelSize(max(6, int(2.2 * k)))
        p.setFont(f)
        p.setPen(QColor("#888"))
        p.drawText(QRectF(rect.x() + 5 * k, rect.bottom() - 7 * k, W / 2, 5 * k), Qt.AlignLeft | Qt.AlignVCenter,
                   author)


# ----------------------------------------------------------------- рама на стене
FRAMES = [("black", "Чёрная", "#1d1d1f"), ("white", "Белая", "#f4f4f2"), ("oak", "Светлое дерево", "#c9a57a"),
          ("walnut", "Тёмное дерево", "#5a3a22"), ("gold", "Золото", "#c8a24a"), ("silver", "Серебро", "#b9bcc0"),
          ("none", "Без рамы", "")]
MATS = [("white", "Белое", "#fbfbf8"), ("cream", "Кремовое", "#f1e9d8"), ("black", "Чёрное", "#1f1f1f"),
        ("none", "Без паспарту", "")]
WALLS = [("white", "Белая стена", "#efeeea"), ("grey", "Серая", "#c9cbcd"), ("beige", "Бежевая", "#ddd0bb"),
         ("green", "Тёмно-зелёная", "#3f5247"), ("blue", "Тёмно-синяя", "#2d3b52"), ("brick", "Кирпич", "#9c4f3f")]


def _shade(c, f):
    c = QColor(c)
    if f >= 1:
        return c.lighter(int(f * 100))
    return c.darker(int(100 / f))


def frame_scene(img, art_w, art_h, mat_mm=50, frame_mm=25, frame="black", mat="white", wall="white",
                width_px=1400, furniture=True):
    """Сцена: стена, (диван для масштаба), рама с паспарту и работой. art_w/h — размер работы в мм."""
    H = int(width_px * 0.68)
    scene = QImage(width_px, H, QImage.Format_RGB32)
    wall_c = dict((k, c) for k, _, c in WALLS).get(wall, "#efeeea")
    p = QPainter(scene)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    g = QRadialGradient(QPointF(width_px * 0.5, H * 0.25), width_px * 0.8)
    g.setColorAt(0, _shade(wall_c, 1.06))
    g.setColorAt(1, _shade(wall_c, 0.86))
    p.fillRect(scene.rect(), g)
    if wall == "brick":
        p.setPen(QPen(_shade(wall_c, 0.75), 1.2))
        bh = H / 34
        for r in range(36):
            y = r * bh
            p.drawLine(QPointF(0, y), QPointF(width_px, y))
            off = (r % 2) * bh * 1.3
            x = -off
            while x < width_px:
                p.drawLine(QPointF(x, y), QPointF(x, y + bh))
                x += bh * 2.6
    has_mat0 = mat != "none" and mat_mm > 0
    has_fr0 = frame != "none" and frame_mm > 0
    ow_mm = art_w + 2 * (mat_mm if has_mat0 else 0) + 2 * (frame_mm if has_fr0 else 0)
    oh_mm = art_h + 2 * (mat_mm if has_mat0 else 0) + 2 * (frame_mm if has_fr0 else 0)
    if furniture:
        k = width_px / 2600.0
    else:                                   # крупный план: рама занимает большую часть кадра
        k = min(width_px * 0.5 / ow_mm, H * 0.66 / oh_mm)
    floor_y = H * 0.93
    sofa_h = 0
    if furniture:
        sofa_w, sofa_h = 1900 * k, 820 * k
        sx = (width_px - sofa_w) / 2
        sy = floor_y - sofa_h
        sofa = QColor("#8d8f91") if wall not in ("grey",) else QColor("#5f6b73")
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawRoundedRect(QRectF(sx - 10, floor_y - 12, sofa_w + 20, 22), 10, 10)
        p.setBrush(sofa.darker(115))
        p.drawRoundedRect(QRectF(sx, sy + sofa_h * 0.05, sofa_w, sofa_h * 0.6), 18, 18)          # спинка
        p.setBrush(sofa)
        p.drawRoundedRect(QRectF(sx - 30 * k, sy + sofa_h * 0.35, 230 * k, sofa_h * 0.6), 16, 16)  # подлокотники
        p.drawRoundedRect(QRectF(sx + sofa_w - 200 * k, sy + sofa_h * 0.35, 230 * k, sofa_h * 0.6), 16, 16)
        p.setBrush(sofa.lighter(108))
        p.drawRoundedRect(QRectF(sx + 170 * k, sy + sofa_h * 0.52, sofa_w - 340 * k, sofa_h * 0.33), 14, 14)
        p.setBrush(sofa.darker(140))
        for lx in (sx + 80 * k, sx + sofa_w - 110 * k):
            p.drawRect(QRectF(lx, floor_y - 40 * k, 30 * k, 40 * k))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(0, 0, 0, 28))
    p.drawRect(QRectF(0, floor_y, width_px, H - floor_y))
    # рама
    has_mat = mat != "none" and mat_mm > 0
    has_frame = frame != "none" and frame_mm > 0
    m = mat_mm if has_mat else 0
    fw = frame_mm if has_frame else 0
    ow, oh = (art_w + 2 * m + 2 * fw) * k, (art_h + 2 * m + 2 * fw) * k
    top_space = (floor_y - sofa_h) if furniture else floor_y
    cx = width_px / 2
    cy = top_space - 250 * k - oh / 2 if furniture else floor_y * 0.48
    cy = max(oh / 2 + 20, cy)
    outer = QRectF(cx - ow / 2, cy - oh / 2, ow, oh)
    for i in range(10):                                  # мягкая тень
        a = 14 - i
        p.setBrush(QColor(0, 0, 0, max(0, a)))
        d = i * 2.2
        p.drawRoundedRect(outer.adjusted(-d * 0.6 + 6, -d * 0.4 + 10, d * 0.6 + 6, d * 0.9 + 14), 4 + d, 4 + d)
    if has_frame:
        fc = QColor(dict((k2, c) for k2, _, c in FRAMES)[frame])
        f = fw * k
        inner = outer.adjusted(f, f, -f, -f)
        sides = [((outer.topLeft(), outer.topRight(), inner.topRight(), inner.topLeft()), 1.18),
                 ((outer.topLeft(), inner.topLeft(), inner.bottomLeft(), outer.bottomLeft()), 1.06),
                 ((outer.topRight(), outer.bottomRight(), inner.bottomRight(), inner.topRight()), 0.86),
                 ((outer.bottomLeft(), inner.bottomLeft(), inner.bottomRight(), outer.bottomRight()), 0.74)]
        from PySide6.QtGui import QPolygonF
        for pts, sh in sides:
            col = _shade(fc, sh)
            if frame in ("gold", "silver"):
                gg = QLinearGradient(pts[0], pts[2])
                gg.setColorAt(0, _shade(col, 1.25))
                gg.setColorAt(0.5, col)
                gg.setColorAt(1, _shade(col, 0.8))
                p.setBrush(gg)
            else:
                p.setBrush(col)
            p.drawPolygon(QPolygonF(list(pts)))
        p.setPen(QPen(_shade(fc, 0.6), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(inner)
        p.setPen(Qt.NoPen)
    else:
        inner = outer
    if has_mat:
        mc = QColor(dict((k2, c) for k2, _, c in MATS)[mat])
        p.setBrush(mc)
        p.drawRect(inner)
        p.setBrush(QColor(0, 0, 0, 22))
        p.drawRect(QRectF(inner.x(), inner.y(), inner.width(), max(2, 6 * k)))    # тень от рамы на паспарту
        win = inner.adjusted(m * k, m * k, -m * k, -m * k)
        bev = max(1.5, 2.5 * k)
        p.setBrush(_shade(mc, 1.08) if mat != "black" else QColor("#3a3a3a"))
        p.drawRect(win.adjusted(-bev, -bev, bev, bev))
    else:
        win = inner
    if img is not None:
        core.draw_image_in(p, img, win, "fill")
    if not has_frame and not has_mat:
        p.setPen(QPen(QColor(0, 0, 0, 60), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRect(win)
    # подпись размеров
    f = QFont("Segoe UI")
    f.setPixelSize(max(11, int(width_px / 95)))
    p.setFont(f)
    p.setPen(QColor(255, 255, 255, 220) if QColor(wall_c).lightness() < 120 else QColor(0, 0, 0, 150))
    tw = (art_w + 2 * m + 2 * fw) / 10
    th = (art_h + 2 * m + 2 * fw) / 10
    p.drawText(QRectF(0, 8, width_px - 14, 30), Qt.AlignRight | Qt.AlignTop,
               f"работа {art_w / 10:g}×{art_h / 10:g} см · в раме ≈ {tw:.0f}×{th:.0f} см" +
               (" · диван 190 см" if furniture else ""))
    p.end()
    return scene
