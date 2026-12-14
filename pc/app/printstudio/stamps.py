"""Метки на листах: QR-код, подпись/печать из библиотеки «Мои подписи»."""
import os, io, time, uuid
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QListWidget, QListWidgetItem, QFileDialog)
from PySide6.QtGui import QPixmap, QIcon
from . import core

CORNERS = ["Внизу справа", "Внизу слева", "Внизу по центру", "Вверху справа", "Вверху слева"]


# ------------------------------------------------------------------ библиотека подписей
def signs_dir():
    d = os.path.join(core.data_dir(), "signs")
    os.makedirs(d, exist_ok=True)
    return d


def signs():
    """[(имя, путь)] — PNG с прозрачным фоном."""
    out = []
    for fn in sorted(os.listdir(signs_dir())):
        if fn.lower().endswith(".png"):
            out.append((os.path.splitext(fn)[0], os.path.join(signs_dir(), fn)))
    return out


def trim(img):
    """Обрезает прозрачные поля."""
    img = img.convertToFormat(QImage.Format_ARGB32)
    w, h = img.width(), img.height()
    x0, y0, x1, y1 = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            if img.pixelColor(x, y).alpha() > 8:
                x0, x1, y0, y1 = min(x0, x), max(x1, x), min(y0, y), max(y1, y)
    if x1 < 0:
        return img
    return img.copy(x0, y0, x1 - x0 + 1, y1 - y0 + 1)


def white_to_alpha(img, limit=225):
    img = img.convertToFormat(QImage.Format_ARGB32)
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.red() > limit and c.green() > limit and c.blue() > limit:
                img.setPixelColor(x, y, QColor(0, 0, 0, 0))
    return img


def sign_save(img, name=None):
    name = (name or time.strftime("Подпись %d.%m %H%M%S")).strip()
    name = "".join(ch for ch in name if ch.isalnum() or ch in " ._-")[:40] or uuid.uuid4().hex[:6]
    fn = os.path.join(signs_dir(), name + ".png")
    img = trim(img)
    if img.width() > 900:
        img = img.scaledToWidth(900, Qt.SmoothTransformation)
    img.save(fn)
    return fn


def sign_delete(path):
    try:
        if os.path.dirname(path) == signs_dir():
            os.remove(path)
    except OSError:
        pass


# ------------------------------------------------------------------ рисование
def qr_image(text, px=400):
    import segno
    b = io.BytesIO()
    segno.make(text or "PrintStudio", error="m").save(b, kind="png", scale=8, border=1)
    im = QImage.fromData(b.getvalue())
    return im.scaled(px, px, Qt.KeepAspectRatio, Qt.FastTransformation)


def _spot(corner, W, H, w, h, m):
    if corner == 1:
        return m, H - h - m
    if corner == 2:
        return (W - w) / 2, H - h - m
    if corner == 3:
        return W - w - m, m
    if corner == 4:
        return m, m
    return W - w - m, H - h - m


def overlay(render, qr_text=None, qr_corner=0, qr_mm=18, sign_path=None, sign_corner=0, sign_mm=45,
            first_only=False):
    """Оборачивает рендер листа: рисует QR и/или подпись поверх."""
    qr = qr_image(qr_text) if qr_text else None
    sg = QImage(sign_path) if sign_path and os.path.exists(sign_path) else None

    def r(i, dpi):
        sheet = render(i, dpi)
        p = QPainter(sheet)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        W, H = sheet.width(), sheet.height()
        m = core.mm2px(8, dpi)
        if sg is not None and not sg.isNull():
            w = core.mm2px(sign_mm, dpi)
            h = w * sg.height() / sg.width()
            x, y = _spot(sign_corner, W, H, w, h, m + core.mm2px(6, dpi))
            p.drawImage(QRectF(x, y, w, h), sg)
        if qr is not None:
            s = core.mm2px(qr_mm, dpi)
            x, y = _spot(qr_corner, W, H, s, s, m)
            p.fillRect(QRectF(x - 2, y - 2, s + 4, s + 4), QColor("white"))
            p.drawImage(QRectF(x, y, s, s), qr)
        p.end()
        return sheet
    return r


# ------------------------------------------------------------------ окно «Мои подписи»
class SignLibrary(QDialog):
    """Список сохранённых подписей и печатей; можно добавить из файла или удалить."""
    def __init__(self, parent=None):
        super().__init__(parent)
        from .widgets import button, hbox, label
        self.setWindowTitle("Мои подписи и печати")
        self.resize(520, 420)
        lay = QVBoxLayout(self)
        lay.addWidget(label("Хранятся на этом компьютере. Подпись можно поставить на листы в «Быстрой печати» "
                            "или вставить в PDF в редакторе.", "Muted", wrap=True))
        self.lst = QListWidget()
        self.lst.setViewMode(QListWidget.IconMode)
        self.lst.setIconSize(__import__("PySide6.QtCore", fromlist=["QSize"]).QSize(150, 70))
        self.lst.setResizeMode(QListWidget.Adjust)
        self.lst.setSpacing(8)
        lay.addWidget(self.lst, 1)
        add = button("Добавить из файла…", icon_name="add")
        add.clicked.connect(self.add)
        rm = button("Удалить", icon_name="trash")
        rm.clicked.connect(self.remove)
        ok = button("Готово", primary=True)
        ok.clicked.connect(self.accept)
        lay.addWidget(hbox(add, rm, None, ok))
        self.fill()

    def fill(self):
        self.lst.clear()
        for name, path in signs():
            pm = QPixmap(path)
            bg = QPixmap(150, 70)
            bg.fill(QColor("white"))
            pp = QPainter(bg)
            s = pm.scaled(140, 60, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pp.drawPixmap((150 - s.width()) // 2, (70 - s.height()) // 2, s)
            pp.end()
            it = QListWidgetItem(QIcon(bg), name)
            it.setData(Qt.UserRole, path)
            self.lst.addItem(it)

    def add(self):
        f, _ = QFileDialog.getOpenFileName(self, "Картинка подписи или печати", "", "Изображения (*.png *.jpg *.jpeg *.bmp)")
        if f:
            img = QImage(f)
            if img.isNull():
                return
            if not img.hasAlphaChannel():
                img = white_to_alpha(img)
            sign_save(img, os.path.splitext(os.path.basename(f))[0])
            self.fill()

    def remove(self):
        for it in self.lst.selectedItems():
            sign_delete(it.data(Qt.UserRole))
        self.fill()
