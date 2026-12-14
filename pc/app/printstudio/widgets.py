"""Общие виджеты интерфейса."""
import os
from PySide6.QtCore import (Qt, Signal, QRectF, QPointF, QThread, QObject, QSize, QTimer, QVariantAnimation,
                            QEasingCurve, QPropertyAnimation)
from PySide6.QtGui import QPainter, QColor, QImage, QPixmap, QIcon, QPen
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QFrame, QLabel, QButtonGroup,
                               QCheckBox, QSpinBox, QComboBox, QSizePolicy, QListWidget, QListWidgetItem,
                               QFileDialog, QScrollArea, QProgressDialog, QApplication, QMessageBox,
                               QAbstractItemView)

from . import core


def label(text, obj=None, wrap=False):
    l = QLabel(text)
    if obj:
        l.setObjectName(obj)
    if wrap:
        l.setWordWrap(True)
    return l


def hbox(*items, spacing=8, margins=(0, 0, 0, 0)):
    w = QWidget()
    l = QHBoxLayout(w)
    l.setContentsMargins(*margins)
    l.setSpacing(spacing)
    for it in items:
        if it is None:
            l.addStretch(1)
        elif isinstance(it, int):
            l.addSpacing(it)
        else:
            l.addWidget(it)
    return w


def vbox(*items, spacing=8, margins=(0, 0, 0, 0)):
    w = QWidget()
    l = QVBoxLayout(w)
    l.setContentsMargins(*margins)
    l.setSpacing(spacing)
    for it in items:
        if it is None:
            l.addStretch(1)
        elif isinstance(it, int):
            l.addSpacing(it)
        else:
            l.addWidget(it)
    return w


def button(text, primary=False, icon_name=None, tip=None, obj=None):
    b = QPushButton(text)
    if primary:
        b.setObjectName("Primary")
    if obj:
        b.setObjectName(obj)
    if icon_name:
        b.setIcon(core.icon(icon_name, "white" if primary else None))
        b.setIconSize(QSize(16, 16))
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


class Seg(QFrame):
    """Сегментный переключатель."""
    changed = Signal(int)

    def __init__(self, options, current=0):
        super().__init__()
        self.setObjectName("SegBox")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, t in enumerate(options):
            b = QPushButton(t)
            b.setObjectName("Seg")
            b.setCheckable(True)
            b.setMinimumWidth(10)
            b.setCursor(Qt.PointingHandCursor)
            self.group.addButton(b, i)
            lay.addWidget(b)
        self.group.button(current).setChecked(True)
        self.group.idClicked.connect(self.changed.emit)

    def index(self):
        return self.group.checkedId()

    def text(self):
        return self.group.checkedButton().text()

    def set_index(self, i):
        self.group.button(i).setChecked(True)


# быстрый выбор бумаги: (кнопка, тип бумаги, качество, без полей)
PAPER_CHIPS = [("Обычная", "Обычная бумага", "Стандарт", False),
               ("Глянец", "Фотобумага глянцевая", "Высокое", True),
               ("Матовая", "Фотобумага матовая", "Высокое", False)]


def paper_chips(current="Обычная бумага"):
    names = [m for _, m, _, _ in PAPER_CHIPS]
    seg = Seg([c for c, _, _, _ in PAPER_CHIPS], names.index(current) if current in names else 0)
    seg.setToolTip("Тип бумаги сразу выставляется в драйвере Canon, цвет подстраивается под бумагу")
    return seg


def paper_chip_media(seg):
    return PAPER_CHIPS[seg.index()][1]


def field(title, widget):
    return vbox(label(title, "Muted", wrap=True), widget, spacing=4)


def toggle(text, checked=False, tip=None):
    c = QCheckBox(text)
    c.setChecked(checked)
    c.setCursor(Qt.PointingHandCursor)
    c.setLayoutDirection(Qt.LeftToRight)
    if tip:
        c.setToolTip(tip)
    return c


def spin(value=1, lo=1, hi=99, suffix=""):
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(value)
    if suffix:
        s.setSuffix(suffix)
    return s


