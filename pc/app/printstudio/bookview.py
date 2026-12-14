"""Просмотр PDF «книжкой»: разворот за разворотом, как будет выглядеть сложенная брошюра."""
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QLinearGradient, QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QVBoxLayout, QWidget
from . import core
from .widgets import button, hbox, label


def spreads(n):
    """Список разворотов [(левая, правая)] с индексами страниц (None — пустая). n — число страниц."""
    pages = list(range(n))
    while len(pages) % 4:                      # в брошюре число страниц кратно 4
        pages.append(None)
    seq = pages
    out = [(None, seq[0])]                     # обложка справа
    for i in range(1, len(seq) - 1, 2):
        out.append((seq[i], seq[i + 1]))
    if seq[-1] is not None:
        out.append((seq[-1], None))            # задняя сторона обложки слева
    return out


class _Canvas(QWidget):
    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self.sp = spreads(doc.page_count)
        self.i = 0
        self.cache = {}
        self.setMinimumSize(640, 440)

    def page_img(self, idx, h):
        if idx is None or idx >= self.doc.page_count:
            return None
        key = (idx, h)
        if key not in self.cache:
            if len(self.cache) > 24:
                self.cache.clear()
            page = self.doc[idx]
            dpi = max(40, int(h / (page.rect.height / 72)))
            self.cache[key] = core.render_pdf_page(self.doc, idx, dpi)
        return self.cache[key]

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        pal = core.palette()
        p.fillRect(self.rect(), QColor(pal["bg"]))
        W, H = self.width(), self.height()
        ph = H - 50
        ref = self.page_img(0, ph)
        ratio = (ref.width() / ref.height()) if ref and ref.height() else 0.707
        pw = ph * ratio
        if pw * 2 > W - 30:
            pw = (W - 30) / 2
            ph = pw / ratio
        cx, top = W / 2, (H - ph) / 2
        left, right = self.sp[self.i]
        # тень под книгой
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawRoundedRect(QRectF(cx - pw - 4, top + 8, pw * 2 + 8, ph + 4), 8, 8)
        for idx, x, is_left in ((left, cx - pw, True), (right, cx, False)):
            r = QRectF(x, top, pw, ph)
            if idx is None:
                if (is_left and self.i == 0) or (not is_left and self.i == len(self.sp) - 1):
                    continue
                p.setBrush(QColor("#f4f1ea"))
                p.drawRect(r)
                continue
            p.setBrush(QColor("white"))
            p.drawRect(r)
            im = self.page_img(idx, int(ph))
            if im is not None:
                p.drawImage(r, im)
            p.setPen(QColor(120, 120, 120))
            p.drawText(QRectF(x, top + ph + 4, pw, 18), Qt.AlignCenter, str(idx + 1))
            p.setPen(Qt.NoPen)
        # изгиб корешка
        g = QLinearGradient(cx - 26, 0, cx + 26, 0)
        g.setColorAt(0, QColor(0, 0, 0, 0))
        g.setColorAt(0.5, QColor(0, 0, 0, 55))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(cx - 26, top, 52, ph), g)
        p.end()


class BookView(QDialog):
    def __init__(self, doc, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Просмотр книжкой")
        self.resize(980, 640)
        lay = QVBoxLayout(self)
        self.cv = _Canvas(doc)
        lay.addWidget(self.cv, 1)
        self.info = label("", "Muted")
        self.info.setAlignment(Qt.AlignCenter)
        self.prev = button("", icon_name="left", tip="Назад (←)")
        self.next = button("", icon_name="right", tip="Вперёд (→)")
        self.prev.clicked.connect(lambda: self.go(-1))
        self.next.clicked.connect(lambda: self.go(1))
        lay.addWidget(hbox(self.prev, None, self.info, None, self.next))
        QShortcut(QKeySequence(Qt.Key_Left), self, activated=lambda: self.go(-1))
        QShortcut(QKeySequence(Qt.Key_Right), self, activated=lambda: self.go(1))
        self.go(0)

    def go(self, d):
        c = self.cv
        c.i = max(0, min(len(c.sp) - 1, c.i + d))
        l, r = c.sp[c.i]
        pages = [str(x + 1) for x in (l, r) if x is not None and x < c.doc.page_count]
        what = "обложка" if c.i == 0 else ("задняя сторона" if c.i == len(c.sp) - 1 else "разворот")
        self.info.setText(f"{what} · стр. {' – '.join(pages) or '—'} · {c.i + 1} из {len(c.sp)}")
        self.prev.setEnabled(c.i > 0)
        self.next.setEnabled(c.i < len(c.sp) - 1)
        c.update()
