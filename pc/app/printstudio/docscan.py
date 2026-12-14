"""Окна: «Документ с фото телефона» (выравнивание по углам) и «Несколько фото на стекле»."""
import os, time, tempfile

from PIL import Image, ImageOps
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QPainter, QPen, QColor, QPolygonF, QBrush
from PySide6.QtWidgets import (QDialog, QWidget, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem,
                               QAbstractItemView, QFileDialog, QApplication)

from . import core, imgtools as T
from .widgets import label, hbox, button, Seg, field, toggle, SheetPreview, info, warn, thumb_icon


class CornerView(QWidget):
    """Фото с четырьмя перетаскиваемыми углами."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(420, 480)
        self.img = None
        self.q = None
        self.pts = []
        self.drag = -1
        self.setMouseTracking(True)

    def set_image(self, pil, pts):
        self.img = pil
        small = pil.copy()
        small.thumbnail((1400, 1400))
        self.scale_src = pil.width / small.width
        self.q = core.pil_to_qimage(small)
        self.pts = [QPointF(x / self.scale_src, y / self.scale_src) for x, y in pts]
        self.update()

    def corners(self):
        return [(p.x() * self.scale_src, p.y() * self.scale_src) for p in self.pts]

    def _tr(self):
        if self.q is None:
            return 1, 0, 0
        k = min((self.width() - 20) / self.q.width(), (self.height() - 20) / self.q.height())
        ox = (self.width() - self.q.width() * k) / 2
        oy = (self.height() - self.q.height() * k) / 2
        return k, ox, oy

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(40, 42, 48))
        if self.q is None:
            return
        k, ox, oy = self._tr()
        p.drawImage(QRectF(ox, oy, self.q.width() * k, self.q.height() * k), self.q)
        poly = QPolygonF([QPointF(ox + pt.x() * k, oy + pt.y() * k) for pt in self.pts])
        p.setPen(QPen(QColor("#2F6FED"), 2))
        p.setBrush(QColor(47, 111, 237, 40))
        p.drawPolygon(poly)
        for pt in poly:
            p.setBrush(QColor("white"))
            p.setPen(QPen(QColor("#2F6FED"), 3))
            p.drawEllipse(pt, 9, 9)

    def _hit(self, pos):
        k, ox, oy = self._tr()
        for i, pt in enumerate(self.pts):
            if (QPointF(ox + pt.x() * k, oy + pt.y() * k) - pos).manhattanLength() < 24:
                return i
        return -1

    def mousePressEvent(self, e):
        self.drag = self._hit(e.position())

    def mouseMoveEvent(self, e):
        if self.drag < 0 or self.q is None:
            self.setCursor(Qt.PointingHandCursor if self._hit(e.position()) >= 0 else Qt.ArrowCursor)
            return
        k, ox, oy = self._tr()
        x = min(max(0, (e.position().x() - ox) / k), self.q.width())
        y = min(max(0, (e.position().y() - oy) / k), self.q.height())
        self.pts[self.drag] = QPointF(x, y)
        self.update()

    def mouseReleaseEvent(self, e):
        if self.drag >= 0:
            self.drag = -1
            self.changed.emit()


class DocScanDialog(QDialog):
    """Фото листа с телефона → ровный «скан»."""

    def __init__(self, parent, path=None):
        super().__init__(parent)
        self.setWindowTitle("Документ с фото телефона")
        self.resize(1100, 720)
        self.result_img = None
        self.src = None
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        left.addWidget(label("Перетащите синие углы точно на углы листа.", "Muted"))
        self.view = CornerView()
        self.view.changed.connect(self.update_result)
        left.addWidget(self.view, 1)
        op = button("Другое фото…", icon_name="open")
        op.clicked.connect(lambda: self.open())
        auto = button("Найти лист автоматически")
        auto.clicked.connect(self.auto)
        full = button("Весь кадр")
        full.clicked.connect(self.full)
        left.addWidget(hbox(op, None, auto, full))
        lay.addLayout(left, 5)
        right = QVBoxLayout()
        self.pv = SheetPreview()
        right.addWidget(self.pv, 1)
        self.mode = Seg(["Цветной", "Серый", "Чёрно-белый"], 1)
        self.mode.changed.connect(self.update_result)
        right.addWidget(field("Вид", self.mode))
        self.a4 = toggle("Пропорции листа A4", True)
        self.a4.toggled.connect(self.update_result)
        right.addWidget(self.a4)
        cancel = button("Отмена")
        cancel.clicked.connect(self.reject)
        ok = button("Готово", primary=True)
        ok.clicked.connect(self.accept)
        right.addWidget(hbox(None, cancel, ok))
        lay.addLayout(right, 4)
        if path:
            self.open(path)

    def open(self, path=None):
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Фото документа", "",
                                                  "Изображения (*.jpg *.jpeg *.png *.heic *.webp *.bmp)")
        if not path:
            return False
        try:
            im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        except Exception:
            warn(self, "Не удалось открыть фото.")
            return False
        self.src = im
        self.auto()
        return True

    def auto(self):
        if self.src is None:
            return
        c = T.find_document(self.src)
        if not c:
            c = self._full_pts()
        self.view.set_image(self.src, c)
        self.update_result()

    def _full_pts(self):
        W, H = self.src.size
        m = min(W, H) * 0.04
        return [(m, m), (W - m, m), (W - m, H - m), (m, H - m)]

    def full(self):
        if self.src is not None:
            self.view.set_image(self.src, self._full_pts())
            self.update_result()

    def update_result(self, *a):
        if self.src is None:
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            w = T.warp_document(self.src, self.view.corners(), 1.4142 if self.a4.isChecked() else None)
            if max(w.size) > 3508:
                w.thumbnail((3508, 3508), Image.LANCZOS)
            self.result_img = T.scan_look(w, ["color", "gray", "bw"][self.mode.index()])
        finally:
            QApplication.restoreOverrideCursor()
        self.pv.set_image(core.pil_to_qimage(self.result_img.resize(
            (max(1, self.result_img.width // 4), max(1, self.result_img.height // 4)))))


def auto_docscan(path, mode="gray"):
    """Без окна (для телефона/бота/папки)."""
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    c = T.find_document(im)
    if c:
        im = T.warp_document(im, c, 1.4142)
    if max(im.size) > 3508:
        im.thumbnail((3508, 3508), Image.LANCZOS)
    return T.scan_look(im, mode)


class SplitDialog(QDialog):
    """Найденные на скане фото."""

    def __init__(self, parent, photos, send_to_photo=None):
        super().__init__(parent)
        self.setWindowTitle(f"Найдено фото: {len(photos)}")
        self.resize(900, 560)
        self.photos = photos
        self.send_to_photo = send_to_photo
        lay = QVBoxLayout(self)
        lay.addWidget(label("Каждое фото вырезано и выровнено. Выберите, что сделать.", "Muted"))
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        from PySide6.QtCore import QSize
        self.list.setIconSize(QSize(220, 220))
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        for i, p in enumerate(photos):
            t = p.copy()
            t.thumbnail((440, 440))
            it = QListWidgetItem(thumb_icon(core.pil_to_qimage(t), 220), f"{i + 1}: {p.width}×{p.height}")
            self.list.addItem(it)
        lay.addWidget(self.list, 1)
        self.rest = toggle("Реставрировать (пыль, выцветание, оттенок)", False)
        lay.addWidget(self.rest)
        sv = button("Сохранить в папку…", icon_name="save")
        sv.clicked.connect(self.save)
        ph = button("Печатать в «Фото»", primary=True, icon_name="photo")
        ph.clicked.connect(self.to_photo)
        close = button("Закрыть")
        close.clicked.connect(self.reject)
        lay.addWidget(hbox(sv, None, close, ph))

    def processed(self):
        out = []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for p in self.photos:
                out.append(T.restore(p) if self.rest.isChecked() else p)
        finally:
            QApplication.restoreOverrideCursor()
        return out

    def write(self, folder):
        paths = []
        stamp = time.strftime("%Y%m%d_%H%M%S")
        for i, p in enumerate(self.processed()):
            path = os.path.join(folder, f"фото_{stamp}_{i + 1}.jpg")
            p.save(path, quality=95, dpi=(300, 300))
            paths.append(path)
        return paths

    def save(self):
        d = QFileDialog.getExistingDirectory(self, "Папка для фото", core.settings()["save_dir"] or core.default_save_dir())
        if d:
            ps = self.write(d)
            info(self, f"Сохранено фото: {len(ps)}\n{d}")

    def to_photo(self):
        d = os.path.join(tempfile.gettempdir(), "PrintStudio_split")
        os.makedirs(d, exist_ok=True)
        ps = self.write(d)
        self.accept()
        if self.send_to_photo:
            self.send_to_photo(ps)