def combo(items, current=None):
    c = QComboBox()
    c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    c.setMinimumContentsLength(8)
    for it in items:
        if isinstance(it, tuple):
            c.addItem(it[1], it[0])
        else:
            c.addItem(it, it)
    if current is not None:
        i = c.findData(current)
        if i >= 0:
            c.setCurrentIndex(i)
    return c


def paper_combo(current="A4"):
    return combo([(k, t) for k, t, _ in core.PAPERS], current)


class SheetPreview(QWidget):
    """Показывает лист бумаги с тенью. Колесо мыши — увеличение, перетаскивание — сдвиг,
    двойной щелчок — вернуть целиком."""

    def __init__(self):
        super().__init__()
        self.setObjectName("Canvas")
        self.img = None
        self.caption = ""
        self.zoom = 1.0
        self.pan = QPointF(0, 0)
        self._drag = None
        self._fade = 1.0
        self.setMinimumSize(300, 300)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self.setToolTip("Колесо мыши — увеличить · перетащить — сдвинуть · двойной щелчок — весь лист")
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(220)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._on_fade)

    def _on_fade(self, v):
        self._fade = float(v)
        self.update()

    def set_image(self, img, caption=""):
        first = self.img is None or self.img.isNull() or (img is not None and self.img.size() != img.size())
        self.img = img
        self.caption = caption
        if first:
            self.zoom = 1.0
            self.pan = QPointF(0, 0)
            self._anim.stop()
            self._anim.start()
        self.update()

    def _base(self):
        cap_h = 28 if self.caption else 0
        avail = QRectF(24, 20, self.width() - 48, self.height() - 40 - cap_h)
        s = min(avail.width() / self.img.width(), avail.height() / self.img.height())
        return avail, s

    def _rect(self):
        avail, s = self._base()
        s *= self.zoom
        w, h = self.img.width() * s, self.img.height() * s
        return QRectF(avail.x() + (avail.width() - w) / 2 + self.pan.x(),
                      avail.y() + (avail.height() - h) / 2 + self.pan.y(), w, h)

    def wheelEvent(self, e):
        if self.img is None or self.img.isNull():
            return
        old = self._rect()
        f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        nz = max(1.0, min(12.0, self.zoom * f))
        if nz == self.zoom:
            return
        pos = e.position()
        rx = (pos.x() - old.x()) / old.width()
        ry = (pos.y() - old.y()) / old.height()
        self.zoom = nz
        if nz == 1.0:
            self.pan = QPointF(0, 0)
        else:
            new = self._rect()
            self.pan += QPointF(pos.x() - (new.x() + rx * new.width()), pos.y() - (new.y() + ry * new.height()))
        self.setCursor(Qt.OpenHandCursor if self.zoom > 1 else Qt.ArrowCursor)
        self.update()
        e.accept()

    def mousePressEvent(self, e):
        if self.zoom > 1 and e.button() == Qt.LeftButton:
            self._drag = (e.position(), QPointF(self.pan))
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag:
            p0, pan0 = self._drag
            self.pan = pan0 + (e.position() - p0)
            self.update()

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.setCursor(Qt.OpenHandCursor if self.zoom > 1 else Qt.ArrowCursor)

    def mouseDoubleClickEvent(self, e):
        self.zoom = 1.0 if self.zoom > 1 else 2.5
        self.pan = QPointF(0, 0)
        if self.zoom > 1:
            r = self._rect()
            c = QPointF(r.center())
            self.pan = QPointF(c.x() - e.position().x(), c.y() - e.position().y()) * 1.0
        self.setCursor(Qt.OpenHandCursor if self.zoom > 1 else Qt.ArrowCursor)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        pal = core.palette()
        p.fillRect(self.rect(), QColor(pal["canvas"]))
        if self.img is None or self.img.isNull():
            p.setPen(QColor(pal["text2"]))
            p.drawText(self.rect(), Qt.AlignCenter, "Перетащите сюда файлы\nили нажмите «Добавить»")
            return
        r = self._rect()
        f = self._fade
        if f < 1:
            p.setOpacity(f)
            d = (1 - f) * 14
            r = r.translated(0, d)
        if self.zoom == 1:
            for i in range(6, 0, -1):
                p.fillRect(r.adjusted(-i, -i + 3, i, i + 3), QColor(0, 0, 0, 6))
        p.drawImage(r, self.img)
        p.setOpacity(1)
        if self.caption and self.zoom == 1:
            p.setPen(QColor(pal["text2"]))
            p.drawText(QRectF(0, r.bottom() + 6, self.width(), 22), Qt.AlignHCenter | Qt.AlignTop, self.caption)
        if self.zoom > 1:
            t = f"{int(self.zoom * 100)}%  ·  двойной щелчок — весь лист"
            fm = p.fontMetrics()
            bw = fm.horizontalAdvance(t) + 20
            br = QRectF(self.width() - bw - 12, self.height() - 34, bw, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 150))
            p.drawRoundedRect(br, 12, 12)
            p.setPen(QColor("white"))
            p.drawText(br, Qt.AlignCenter, t)


