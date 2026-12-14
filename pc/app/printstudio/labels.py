"""Конверты и этикетки: адреса, наклейки на листе A4 (в т.ч. с начатого листа)."""
import math
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QFontMetricsF
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QVBoxLayout, QPlainTextEdit, QWidget)
from . import core
from .widgets import label, hbox, vbox, button, Seg, field, toggle, spin, combo, SheetPreview, info, warn

core.CUSTOM_MM.setdefault("C5", (162.0, 229.0))
core.CUSTOM_MM.setdefault("C6", (114.0, 162.0))

ENVELOPES = [("DL 220×110", "Env", (110.0, 220.0)), ("C5 229×162", "C5", (162.0, 229.0)),
             ("C6 162×114", "C6", (114.0, 162.0))]

# (название, колонок, рядов, ширина, высота, отступ слева, отступ сверху) — мм, лист A4
GRIDS = [
    ("21 шт · 3×7 · 63,5×38,1", 3, 7, 63.5, 38.1, 7.2, 15.1),
    ("24 шт · 3×8 · 63,5×33,9", 3, 8, 63.5, 33.9, 7.2, 13.0),
    ("8 шт · 2×4 · 99,1×67,7", 2, 4, 99.1, 67.7, 4.6, 13.1),
    ("10 шт · 2×5 · 99,1×57", 2, 5, 99.1, 57.0, 4.6, 12.0),
    ("44 шт · 4×11 · 48,5×25,4", 4, 11, 48.5, 25.4, 8.0, 8.8),
    ("65 шт · 5×13 · 38,1×21,2", 5, 13, 38.1, 21.2, 4.7, 10.7),
]


def fit_text(p, rect, text, family, max_px, align):
    """Рисует текст в прямоугольнике, уменьшая шрифт, пока он не поместится."""
    px = max_px
    f = QFont(family)
    while px > 6:
        f.setPixelSize(int(px))
        br = QFontMetricsF(f).boundingRect(rect, align | Qt.TextWordWrap, text)
        if br.height() <= rect.height() and br.width() <= rect.width() + 1:
            break
        px *= 0.92
    f.setPixelSize(int(px))
    p.setFont(f)
    p.drawText(rect, align | Qt.TextWordWrap, text)


