"""Скетчбук и зин: страницы A5 раскладываются на листы A4 для двусторонней печати,
сгиба пополам и сшивки тетрадками. Плюс мини-зин из одного листа (8 страниц)."""
import datetime
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QTransform

from . import core
from .pages_study import Canvas, light

PAGE_KINDS = [("blank", "Чистые"), ("dots", "Точки 5 мм"), ("grid", "Клетка 5 мм"), ("lines", "Линейка 8 мм"),
              ("story", "Раскадровка (6 кадров)"), ("thumbs", "Миниатюры для эскизов"), ("mixed", "Чистые + точки через одну")]


def content_page(kind, dpi, number=None, color="#9aa3ad", outer_right=True):
    """Страница A5 (148×210) нужного вида."""
    cv = Canvas("A5", dpi, False)
    W, H = cv.W, cv.H
    m = 10
    lc = light(color, 0.45)
    if kind == "dots":
        cv.p.setPen(Qt.NoPen)
        cv.p.setBrush(QColor(lc))
        y = m
        while y <= H - m:
            x = m
            while x <= W - m:
                cv.p.drawEllipse(QPointF(x, y), 0.28, 0.28)
                x += 5
            y += 5
        cv.p.setBrush(Qt.NoBrush)
    elif kind == "grid":
        cv.pen(light(color, 0.6), 0.12)
        x = m
        while x <= W - m + 0.01:
            cv.line(x, m, x, H - m)
            x += 5
        y = m
        while y <= H - m + 0.01:
            cv.line(m, y, W - m, y)
            y += 5
    elif kind == "lines":
        cv.pen(light(color, 0.55), 0.15)
        y = m + 12
        while y <= H - m:
            cv.line(m, y, W - m, y)
            y += 8
    elif kind == "story":
        cols, rows = 2, 3
        gw, gh = (W - 2 * m - 6) / cols, (H - 2 * m - 6 * (rows - 1)) / rows
        for r in range(rows):
            for c in range(cols):
                x, y = m + c * (gw + 6), m + r * (gh + 6)
                fh = gh - 12
                cv.pen(color, 0.3)
                cv.rect(x, y, gw, fh)
                cv.pen(light(color, 0.55), 0.15)
                cv.line(x, y + fh + 5, x + gw, y + fh + 5)
                cv.line(x, y + fh + 10, x + gw, y + fh + 10)
    elif kind == "thumbs":
        cols, rows = 3, 4
        gw, gh = (W - 2 * m - 5 * (cols - 1)) / cols, (H - 2 * m - 5 * (rows - 1)) / rows
        cv.pen(light(color, 0.3), 0.25)
        for r in range(rows):
            for c in range(cols):
                cv.rect(m + c * (gw + 5), m + r * (gh + 5), gw, gh, r=1)
    if number is not None:
        al = Qt.AlignRight if outer_right else Qt.AlignLeft
        x = W - m - 20 if outer_right else m
        cv.text(x, H - 7, 20, 4, str(number), 7, False, "#999", al | Qt.AlignTop, wrap=False)
    return cv.done()


def cover_page(dpi, title, author, color="#2f6db5", back=False):
    cv = Canvas("A5", dpi, False)
    W, H = cv.W, cv.H
    if back:
        cv.text(10, H - 18, W - 20, 5, "Сделано в PrintStudio", 7, False, "#aaa", Qt.AlignHCenter | Qt.AlignTop,
                wrap=False)
        return cv.done()
    cv.p.setPen(Qt.NoPen)
    cv.rect(0, 0, W, H, fill=light(color, 0.9))
    cv.pen(color, 0.6)
    cv.rect(9, 9, W - 18, H - 18, r=2)
    cv.pen(light(color, 0.4), 0.25)
    cv.rect(11, 11, W - 22, H - 22, r=1.5)
    t = title or "Скетчбук"
    pt = cv.fit_pt(t, W - 36, 40, 30, 12, True)
    cv.text(18, H * 0.36, W - 36, 44, t, pt, True, color, Qt.AlignHCenter | Qt.AlignTop)
    if author:
        cv.text(18, H * 0.36 + 46, W - 36, 8, author, 12, False, "#444", Qt.AlignHCenter | Qt.AlignTop, wrap=False)
    cv.text(18, H - 30, W - 36, 6, str(datetime.date.today().year), 10, False, "#666",
            Qt.AlignHCenter | Qt.AlignTop, wrap=False)
    cv.text(18, H - 24, W - 36, 5, "если нашли — верните, пожалуйста: ______________________", 6.5, False, "#888",
            Qt.AlignHCenter | Qt.AlignTop, wrap=False)
    return cv.done()