class ThumbList(QListWidget):
    """Список миниатюр с перетаскиванием для смены порядка."""
    filesDropped = Signal(list)
    reordered = Signal()

    def __init__(self, icon_size=96, horizontal=False):
        super().__init__()
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Snap)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSpacing(6)
        self.setWordWrap(True)
        if horizontal:
            self.setFlow(QListWidget.LeftToRight)
            self.setWrapping(False)
        else:
            self.setFlow(QListWidget.LeftToRight)
            self.setWrapping(True)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile()]
            self.filesDropped.emit(paths)
            e.acceptProposedAction()
        else:
            super().dropEvent(e)
            QTimer.singleShot(0, self.reordered.emit)


def thumb_icon(img, size=160):
    if img is None or img.isNull():
        return QIcon()
    t = img.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.drawImage((size - t.width()) // 2, (size - t.height()) // 2, t)
    p.setPen(QPen(QColor(0, 0, 0, 40)))
    p.drawRect((size - t.width()) // 2, (size - t.height()) // 2, t.width() - 1, t.height() - 1)
    p.end()
    return QIcon(pm)


def open_files(parent, title, filt):
    files, _ = QFileDialog.getOpenFileNames(parent, title, core.settings()["save_dir"], filt)
    return files


def save_file(parent, title, name, filt="PDF (*.pdf)"):
    path, _ = QFileDialog.getSaveFileName(parent, title, os.path.join(core.settings()["save_dir"], name), filt)
    if path and filt.startswith("PDF") and not path.lower().endswith(".pdf"):
        path += ".pdf"
    return path


IMG_FILTER = "Изображения (*.jpg *.jpeg *.png *.bmp *.gif *.webp *.tif *.tiff)"
PDF_FILTER = "PDF (*.pdf)"
ALL_FILTER = ("Документы и фото (*.pdf *.jpg *.jpeg *.png *.bmp *.gif *.webp *.tif *.tiff *.txt *.docx *.doc *.odt *.rtf *.xlsx *.xlsm *.xls *.ods *.csv *.pptx *.ppt *.html *.htm *.md);;Все файлы (*.*)")


class Worker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, **kw):
        super().__init__()
        self.fn, self.args, self.kw = fn, args, kw

    def run(self):
        try:
            self.done.emit(self.fn(*self.args, **self.kw))
        except Exception as ex:
            core.log_error("worker")
            self.failed.emit(str(ex))


_workers = []


def run_async(fn, on_done, on_fail=None, *args, **kw):
    w = Worker(fn, *args, **kw)
    _workers.append(w)
    w.done.connect(on_done)
    if on_fail:
        w.failed.connect(on_fail)
    w.finished.connect(lambda: _workers.remove(w) if w in _workers else None)
    w.start()
    return w


class BusyBar(QWidget):
    """Анимированная полоса: бегущий луч (как лампа сканера). start()/stop()."""

    def __init__(self, height=6):
        super().__init__()
        self.setFixedHeight(height)
        self._t = 0.0
        self._a = QVariantAnimation(self)
        self._a.setStartValue(0.0)
        self._a.setEndValue(1.0)
        self._a.setDuration(1400)
        self._a.setLoopCount(-1)
        self._a.setEasingCurve(QEasingCurve.InOutSine)
        self._a.valueChanged.connect(self._tick)
        self.hide()

    def _tick(self, v):
        self._t = float(v)
        self.update()

    def start(self):
        self.show()
        self._a.start()

    def stop(self):
        self._a.stop()
        self.hide()

    def paintEvent(self, e):
        from PySide6.QtGui import QLinearGradient
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = core.palette()
        r = QRectF(self.rect())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal["border"]))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        w = r.width() * 0.35
        x = -w + (r.width() + w) * self._t
        g = QLinearGradient(x, 0, x + w, 0)
        c = QColor(pal["accent"])
        c0 = QColor(c)
        c0.setAlpha(0)
        g.setColorAt(0, c0)
        g.setColorAt(0.5, c)
        g.setColorAt(1, c0)
        p.setBrush(g)
        p.drawRoundedRect(QRectF(max(0, x), 0, min(w, r.width() - max(0, x)), r.height()), r.height() / 2, r.height() / 2)


