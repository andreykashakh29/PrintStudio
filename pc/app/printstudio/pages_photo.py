import time
"""Быстрая печать, Фото, Коллажи."""
import os, math
from PySide6.QtCore import Qt, QRectF, QTimer, QSize
from PySide6.QtGui import QPainter, QColor, QImage, QPen, QFont, QPixmap, QIcon
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem, QLineEdit, QMessageBox,
                               QColorDialog, QPushButton, QDoubleSpinBox, QAbstractItemView, QComboBox, QLabel)

from . import core
from .widgets import (paper_chips, paper_chip_media, label, hbox, vbox, button, Seg, field, toggle, spin, combo, paper_combo, SheetPreview,
                      ThumbList, thumb_icon, open_files, save_file, IMG_FILTER, ALL_FILTER, RightPanel, info,
                      warn, ask, progress_dialog)


class Page(QWidget):
    title = ""

    def accept_files(self, paths):
        return False

    def do_print(self):
        pass

    def on_show(self):
        pass


def quality_seg():
    return Seg(list(core.QUALITY.keys()), 1)


# =================================================================== ФОТО
def grid_slots(W, H, m, cw, ch, gap):
    """Максимальная сетка ячеек cw×ch (мм) на листе W×H с полями m, выбор лучшей ориентации."""
    best = []
    for (a, b) in ((cw, ch), (ch, cw)):
        cols = int((W - 2 * m + gap) // (a + gap))
        rows = int((H - 2 * m + gap) // (b + gap))
        if cols * rows > len(best):
            bw = cols * a + (cols - 1) * gap
            bh = rows * b + (rows - 1) * gap
            x0, y0 = (W - bw) / 2, (H - bh) / 2
            best = [QRectF(x0 + c * (a + gap), y0 + r * (b + gap), a, b) for r in range(rows) for c in range(cols)]
    return best


def even_slots(W, H, m, cols, rows, gap):
    cw = (W - 2 * m - (cols - 1) * gap) / cols
    ch = (H - 2 * m - (rows - 1) * gap) / rows
    return [QRectF(m + c * (cw + gap), m + r * (ch + gap), cw, ch) for r in range(rows) for c in range(cols)]


def frac_slots(W, H, m, gap, fr):
    """Слоты в долях печатной области: (x, y, w, h) от 0 до 1."""
    AW, AH = W - 2 * m, H - 2 * m
    g = gap / 2
    out = []
    for (x, y, w, h) in fr:
        l = m + x * AW + (g if x > 0 else 0)
        t = m + y * AH + (g if y > 0 else 0)
        r = m + (x + w) * AW - (g if x + w < 0.999 else 0)
        bt = m + (y + h) * AH - (g if y + h < 0.999 else 0)
        out.append(QRectF(l, t, r - l, bt - t))
    return out


MIXED = {
    "1+2": [(0, 0, 1, .6), (0, .6, .5, .4), (.5, .6, .5, .4)],
    "1+3": [(0, 0, 1, .55), (0, .55, 1 / 3, .45), (1 / 3, .55, 1 / 3, .45), (2 / 3, .55, 1 / 3, .45)],
    "1+4": [(0, 0, 1, .5), (0, .5, .5, .25), (.5, .5, .5, .25), (0, .75, .5, .25), (.5, .75, .5, .25)],
    "2+4": [(0, 0, .5, .5), (.5, 0, .5, .5), (0, .5, .25, .5), (.25, .5, .25, .5), (.5, .5, .25, .5), (.75, .5, .25, .5)],
    "side": [(0, 0, .62, 1), (.62, 0, .38, 1 / 3), (.62, 1 / 3, .38, 1 / 3), (.62, 2 / 3, .38, 1 / 3)],
}

PHOTO_LAYOUTS = [
    # ключ, подпись, повторять одно фото?
    ("1", "1 на лист", False),
    ("2", "2 на лист", False),
    ("4", "4 на лист", False),
    ("6", "6 на лист", False),
    ("9", "9 на лист", False),
    ("12", "12 на лист", False),
    ("1+2", "Большое + 2", False),
    ("1+3", "Большое + 3", False),
    ("1+4", "Большое + 4", False),
    ("2+4", "2 + 4", False),
    ("side", "Большое + 3 сбоку", False),
    ("15x21", "15×21 (2 на A4)", False),
    ("13x18", "13×18 (реальный размер)", False),
    ("10x15", "10×15 (реальный размер)", False),
    ("9x13", "9×13 (реальный размер)", False),
    ("sq10", "Квадрат 10×10", False),
    ("sq6", "Квадрат 6×6", False),
    ("polaroid", "Полароид", False),
    ("strip", "Фотополоски", False),
    ("wallet", "Карманные 6×9", False),
    ("doc35", "На документы 3,5×4,5", True),
    ("doc30", "На документы 3×4", True),
    ("contact", "Контактный лист 4×5", False),
]
POLAROID = ("polaroid",)


class TemplateGallery(QListWidget):
    """Визуальный выбор шаблона: миниатюры листа с расположением фото."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(58, 76))
        self.setGridSize(QSize(84, 112))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setWordWrap(True)
        self.setFixedHeight(250)
        self.setSpacing(2)
        self.itemClicked.connect(self._pick)
        self._built = False

    def rebuild(self):
        if not hasattr(self.page, "borderless"):
            return
        cur = self.page.layout_cb.currentData()
        self.clear()
        W, H = core.paper_size_mm(self.page.paper_cb.currentData())
        for k, t, _ in PHOTO_LAYOUTS:
            it = QListWidgetItem(self._icon(k, W, H), t)
            it.setData(Qt.UserRole, k)
            it.setToolTip(t)
            self.addItem(it)
        self._built = True
        self.sync()

    def _icon(self, k, W, H):
        sc = 76 / max(W, H)
        pw, ph = int(W * sc), int(H * sc)
        pm = QPixmap(58, 76)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        ox, oy = (58 - pw) / 2, (76 - ph) / 2
        p.setPen(QPen(QColor(180, 186, 196), 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawRect(QRectF(ox, oy, pw - 1, ph - 1))
        acc = QColor(core.palette()["accent"])
        acc.setAlpha(170)
        p.setPen(Qt.NoPen)
        p.setBrush(acc)
        try:
            sl = self.page.slots(k, W, H)
        except Exception:
            sl = []
        for r in sl[:60]:
            p.drawRoundedRect(QRectF(ox + r.x() * sc, oy + r.y() * sc, max(1.5, r.width() * sc), max(1.5, r.height() * sc)), 1, 1)
        p.end()
        return QIcon(pm)

    def sync(self):
        k = self.page.layout_cb.currentData()
        for i in range(self.count()):
            if self.item(i).data(Qt.UserRole) == k:
                self.blockSignals(True)
                self.setCurrentRow(i)
                self.blockSignals(False)
                self.scrollToItem(self.item(i))
                break

    def _pick(self, it):
        k = it.data(Qt.UserRole)
        cb = self.page.layout_cb
        for i in range(cb.count()):
            if cb.itemData(i) == k:
                cb.setCurrentIndex(i)


class PhotoPage(Page):
    title = "Печать фото"

    def __init__(self):
        super().__init__()
        self.photos = []      # dict(path, img, enh)
        self.sheet = 0
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        left = QWidget()
        left.setFixedWidth(170)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 14, 8, 12)
        self.count_lbl = label("ФОТО · 0", "Muted")
        ll.addWidget(self.count_lbl)
        self.list = ThumbList(118)
        self.list.setFlow(QListWidget.TopToBottom)
        self.list.setWrapping(False)
        self.list.filesDropped.connect(self.accept_files)
        self.list.reordered.connect(self._reordered)
        self.list.currentRowChanged.connect(self._sel_changed)
        ll.addWidget(self.list, 1)
        add = button("Добавить", icon_name="add")
        add.setMinimumWidth(110)
        add.clicked.connect(self.add_dialog)
        rm = button("", icon_name="trash", tip="Убрать выбранные")
        rm.clicked.connect(self.remove_sel)
        srt = button("", icon_name="up", tip="Порядок фотографий")
        from PySide6.QtWidgets import QMenu
        sm = QMenu(srt)
        sm.addAction("По имени файла", lambda: self.sort_photos("name"))
        sm.addAction("По дате: старые первыми", lambda: self.sort_photos("old"))
        sm.addAction("По дате: новые первыми", lambda: self.sort_photos("new"))
        sm.addAction("Перемешать", lambda: self.sort_photos("shuffle"))
        sm.addAction("Развернуть порядок", lambda: self.sort_photos("rev"))
        srt.setMenu(sm)
        ll.addWidget(hbox(add, srt, rm))
        root.addWidget(left)

        mid = QVBoxLayout()
        mid.setContentsMargins(0, 0, 0, 0)
        self.preview = SheetPreview()
        mid.addWidget(self.preview, 1)
        self.prev_b = button("", icon_name="left", tip="Предыдущий лист")
        self.next_b = button("", icon_name="right", tip="Следующий лист")
        self.prev_b.clicked.connect(lambda: self.goto(self.sheet - 1))
        self.next_b.clicked.connect(lambda: self.goto(self.sheet + 1))
        self.sheet_lbl = label("", "Muted")
        mid.addWidget(hbox(None, self.prev_b, self.sheet_lbl, self.next_b, None, margins=(0, 6, 0, 10)))
        mw = QWidget()
        mw.setLayout(mid)
        root.addWidget(mw, 1)

        rp = RightPanel("Параметры")
        self.layout_cb = combo([(k, t) for k, t, _ in PHOTO_LAYOUTS], "2")
        self.paper_cb = paper_combo("A4")
        rp.add(field("Бумага", self.paper_cb))
        self.gallery = TemplateGallery(self)
        rp.add(field("Шаблон", self.gallery))
        self.layout_cb.setVisible(False)
        rp.add(self.layout_cb)
        self.media_seg = paper_chips("Фотобумага глянцевая")
        rp.add(field("Тип бумаги — принтер настроится сам", self.media_seg))
        self.media_cb = combo(core.MEDIA, "Фотобумага глянцевая")
        self.media_cb.setToolTip("Все типы бумаги, включая плотную и конверты")
        rp.add(self.media_cb)
        self.proof = toggle("Как будет на бумаге (предпросмотр)", False,
                            "Показывает примерно, как фото будет выглядеть на выбранной бумаге с вашими поправками цвета")
        self.proof.toggled.connect(lambda *_: self.refresh())
        self.media_cb.currentIndexChanged.connect(lambda *_: self.refresh() if self.proof.isChecked() else None)
        cb = button("Цвет под бумагу…", tip="Поправить яркость/насыщенность/оттенок для этой бумаги")
        cb.clicked.connect(self.color_dialog)
        rp.add(self.proof)
        rp.add(cb)
        self.fit_seg = Seg(["Заполнить", "Целиком"], 0)
        self.fit_seg.setToolTip("Заполнить — обрезать края, Целиком — с белыми полями")
        rp.add(field("Кадрирование", self.fit_seg))
        self.q_seg = Seg(list(core.QUALITY.keys()), 2)
        rp.add(field("Качество", self.q_seg))
        self.borderless = toggle("Без полей")
        self.enhance = toggle("Автоулучшение (цвет, резкость)")
        self.media_seg.changed.connect(self._paper_chip)
        self.media_cb.currentTextChanged.connect(self._media_sync)
        self.gray = toggle("Чёрно-белая печать")
        self.cut = toggle("Линии отреза", True)
        for w in (self.borderless, self.enhance, self.gray, self.cut):
            rp.add(w)
        self.copies = spin(1, 1, 99)
        rp.add(field("Копии", self.copies))
        rp.add(label("Совет: для «без полей» в окне драйвера включите «Печать без полей» и тот же тип бумаги.",
                     "Hint", wrap=True))
        rp.finish()
        self.info_lbl = label("", "Muted", wrap=True)
        rp.foot.addWidget(self.info_lbl)
        pdf_b = button("В PDF", icon_name="save")
        pdf_b.clicked.connect(self.save_pdf)
        self.print_b = button("Печать · Ctrl+P", primary=True)
        self.print_b.clicked.connect(self.do_print)
        rp.foot.addWidget(hbox(pdf_b, self.print_b))
        root.addWidget(rp)

        for w in (self.layout_cb, self.paper_cb):
            w.currentIndexChanged.connect(self.refresh)
        self.layout_cb.currentIndexChanged.connect(lambda *_: self.gallery.sync())
        self.paper_cb.currentIndexChanged.connect(lambda *_: self.gallery.rebuild())
        self.borderless.toggled.connect(lambda *_: self.gallery.rebuild())
        for s in (self.fit_seg, self.q_seg):
            s.changed.connect(self.refresh)
        for t in (self.borderless, self.enhance, self.gray, self.cut):
            t.toggled.connect(self.refresh)
        self.copies.valueChanged.connect(self.refresh)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._render_preview)
        self.gallery.rebuild()
        self.refresh()

    # ---------- данные
    def add_dialog(self):
        self.accept_files(open_files(self, "Выберите фото", IMG_FILTER))

    def accept_files(self, paths):
        paths = [p for p in paths if p.lower().endswith(core.IMAGE_EXT)]
        if not paths:
            return False
        for p in paths:
            try:
                img = core.load_image(p)
                if max(img.width(), img.height()) > 4000:
                    img = img.scaled(4000, 4000, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.photos.append({"path": p, "img": img, "enh": None})
                it = QListWidgetItem(thumb_icon(img, 220), "")
                it.setToolTip(os.path.basename(p))
                it.setData(Qt.UserRole, len(self.photos) - 1)
                self.list.addItem(it)
            except Exception:
                core.log_error("load photo")
                warn(self, f"Не удалось открыть: {os.path.basename(p)}")
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)
        self.refresh()
        return True

    def sort_photos(self, how):
        import random
        from . import batch
        items = [self.list.takeItem(0) for _ in range(self.list.count())]
        if not items:
            return

        def pth(it):
            return self.photos[it.data(Qt.UserRole)].get("path") or ""

        def mt(it):
            try:
                return os.path.getmtime(pth(it))
            except OSError:
                return 0
        if how == "rev":
            items.reverse()
        elif how == "shuffle":
            random.shuffle(items)
        else:
            items.sort(key={"name": lambda it: batch._natural(os.path.basename(pth(it))),
                            "old": mt, "new": lambda it: -mt(it)}[how])
        for it in items:
            self.list.addItem(it)
        self.refresh()

    def remove_sel(self):
        rows = sorted({self.list.row(i) for i in self.list.selectedItems()}, reverse=True)
        order = self.ordered()
        for r in rows:
            self.list.takeItem(r)
        keep = [p for i, p in enumerate(order) if i not in rows]
        self.photos = keep
        for i in range(self.list.count()):
            self.list.item(i).setData(Qt.UserRole, i)
        self.refresh()

    def _reordered(self, *a):
        self.refresh()

    def _sel_changed(self, row):
        if self.repeat_mode():
            self.refresh()

    def ordered(self):
        out = []
        for i in range(self.list.count()):
            idx = self.list.item(i).data(Qt.UserRole)
            if idx is not None and 0 <= idx < len(self.photos):
                out.append(self.photos[idx])
        return out

    def photo_img(self, ph):
        if self.enhance.isChecked():
            if ph["enh"] is None:
                ph["enh"] = core.pil_to_qimage(core.enhance_pil(core.qimage_to_pil(ph["img"])))
            return ph["enh"]
        return ph["img"]

    # ---------- макет
    def repeat_mode(self):
        k = self.layout_cb.currentData()
        return any(k == key and rep for key, _, rep in PHOTO_LAYOUTS)

    def slots(self, k=None, W=None, H=None):
        k = k or self.layout_cb.currentData()
        if W is None:
            W, H = core.paper_size_mm(self.paper_cb.currentData())
        m = 0 if self.borderless.isChecked() else core.settings()["margin_mm"]
        gap = 0 if self.borderless.isChecked() else 3
        if k in MIXED:
            fr = MIXED[k]
            if W > H:      # альбомный лист — поворачиваем схему
                fr = [(y, x, h, w) for (x, y, w, h) in fr]
            return frac_slots(W, H, m, max(gap, 2), fr)
        if k in ("6", "9", "12"):
            c, r = {"6": (2, 3), "9": (3, 3), "12": (3, 4)}[k]
            if W > H:
                c, r = r, c
            return even_slots(W, H, m, c, r, max(gap, 2))
        if k == "15x21":
            return grid_slots(W, H, m, 148, 210, 1) or [QRectF(m, m, W - 2 * m, H - 2 * m)]
        if k == "sq10":
            return grid_slots(W, H, max(m, 5), 100, 100, 3)
        if k == "sq6":
            return grid_slots(W, H, max(m, 5), 60, 60, 3)
        if k == "polaroid":
            return grid_slots(W, H, max(m, 6), 88, 107, 6)
        if k == "strip":
            return grid_slots(W, H, max(m, 6), 50, 150, 4)
        if k == "wallet":
            return grid_slots(W, H, max(m, 5), 60, 90, 3)
        if k == "1":
            return [QRectF(m, m, W - 2 * m, H - 2 * m)]
        if k == "2":
            return even_slots(W, H, m, 1, 2, gap) if H >= W else even_slots(W, H, m, 2, 1, gap)
        if k == "4":
            return even_slots(W, H, m, 2, 2, gap)
        if k == "10x15":
            return grid_slots(W, H, m, 101.6, 152.4, 2) or [QRectF(m, m, W - 2 * m, H - 2 * m)]
        if k == "13x18":
            return grid_slots(W, H, m, 127, 177.8, 2) or [QRectF(m, m, W - 2 * m, H - 2 * m)]
        if k == "9x13":
            return grid_slots(W, H, m, 89, 127, 2) or [QRectF(m, m, W - 2 * m, H - 2 * m)]
        if k == "doc35":
            return grid_slots(W, H, max(m, 5), 35, 45, 3)
        if k == "doc30":
            return grid_slots(W, H, max(m, 5), 30, 40, 3)
        if k == "contact":
            return even_slots(W, H, max(m, 8), 4, 5, 4)
        return [QRectF(m, m, W - 2 * m, H - 2 * m)]

    def sheet_count(self):
        n = len(self.photos)
        if not n:
            return 0
        if self.repeat_mode():
            return 1
        per = len(self.slots()) * (4 if self.layout_cb.currentData() == "strip" else 1)
        return max(1, math.ceil(n / max(1, per)))

    def render(self, i, dpi):
        paper = self.paper_cb.currentData()
        img = core.new_sheet(paper, False, dpi)
        p = QPainter(img)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        k = dpi / 25.4
        slots = self.slots()
        photos = self.ordered()
        mode = "fill" if self.fit_seg.index() == 0 else "fit"
        if self.repeat_mode():
            row = max(0, self.list.currentRow())
            ph = photos[row] if row < len(photos) else (photos[0] if photos else None)
            seq = [ph] * len(slots)
        else:
            seq = photos[i * len(slots):(i + 1) * len(slots)]
        key = self.layout_cb.currentData()
        contact = key == "contact"
        if key == "strip":
            # фотополоска: в каждой полоске 4 кадра подряд
            frames = []
            for r in slots:
                fh = (r.height() - 5 * 3) / 4
                frames += [QRectF(r.x() + 3, r.y() + 3 + j * (fh + 3), r.width() - 6, fh) for j in range(4)]
            seq = photos[i * len(frames):(i + 1) * len(frames)]
            for r in slots:
                p.setPen(QPen(QColor(200, 200, 200), max(1, dpi / 300)))
                p.setBrush(QColor(255, 255, 255))
                p.drawRect(QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k))
            slots_draw = frames
        else:
            slots_draw = slots
        for r, ph in zip(slots_draw, seq):
            if ph is None:
                continue
            rr = QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k)
            if contact:
                cap = 5 * k
                core.draw_image_in(p, self.photo_img(ph), QRectF(rr.x(), rr.y(), rr.width(), rr.height() - cap), "fit")
                f = QFont("Segoe UI")
                f.setPixelSize(max(6, int(2.4 * k)))
                p.setFont(f)
                p.setPen(QColor("#444"))
                p.drawText(QRectF(rr.x(), rr.bottom() - cap, rr.width(), cap), Qt.AlignCenter | Qt.TextSingleLine,
                           os.path.basename(ph["path"])[:40])
            elif key == "polaroid":
                p.setPen(QPen(QColor(215, 215, 215), max(1, dpi / 300)))
                p.setBrush(QColor(255, 255, 255))
                p.drawRect(rr)
                b = 5 * k
                inner = QRectF(rr.x() + b, rr.y() + b, rr.width() - 2 * b, rr.width() - 2 * b)
                core.draw_image_in(p, self.photo_img(ph), inner, "fill")
            else:
                core.draw_image_in(p, self.photo_img(ph), rr, mode)
        if self.cut.isChecked() and not self.borderless.isChecked() and len(slots) > 1:
            p.setPen(QPen(QColor(170, 170, 170), max(1, dpi / 300)))
            L = 3 * k
            for r in slots[:len(seq)]:
                rr = QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k)
                for (x, y, dx, dy) in ((rr.left(), rr.top(), -1, -1), (rr.right(), rr.top(), 1, -1),
                                       (rr.left(), rr.bottom(), -1, 1), (rr.right(), rr.bottom(), 1, 1)):
                    p.drawLine(int(x + dx * 0.6 * k), int(y), int(x + dx * (0.6 * k + L)), int(y))
                    p.drawLine(int(x), int(y + dy * 0.6 * k), int(x), int(y + dy * (0.6 * k + L)))
        p.end()
        return img

    # ---------- превью
    def refresh(self, *a):
        n = self.sheet_count()
        self.sheet = min(self.sheet, max(0, n - 1))
        self.count_lbl.setText(f"ФОТО · {len(self.photos)}")
        self._timer.start(120)

    def goto(self, i):
        n = self.sheet_count()
        if 0 <= i < n:
            self.sheet = i
            self._render_preview()

    def _render_preview(self):
        n = self.sheet_count()
        self.prev_b.setEnabled(self.sheet > 0)
        self.next_b.setEnabled(self.sheet < n - 1)
        self.print_b.setEnabled(n > 0)
        if not n:
            self.preview.set_image(None)
            self.sheet_lbl.setText("")
            self.info_lbl.setText("Добавьте фото: кнопка «Добавить» или перетащите файлы в окно.")
            return
        img = self.render(self.sheet, 60)
        if self.proof.isChecked():
            from . import color
            img = color.soft_proof(img, self.media_cb.currentText())
        paper = self.paper_cb.currentText()
        slots = len(self.slots())
        self.preview.set_image(img, f"{paper} · {self.layout_cb.currentText()} · {slots} на листе")
        self.sheet_lbl.setText(f"лист {self.sheet + 1} из {n}")
        sheets = n * self.copies.value()
        self.info_lbl.setText(f"Расход: {sheets} л. · {core.ink_estimate_text(img)}")

    def _paper_chip(self, i):
        from .widgets import PAPER_CHIPS
        _, media, q, bl = PAPER_CHIPS[i]
        self.media_cb.setCurrentText(media)
        self.q_seg.set_index(list(core.QUALITY.keys()).index(q))
        self.borderless.setChecked(bl)

    def _media_sync(self, text):
        from .widgets import PAPER_CHIPS
        names = [m for _, m, _, _ in PAPER_CHIPS]
        if text in names and self.media_seg.index() != names.index(text):
            self.media_seg.blockSignals(True)
            self.media_seg.set_index(names.index(text))
            self.media_seg.blockSignals(False)

    def color_dialog(self):
        from .color import ColorDialog
        if ColorDialog(self, self.media_cb.currentText()).exec():
            self.refresh()

    def opts(self):
        return core.PrintOptions(paper=self.paper_cb.currentData(), copies=self.copies.value(),
                                 gray=self.gray.isChecked(), dpi=core.QUALITY[self.q_seg.text()],
                                 borderless=self.borderless.isChecked(), media=self.media_cb.currentText(),
                                 title=f"Фото · {len(self.photos)} шт · {self.layout_cb.currentText()}", kind="photo",
                                 text=" ".join(os.path.basename(ph["path"]) for ph in self.photos))

    def do_print(self):
        n = self.sheet_count()
        if not n:
            return
        if core.print_pages(n, self.render, self.opts(), self):
            st = core.settings()["stats"]
            st["photos"] = st.get("photos", 0) + len(self.photos) * self.copies.value()
            core.settings().save()
            info(self, "Отправлено на печать.")

    def save_pdf(self):
        n = self.sheet_count()
        if not n:
            return
        path = save_file(self, "Сохранить PDF", "Фото.pdf")
        if path:
            core.export_pdf(path, n, self.render, self.opts(), 300)
            core.open_path(path)


# =================================================================== КОЛЛАЖИ
COLLAGES = [
    ("2x2", "Сетка 2×2", [(0, 0, .5, .5), (.5, 0, .5, .5), (0, .5, .5, .5), (.5, .5, .5, .5)]),
    ("3x3", "Сетка 3×3", [(c / 3, r / 3, 1 / 3, 1 / 3) for r in range(3) for c in range(3)]),
    ("2x3", "Сетка 2×3", [(c / 2, r / 3, .5, 1 / 3) for r in range(3) for c in range(2)]),
    ("3x4", "Сетка 3×4", [(c / 3, r / 4, 1 / 3, .25) for r in range(4) for c in range(3)]),
    ("1+2", "Большое слева + 2", [(0, 0, .62, 1), (.62, 0, .38, .5), (.62, .5, .38, .5)]),
    ("1+3", "Большое сверху + 3", [(0, 0, 1, .6), (0, .6, 1 / 3, .4), (1 / 3, .6, 1 / 3, .4), (2 / 3, .6, 1 / 3, .4)]),
    ("mosaic5", "Мозаика 2+3", [(0, 0, .5, .5), (.5, 0, .5, .5), (0, .5, 1 / 3, .5), (1 / 3, .5, 1 / 3, .5),
                                 (2 / 3, .5, 1 / 3, .5)]),
    ("strip4", "Фотополоска 4", [(0, r / 4, 1, .25) for r in range(4)]),
    ("center", "Центр + 4 угла", [(0, 0, .3, .3), (.7, 0, .3, .3), (.15, .25, .7, .5), (0, .7, .3, .3), (.7, .7, .3, .3)]),
]


class CollagePage(Page):
    title = "Коллажи"

    def __init__(self):
        super().__init__()
        self.photos = []
        self.bg = QColor("#FFFFFF")
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        left = QWidget()
        left.setFixedWidth(170)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 14, 8, 12)
        ll.addWidget(label("ФОТО (перетаскивайте для порядка)", "Muted", wrap=True))
        self.list = ThumbList(118)
        self.list.setFlow(QListWidget.TopToBottom)
        self.list.setWrapping(False)
        self.list.filesDropped.connect(self.accept_files)
        self.list.reordered.connect(self.refresh)
        ll.addWidget(self.list, 1)
        add = button("Добавить", icon_name="add")
        add.setMinimumWidth(110)
        add.clicked.connect(lambda: self.accept_files(open_files(self, "Выберите фото", IMG_FILTER)))
        rm = button("", icon_name="trash", tip="Убрать выбранные")
        rm.clicked.connect(self.remove_sel)
        ll.addWidget(hbox(add, rm))
        root.addWidget(left)
        self.preview = SheetPreview()
        root.addWidget(self.preview, 1)

        rp = RightPanel("Коллаж")
        self.tpl = combo([(k, t) for k, t, _ in COLLAGES], "2x2")
        rp.add(field("Шаблон", self.tpl))
        self.paper_cb = paper_combo("A4")
        rp.add(field("Бумага", self.paper_cb))
        self.orient = Seg(["Книжная", "Альбомная"], 0)
        rp.add(field("Ориентация", self.orient))
        self.gap = QDoubleSpinBox()
        self.gap.setRange(0, 30)
        self.gap.setValue(4)
        self.gap.setSuffix(" мм")
        self.margin = QDoubleSpinBox()
        self.margin.setRange(0, 40)
        self.margin.setValue(8)
        self.margin.setSuffix(" мм")
        self.radius = QDoubleSpinBox()
        self.radius.setRange(0, 30)
        self.radius.setValue(3)
        self.radius.setSuffix(" мм")
        rp.add(hbox(field("Промежуток", self.gap), field("Поля", self.margin)))
        rp.add(field("Скругление углов", self.radius))
        self.bg_b = button("Цвет фона")
        self.bg_b.clicked.connect(self.pick_bg)
        rp.add(self.bg_b)
        self.title_ed = QLineEdit()
        self.title_ed.setPlaceholderText("Например: Лето 2026")
        rp.add(field("Надпись (необязательно)", self.title_ed))
        self.title_size = spin(28, 8, 120, " pt")
        rp.add(field("Размер надписи", self.title_size))
        self.fit = Seg(["Заполнить", "Целиком"], 0)
        rp.add(field("Фото в ячейках", self.fit))
        self.q_seg = Seg(list(core.QUALITY.keys()), 2)
        rp.add(field("Качество", self.q_seg))
        self.media_seg = paper_chips("Фотобумага глянцевая")
        rp.add(field("Тип бумаги", self.media_seg))
        self.copies = spin(1, 1, 99)
        rp.add(field("Копии", self.copies))
        rp.finish()
        png_b = button("PNG")
        png_b.clicked.connect(self.save_png)
        pdf_b = button("PDF")
        pdf_b.clicked.connect(self.save_pdf)
        pr = button("Печать", primary=True)
        pr.clicked.connect(self.do_print)
        rp.foot.addWidget(hbox(png_b, pdf_b, pr))
        root.addWidget(rp)
        for w in (self.tpl, self.paper_cb):
            w.currentIndexChanged.connect(self.refresh)
        for w in (self.gap, self.margin, self.radius, self.title_size):
            w.valueChanged.connect(self.refresh)
        self.title_ed.textChanged.connect(self.refresh)
        self.orient.changed.connect(self.refresh)
        self.fit.changed.connect(self.refresh)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._render_preview)
        self._update_bg_btn()
        self.refresh()

    def pick_bg(self):
        c = QColorDialog.getColor(self.bg, self, "Цвет фона")
        if c.isValid():
            self.bg = c
            self._update_bg_btn()
            self.refresh()

    def _update_bg_btn(self):
        fg = "#000" if self.bg.lightness() > 128 else "#fff"
        self.bg_b.setStyleSheet(f"background:{self.bg.name()}; color:{fg};")

    def accept_files(self, paths):
        paths = [p for p in paths if p.lower().endswith(core.IMAGE_EXT)]
        if not paths:
            return False
        for p in paths:
            try:
                img = core.load_image(p)
                if max(img.width(), img.height()) > 3500:
                    img = img.scaled(3500, 3500, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.photos.append(img)
                it = QListWidgetItem(thumb_icon(img, 220), "")
                it.setData(Qt.UserRole, len(self.photos) - 1)
                it.setToolTip(os.path.basename(p))
                self.list.addItem(it)
            except Exception:
                core.log_error("collage load")
        self.refresh()
        return True

    def remove_sel(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self.refresh()

    def ordered(self):
        return [self.photos[self.list.item(i).data(Qt.UserRole)] for i in range(self.list.count())]

    def render(self, i, dpi):
        land = self.orient.index() == 1
        img = core.new_sheet(self.paper_cb.currentData(), land, dpi, self.bg.name())
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        k = dpi / 25.4
        W, H = img.width(), img.height()
        m = self.margin.value() * k
        gap = self.gap.value() * k
        top = m
        title = self.title_ed.text().strip()
        if title:
            f = QFont("Georgia")
            f.setPixelSize(max(6, int(self.title_size.value() / 72 * dpi)))
            p.setFont(f)
            p.setPen(QColor("#000") if self.bg.lightness() > 128 else QColor("#fff"))
            th = f.pixelSize() * 1.6
            p.drawText(QRectF(m, m, W - 2 * m, th), Qt.AlignCenter, title)
            top = m + th
        area = QRectF(m, top, W - 2 * m, H - top - m)
        cells = dict((k2, c) for k2, _, c in COLLAGES)[self.tpl.currentData()]
        photos = self.ordered()
        mode = "fill" if self.fit.index() == 0 else "fit"
        for n, (x, y, w, h) in enumerate(cells):
            r = QRectF(area.x() + x * area.width() + gap / 2, area.y() + y * area.height() + gap / 2,
                       w * area.width() - gap, h * area.height() - gap)
            if photos:
                core.draw_image_in(p, photos[n % len(photos)], r, mode, self.radius.value() * k)
            else:
                p.setBrush(QColor(0, 0, 0, 25))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(r, self.radius.value() * k, self.radius.value() * k)
        p.end()
        return img

    def refresh(self, *a):
        self._timer.start(120)

    def _render_preview(self):
        self.preview.set_image(self.render(0, 50),
                               f"{self.tpl.currentText()} · {len(self.photos)} фото" if self.photos else
                               "Добавьте фото — они встанут в ячейки по порядку")

    def opts(self):
        return core.PrintOptions(paper=self.paper_cb.currentData(), landscape=self.orient.index() == 1,
                                 copies=self.copies.value(), dpi=core.QUALITY[self.q_seg.text()],
                                 title="Коллаж", kind="photo", media=paper_chip_media(self.media_seg))

    def do_print(self):
        if not self.photos:
            warn(self, "Сначала добавьте фото.")
            return
        if core.print_pages(1, self.render, self.opts(), self):
            info(self, "Коллаж отправлен на печать.")

    def save_pdf(self):
        path = save_file(self, "Сохранить коллаж", "Коллаж.pdf")
        if path:
            core.export_pdf(path, 1, self.render, self.opts(), 300)
            core.open_path(path)

    def save_png(self):
        path = save_file(self, "Сохранить коллаж", "Коллаж.png", "PNG (*.png)")
        if path:
            if not path.lower().endswith(".png"):
                path += ".png"
            self.render(0, 300).save(path)
            core.open_path(path)


# =================================================================== БЫСТРАЯ ПЕЧАТЬ
class QuickPage(Page):
    title = "Быстрая печать"

    def __init__(self):
        super().__init__()
        self.jobs = []  # dict(path, kind, pages, doc)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        mid = QVBoxLayout()
        mid.setContentsMargins(20, 18, 20, 18)
        mid.setSpacing(12)
        mid.addWidget(label("Перетащите сюда любые файлы, целую папку или ZIP-архив — PDF, фото, текст, Word, Excel — и нажмите «Печать».",
                            "Hint", wrap=True))
        self.list = QListWidget()
        self.list.setObjectName("Panel")
        self.list.setIconSize(QSize(56, 56))
        self.list.setSpacing(2)
        self.list.setAcceptDrops(True)
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.currentRowChanged.connect(self.show_preview)
        mid.addWidget(self.list, 2)
        add = button("Добавить файлы", icon_name="add")
        add.clicked.connect(lambda: self.accept_files(open_files(self, "Файлы для печати", ALL_FILTER)))
        rm = button("Убрать", icon_name="trash")
        rm.clicked.connect(self.remove_sel)
        clr = button("Очистить")
        clr.clicked.connect(self.clear)
        self.order_b = button("Порядок", icon_name="up", tip="Расставить файлы по имени, номеру или дате")
        from PySide6.QtWidgets import QMenu
        om = QMenu(self.order_b)
        om.addAction("По имени (1, 2, 10)", lambda: self.sort_by("name"))
        om.addAction("Сначала старые", lambda: self.sort_by("old"))
        om.addAction("Сначала новые", lambda: self.sort_by("new"))
        om.addAction("Сначала маленькие", lambda: self.sort_by("small"))
        om.addSeparator()
        om.addAction("Развернуть порядок", lambda: self.sort_by("rev"))
        self.order_b.setMenu(om)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.item_menu)
        from PySide6.QtGui import QShortcut, QKeySequence
        d = QShortcut(QKeySequence(Qt.Key_Delete), self.list)
        d.setContext(Qt.WidgetShortcut)
        d.activated.connect(self.remove_sel)
        addf = button("Папку…", icon_name="open", tip="Добавить все файлы из папки (по порядку номеров в именах)")
        addf.clicked.connect(self.add_folder)
        addz = button("ZIP…", tip="Распаковать архив и добавить его файлы")
        addz.clicked.connect(self.add_zip)
        mid.addWidget(hbox(add, addf, addz, self.order_b, rm, clr, None))
        self.preview = SheetPreview()
        self.preview.setMinimumHeight(260)
        mid.addWidget(self.preview, 3)
        mw = QWidget()
        mw.setLayout(mid)
        root.addWidget(mw, 1)

        rp = RightPanel("Печать")
        self.paper_cb = paper_combo("A4")
        rp.add(field("Бумага", self.paper_cb))
        self.scale = Seg(["Вписать", "100%"], 0)
        rp.add(field("Масштаб", self.scale))
        self.range_ed = QLineEdit()
        self.range_ed.setPlaceholderText("все, или 1-3,5")
        rp.add(field("Страницы (для PDF)", self.range_ed))
        self.q_seg = Seg(list(core.QUALITY.keys()), 1)
        rp.add(field("Качество", self.q_seg))
        self.gray = toggle("Чёрно-белая (экономия цвета)")
        rp.add(self.gray)
        self.media_seg = paper_chips("Обычная бумага")
        rp.add(field("Тип бумаги", self.media_seg))
        self.sep_cb = toggle("Лист-разделитель перед каждым файлом")
        self.sep_cb.setToolTip("Отдельный лист с названием файла — удобно, когда печатаете пачку документов для разных людей")
        self.stamp_cb = toggle("Имя файла внизу каждого листа")
        from . import stamps
        self.qr_cb = toggle("QR-код на листе")
        self.qr_cb.setToolTip("QR со ссылкой или текстом; если поле пустое — в код попадёт имя файла")
        self.qr_text = QLineEdit()
        self.qr_text.setPlaceholderText("https://… или текст (пусто — имя файла)")
        self.qr_corner = combo(stamps.CORNERS)
        self.qr_corner.setCurrentIndex(1)
        self.sign_cb = combo(["Без подписи / печати"] + [n for n, _p in stamps.signs()])
        self.sign_corner = combo(stamps.CORNERS)
        self.sign_last = toggle("Подпись только на последнем листе файла", True)
        sl = button("Мои подписи…", tip="Добавить или удалить подпись и печать")
        sl.clicked.connect(self.edit_signs)
        for w_ in (self.sep_cb, self.stamp_cb, self.qr_cb):
            rp.add(w_)
            w_.toggled.connect(lambda *_: (self.update_sum(), self.show_preview(self.list.currentRow())))
        rp.add(self.qr_text)
        rp.add(field("Где QR", self.qr_corner))
        rp.add(field("Подпись / печать", self.sign_cb))
        rp.add(field("Где подпись", self.sign_corner))
        rp.add(self.sign_last)
        rp.add(sl)
        for w_ in (self.qr_corner, self.sign_cb, self.sign_corner):
            w_.currentIndexChanged.connect(lambda *_: self.show_preview(self.list.currentRow()))
        self.sign_last.toggled.connect(lambda *_: self.show_preview(self.list.currentRow()))
        self.qr_text.editingFinished.connect(lambda: self.show_preview(self.list.currentRow()))
        self.copies = spin(1, 1, 99)
        rp.add(field("Копии", self.copies))
        rp.finish()
        self.sum_lbl = label("", "Muted", wrap=True)
        rp.foot.addWidget(self.sum_lbl)
        self.print_b = button("Печать · Ctrl+P", primary=True)
        self.print_b.clicked.connect(lambda *_: self.do_print())
        rp.foot.addWidget(self.print_b)
        later = button("Отложить…", tip="Напечатать через заданное время (программа должна быть открыта)")
        later.clicked.connect(self.ask_later)
        rp.foot.addWidget(later)
        root.addWidget(rp)
        self.range_ed.textChanged.connect(self.update_sum)
        self.copies.valueChanged.connect(self.update_sum)
        self.paper_cb.currentIndexChanged.connect(lambda: self.show_preview(self.list.currentRow()))
        self.scale.changed.connect(lambda *_: self.show_preview(self.list.currentRow()))
        self.gray.toggled.connect(lambda *_: self.show_preview(self.list.currentRow()))
        self.update_sum()

    def _job_path(self, it):
        j = self.jobs[it.data(Qt.UserRole)]
        return j.get("orig") or j.get("path") or ""

    def sort_by(self, how):
        items = [self.list.takeItem(0) for _ in range(self.list.count())]
        if not items:
            return
        from . import batch

        def size(p):
            try:
                return os.path.getsize(p)
            except OSError:
                return 0

        def mtime(p):
            try:
                return os.path.getmtime(p)
            except OSError:
                return 0
        if how == "rev":
            items.reverse()
        else:
            key = {"name": lambda it: batch._natural(os.path.basename(self._job_path(it))),
                   "old": lambda it: mtime(self._job_path(it)),
                   "new": lambda it: -mtime(self._job_path(it)),
                   "small": lambda it: size(self._job_path(it))}[how]
            items.sort(key=key)
        for it in items:
            self.list.addItem(it)
        self.list.setCurrentRow(0)
        self.update_sum()

    def item_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        it = self.list.itemAt(pos)
        if it is None:
            return
        m = QMenu(self)
        m.addAction("Показать в папке", lambda: self.reveal(self._job_path(it)))
        m.addAction("Дубликат (напечатать дважды)", lambda: self.duplicate(it))
        m.addAction("Убрать", lambda: (self.list.setCurrentItem(it), self.remove_sel()))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def reveal(self, path):
        import subprocess, sys
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        if path and os.path.exists(path) and sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def duplicate(self, it):
        j = dict(self.jobs[it.data(Qt.UserRole)])
        self.jobs.append(j)
        n = QListWidgetItem(it.icon(), it.text())
        n.setData(Qt.UserRole, len(self.jobs) - 1)
        self.list.insertItem(self.list.row(it) + 1, n)
        self.update_sum()

    def add_folder(self):
        from PySide6.QtWidgets import QFileDialog
        d = QFileDialog.getExistingDirectory(self, "Папка с файлами для печати")
        if d:
            self.accept_files([d])

    def add_zip(self):
        from PySide6.QtWidgets import QFileDialog
        f, _ = QFileDialog.getOpenFileName(self, "ZIP-архив с файлами", "", "ZIP (*.zip)")
        if f:
            self.accept_files([f])

    def accept_files(self, paths):
        import fitz
        from . import batch
        paths = batch.expand(paths)
        if len(paths) > 30 and QMessageBox.question(
                self, core.APP_NAME, f"Найдено файлов: {len(paths)}. Добавить все?") != QMessageBox.Yes:
            return
        added = False
        for p in paths:
            if not os.path.isfile(p):
                continue
            low = p.lower()
            try:
                from . import convert
                if convert.needs_convert(p):
                    conv = convert.convert_ui(self, p)
                    if not conv:
                        continue
                    doc = fitz.open(conv)
                    job = {"path": conv, "orig": p, "kind": "pdf", "pages": doc.page_count, "doc": doc}
                    thumb = core.render_pdf_page(doc, 0, 30)
                elif low.endswith(core.PDF_EXT):
                    from .pdftools import open_pdf
                    doc = open_pdf(p, self)
                    job = {"path": p, "kind": "pdf", "pages": doc.page_count, "doc": doc}
                    thumb = core.render_pdf_page(doc, 0, 30)
                elif low.endswith(core.IMAGE_EXT):
                    img = core.load_image(p)
                    job = {"path": p, "kind": "img", "pages": 1, "img": img}
                    thumb = img
                elif low.endswith(core.TEXT_EXT):
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        txt = f.read()
                    job = {"path": p, "kind": "txt", "text": txt}
                    job["pages"], job["render"] = core.text_to_sheets(txt, self.paper_cb.currentData())
                    thumb = job["render"](0, 30)
                else:
                    job = {"path": p, "kind": "shell", "pages": 0}
                    thumb = None
            except Exception:
                core.log_error("quick add")
                warn(self, f"Не удалось открыть {os.path.basename(p)}")
                continue
            self.jobs.append(job)
            pages = f"{job['pages']} стр." if job["kind"] != "shell" else "через программу Windows"
            it = QListWidgetItem(thumb_icon(thumb, 112), f"{os.path.basename(p)}\n{pages}")
            it.setData(Qt.UserRole, len(self.jobs) - 1)
            self.list.addItem(it)
            core.settings().add_recent(p)
            added = True
        if added and self.list.currentRow() < 0:
            self.list.setCurrentRow(0)
        self.update_sum()
        return added

    def ordered(self):
        return [self.jobs[self.list.item(i).data(Qt.UserRole)] for i in range(self.list.count())]

    def remove_sel(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))
        self.update_sum()

    def clear(self):
        self.list.clear()
        self.jobs = []
        self.preview.set_image(None)
        self.update_sum()

    def sheets(self):
        """Список функций-рендеров для каждого листа."""
        out = []
        paper = self.paper_cb.currentData()
        fit = self.scale.index() == 0
        jobs_ = self.ordered()
        total = len(jobs_)
        for k, job in enumerate(jobs_, 1):
            start = len(out)
            if job["kind"] in ("pdf", "img", "txt") and self.sep_cb.isChecked():
                out.append(self._sep_renderer(os.path.basename(job["path"]), k, total, paper))
            start = len(out)
            if job["kind"] == "pdf":
                for idx in core.parse_ranges(self.range_ed.text(), job["pages"]):
                    out.append(self._pdf_renderer(job["doc"], idx, paper, fit))
            elif job["kind"] == "img":
                out.append(self._img_renderer(job["img"], paper, fit))
            elif job["kind"] == "txt":
                n, r = core.text_to_sheets(job["text"], paper)
                out.extend([(lambda i, dpi, r=r, j=j: r(j, dpi)) for j in range(n)])
            if self.stamp_cb.isChecked() and job["kind"] in ("pdf", "img", "txt"):
                for pos in range(start, len(out)):
                    out[pos] = self._stamped(out[pos], os.path.basename(job["path"]))
            if job["kind"] in ("pdf", "img", "txt") and len(out) > start:
                from . import stamps
                sp = None
                if self.sign_cb.currentIndex() > 0:
                    sp = dict(stamps.signs()).get(self.sign_cb.currentText())
                qt = (self.qr_text.text().strip() or os.path.basename(job["path"])) if self.qr_cb.isChecked() else None
                if sp or qt:
                    for pos in range(start, len(out)):
                        last = pos == len(out) - 1
                        use_sign = sp if (last or not self.sign_last.isChecked()) else None
                        out[pos] = stamps.overlay(out[pos], qr_text=qt, qr_corner=self.qr_corner.currentIndex(),
                                                  sign_path=use_sign, sign_corner=self.sign_corner.currentIndex())
        return out

    def edit_signs(self):
        from . import stamps
        stamps.SignLibrary(self).exec()
        cur = self.sign_cb.currentText()
        self.sign_cb.clear()
        self.sign_cb.addItems(["Без подписи / печати"] + [n for n, _p in stamps.signs()])
        i = self.sign_cb.findText(cur)
        self.sign_cb.setCurrentIndex(max(0, i))

    @staticmethod
    def _sep_renderer(name, k, total, paper):
        def r(_i, dpi):
            from PySide6.QtGui import QFont, QColor, QPen
            sheet = core.new_sheet(paper, False, dpi)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.Antialiasing)
            w, h = sheet.width(), sheet.height()
            m = core.mm2px(20, dpi)
            p.setPen(QPen(QColor("#9aa0aa"), max(2, dpi // 75)))
            p.drawLine(int(m), int(h * 0.36), int(w - m), int(h * 0.36))
            f = QFont("Arial")
            f.setBold(True)
            f.setPixelSize(int(dpi / 72 * 30))
            p.setFont(f)
            p.setPen(QColor("#22262e"))
            p.drawText(QRectF(m, h * 0.38, w - 2 * m, h * 0.3), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, name)
            f.setBold(False)
            f.setPixelSize(int(dpi / 72 * 14))
            p.setFont(f)
            p.setPen(QColor("#6b7280"))
            p.drawText(QRectF(m, h * 0.30, w - 2 * m, h * 0.05), Qt.AlignHCenter | Qt.AlignBottom,
                       f"Документ {k} из {total} · {time.strftime('%d.%m.%Y')}")
            p.end()
            return sheet
        return r

    @staticmethod
    def _stamped(render, name):
        def r(i, dpi):
            from PySide6.QtGui import QFont, QColor
            sheet = render(i, dpi)
            p = QPainter(sheet)
            f = QFont("Arial")
            f.setPixelSize(max(8, int(dpi / 72 * 8)))
            p.setFont(f)
            p.setPen(QColor("#8a8f98"))
            m = core.mm2px(6, dpi)
            p.drawText(QRectF(m, sheet.height() - m * 1.6, sheet.width() - 2 * m, m),
                       Qt.AlignHCenter | Qt.AlignVCenter, name)
            p.end()
            return sheet
        return r

    @staticmethod
    def _pdf_renderer(doc, idx, paper, fit):
        def r(_i, dpi):
            page = doc[idx]
            pw, ph = page.rect.width / 72 * 25.4, page.rect.height / 72 * 25.4
            land = pw > ph * 1.05
            sheet = core.new_sheet(paper, land, dpi)
            img = core.render_pdf_page(doc, idx, dpi)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            if fit:
                m = core.mm2px(core.settings()["margin_mm"], dpi)
                core.draw_image_in(p, img, QRectF(m, m, sheet.width() - 2 * m, sheet.height() - 2 * m), "fit", 0, False)
            else:
                x = (sheet.width() - img.width()) / 2
                y = (sheet.height() - img.height()) / 2
                p.drawImage(int(x), int(y), img)
            p.end()
            return sheet
        return r

    @staticmethod
    def _img_renderer(img, paper, fit):
        def r(_i, dpi):
            sheet = core.new_sheet(paper, False, dpi)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            m = core.mm2px(core.settings()["margin_mm"], dpi)
            area = QRectF(m, m, sheet.width() - 2 * m, sheet.height() - 2 * m)
            if fit:
                core.draw_image_in(p, img, area, "fit", 0, True)
            else:
                # 100%: считаем, что фото 300 dpi
                s = dpi / 300.0
                w, h = img.width() * s, img.height() * s
                p.drawImage(QRectF((sheet.width() - w) / 2, (sheet.height() - h) / 2, w, h), img)
            p.end()
            return sheet
        return r

    def show_preview(self, row):
        if row < 0 or row >= self.list.count():
            self.preview.set_image(None)
            return
        job = self.jobs[self.list.item(row).data(Qt.UserRole)]
        paper = self.paper_cb.currentData()
        fit = self.scale.index() == 0
        try:
            if job["kind"] == "pdf":
                img = self._pdf_renderer(job["doc"], 0, paper, fit)(0, 50)
            elif job["kind"] == "img":
                img = self._img_renderer(job["img"], paper, fit)(0, 50)
            elif job["kind"] == "txt":
                img = job["render"](0, 50)
            else:
                self.preview.set_image(None)
                return
            if self.gray.isChecked():
                img = core.to_gray(img)
            self.preview.set_image(img, os.path.basename(job.get("orig", job["path"])))
        except Exception:
            core.log_error("quick preview")

    def update_sum(self):
        jobs = self.ordered()
        n = 0
        shell = 0
        for j in jobs:
            if j["kind"] == "pdf":
                n += len(core.parse_ranges(self.range_ed.text(), j["pages"]))
            elif j["kind"] == "shell":
                shell += 1
            else:
                n += j["pages"]
        txt = f"Файлов: {len(jobs)} · листов: {n * self.copies.value()}"
        if shell:
            txt += f"\n{shell} файл(ов) Word/Excel и др. будут напечатаны через их программу."
        self.sum_lbl.setText(txt)
        self.print_b.setEnabled(bool(jobs))

    def ask_later(self):
        from PySide6.QtWidgets import QInputDialog
        if not self.ordered():
            return
        opts_ = ["через 5 минут", "через 30 минут", "через 1 час", "через 3 часа", "в указанное время…"]
        v, ok = QInputDialog.getItem(self, "Отложить печать", "Когда напечатать?", opts_, 1, False)
        if not ok:
            return
        mins = {0: 5, 1: 30, 2: 60, 3: 180}.get(opts_.index(v))
        if mins is None:
            t, ok = QInputDialog.getText(self, "Время печати", "Время (ЧЧ:ММ, 24 часа):", text=time.strftime("%H:%M"))
            try:
                hh, mm = [int(x) for x in t.strip().split(":")]
                now = time.localtime()
                mins = ((hh * 60 + mm) - (now.tm_hour * 60 + now.tm_min)) % 1440 or 1440
            except Exception:
                warn(self, "Не понял время. Формат: 14:30")
                return
            if not ok:
                return
        self.do_print(mins)

    def do_print(self, delay=0):
        if not isinstance(delay, (int, float)) or isinstance(delay, bool):
            delay = 0
        jobs = self.ordered()
        if not jobs:
            return
        sheets = self.sheets()
        names = [os.path.basename(j["path"]) for j in jobs]
        only_img = all(j["kind"] == "img" for j in jobs)
        text = ""
        for j in jobs:
            if j["kind"] == "pdf":
                try:
                    text += " ".join(pg.get_text() for pg in j["doc"])[:8000]
                except Exception:
                    pass
        single = jobs[0]["path"] if len(jobs) == 1 and jobs[0]["kind"] != "txt" else None
        opts = core.PrintOptions(paper=self.paper_cb.currentData(), copies=self.copies.value(),
                                 gray=self.gray.isChecked(), dpi=core.QUALITY[self.q_seg.text()],
                                 title=", ".join(names)[:80], kind="photo" if only_img else "doc",
                                 text=" ".join(names) + " " + text, source=single,
                                 media=paper_chip_media(self.media_seg))
        if single and (self.range_ed.text().strip() or self.scale.index() != 0):
            opts.source = None
        def go():
            ok = True
            if sheets:
                dlg = progress_dialog(self, "Печать…", len(sheets))
                ok = core.print_pages(len(sheets), lambda i, dpi: sheets[i](i, dpi), opts, self,
                                      progress=lambda a, b: dlg.setValue(a))
                dlg.close()
            for j in jobs:
                if j["kind"] == "shell":
                    try:
                        if not core.shell_print(j["path"]):
                            warn(self, "Печать через программу доступна только в Windows.")
                    except Exception:
                        warn(self, f"Не удалось напечатать {os.path.basename(j['path'])}: нет программы для этого типа файлов.")
            if ok:
                info(self, "Задание отправлено на принтер.")
        if delay:
            from PySide6.QtCore import QTimer as _T
            _T.singleShot(int(delay * 60000), go)
            at = time.strftime("%H:%M", time.localtime(time.time() + delay * 60))
            w = self.window()
            if hasattr(w, "statusBar_msg"):
                w.statusBar_msg(f"Печать отложена до {at} — не закрывайте программу")
            info(self, f"Напечатаю в {at}. Программа должна оставаться открытой (можно свернуть в трей).")
            return
        go()
