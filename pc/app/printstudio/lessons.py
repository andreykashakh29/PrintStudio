"""Шаблоны для учёбы: листы для печати под конкретные занятия (словарь, карточки, ЭКГ-сетка, Корнелл, майнд-карта)."""
import time
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QFontMetricsF
from PySide6.QtWidgets import QDialog, QHBoxLayout, QVBoxLayout, QWidget, QLineEdit, QPlainTextEdit
from . import core
from .widgets import label, hbox, button, field, combo, toggle, spin, SheetPreview, info, warn

TEMPLATES = [
    ("vocab", "Словарь: слово · перевод · пример"),
    ("cards", "Карточки слов (вырезать и сложить)"),
    ("ecg", "ЭКГ-сетка (1 мм / 5 мм) для тренировки"),
    ("cornell", "Конспект по методу Корнелл"),
    ("mind", "Майнд-карта: пустая"),
    ("weekly_words", "Прописи: слова для повторения"),
]


def _font(px, bold=False):
    f = QFont("Arial")
    f.setPixelSize(max(6, int(px)))
    f.setBold(bold)
    return f


def _header(p, W, dpi, title, sub):
    mm = lambda v: core.mm2px(v, dpi)
    p.setPen(QColor("#1d2330"))
    p.setFont(_font(mm(7), True))
    p.drawText(QRectF(mm(14), mm(10), W - mm(28), mm(10)), Qt.AlignLeft | Qt.AlignVCenter, title)
    p.setFont(_font(mm(3.6)))
    p.setPen(QColor("#6b7280"))
    p.drawText(QRectF(mm(14), mm(20), W - mm(28), mm(6)), Qt.AlignLeft | Qt.AlignVCenter, sub)
    p.setPen(QPen(QColor("#c9ccd2"), max(1, dpi // 100)))
    p.drawLine(int(mm(14)), int(mm(27)), int(W - mm(14)), int(mm(27)))


def render(kind, title, text, dpi, landscape=False):
    sheet = core.new_sheet("A4", landscape or kind in ("ecg", "mind"), dpi)
    p = QPainter(sheet)
    p.setRenderHint(QPainter.Antialiasing)
    W, H = sheet.width(), sheet.height()
    mm = lambda v: core.mm2px(v, dpi)
    thin = QPen(QColor("#c9ccd2"), max(1, dpi // 150))
    if kind == "vocab":
        _header(p, W, dpi, title or "Словарь", "Слово · перевод · пример · дата")
        x0, x1, y0 = mm(14), W - mm(14), mm(32)
        cols = [0.28, 0.30, 0.42]
        names = ["Слово", "Перевод", "Пример"]
        rh = mm(9.5)
        p.setPen(QColor("#6b7280"))
        p.setFont(_font(mm(3.4), True))
        xx = x0
        for c, n in zip(cols, names):
            p.drawText(QRectF(xx + mm(2), y0 - mm(1), (x1 - x0) * c, mm(5)), Qt.AlignLeft | Qt.AlignVCenter, n)
            xx += (x1 - x0) * c
        words = [w.strip() for w in text.replace("\r", "").split("\n") if w.strip()]
        n = int((H - y0 - mm(12)) // rh)
        p.setFont(_font(mm(4.4)))
        for r in range(n):
            y = y0 + mm(5) + r * rh
            p.setPen(thin)
            p.drawLine(int(x0), int(y + rh), int(x1), int(y + rh))
            xx = x0
            for c in cols[:-1]:
                xx += (x1 - x0) * c
                p.drawLine(int(xx), int(y), int(xx), int(y + rh))
            if r < len(words):
                parts = [s.strip() for s in words[r].replace(" - ", "\t").replace(" — ", "\t").split("\t")]
                p.setPen(QColor("#111"))
                xx = x0
                for k, c in enumerate(cols):
                    if k < len(parts):
                        p.drawText(QRectF(xx + mm(2), y, (x1 - x0) * c - mm(3), rh), Qt.AlignLeft | Qt.AlignVCenter, parts[k])
                    xx += (x1 - x0) * c
    elif kind == "cards":
        _header(p, W, dpi, title or "Карточки", "Режем по пунктиру, сгибаем по центру — получается двусторонняя карточка")
        pairs = []
        for ln in text.replace("\r", "").split("\n"):
            if not ln.strip():
                continue
            s = ln.replace(" — ", "\t").replace(" - ", "\t").replace(" = ", "\t").split("\t")
            pairs.append((s[0].strip(), s[1].strip() if len(s) > 1 else ""))
        cw, ch, gx, gy = (W - mm(28)) / 2, mm(30), 0, mm(4)
        x0, y0 = mm(14), mm(34)
        n = 0
        rows = int((H - y0 - mm(8)) // (ch + gy))
        for r in range(rows):
            for c in range(2):
                rect = QRectF(x0 + c * cw, y0 + r * (ch + gy), cw, ch)
                p.setPen(QPen(QColor("#9aa0aa"), max(1, dpi // 150), Qt.DashLine))
                p.drawRect(rect)
                p.drawLine(int(rect.center().x()), int(rect.top()), int(rect.center().x()), int(rect.bottom()))
                if n < len(pairs):
                    p.setPen(QColor("#111"))
                    for k, side in enumerate(pairs[n]):
                        half = QRectF(rect.left() + k * cw / 2, rect.top(), cw / 2, ch).adjusted(mm(2), mm(2), -mm(2), -mm(2))
                        f = _font(mm(5.5), k == 0)
                        p.setFont(f)
                        p.drawText(half, Qt.AlignCenter | Qt.TextWordWrap, side)
                n += 1
    elif kind == "ecg":
        # лист ЭКГ: мелкая сетка 1 мм, жирная 5 мм (розово-красная), шапка для данных
        pink_t, pink_b = QColor(244, 190, 190), QColor(226, 120, 120)
        top = mm(24)
        p.setPen(QColor("#111"))
        p.setFont(_font(mm(4)))
        p.drawText(QRectF(mm(10), mm(6), W - mm(20), mm(8)), Qt.AlignLeft | Qt.AlignVCenter,
                   (title or "ЭКГ") + "    ФИО: ______________________    Дата: ____________    ЧСС: ______")
        p.setFont(_font(mm(3)))
        p.setPen(QColor("#555"))
        p.drawText(QRectF(mm(10), mm(14), W - mm(20), mm(6)), Qt.AlignLeft | Qt.AlignVCenter,
                   "Скорость 25 мм/с · 10 мм = 1 мВ · 1 мм = 0,04 с")
        x, i = mm(10), 0
        right, bottom = W - mm(10), H - mm(10)
        p.setPen(QPen(pink_t, max(1, dpi // 200)))
        while x <= right + 1:
            if i % 5:
                p.drawLine(int(x), int(top), int(x), int(bottom))
            x += mm(1)
            i += 1
        y, i = top, 0
        while y <= bottom + 1:
            if i % 5:
                p.drawLine(int(mm(10)), int(y), int(right), int(y))
            y += mm(1)
            i += 1
        p.setPen(QPen(pink_b, max(2, dpi // 120)))
        x = mm(10)
        while x <= right + 1:
            p.drawLine(int(x), int(top), int(x), int(bottom))
            x += mm(5)
        y = top
        while y <= bottom + 1:
            p.drawLine(int(mm(10)), int(y), int(right), int(y))
            y += mm(5)
        # калибровочный сигнал 1 мВ
        p.setPen(QPen(QColor("#111"), max(2, dpi // 100)))
        bx, by = mm(15), top + mm(40)
        p.drawLine(int(bx), int(by), int(bx + mm(2)), int(by))
        p.drawLine(int(bx + mm(2)), int(by), int(bx + mm(2)), int(by - mm(10)))
        p.drawLine(int(bx + mm(2)), int(by - mm(10)), int(bx + mm(7)), int(by - mm(10)))
        p.drawLine(int(bx + mm(7)), int(by - mm(10)), int(bx + mm(7)), int(by))
        p.drawLine(int(bx + mm(7)), int(by), int(bx + mm(9)), int(by))
    elif kind == "cornell":
        _header(p, W, dpi, title or "Конспект", "Тема: ____________________    Дата: " + time.strftime("%d.%m.%Y"))
        x0, x1 = mm(14), W - mm(14)
        top, bot = mm(32), H - mm(14)
        sum_h = mm(48)
        cue_w = (x1 - x0) * 0.3
        p.setPen(QPen(QColor("#9aa0aa"), max(2, dpi // 100)))
        p.drawRect(QRectF(x0, top, x1 - x0, bot - top))
        p.drawLine(int(x0 + cue_w), int(top), int(x0 + cue_w), int(bot - sum_h))
        p.drawLine(int(x0), int(bot - sum_h), int(x1), int(bot - sum_h))
        p.setFont(_font(mm(3.4), True))
        p.setPen(QColor("#6b7280"))
        p.drawText(QRectF(x0 + mm(2), top + mm(1), cue_w, mm(6)), Qt.AlignLeft | Qt.AlignVCenter, "Вопросы / ключевые слова")
        p.drawText(QRectF(x0 + cue_w + mm(3), top + mm(1), x1 - x0 - cue_w, mm(6)), Qt.AlignLeft | Qt.AlignVCenter, "Конспект")
        p.drawText(QRectF(x0 + mm(2), bot - sum_h + mm(1), x1 - x0, mm(6)), Qt.AlignLeft | Qt.AlignVCenter, "Краткий итог своими словами")
        p.setPen(QPen(QColor("#e1e4ea"), max(1, dpi // 150)))
        y = top + mm(14)
        while y < bot - sum_h - mm(2):
            p.drawLine(int(x0 + cue_w + mm(2)), int(y), int(x1 - mm(2)), int(y))
            y += mm(8)
        y = bot - sum_h + mm(14)
        while y < bot - mm(2):
            p.drawLine(int(x0 + mm(2)), int(y), int(x1 - mm(2)), int(y))
            y += mm(8)
    elif kind == "mind":
        c = QPointF(W / 2, H / 2)
        p.setPen(QPen(QColor("#9aa0aa"), max(2, dpi // 100)))
        p.setBrush(QColor("#f4f6fb"))
        p.drawEllipse(c, mm(32), mm(20))
        p.setPen(QColor("#111"))
        p.setFont(_font(mm(6), True))
        p.drawText(QRectF(c.x() - mm(30), c.y() - mm(18), mm(60), mm(36)), Qt.AlignCenter | Qt.TextWordWrap, title or "Тема")
        import math
        n = 6
        for k in range(n):
            a = -math.pi / 2 + k * 2 * math.pi / n
            ex, ey = c.x() + math.cos(a) * mm(85), c.y() + math.sin(a) * mm(58)
            p.setPen(QPen(QColor("#b7bdc9"), max(2, dpi // 100)))
            p.drawLine(QPointF(c.x() + math.cos(a) * mm(32), c.y() + math.sin(a) * mm(20)), QPointF(ex, ey))
            p.setBrush(QColor("white"))
            p.drawRoundedRect(QRectF(ex - mm(22), ey - mm(9), mm(44), mm(18)), mm(5), mm(5))
    else:  # weekly_words — прописи: слово крупно серым + строки для переписывания
        _header(p, W, dpi, title or "Прописи", "Обведите слово и допишите строку самостоятельно")
        words = [w.strip() for w in text.replace("\r", "").split("\n") if w.strip()] or ["word"]
        y = mm(32)
        rh = mm(16)
        i = 0
        while y + rh < H - mm(10):
            wd = words[i % len(words)].split(" - ")[0].split(" — ")[0]
            p.setPen(QPen(QColor("#d3d7de"), max(1, dpi // 150)))
            p.drawLine(int(mm(14)), int(y + rh), int(W - mm(14)), int(y + rh))
            p.drawLine(int(mm(14)), int(y + rh * 0.55), int(W - mm(14)), int(y + rh * 0.55))
            p.setPen(QColor("#c4c9d2"))
            p.setFont(_font(mm(9)))
            p.drawText(QRectF(mm(14), y, mm(80), rh), Qt.AlignLeft | Qt.AlignBottom, wd)
            y += rh + mm(3)
            i += 1
    p.end()
    return sheet


class LessonsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Шаблоны для уроков")
        self.resize(1000, 660)
        root = QHBoxLayout(self)
        left = QVBoxLayout()
        self.kind = combo([(k, n) for k, n in TEMPLATES])
        left.addWidget(field("Шаблон", self.kind))
        self.title = QLineEdit()
        self.title.setPlaceholderText("Название (необязательно)")
        left.addWidget(field("Заголовок", self.title))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Слова, по одному в строке:\nbook - книга\ncat - кошка")
        left.addWidget(field("Слова (если нужны шаблону)", self.text), 1)
        self.copies = spin(1, 1, 99)
        left.addWidget(field("Копий", self.copies))
        self.hint = label("", "Muted", wrap=True)
        left.addWidget(self.hint)
        pb = button("Печать", primary=True)
        pb.clicked.connect(self.do_print)
        left.addWidget(pb)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(330)
        root.addWidget(lw)
        self.preview = SheetPreview()
        root.addWidget(self.preview, 1)
        self.kind.currentIndexChanged.connect(self.refresh)
        self.title.textChanged.connect(self.refresh)
        self.text.textChanged.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        k = self.kind.currentData()
        needs = k in ("vocab", "cards", "weekly_words")
        self.text.setEnabled(needs)
        self.hint.setText({"ecg": "Лист для тренировки чтения: калибровка 1 мВ, мелкая сетка 1 мм и жирная 5 мм. "
                                  "Печатайте в «Стандарт»+ на обычной бумаге, масштаб 100%.",
                           "cards": "Формат строки: слово - перевод. На листе помещается 16 карточек.",
                           "vocab": "Формат строки: слово - перевод - пример (необязательно)."}.get(k, ""))
        self.preview.set_image(render(k, self.title.text(), self.text.toPlainText(), 110), "")

    def do_print(self):
        k, t, tx = self.kind.currentData(), self.title.text(), self.text.toPlainText()
        land = k in ("ecg", "mind")
        opts = core.PrintOptions(paper="A4", landscape=land, copies=self.copies.value(), title=dict(TEMPLATES)[k], kind="doc")
        if core.print_pages(1, lambda i, dpi: render(k, t, tx, dpi), opts, self):
            info(self, "Отправлено на принтер.")