class PrintProgress(QWidget):
    """Окно печати с анимацией: лист выезжает из принтера. Интерфейс как у QProgressDialog."""

    def __init__(self, parent, text, maximum):
        from PySide6.QtWidgets import QDialog
        super().__init__()
        self.dlg = QDialog(parent)
        self.dlg.setWindowTitle(core.APP_NAME)
        self.dlg.setWindowModality(Qt.WindowModal)
        self.dlg.setFixedSize(360, 230)
        self.indeterminate = maximum <= 0
        self.max = max(1, maximum)
        self.val = 0
        self.canceled = False
        self.text = text
        lay = QVBoxLayout(self.dlg)
        self.anim_w = _PrinterAnim(self)
        lay.addWidget(self.anim_w, 1)
        self.lbl = QLabel(text)
        self.lbl.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.lbl)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.cancel)
        lay.addWidget(cancel, 0, Qt.AlignCenter)
        self._shown = False

    def cancel(self):
        self.canceled = True

    def wasCanceled(self):
        return self.canceled

    def setLabelText(self, t):
        self.text = t
        self.lbl.setText(t)

    def setMaximum(self, m):
        self.max = max(1, m)

    def setValue(self, v):
        self.val = v
        if not self._shown:
            self.dlg.show()
            self.anim_w.start()
            self._shown = True
        if not self.indeterminate:
            self.lbl.setText(f"{self.text}  {min(v, self.max)} из {self.max}")
        QApplication.processEvents()
        if v >= self.max and not self.indeterminate:
            QTimer.singleShot(500, self.close)

    def close(self):
        self.anim_w.stop()
        self.dlg.close()

    def show(self):
        self.setValue(self.val)


class _PrinterAnim(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.t = 0.0
        self.a = QVariantAnimation(self)
        self.a.setStartValue(0.0)
        self.a.setEndValue(1.0)
        self.a.setDuration(1600)
        self.a.setLoopCount(-1)
        self.a.valueChanged.connect(lambda v: (setattr(self, "t", float(v)), self.update()))

    def start(self):
        self.a.start()

    def stop(self):
        self.a.stop()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = core.palette()
        cx = self.width() / 2
        acc = QColor(pal["accent"])
        # лист выезжает вниз
        t = self.t
        ph = 70 * t
        p.setPen(QPen(QColor(pal["border"]), 1))
        p.setBrush(QColor("white"))
        p.drawRect(QRectF(cx - 30, 60, 60, ph))
        p.setPen(QPen(acc, 2))
        for i in range(4):
            y = 70 + i * 12
            if y < 60 + ph - 4:
                p.drawLine(QPointF(cx - 20, y), QPointF(cx + 10 + (i % 2) * 10, y))
        # корпус принтера
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal["text2"]))
        p.drawRoundedRect(QRectF(cx - 60, 18, 120, 44), 10, 10)
        p.setBrush(QColor(pal["canvas"]))
        p.drawRect(QRectF(cx - 36, 54, 72, 6))
        lamp = QColor(acc)
        lamp.setAlpha(int(120 + 135 * abs(1 - 2 * t)))
        p.setBrush(lamp)
        p.drawEllipse(QPointF(cx + 44, 32), 5, 5)
        # общий прогресс
        frac = self.t if self.owner.indeterminate else min(1.0, self.owner.val / self.owner.max)
        bar = QRectF(cx - 100, self.height() - 10, 200, 6)
        p.setBrush(QColor(pal["border"]))
        p.drawRoundedRect(bar, 3, 3)
        p.setBrush(acc)
        p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * frac, bar.height()), 3, 3)