def image_page(img, dpi, fill=False, margin=8, caption=""):
    """Картинка на странице A5 (для зина)."""
    cv = Canvas("A5", dpi, False)
    cv.p.resetTransform()
    W, H = cv.img.width(), cv.img.height()
    m = 0 if fill else core.mm2px(margin, dpi)
    bottom = core.mm2px(8, dpi) if caption and not fill else 0
    cv.p.setRenderHint(QPainter.SmoothPixmapTransform)
    core.draw_image_in(cv.p, img, QRectF(m, m, W - 2 * m, H - 2 * m - bottom), "fill" if fill else "fit")
    cv.p.scale(cv.k, cv.k)
    if caption and not fill:
        cv.text(margin, cv.H - margin - 6, cv.W - 2 * margin, 5, caption, 8, False, "#444",
                Qt.AlignHCenter | Qt.AlignTop, wrap=False)
    return cv.done()


# ----------------------------------------------------------------- раскладка
def impose(n_pages, per_sig):
    """Страницы 0..n-1 (n кратно 4) → список сторон [(левая, правая, лист, лицо?, тетрадка, внутренняя?)].
    Тетрадки по per_sig листов; внутри тетрадки — классический спуск полос для сгиба."""
    sides = []
    sig_pages = per_sig * 4
    start = 0
    sig = 0
    while start < n_pages:
        cnt = min(sig_pages, n_pages - start)
        s = cnt // 4
        for k in range(s):
            last = start + cnt - 1
            sides.append((last - 2 * k, start + 2 * k, k, True, sig, k == s - 1))
            sides.append((start + 2 * k + 1, last - 2 * k - 1, k, False, sig, k == s - 1))
        start += cnt
        sig += 1
    return sides


def side_sheet(left, right, page_fn, dpi, inner=False, front=True, holes=3, marks=True):
    """Лист A4 альбомный: две страницы A5 и метки сгиба/сшивки."""
    sheet = core.new_sheet("A4", True, dpi)
    p = QPainter(sheet)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    W, H = sheet.width(), sheet.height()
    for idx, x in ((left, 0), (right, W / 2)):
        if idx is None:
            continue
        img = page_fn(idx, dpi)
        if img is not None:
            p.drawImage(QRectF(x, 0, W / 2, H), img)
    if marks:
        k = dpi / 25.4
        pen = QPen(QColor("#b0b0b0"), max(1, 0.25 * k), Qt.DashLine)
        p.setPen(pen)
        p.drawLine(QPointF(W / 2, 0), QPointF(W / 2, 6 * k))
        p.drawLine(QPointF(W / 2, H - 6 * k), QPointF(W / 2, H))
        if inner and not front and holes:
            p.setPen(QPen(QColor("#888"), max(1, 0.3 * k)))
            ys = [H * (i + 1) / (holes + 1) for i in range(holes)]
            for y in ys:
                p.drawEllipse(QPointF(W / 2, y), 0.8 * k, 0.8 * k)
    p.end()
    return sheet


def mini_zine(page_fn, dpi):
    """8 страниц на одном листе A4 (альбомный). Верхний ряд перевёрнут.
    Порядок: верх 5 4 3 2 (вверх ногами), низ 6 7 8 1. Разрез — между средними клетками по горизонтали."""
    sheet = core.new_sheet("A4", True, dpi)
    p = QPainter(sheet)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    W, H = sheet.width(), sheet.height()
    cw, ch = W / 4, H / 2
    top = [4, 3, 2, 1]
    bottom = [5, 6, 7, 0]
    for c in range(4):
        for row, order in ((0, top), (1, bottom)):
            img = page_fn(order[c], dpi)
            if img is None:
                continue
            r = QRectF(c * cw, row * ch, cw, ch)
            if row == 0:
                p.save()
                p.translate(r.center())
                p.rotate(180)
                p.drawImage(QRectF(-cw / 2, -ch / 2, cw, ch), img)
                p.restore()
            else:
                p.drawImage(r, img)
    k = dpi / 25.4
    p.setPen(QPen(QColor("#c0c0c0"), max(1, 0.2 * k), Qt.DotLine))
    for c in (1, 2, 3):
        p.drawLine(QPointF(c * cw, 0), QPointF(c * cw, H))
    p.drawLine(QPointF(0, ch), QPointF(cw, ch))
    p.drawLine(QPointF(3 * cw, ch), QPointF(W, ch))
    p.setPen(QPen(QColor("#d04040"), max(1, 0.35 * k)))
    p.drawLine(QPointF(cw, ch), QPointF(3 * cw, ch))          # линия разреза
    p.end()
    return sheet


def mini_page(kind, dpi, number=None):
    """Страница мини-зина (A7-пропорции ≈ 74×105): берём страницу A5 и уменьшаем."""
    return content_page(kind, max(40, dpi // 2), number)