def envelope_sheet(kind, sender, to, font_pt, stamp, dpi):
    sheet = core.new_sheet(kind, True, dpi)
    p = QPainter(sheet)
    p.setRenderHint(QPainter.Antialiasing)
    W, H = sheet.width(), sheet.height()
    mm = lambda v: core.mm2px(v, dpi)
    p.setPen(QColor("#111"))
    fpx = font_pt / 72 * dpi
    if sender.strip():
        fit_text(p, QRectF(mm(10), mm(8), W * 0.42, H * 0.34), sender.strip(), "Arial", fpx * 0.75, Qt.AlignLeft | Qt.AlignTop)
    if to.strip():
        fit_text(p, QRectF(W * 0.42, H * 0.46, W * 0.54 - mm(8), H * 0.42), to.strip(), "Arial", fpx * 1.25, Qt.AlignLeft | Qt.AlignTop)
    if stamp:
        pen = QPen(QColor("#b8bcc4"), max(1, dpi // 100), Qt.DashLine)
        p.setPen(pen)
        p.drawRect(QRectF(W - mm(32), mm(8), mm(22), mm(25)))
    p.end()
    return sheet


def label_pages(grid, blocks, repeat, start, outline, font_pt, dpi):
    """Список функций-рендеров листов. blocks — тексты этикеток."""
    name, cols, rows, lw, lh, ml, mt = grid
    per = cols * rows
    start = max(1, min(start, per)) - 1
    if repeat and blocks:
        seq = [None] * start + [blocks[0]] * (per - start)
    else:
        seq = [None] * start + list(blocks)
    pages = max(1, math.ceil(len(seq) / per)) if seq else 0
    out = []
    for pg in range(pages):
        chunk = seq[pg * per:(pg + 1) * per]

        def r(_i, d, chunk=chunk):
            sheet = core.new_sheet("A4", False, d)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.Antialiasing)
            mm = lambda v: core.mm2px(v, d)
            for k in range(per if outline else len(chunk)):
                txt = chunk[k] if k < len(chunk) else None
                cx, cy = k % cols, k // cols
                rect = QRectF(mm(ml + cx * lw), mm(mt + cy * lh), mm(lw), mm(lh))
                if outline:
                    p.setPen(QPen(QColor("#c9ccd2"), max(1, d // 150), Qt.DashLine))
                    p.drawRect(rect)
                if txt:
                    p.setPen(QColor("#111"))
                    fit_text(p, rect.adjusted(mm(3), mm(2.5), -mm(3), -mm(2.5)), txt, "Arial",
                             font_pt / 72 * d, Qt.AlignLeft | Qt.AlignVCenter)
            p.end()
            return sheet
        out.append(r)
    return out


class LabelsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Конверты и этикетки")
        self.resize(980, 640)
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        self.mode = Seg(["Конверт", "Этикетки"], 0)
        left.addWidget(self.mode)
        # --- конверт
        self.env_box = QWidget()
        el = QVBoxLayout(self.env_box)
        el.setContentsMargins(0, 0, 0, 0)
        self.env_cb = combo([n for n, _, _ in ENVELOPES])
        el.addWidget(field("Формат", self.env_cb))
        self.sender = QPlainTextEdit()
        self.sender.setPlaceholderText("Иванов И. И.\nул. Абая, 1, кв. 2\nАлматы, 050000")
        self.sender.setFixedHeight(84)
        el.addWidget(field("От кого", self.sender))
        self.to = QPlainTextEdit()
        self.to.setPlaceholderText("Петров П. П.\nпр. Назарбаева, 10\nАстана, 010000")
        self.to.setFixedHeight(84)
        el.addWidget(field("Кому", self.to))
        self.stamp = toggle("Рамка для марки", True)
        el.addWidget(self.stamp)
        left.addWidget(self.env_box)
        # --- этикетки
        self.lab_box = QWidget()
        ll = QVBoxLayout(self.lab_box)
        ll.setContentsMargins(0, 0, 0, 0)
        self.grid_cb = combo([g[0] for g in GRIDS])
        ll.addWidget(field("Лист этикеток (A4)", self.grid_cb))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Текст этикетки.\nНесколько этикеток — разделяйте пустой строкой.")
        self.text.setFixedHeight(120)
        ll.addWidget(self.text)
        self.repeat = toggle("Повторить первую на весь лист", True)
        self.outline = toggle("Тонкие контуры (для проверки)")
        self.start = spin(1, 1, 99)
        ll.addWidget(self.repeat)
        ll.addWidget(self.outline)
        ll.addWidget(field("Начать с этикетки №", self.start))
        left.addWidget(self.lab_box)
        self.size = spin(14, 6, 60)
        left.addWidget(field("Размер шрифта, pt", self.size))
        self.copies = spin(1, 1, 99)
        left.addWidget(field("Копии", self.copies))
        left.addStretch(1)
        self.sum = label("", "Muted", wrap=True)
        left.addWidget(self.sum)
        pb = button("Печать", primary=True)
        pb.clicked.connect(self.do_print)
        left.addWidget(pb)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(330)
        root.addWidget(lw)
        self.preview = SheetPreview()
        root.addWidget(self.preview, 1)
        for w in (self.sender, self.to, self.text):
            w.textChanged.connect(self.refresh)
        for w in (self.env_cb, self.grid_cb):
            w.currentIndexChanged.connect(self.refresh)
        for w in (self.stamp, self.repeat, self.outline):
            w.toggled.connect(self.refresh)
        self.start.valueChanged.connect(self.refresh)
        self.size.valueChanged.connect(self.refresh)
        self.mode.changed.connect(self.refresh)
        self.refresh()

    # ---------- данные
    def blocks(self):
        raw = self.text.toPlainText().replace("\r", "")
        return [b.strip() for b in raw.split("\n\n") if b.strip()]

    def sheets(self):
        if self.mode.index() == 0:
            kind = ENVELOPES[self.env_cb.currentIndex()][1]
            if not (self.sender.toPlainText().strip() or self.to.toPlainText().strip()):
                return [], kind
            return [lambda i, dpi: envelope_sheet(kind, self.sender.toPlainText(), self.to.toPlainText(),
                                                  self.size.value(), self.stamp.isChecked(), dpi)], kind
        blocks = self.blocks()
        if not blocks:
            return [], "A4"
        return label_pages(GRIDS[self.grid_cb.currentIndex()], blocks, self.repeat.isChecked(),
                           self.start.value(), self.outline.isChecked(), self.size.value(), 150), "A4"

    def refresh(self, *_):
        env = self.mode.index() == 0
        self.env_box.setVisible(env)
        self.lab_box.setVisible(not env)
        sh, _k = self.sheets()
        if sh:
            self.preview.set_image(sh[0](0, 110), f"Листов: {len(sh) * self.copies.value()}")
        else:
            self.preview.set_image(None, "Введите текст")
        self.sum.setText(f"Листов к печати: {len(sh) * self.copies.value()}" if sh else "")

    def do_print(self):
        sh, paper = self.sheets()
        if not sh:
            warn(self, "Сначала введите текст.")
            return
        opts = core.PrintOptions(paper=paper, copies=self.copies.value(),
                                 media="Конверт" if self.mode.index() == 0 else "Обычная бумага",
                                 title="Конверт" if self.mode.index() == 0 else "Этикетки", kind="doc")
        if core.print_pages(len(sh), lambda i, dpi: sh[i](i, dpi), opts, self):
            info(self, "Отправлено на принтер.")