def progress_dialog(parent, text, maximum):
    return PrintProgress(parent, text, maximum)


class _FadeOverlay(QWidget):
    """Снимок прежнего содержимого поверх нового, плавно исчезает. Без графических эффектов — без артефактов."""

    def __init__(self, parent, pm, ms):
        super().__init__(parent)
        self.pm = pm
        self.a = 1.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setGeometry(parent.rect())
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(1.0)
        self.anim.setEndValue(0.0)
        self.anim.setDuration(ms)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(self._v)
        self.anim.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        self.anim.start()

    def _v(self, v):
        self.a = float(v)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setOpacity(self.a)
        p.drawPixmap(0, int((1 - self.a) * -10), self.pm)


def snapshot(widget):
    return widget.grab()


def crossfade(container, old_pixmap, ms=200):
    """Вызвать после смены содержимого container: старая картинка плавно растворяется."""
    if old_pixmap is None or old_pixmap.isNull():
        return
    _FadeOverlay(container, old_pixmap, ms)


def fade_in(widget, ms=220):
    """Совместимость: плавная смена без эффектов прозрачности."""
    return


def info(parent, text):
    QMessageBox.information(parent, core.APP_NAME, text)


def warn(parent, text):
    QMessageBox.warning(parent, core.APP_NAME, text)


def ask(parent, text):
    return QMessageBox.question(parent, core.APP_NAME, text) == QMessageBox.Yes


def scroll(widget):
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setWidget(widget)
    s.setFrameShape(QFrame.NoFrame)
    return s


class RightPanel(QWidget):
    """Правая панель параметров с прокруткой и закреплённым низом."""

    def __init__(self, title, width=320):
        super().__init__()
        self.setObjectName("RightPanel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        inner = QWidget()
        inner.setObjectName("RightPanel")
        inner.setAttribute(Qt.WA_StyledBackground, True)
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(18, 18, 18, 10)
        self.body.setSpacing(12)
        self.body.addWidget(label(title, "H2"))
        sa = scroll(inner)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(sa, 1)
        foot = QWidget()
        foot.setObjectName("RightPanel")
        foot.setAttribute(Qt.WA_StyledBackground, True)
        self.foot = QVBoxLayout(foot)
        self.foot.setContentsMargins(18, 8, 18, 18)
        self.foot.setSpacing(8)
        outer.addWidget(foot)

    def add(self, w):
        self.body.addWidget(w)
        return w

    def finish(self):
        self.body.addStretch(1)


# ------------------------------------------------------------------ пресеты: снимок настроек страницы
def collect_state(page):
    from PySide6.QtWidgets import QDoubleSpinBox, QLineEdit
    st = {}
    for name, w in vars(page).items():
        if name.startswith("_") or name in ("list", "preview", "gallery"):
            continue
        if isinstance(w, Seg):
            st[name] = ["seg", w.index()]
        elif isinstance(w, QComboBox):
            st[name] = ["combo", w.currentData() if w.currentData() is not None else w.currentText()]
        elif isinstance(w, QCheckBox):
            st[name] = ["check", w.isChecked()]
        elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
            st[name] = ["spin", w.value()]
    return st


def apply_state(page, st):
    from PySide6.QtWidgets import QDoubleSpinBox
    for name, (kind, val) in st.items():
        w = getattr(page, name, None)
        if w is None:
            continue
        try:
            if kind == "seg" and isinstance(w, Seg):
                w.set_index(val)
                if hasattr(w, "changed"):
                    w.changed.emit(val)
            elif kind == "combo" and isinstance(w, QComboBox):
                i = w.findData(val)
                if i < 0:
                    i = w.findText(str(val))
                if i >= 0:
                    w.setCurrentIndex(i)
            elif kind == "check" and isinstance(w, QCheckBox):
                w.setChecked(bool(val))
            elif kind == "spin" and isinstance(w, (QSpinBox, QDoubleSpinBox)):
                w.setValue(val)
        except Exception:
            core.log_error("apply preset")
    if hasattr(page, "refresh"):
        try:
            page.refresh()
        except Exception:
            pass


class PageCheckDialog:
    """Перед печатью: пустые и почти целиком тёмные страницы — пропустить, оставить или осветлить."""
    Accepted = 1

    def __init__(self, parent, count, render, found):
        from PySide6.QtWidgets import QDialog, QListWidget, QListWidgetItem, QComboBox
        self.count = count
        self.dlg = QDialog(parent)
        self.dlg.setWindowTitle("Проверка перед печатью")
        self.dlg.resize(640, 520)
        lay = QVBoxLayout(self.dlg)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)
        nb = sum(1 for _, k, _ in found if k == "blank")
        nd = len(found) - nb
        parts = []
        if nb:
            parts.append(f"пустых: {nb}")
        if nd:
            parts.append(f"почти целиком тёмных: {nd}")
        t = QLabel(f"Из {count} стр. найдено " + ", ".join(parts) + ".")
        t.setObjectName("H2")
        t.setWordWrap(True)
        lay.addWidget(t)
        h = QLabel("Тёмные страницы (слайды с чёрным фоном, сканы обложек) тратят много чернил и долго сохнут. "
                   "Для каждой выберите, что сделать.")
        h.setObjectName("Hint")
        h.setWordWrap(True)
        lay.addWidget(h)
        self.list = QListWidget()
        self.list.setIconSize(QSize(64, 86))
        self.list.setSpacing(2)
        lay.addWidget(self.list, 1)
        self.rows = []
        for i, kind, share in found:
            try:
                th = render(i, 16)
                pm = QPixmap.fromImage(th.scaled(64, 86, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            except Exception:
                pm = QPixmap()
            it = QListWidgetItem(QIcon(pm), "")
            it.setSizeHint(QSize(560, 96))
            self.list.addItem(it)
            w = QWidget()
            wl = QHBoxLayout(w)
            wl.setContentsMargins(84, 4, 8, 4)
            desc = f"Страница {i + 1} — " + ("пустая" if kind == "blank" else f"тёмная, залито ≈{int(share * 100)}%")
            wl.addWidget(QLabel(desc), 1)
            cb = QComboBox()
            if kind == "blank":
                cb.addItems(["Пропустить", "Напечатать"])
            else:
                cb.addItems(["Осветлить (инверсия)", "Пропустить", "Напечатать как есть"])
            cb.setMinimumWidth(190)
            wl.addWidget(cb)
            self.list.setItemWidget(it, w)
            self.rows.append((i, kind, cb))
        btns = QHBoxLayout()
        allb = QPushButton("Напечатать всё как есть")
        allb.clicked.connect(self._all)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.dlg.reject)
        ok = QPushButton("Печатать")
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self.dlg.accept)
        btns.addWidget(allb)
        btns.addStretch(1)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)
        self.never = QPushButton("Больше не проверять")
        self.never.setFlat(True)
        self.never.setToolTip("Проверку можно снова включить в Настройках")
        self.never.clicked.connect(self._never)
        lay.addWidget(self.never, 0, Qt.AlignLeft)

    def _all(self):
        for i, kind, cb in self.rows:
            cb.setCurrentIndex(1 if kind == "blank" else 2)
        self.dlg.accept()

    def _never(self):
        core.settings()["page_check"] = False
        core.settings().save()
        self.never.setText("Проверка выключена — включить можно в Настройках")
        self.never.setEnabled(False)

    def exec(self):
        return self.dlg.exec()

    def result_sets(self):
        skip, inv = set(), set()
        for i, kind, cb in self.rows:
            t = cb.currentText()
            if t.startswith("Пропустить"):
                skip.add(i)
            elif t.startswith("Осветлить"):
                inv.add(i)
        return skip, inv
