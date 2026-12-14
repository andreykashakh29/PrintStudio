"""Раздел «Творчество»: постер из листов A4, контур и тон с фото, листы для практики, наклейки, фон и увеличение."""
import os, math, tempfile, time

from PIL import Image, ImageFilter, ImageOps, ImageDraw
from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, QSize
from PySide6.QtGui import QImage, QPainter, QColor, QPen, QFont
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QStackedWidget, QSlider, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QColorDialog, QApplication)

from . import core, jobs
from .pages_photo import Page
from .pages_study import Canvas, light, ACCENTS
from .widgets import (label, hbox, vbox, button, Seg, field, toggle, spin, combo, paper_combo, SheetPreview,
                      info, warn, save_file, open_files, IMG_FILTER, PDF_FILTER, run_async, BusyBar, thumb_icon, scroll)
from . import imgtools as T

LETTERS = "АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЭЮЯ"


def load_pil(path):
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA" if "A" in im.mode or im.mode == "P" else "RGB")
    return im


def pil_q(im):
    if im.mode == "RGBA":
        return core.pil_to_qimage(im)
    return core.pil_to_qimage(im.convert("RGB"))


def slider(lo, hi, val):
    s = QSlider(Qt.Horizontal)
    s.setRange(lo, hi)
    s.setValue(val)
    return s


def fit_on_sheet(pil, paper, dpi, margin=8, landscape=None, caption=""):
    """Картинка целиком на листе, ориентация по картинке."""
    land = pil.width > pil.height if landscape is None else landscape
    cv = Canvas(paper, dpi, land)
    W, H = cv.W, cv.H
    top = 0
    if caption:
        cv.text(margin, margin - 2, W - 2 * margin, 6, caption, 9, False, "#888")
        top = 5
    aw, ah = W - 2 * margin, H - 2 * margin - top
    k = min(aw / pil.width, ah / pil.height)
    w, h = pil.width * k, pil.height * k
    cv.p.drawImage(QRectF(margin + (aw - w) / 2, margin + top + (ah - h) / 2, w, h), pil_q(pil))
    return cv.done()


# =================================================================== постер
class PosterTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.img = None
        self.path = ""
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.addWidget(label("Большая картинка из нескольких листов A4: печатаете, обрезаете поля по меткам и "
                          "склеиваете внахлёст. Для референсов, плакатов, картин по клеткам.", "Muted", wrap=True))
        op = button("Открыть картинку…", icon_name="open", primary=True)
        op.clicked.connect(self.open)
        self.name = label("", "Muted")
        v.addWidget(hbox(op, self.name, None))
        self.cols = spin(2, 1, 10, " листа в ширину")
        self.cols.setMinimumWidth(150)
        self.cols.valueChanged.connect(page.refresh)
        v.addWidget(field("Размер", self.cols))
        self.size_lbl = label("", "H2")
        v.addWidget(self.size_lbl)
        self.orient = Seg(["Авто", "Книжные листы", "Альбомные листы"], 0)
        self.orient.changed.connect(page.refresh)
        v.addWidget(field("Листы", self.orient))
        self.overlap = combo([(0, "Без нахлёста (встык)"), (6, "6 мм на клей"), (10, "10 мм на клей"),
                              (15, "15 мм на клей")], 10)
        self.overlap.currentIndexChanged.connect(page.refresh)
        v.addWidget(field("Нахлёст для склейки", self.overlap))
        self.marks = toggle("Метки обреза и подписи листов", True)
        self.map = toggle("Первым листом — схема сборки", True)
        self.gridc = toggle("Сетка поверх картинки (для перерисовки)", False)
        for c in (self.marks, self.map, self.gridc):
            c.toggled.connect(page.refresh)
            v.addWidget(c)
        self.dpi_lbl = label("", "Hint", wrap=True)
        v.addWidget(self.dpi_lbl)
        v.addStretch(1)

    def open(self, path=None):
        ps = [path] if path else open_files(self, "Картинка для постера", IMG_FILTER)
        if not ps or not ps[0]:
            return
        try:
            self.img = load_pil(ps[0]).convert("RGB")
            self.path = ps[0]
            self.name.setText(os.path.basename(ps[0]))
        except Exception:
            warn(self, "Не удалось открыть картинку.")
            return
        self.page.refresh()

    def geometry(self):
        """Параметры раскладки в мм."""
        m = 5.0                                   # непечатаемое поле G3470 ~3–5 мм
        ov = float(self.overlap.currentData())
        iw, ih = self.img.size
        best = None
        for land in ((False, True) if self.orient.index() == 0 else ((self.orient.index() == 2),)):
            W, H = core.paper_size_mm("A4")
            if land:
                W, H = H, W
            cw, ch = W - 2 * m, H - 2 * m         # печатаемая область
            sx, sy = cw - ov, ch - ov             # шаг
            cols = self.cols.value()
            pw = cols * sx + ov                   # ширина постера, мм
            ph = pw * ih / iw
            rows = max(1, math.ceil((ph - ov) / sy - 1e-6))
            if best is None or rows * cols < best["n"]:
                best = dict(land=land, W=W, H=H, m=m, ov=ov, cw=cw, ch=ch, sx=sx, sy=sy, cols=cols, rows=rows,
                            pw=pw, ph=ph, n=rows * cols)
        return best

    def build(self):
        if self.img is None:
            self.size_lbl.setText("")
            self.dpi_lbl.setText("")
            return 0, None, "A4", "Постер", ""
        g = self.geometry()
        dpi_eff = self.img.width / (g["pw"] / 25.4)
        n = g["n"]
        word = "лист" if n % 10 == 1 and n % 100 != 11 else ("листа" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "листов")
        self.size_lbl.setText(f"{g['pw'] / 10:.0f} × {g['ph'] / 10:.0f} см · {n} {word} ({g['cols']}×{g['rows']})")
        q = "отлично" if dpi_eff >= 200 else ("нормально для плаката" if dpi_eff >= 110 else
                                               "мало — будет размыто; уменьшите размер или увеличьте фото во вкладке «Фон и размер»")
        self.dpi_lbl.setText(f"Чёткость: {dpi_eff:.0f} точек на дюйм — {q}.")
        src = self.img
        k_img = src.width / g["pw"]               # пикселей на мм постера
        grid_img = None
        if self.gridc.isChecked():
            grid_img, _, _ = T.grid_overlay(src, max(4, g["cols"] * 3))
        base = grid_img or src
        has_map = self.map.isChecked()

        def tile(r, c, dpi):
            cv = Canvas("A4", dpi, g["land"])
            x0, y0 = c * g["sx"], r * g["sy"]
            w = min(g["cw"], g["pw"] - x0)
            h = min(g["ch"], g["ph"] - y0)
            if w > 0 and h > 0:
                box = (int(x0 * k_img), int(y0 * k_img), int((x0 + w) * k_img), int((y0 + h) * k_img))
                crop = base.crop(box)
                cv.p.setRenderHint(QPainter.SmoothPixmapTransform)
                cv.p.drawImage(QRectF(g["m"], g["m"], w, h), pil_q(crop))
            if self.marks.isChecked():
                cv.pen("#777", 0.2)
                m = g["m"]
                # метки по углам печатной области (снаружи)
                L = 3.5
                for x in (m, m + w):
                    cv.line(x, 0.5, x, m - 0.8)
                    cv.line(x, m + h + 0.8, x, g["H"] - 0.5)
                for y in (m, m + h):
                    cv.line(0.5, y, m - 0.8, y)
                    cv.line(m + w + 0.8, y, g["W"] - 0.5, y)
                if g["ov"] and c > 0:
                    cv.pen("#d33", 0.25, Qt.DashLine)
                    cv.line(m + g["ov"], m, m + g["ov"], m + h)
                if g["ov"] and r > 0:
                    cv.pen("#d33", 0.25, Qt.DashLine)
                    cv.line(m, m + g["ov"], m + w, m + g["ov"])
                lab = f"{LETTERS[r % len(LETTERS)]}{c + 1}"
                cv.text(m, g["H"] - m + 0.6, 40, 4, f"{lab}  ·  ряд {r + 1}, лист {c + 1}", 6.5, True, "#888")
            return cv.done()

        def mapsheet(dpi):
            cv = Canvas("A4", dpi, False)
            W, H = cv.W, cv.H
            m = 14
            cv.text(m, m, W - 2 * m, 10, "Схема сборки постера", 16, True, ACCENTS[0][0])
            cv.text(m, m + 9, W - 2 * m, 20,
                    f"Размер {g['pw'] / 10:.1f} × {g['ph'] / 10:.1f} см · {g['cols']}×{g['rows']} листов A4 "
                    f"({'альбомных' if g['land'] else 'книжных'}).", 10, False, "#444")
            aw, ah = W - 2 * m, H - m - 40 - 60
            k = min(aw / g["pw"], ah / g["ph"])
            ox, oy = m + (aw - g["pw"] * k) / 2, m + 24
            cv.p.drawImage(QRectF(ox, oy, g["pw"] * k, g["ph"] * k), pil_q(src.resize(
                (max(1, int(g["pw"] * k * dpi / 25.4)), max(1, int(g["ph"] * k * dpi / 25.4))))))
            cv.pen("#d33", 0.35)
            for r in range(g["rows"]):
                for c in range(g["cols"]):
                    x, y = ox + c * g["sx"] * k, oy + r * g["sy"] * k
                    ww = min(g["cw"], g["pw"] - c * g["sx"]) * k
                    hh = min(g["ch"], g["ph"] - r * g["sy"]) * k
                    cv.rect(x, y, ww, hh)
                    cv.text(x + 1, y + 1, 20, 6, f"{LETTERS[r % len(LETTERS)]}{c + 1}", 10, True, "#d33")
            yy = oy + g["ph"] * k + 8
            steps = ["1. Обрежьте белые поля по серым меткам (ножом по линейке).",
                     "2. Раскладывайте по схеме слева направо, сверху вниз: А1, А2… затем Б1…"]
            if g["ov"]:
                steps += [f"3. Красный пунктир — полоса {g['ov']:.0f} мм под клей: на неё ложится левый/верхний сосед.",
                          "4. Клей-карандаш или двусторонний скотч, разглаживайте от центра."]
            for s in steps:
                cv.text(m, yy, W - 2 * m, 8, s, 10, False, "#333")
                yy += 6.5
            return cv.done()

        tiles = [(r, c) for r in range(g["rows"]) for c in range(g["cols"])]
        count = len(tiles) + (1 if has_map else 0)

        def render(i, dpi):
            if has_map:
                if i == 0:
                    return mapsheet(dpi)
                i -= 1
            r, c = tiles[i]
            return tile(r, c, dpi)
        return count, render, "A4", f"Постер {g['pw'] / 10:.0f}×{g['ph'] / 10:.0f} см", self.path


# =================================================================== контур и тон
class ContourTab(QWidget):
    MODES = ["Набросок", "Линии", "Раскраска", "Тон (нотан)", "Сетка"]

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.img = None
        self.path = ""
        self.cache = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.addWidget(label("Из фото — основа для рисунка: контур для перевода на бумагу, раскраска, "
                          "тональные зоны для этюда, сетка для перерисовки по клеткам.", "Muted", wrap=True))
        op = button("Открыть фото…", icon_name="open", primary=True)
        op.clicked.connect(self.open)
        self.name = label("", "Muted")
        v.addWidget(hbox(op, self.name, None))
        self.mode = Seg(self.MODES, 1)
        self.mode.changed.connect(self.mode_changed)
        v.addWidget(self.mode)
        self.detail = slider(5, 100, 50)
        self.thick = slider(1, 4, 2)
        self.levels = slider(2, 5, 3)
        self.colors = slider(4, 24, 10)
        self.cells = slider(3, 16, 6)
        self.f_detail = field("Детализация", self.detail)
        self.f_thick = field("Толщина линий", self.thick)
        self.f_levels = field("Тонов: 2 — свет/тень, 3–5 — с полутонами", self.levels)
        self.f_colors = field("Сколько цветов/зон", self.colors)
        self.f_cells = field("Клеток по большей стороне", self.cells)
        for f in (self.f_detail, self.f_thick, self.f_levels, self.f_colors, self.f_cells):
            v.addWidget(f)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(page.refresh)
        for s in (self.detail, self.thick, self.levels, self.colors, self.cells):
            s.valueChanged.connect(lambda *_: self.timer.start(250))
        self.no_bg = toggle("Убрать фон (только главный объект)", False)
        self.with_photo = toggle("Добавить лист с исходным фото (референс)", False)
        self.blank_grid = toggle("Добавить пустую сетку для рисунка", True)
        self.light = toggle("Светлые линии (чтобы закрыть рисунком)", False)
        for c in (self.no_bg, self.with_photo, self.blank_grid, self.light):
            c.toggled.connect(lambda *_: (self.cache.clear(), page.refresh()))
            v.addWidget(c)
        self.paper = paper_combo("A4")
        self.paper.currentIndexChanged.connect(page.refresh)
        v.addWidget(field("Бумага", self.paper))
        v.addStretch(1)
        self.mode_changed(1)

    def mode_changed(self, i):
        self.f_detail.setVisible(i in (0, 1, 2))
        self.f_thick.setVisible(i in (1, 2))
        self.f_levels.setVisible(i == 3)
        self.f_colors.setVisible(i == 2)
        self.f_cells.setVisible(i == 4)
        self.blank_grid.setVisible(i == 4)
        self.light.setVisible(i in (1, 2))
        self.page.refresh()

    def open(self, path=None):
        ps = [path] if path else open_files(self, "Фото", IMG_FILTER)
        if not ps or not ps[0]:
            return
        try:
            im = load_pil(ps[0]).convert("RGB")
        except Exception:
            warn(self, "Не удалось открыть фото.")
            return
        im.thumbnail((2400, 2400), Image.LANCZOS)
        self.img, self.path = im, ps[0]
        self.cache.clear()
        self.name.setText(os.path.basename(ps[0]))
        self.page.refresh()

    def source(self):
        if "src" not in self.cache:
            im = self.img
            if self.no_bg.isChecked():
                QApplication.setOverrideCursor(Qt.WaitCursor)
                try:
                    im = T.on_background(T.remove_bg(im), (255, 255, 255))
                finally:
                    QApplication.restoreOverrideCursor()
            self.cache["src"] = im
        return self.cache["src"]

    def result(self):
        m = self.mode.index()
        key = (m, self.detail.value(), self.thick.value(), self.levels.value(), self.colors.value(),
               self.cells.value(), self.light.isChecked())
        if self.cache.get("key") != key:
            src = self.source()
            extra = None
            if m == 0:
                out = T.sketch(src, self.detail.value())
            elif m == 1:
                out = T.lines(src, self.detail.value(), self.thick.value())
            elif m == 2:
                out, extra = T.coloring(src, self.colors.value(), self.detail.value(), self.thick.value())
            elif m == 3:
                out = T.notan(src, self.levels.value())
            else:
                out, cols, rows = T.grid_overlay(src, self.cells.value())
                extra = (cols, rows)
            if m in (1, 2) and self.light.isChecked():
                out = out.point(lambda v: 255 if v > 128 else 175)
            self.cache.update(key=key, out=out, extra=extra)
        return self.cache["out"], self.cache["extra"]

    def build(self):
        if self.img is None:
            return 0, None, "A4", "Контур", ""
        out, extra = self.result()
        m = self.mode.index()
        paper = self.paper.currentData()
        sheets = [lambda dpi: fit_on_sheet(out, paper, dpi)]
        if m == 2 and extra is not None and self.with_photo.isChecked():
            sheets.append(lambda dpi: fit_on_sheet(extra, paper, dpi, caption="Цветовой образец"))
        if m == 4 and self.blank_grid.isChecked():
            cols, rows = extra
            src = self.source()

            def blank(dpi):
                land = src.width > src.height
                cv = Canvas(paper, dpi, land)
                mg = 10
                aw, ah = cv.W - 2 * mg, cv.H - 2 * mg
                k = min(aw / src.width, ah / src.height)
                w, h = src.width * k, src.height * k
                x0, y0 = mg + (aw - w) / 2, mg + (ah - h) / 2
                cv.pen("#e07070", 0.25)
                for i in range(cols + 1):
                    cv.line(x0 + i * w / cols, y0, x0 + i * w / cols, y0 + h)
                for j in range(rows + 1):
                    cv.line(x0, y0 + j * h / rows, x0 + w, y0 + j * h / rows)
                for i in range(cols):
                    for j in range(rows):
                        cv.text(x0 + i * w / cols + 0.8, y0 + j * h / rows + 0.5, 12, 4,
                                f"{LETTERS[j % len(LETTERS)]}{i + 1}", 6, False, "#e07070")
                return cv.done()
            sheets.append(blank)
        if m != 2 and self.with_photo.isChecked():
            sheets.append(lambda dpi: fit_on_sheet(self.source(), paper, dpi, caption="Референс"))
        return len(sheets), (lambda i, dpi: sheets[i](dpi)), paper, \
            f"{self.MODES[m]}: {os.path.basename(self.path)}", self.path


# =================================================================== практика
PRACTICE = [
    ("p1", "Перспектива: 1 точка схода"), ("p2", "Перспектива: 2 точки схода"),
    ("p3", "Перспектива: 3 точки схода"), ("figure", "Пропорции фигуры (8 голов)"),
    ("face", "Пропорции лица и головы"), ("ellipse", "Эллипсы и окружности"),
    ("hatch", "Штриховка и тональная растяжка"), ("values", "Тональная шкала (9 ступеней)"),
    ("thumbs", "Миниатюры композиции"), ("wheel", "Цветовой круг для заполнения"),
    ("boxes", "Кубы в перспективе — тренировка"), ("gesture", "Жестовые наброски: 30-сек. рамки"),
]


def practice_sheet(kind, paper, dpi, land, color, density, title):
    cv = Canvas(paper, dpi, land)
    W, H = cv.W, cv.H
    m = 10
    lc = light(color, 0.45)

    def head(s):
        cv.text(m, m - 3, W - 2 * m, 8, title or s, 12, True, color)
        return m + 7

    def rays(vx, vy, n, x0, y0, x1, y1):
        """Лучи из точки схода к краям прямоугольника."""
        cv.p.save()
        cv.p.setClipRect(QRectF(x0, y0, x1 - x0, y1 - y0))
        R = 3 * max(W, H)
        for k in range(n):
            a = 2 * math.pi * k / n
            cv.line(vx, vy, vx + R * math.cos(a), vy + R * math.sin(a))
        cv.p.restore()

    if kind in ("p1", "p2", "p3"):
        y = head({"p1": "Перспектива с 1 точкой схода", "p2": "Перспектива с 2 точками схода",
                  "p3": "Перспектива с 3 точками схода"}[kind])
        x0, y0, x1, y1 = m, y, W - m, H - m
        cv.pen("#bbb", 0.3)
        cv.rect(x0, y0, x1 - x0, y1 - y0)
        hy = y0 + (y1 - y0) * 0.45
        n = int(24 + density * 0.6)
        cv.pen(lc, 0.15)
        if kind == "p1":
            vps = [((x0 + x1) / 2, hy)]
        elif kind == "p2":
            vps = [(x0 + (x1 - x0) * 0.08, hy), (x1 - (x1 - x0) * 0.08, hy)]
        else:
            vps = [(x0 + (x1 - x0) * 0.08, hy * 0.7 + y0 * 0.3), (x1 - (x1 - x0) * 0.08, hy * 0.7 + y0 * 0.3),
                   ((x0 + x1) / 2, y1 - 6)]
        for vx, vy in vps:
            rays(vx, vy, n, x0, y0, x1, y1)
        if kind == "p1":
            # сетка пола
            cv.pen(light(color, 0.6), 0.15)
            for j in range(1, 12):
                yy = hy + (y1 - hy) * (j / 12) ** 1.7
                cv.line(x0, yy, x1, yy)
        cv.pen(color, 0.45)
        cv.line(x0, vps[0][1] if kind != "p3" else vps[0][1], x1, vps[0][1])
        for vx, vy in vps:
            cv.circle(vx, vy, 1.0, color)
        cv.text(x0 + 2, vps[0][1] - 5, 50, 4, "линия горизонта", 6.5, False, color)
        return cv.done()

    if kind == "figure":
        y = head("Пропорции фигуры: 8 голов (идеальный канон) и 7,5 (реалистичный)")
        top, bot = y + 6, H - m - 8
        unit = (bot - top) / 8
        marks = ["макушка", "подбородок", "соски / подмышки", "пупок, локти", "пах, запястья",
                 "середина бедра, кончики пальцев", "колени", "середина голени", "стопы"]
        cv.pen("#ccc", 0.2)
        for k in range(9):
            yy = top + k * unit
            cv.line(m + 30, yy, W - m, yy)
            cv.text(m, yy - 2, 30, 4, marks[k], 6, False, "#666", Qt.AlignRight | Qt.AlignTop)
            if k < 8:
                cv.text(m + 31, yy + unit / 2 - 2, 6, 4, str(k + 1), 7, True, color)
        cols = 4
        cw = (W - 2 * m - 38) / cols
        for c in range(cols):
            cx = m + 38 + cw * (c + 0.5)
            cv.pen(lc, 0.25)
            # голова
            cv.p.drawEllipse(QRectF(cx - unit * 0.36, top, unit * 0.72, unit))
            sh = unit * (1.0 if c % 2 == 0 else 0.85)        # плечи: муж/жен
            hip = unit * (0.75 if c % 2 == 0 else 0.9)
            cv.line(cx - sh, top + unit * 1.35, cx + sh, top + unit * 1.35)
            cv.line(cx - hip, top + unit * 4, cx + hip, top + unit * 4)
            cv.line(cx, top + unit, cx, top + unit * 4)
            for s in (-1, 1):
                cv.line(cx + s * sh, top + unit * 1.35, cx + s * sh * 1.05, top + unit * 4.6)
                cv.line(cx + s * hip * 0.55, top + unit * 4, cx + s * hip * 0.45, top + unit * 8)
            cv.text(cx - cw / 2, bot + 1.5, cw, 4, "мужская" if c % 2 == 0 else "женская", 6.5, False, "#999",
                    Qt.AlignCenter)
        return cv.done()

    if kind == "face":
        y = head("Пропорции головы: глаза — на середине, лицо делится на 3 равные части")
        cols, rows = (3, 2) if not land else (4, 2)
        cw, ch = (W - 2 * m) / cols, (H - y - m) / rows
        for i in range(cols * rows):
            c, r = i % cols, i // cols
            cx, cy = m + cw * (c + 0.5), y + ch * (r + 0.5)
            hh = min(ch * 0.8, cw * 1.05)
            hw = hh * 0.72
            top = cy - hh / 2
            cv.pen(lc, 0.3)
            cv.p.drawEllipse(QRectF(cx - hw / 2, top, hw, hh * 0.86))
            cv.p.drawEllipse(QRectF(cx - hw * 0.36, top + hh * 0.55, hw * 0.72, hh * 0.45))
            cv.pen(light(color, 0.6), 0.18, Qt.DashLine)
            cv.line(cx, top - 2, cx, top + hh + 2)
            for f, lbl in ((0.22, "линия волос"), (0.45, "брови"), (0.5, "глаза"), (0.72, "нос"), (0.82, "рот"),
                           (1.0, "подбородок")):
                yy = top + hh * f
                cv.line(cx - hw * 0.62, yy, cx + hw * 0.62, yy)
                if c == 0:
                    cv.text(cx - cw / 2 + 1, yy - 1.8, cw / 2 - hw * 0.62 - 2, 4, lbl, 5.5, False, "#999",
                            Qt.AlignRight)
            # глаза — пятая часть ширины
            for k in range(1, 5):
                cv.line(cx - hw / 2 + hw * k / 5, top + hh * 0.47, cx - hw / 2 + hw * k / 5, top + hh * 0.53)
        return cv.done()

    if kind == "ellipse":
        y = head("Эллипсы: впишите эллипс в каждый квадрат, затем без квадрата")
        n = 4 if density < 50 else 5
        cw = (W - 2 * m) / n
        rows = int((H - y - m) // cw)
        for r in range(rows):
            for c in range(n):
                x, yy = m + c * cw + 3, y + r * cw + 3
                s = cw - 6
                ratio = [1, 0.75, 0.5, 0.33, 0.2][(r + c) % 5]
                hgt = s * ratio
                oy = yy + (s - hgt) / 2
                cv.pen(lc, 0.25)
                if r % 2 == 0:
                    cv.rect(x, oy, s, hgt)
                    cv.pen(light(color, 0.65), 0.15, Qt.DashLine)
                    cv.line(x + s / 2, oy, x + s / 2, oy + hgt)
                    cv.line(x, oy + hgt / 2, x + s, oy + hgt / 2)
                else:
                    cv.pen(light(color, 0.65), 0.15, Qt.DashLine)
                    cv.line(x, oy + hgt / 2, x + s, oy + hgt / 2)
                    cv.line(x + s / 2, oy - 2, x + s / 2, oy + hgt + 2)
        return cv.done()

    if kind == "hatch":
        y = head("Штриховка: заполните каждую полосу от светлого к тёмному")
        names = ["Параллельная штриховка", "Перекрёстная", "Контурная (по форме)", "Точки (стиппль)",
                 "Растушёвка", "Каракули"]
        bh = (H - y - m) / len(names)
        for k, nm in enumerate(names):
            yy = y + k * bh
            cv.text(m, yy + 1, W - 2 * m, 4, nm, 7.5, True, "#555")
            n = 6
            cw = (W - 2 * m) / n
            for i in range(n):
                cv.pen(lc, 0.25)
                cv.rect(m + i * cw + 1, yy + 6, cw - 2, bh - 9, r=1)
        return cv.done()

    if kind == "values":
        y = head("Тональная шкала: от белого (1) до чёрного (9). Нижний ряд — образец")
        n = 9
        cw = (W - 2 * m) / n
        for i in range(n):
            cv.pen("#888", 0.3)
            cv.rect(m + i * cw, y + 4, cw, 30)
            cv.text(m + i * cw, y + 35, cw, 5, str(i + 1), 8, True, "#666", Qt.AlignCenter)
            v = int(255 * (1 - i / (n - 1)))
            cv.p.fillRect(QRectF(m + i * cw, y + 44, cw, 14), QColor(v, v, v))
        yy = y + 66
        cv.text(m, yy, W - 2 * m, 5, "Шары: нарисуйте свет, полутень, собственную и падающую тень, рефлекс", 8, True,
                "#555")
        yy += 7
        r = min((W - 2 * m) / 6, (H - yy - m) / 2.6)
        for k in range(3):
            cx = m + (W - 2 * m) * (k + 0.5) / 3
            cv.pen(lc, 0.3)
            cv.circle(cx, yy + r * 1.1, r)
            cv.pen(light(color, 0.7), 0.2, Qt.DashLine)
            cv.p.drawEllipse(QRectF(cx - r * 0.4, yy + r * 2.0, r * 2.2, r * 0.5))
        return cv.done()

    if kind == "thumbs":
        y = head("Миниатюры: 3–5 минут на вариант композиции")
        fmt = [(4, 3), (3, 4), (16, 9), (1, 1)]
        n_c = 3 if not land else 4
        cw = (W - 2 * m) / n_c
        yy = y + 2
        k = 0
        while True:
            a, b = fmt[k % len(fmt)]
            fw = cw - 6
            fh = fw * b / a
            if fh > cw * 1.3:
                fh = cw * 1.3
                fw = fh * a / b
            if yy + fh + 8 > H - m:
                break
            for c in range(n_c):
                x = m + c * cw + (cw - fw) / 2
                cv.pen("#888", 0.35)
                cv.rect(x, yy, fw, fh)
                cv.pen(light(color, 0.75), 0.12, Qt.DotLine)
                for t in (1 / 3, 2 / 3):
                    cv.line(x + fw * t, yy, x + fw * t, yy + fh)
                    cv.line(x, yy + fh * t, x + fw, yy + fh * t)
            cv.text(m, yy + fh + 0.5, 30, 4, f"{a}:{b}", 6, False, "#aaa")
            yy += fh + 7
            k += 1
        return cv.done()

    if kind == "wheel":
        y = head("Цветовой круг: смешайте краски и заполните сектора")
        names = ["жёлтый", "жёлто-оранж.", "оранжевый", "красно-оранж.", "красный", "красно-фиол.", "фиолетовый",
                 "сине-фиол.", "синий", "сине-зелёный", "зелёный", "жёлто-зелён."]
        cx, cy = W / 2, y + (H - y - m) * 0.42
        R = min(W - 2 * m, (H - y - m) * 0.75) / 2 - 8
        cv.pen("#777", 0.3)
        for k in range(12):
            a0 = -90 + k * 30 - 15
            for rr, r0 in ((R, R * 0.66), (R * 0.64, R * 0.36)):
                path_pts = []
                cv.p.drawPie(QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr), int(-a0 * 16), int(-30 * 16))
            a = math.radians(-90 + k * 30)
            cv.text(cx + (R + 6) * math.cos(a) - 12, cy + (R + 6) * math.sin(a) - 2, 24, 4, names[k], 6, False, "#555",
                    Qt.AlignCenter)
        cv.p.setBrush(QColor("white"))
        cv.circle(cx, cy, R * 0.34)
        cv.p.setBrush(Qt.NoBrush)
        cv.pen("#777", 0.3)
        cv.circle(cx, cy, R * 0.34)
        yy = cy + R + 14
        cv.text(m, yy, W - 2 * m, 5, "Ряды смешения: цвет → + белый / + серый / + чёрный", 8, True, "#555")
        n = 7
        cw = (W - 2 * m) / n
        for r in range(3):
            for i in range(n):
                cv.rect(m + i * cw + 1, yy + 6 + r * 11, cw - 2, 9, r=1)
        return cv.done()

    if kind == "boxes":
        y = head("Кубы в 2-точечной перспективе: дорисуйте коробки по лучам")
        x0, y0, x1, y1 = m, y, W - m, H - m
        hy = y0 + (y1 - y0) * 0.5
        vps = [(x0 - 40, hy), (x1 + 40, hy)]
        cv.pen(light(color, 0.75), 0.12)
        for vx, vy in vps:
            rays(vx, vy, 90, x0, y0, x1, y1)
        cv.pen(color, 0.4)
        cv.line(x0, hy, x1, hy)
        import random
        rnd = random.Random(7)
        cv.pen("#555", 0.35)
        for _ in range(10):
            x = rnd.uniform(x0 + 15, x1 - 15)
            yy = rnd.uniform(y0 + 10, y1 - 25)
            cv.line(x, yy, x, yy + rnd.uniform(10, 25))
        return cv.done()

    if kind == "gesture":
        y = head("Жестовые наброски: 30 секунд на позу, линия действия → масса → конечности")
        cols, rows = (4, 3) if not land else (5, 2)
        cw, ch = (W - 2 * m) / cols, (H - y - m) / rows
        for i in range(cols * rows):
            c, r = i % cols, i // cols
            cv.pen("#bbb", 0.3)
            cv.rect(m + c * cw + 1.5, y + r * ch + 1.5, cw - 3, ch - 3, r=1.5)
            cv.text(m + c * cw + 3, y + r * ch + 2.5, 15, 4, f"{i + 1}", 6.5, True, "#bbb")
        return cv.done()
    return cv.done()


class PracticeTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.addWidget(label("Тренировочные листы: линии печатаются светлыми, чтобы их можно было закрыть рисунком.",
                          "Muted", wrap=True))
        self.kind = combo(PRACTICE, "p2")
        v.addWidget(field("Лист", self.kind))
        self.title = QLineEdit()
        self.title.setPlaceholderText("Свой заголовок (необязательно)")
        v.addWidget(field("Заголовок", self.title))
        self.paper = paper_combo("A4")
        self.color = combo(ACCENTS, "#555555")
        v.addWidget(hbox(field("Бумага", self.paper), field("Цвет линий", self.color)))
        self.land = toggle("Альбомная ориентация", True)
        v.addWidget(self.land)
        self.density = slider(0, 100, 40)
        v.addWidget(field("Густота сетки", self.density))
        self.pages = spin(1, 1, 30, " листов")
        v.addWidget(field("Сколько листов", self.pages))
        self.kind.currentIndexChanged.connect(self.kind_changed)
        for w in (self.paper, self.color):
            w.currentIndexChanged.connect(page.refresh)
        self.title.textChanged.connect(page.refresh)
        self.land.toggled.connect(page.refresh)
        self.density.valueChanged.connect(page.refresh)
        self.pages.valueChanged.connect(page.refresh)
        v.addWidget(label("Совет: для перспективы и кубов берите альбомную ориентацию, для фигуры — книжную. "
                          "Плотная бумага 120–200 г/м² лучше держит карандаш и уголь.", "Hint", wrap=True))
        v.addStretch(1)

    def kind_changed(self, *a):
        self.land.blockSignals(True)
        self.land.setChecked(self.kind.currentData() in ("p1", "p2", "p3", "boxes", "gesture", "thumbs", "ellipse"))
        self.land.blockSignals(False)
        self.page.refresh()

    def build(self):
        k = self.kind.currentData()
        args = (k, self.paper.currentData(), self.land.isChecked(), self.color.currentData(), self.density.value(),
                self.title.text().strip())
        return self.pages.value(), (lambda i, dpi: practice_sheet(args[0], args[1], dpi, *args[2:])), \
            self.paper.currentData(), self.kind.currentText(), ""


# =================================================================== наклейки
STICKER_SHAPES = ["Круг", "Квадрат", "Скруглённый", "По контуру"]


class StickerTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.items = []          # {"path", "img" (PIL RGBA), "cut": PIL RGBA без фона или None}
        self.cache = {}
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.addWidget(label("Наклейки из картинок и рисунков: печать на самоклеящейся бумаге, вырезать по линии. "
                          "«По контуру» сама убирает фон и обводит фигуру белой каймой.", "Muted", wrap=True))
        add = button("Добавить картинки…", icon_name="open", primary=True)
        add.clicked.connect(lambda: self.add(open_files(self, "Картинки", IMG_FILTER)))
        dl = button("", icon_name="trash", tip="Убрать выбранную")
        dl.clicked.connect(self.remove)
        v.addWidget(hbox(add, None, dl))
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(64, 64))
        self.list.setFixedHeight(96)
        self.list.setFlow(QListWidget.LeftToRight)
        v.addWidget(self.list)
        self.shape = Seg(STICKER_SHAPES, 3)
        self.shape.changed.connect(lambda *_: page.refresh())
        v.addWidget(field("Форма", self.shape))
        self.size = spin(50, 15, 180, " мм")
        self.border = combo([(0, "без каймы"), (2, "2 мм"), (3, "3 мм"), (5, "5 мм")], 3)
        v.addWidget(hbox(field("Размер наклейки", self.size), field("Белая кайма", self.border)))
        self.caption = QLineEdit()
        self.caption.setPlaceholderText("Подпись под картинкой (необязательно)")
        v.addWidget(field("Подпись", self.caption))
        self.fill = toggle("Заполнить весь лист повторами", True)
        self.cutline = toggle("Линия реза", True)
        v.addWidget(self.fill)
        v.addWidget(self.cutline)
        for w in (self.size,):
            w.valueChanged.connect(lambda *_: page.refresh())
        self.border.currentIndexChanged.connect(lambda *_: page.refresh())
        self.caption.textChanged.connect(lambda *_: page.refresh())
        for c in (self.fill, self.cutline):
            c.toggled.connect(lambda *_: page.refresh())
        v.addWidget(label("Бумага: «самоклеящаяся для струйных принтеров», в драйвере — «Фотобумага матовая». "
                          "Дайте чернилам высохнуть 10 минут перед резкой.", "Hint", wrap=True))
        v.addStretch(1)

    def add(self, paths):
        for p in paths or []:
            try:
                im = load_pil(p).convert("RGBA")
                im.thumbnail((1600, 1600), Image.LANCZOS)
            except Exception:
                continue
            self.items.append({"path": p, "img": im, "cut": None})
            it = QListWidgetItem(thumb_icon(pil_q(im), 64), "")
            it.setToolTip(os.path.basename(p))
            self.list.addItem(it)
        self.page.refresh()

    def remove(self):
        r = self.list.currentRow()
        if r >= 0:
            self.list.takeItem(r)
            self.items.pop(r)
            self.page.refresh()

    def cutout(self, it):
        if it["cut"] is None:
            im = it["img"]
            has_alpha = im.getextrema()[3][0] < 250
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                cut = im if has_alpha else T.remove_bg(im.convert("RGB"))
                import numpy as _np
                cover = (_np.asarray(cut.split()[-1]) > 60).mean()
                if not has_alpha and not (0.03 < cover < 0.97):
                    cut = im.convert("RGBA")          # главный объект не найден — берём картинку целиком
                it["cut"] = cut
            finally:
                QApplication.restoreOverrideCursor()
            bb = it["cut"].split()[-1].point(lambda v: 255 if v > 40 else 0).getbbox()
            if bb:
                it["cut"] = it["cut"].crop(bb)
        return it["cut"]

    def sticker(self, it, px_per_mm):
        """RGBA картинка наклейки (с каймой) и маска линии реза."""
        shape = self.shape.index()
        S = self.size.value() * px_per_mm
        b = self.border.currentData() * px_per_mm
        cap = self.caption.text().strip()
        cap_h = S * 0.16 if cap else 0
        if shape == 3:
            src = self.cutout(it)
            k = (S - 2 * b) / max(src.size)
            art = src.resize((max(1, int(src.width * k)), max(1, int(src.height * k))), Image.LANCZOS)
            W, H = int(art.width + 2 * b) + 2, int(art.height + 2 * b + cap_h) + 2
            a = Image.new("L", (W, H), 0)
            a.paste(art.split()[-1].point(lambda v: 255 if v > 60 else 0), (int(b) + 1, int(b) + 1))
            if cap:
                d = ImageDraw.Draw(a)
                d.rounded_rectangle([b, H - cap_h - b, W - b, H - b], radius=cap_h / 2, fill=255)
            if b >= 1:
                rad = int(b)
                # расширение маски на ширину каймы
                big = a.filter(ImageFilter.GaussianBlur(rad * 0.9)).point(lambda v: 255 if v > 8 else 0)
                big = big.filter(ImageFilter.MaxFilter(3))
            else:
                big = a
            out = Image.new("RGBA", (W, H), (255, 255, 255, 0))
            white = Image.new("RGBA", (W, H), (255, 255, 255, 255))
            out.paste(white, (0, 0), big)
            out.alpha_composite(art, (int(b) + 1, int(b) + 1))
        else:
            W, H = int(S), int(S + cap_h)
            src = it["img"].convert("RGBA")
            inner = int(S - 2 * b)
            art = ImageOps.fit(src, (inner, inner), Image.LANCZOS)
            big = Image.new("L", (W, H), 0)
            d = ImageDraw.Draw(big)
            if shape == 0:
                d.ellipse([0, 0, W - 1, S - 1], fill=255)
                if cap:
                    d.rounded_rectangle([S * 0.1, S * 0.75, W - S * 0.1, H - 1], radius=cap_h / 2, fill=255)
            elif shape == 1:
                d.rectangle([0, 0, W - 1, H - 1], fill=255)
            else:
                d.rounded_rectangle([0, 0, W - 1, H - 1], radius=S * 0.14, fill=255)
            am = Image.new("L", (inner, inner), 0)
            ImageDraw.Draw(am).ellipse([0, 0, inner - 1, inner - 1], fill=255) if shape == 0 else \
                ImageDraw.Draw(am).rounded_rectangle([0, 0, inner - 1, inner - 1],
                                                     radius=inner * (0.12 if shape == 2 else 0), fill=255)
            out = Image.new("RGBA", (W, H), (255, 255, 255, 0))
            out.paste(Image.new("RGBA", (W, H), (255, 255, 255, 255)), (0, 0), big)
            art.putalpha(Image.fromarray(__import__("numpy").minimum(
                __import__("numpy").asarray(art.split()[-1]), __import__("numpy").asarray(am))))
            out.alpha_composite(art, (int(b), int(b)))
        if cap:
            d = ImageDraw.Draw(out)
            try:
                from PIL import ImageFont
                f = ImageFont.truetype(core.font_file("Arial", True), max(8, int(cap_h * 0.55)))
            except Exception:
                f = None
            d.text((W / 2, H - b - cap_h / 2 - 1), cap, fill=(30, 30, 30, 255), font=f, anchor="mm")
        return out, big

    def build(self):
        if not self.items:
            return 0, None, "A4", "Наклейки", ""
        m, gap = 8, 4
        Wp, Hp = core.paper_size_mm("A4")
        S = self.size.value()
        cap = 0.16 * S if self.caption.text().strip() else 0
        cell_w, cell_h = S + gap, S + cap + gap
        cols = max(1, int((Wp - 2 * m + gap) // cell_w))
        rows = max(1, int((Hp - 2 * m + gap) // cell_h))
        per = cols * rows
        seq = []
        if self.fill.isChecked():
            k = 0
            while len(seq) < per:
                seq.append(k % len(self.items))
                k += 1
        else:
            seq = list(range(len(self.items)))
        pages = max(1, -(-len(seq) // per))
        cache = {}

        def get(i, dpi):
            key = (i, dpi)
            if key not in cache:
                cache[key] = self.sticker(self.items[i], dpi / 25.4)
            return cache[key]

        def render(pi, dpi):
            cv = Canvas("A4", dpi, False)
            ox = (Wp - cols * cell_w + gap) / 2
            for n in range(per):
                idx = pi * per + n
                if idx >= len(seq):
                    break
                r, c = divmod(n, cols)
                im, mask = get(seq[idx], dpi)
                x = ox + c * cell_w + (S - im.width * 25.4 / dpi) / 2
                y = m + r * cell_h
                cv.p.drawImage(QRectF(x, y, im.width * 25.4 / dpi, im.height * 25.4 / dpi), core.pil_to_qimage(im))
                if self.cutline.isChecked():
                    e = mask.filter(ImageFilter.FIND_EDGES).point(lambda v: 255 if v > 60 else 0)
                    e = e.filter(ImageFilter.MaxFilter(3)) if dpi >= 200 else e
                    line = Image.new("RGBA", mask.size, (150, 150, 150, 0))
                    line.putalpha(e)
                    cv.p.drawImage(QRectF(x, y, mask.width * 25.4 / dpi, mask.height * 25.4 / dpi),
                                   core.pil_to_qimage(line))
            return cv.done()
        return pages, render, "A4", f"Наклейки ({len(self.items)})", ""


# =================================================================== фон и размер
class PhotoFixTab(QWidget):
    def __init__(self, page, send_to_photo):
        super().__init__()
        self.page = page
        self.send_to_photo = send_to_photo
        self.img = None
        self.out = None
        self.path = ""
        self.bg = None            # None — прозрачный
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        op = button("Открыть фото…", icon_name="open", primary=True)
        op.clicked.connect(self.open)
        self.name = label("", "Muted")
        v.addWidget(hbox(op, self.name, None))
        v.addWidget(label("Удалить фон", "H2"))
        self.hq = toggle("Высокая точность (волосы, мех)", False)
        self.hq_lbl = label("", "Hint", wrap=True)
        v.addWidget(self.hq)
        v.addWidget(self.hq_lbl)
        self.dl_b = button("Скачать модель высокой точности (170 МБ)")
        self.dl_b.clicked.connect(self.download)
        v.addWidget(self.dl_b)
        self.bg_seg = Seg(["Прозрачный", "Белый", "Свой цвет…"], 0)
        self.bg_seg.changed.connect(self.bg_changed)
        v.addWidget(field("Новый фон", self.bg_seg))
        rb = button("Удалить фон", primary=True, icon_name="star")
        rb.clicked.connect(self.remove_bg)
        undo = button("Вернуть исходное")
        undo.clicked.connect(self.reset)
        v.addWidget(hbox(rb, undo, None))
        self.busy = BusyBar()
        self.busy.hide()
        v.addWidget(self.busy)
        v.addWidget(label("Реставрация старого фото", "H2"))
        self.r_dust = slider(0, 100, 50)
        self.r_fade = slider(0, 100, 50)
        v.addWidget(hbox(field("Пыль и царапины", self.r_dust), field("Вернуть выцветшие цвета", self.r_fade)))
        self.r_cast = toggle("Убрать желтизну / оттенок", True)
        self.r_bw = toggle("Сделать чёрно-белым", False)
        v.addWidget(hbox(self.r_cast, self.r_bw, None))
        rs = button("Восстановить", primary=True)
        rs.clicked.connect(self.restore)
        v.addWidget(hbox(rs, label("Сравнить: кнопка «Вернуть исходное»", "Hint"), None))
        v.addWidget(label("Увеличить для печати", "H2"))
        self.target = spin(15, 3, 120, " см")
        self.target.valueChanged.connect(self.update_info)
        v.addWidget(field("Хочу напечатать шириной", self.target))
        self.up_lbl = label("", "Hint", wrap=True)
        v.addWidget(self.up_lbl)
        ub = button("Увеличить")
        ub.clicked.connect(self.upscale)
        v.addWidget(hbox(ub, None))
        v.addWidget(label("Готово", "H2"))
        sv = button("Сохранить PNG…", icon_name="save")
        sv.clicked.connect(self.save_png)
        tp = button("Печатать в «Фото»", icon_name="photo")
        tp.clicked.connect(self.to_photo)
        tst = button("В наклейки")
        tst.clicked.connect(self.to_stickers)
        v.addWidget(hbox(sv, tp))
        v.addWidget(hbox(tst, None))
        v.addStretch(1)
        self.update_hq()

    def restore(self):
        if self.out is None:
            return
        src = self.out.convert("RGB") if self.out.mode != "RGBA" else T.on_background(self.out)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.out = T.restore(src, self.r_dust.value(), self.r_cast.isChecked(), self.r_fade.value(),
                                 30, 40, self.r_bw.isChecked())
        finally:
            QApplication.restoreOverrideCursor()
        self.__dict__.pop("cut", None)
        self.page.refresh()

    def update_hq(self):
        ok = T.hq_installed()
        self.hq.setEnabled(ok)
        self.dl_b.setVisible(not ok)
        self.hq_lbl.setText("Модель высокой точности установлена." if ok else
                            "Сейчас работает быстрая модель (входит в программу). Для сложных краёв скачайте точную.")

    def download(self):
        self.busy.show()
        self.busy.start()
        self.dl_b.setEnabled(False)
        self.dl_b.setText("Скачиваю…")

        def done(_):
            self.busy.stop()
            self.busy.hide()
            self.update_hq()
            self.hq.setChecked(True)
            info(self, "Модель установлена.")

        def fail(e):
            self.busy.stop()
            self.busy.hide()
            self.dl_b.setEnabled(True)
            self.dl_b.setText("Скачать модель высокой точности (170 МБ)")
            warn(self, f"Не удалось скачать: {e}")
        run_async(T.download_hq, done, fail)

    def open(self, path=None):
        ps = [path] if path else open_files(self, "Фото", IMG_FILTER)
        if not ps or not ps[0]:
            return
        try:
            self.img = load_pil(ps[0])
        except Exception:
            warn(self, "Не удалось открыть фото.")
            return
        self.out = self.img
        self.path = ps[0]
        self.name.setText(f"{os.path.basename(ps[0])} · {self.img.width}×{self.img.height}")
        self.update_info()
        self.page.refresh()

    def bg_changed(self, i):
        if i == 2:
            c = QColorDialog.getColor(QColor(self.bg or (200, 220, 255)), self, "Цвет фона")
            self.bg = (c.red(), c.green(), c.blue()) if c.isValid() else (255, 255, 255)
        else:
            self.bg = None if i == 0 else (255, 255, 255)
        if self.out is not None and self.out.mode == "RGBA" and "cut" in self.__dict__:
            self.compose()

    def compose(self):
        self.out = self.cut if self.bg is None else T.on_background(self.cut, self.bg)
        self.page.refresh()

    def remove_bg(self):
        if self.img is None:
            return
        self.busy.show()
        self.busy.start()

        def done(r):
            self.busy.stop()
            self.busy.hide()
            self.cut = r
            self.compose()
        run_async(T.remove_bg, done, lambda e: (self.busy.hide(), warn(self, f"Ошибка: {e}")),
                  self.img.convert("RGB"), self.hq.isChecked())

    def reset(self):
        self.out = self.img
        self.__dict__.pop("cut", None)
        self.update_info()
        self.page.refresh()

    def update_info(self):
        if self.out is None:
            self.up_lbl.setText("")
            return
        mm = self.target.value() * 10
        dpi = self.out.width / (mm / 25.4)
        f = T.needed_factor(self.out.width, mm, 300)
        if f <= 1.05:
            self.up_lbl.setText(f"Сейчас {dpi:.0f} dpi — увеличивать не нужно.")
        else:
            self.up_lbl.setText(f"Сейчас {dpi:.0f} dpi (нужно ~300). Увеличу в {min(f, 4):.1f} раза"
                                + (" — сильнее не стоит, будет «мыльно»." if f > 4 else "."))

    def upscale(self):
        if self.out is None:
            return
        f = min(4.0, T.needed_factor(self.out.width, self.target.value() * 10, 300))
        if f <= 1.05:
            info(self, "Разрешения и так хватает.")
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.out = T.upscale(self.out, f)
            if "cut" in self.__dict__:
                self.cut = T.upscale(self.cut, f)
        finally:
            QApplication.restoreOverrideCursor()
        self.name.setText(f"{os.path.basename(self.path)} · {self.out.width}×{self.out.height}")
        self.update_info()
        self.page.refresh()

    def temp_png(self):
        d = os.path.join(tempfile.gettempdir(), "PrintStudio_art")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, os.path.splitext(os.path.basename(self.path))[0] + f"_{int(time.time()) % 100000}.png")
        self.out.save(p)
        return p

    def save_png(self):
        if self.out is None:
            return
        p = save_file(self, "Сохранить PNG", os.path.splitext(os.path.basename(self.path))[0] + "_ps.png",
                      "PNG (*.png)")
        if p:
            self.out.save(p)
            info(self, f"Сохранено:\n{p}")

    def to_photo(self):
        if self.out is not None:
            self.send_to_photo([self.temp_png()])

    def to_stickers(self):
        if self.out is None:
            return
        self.page.stickers.add([self.temp_png()])
        self.page.tab.set_index(3)
        self.page.switch(3)

    def build(self):
        if self.out is None:
            return 0, None, "A4", "Фото", ""
        im = self.out
        if im.mode == "RGBA":
            # шахматка для прозрачности в предпросмотре
            bg = Image.new("RGB", im.size, (255, 255, 255))
            sq = max(8, im.width // 40)
            d = ImageDraw.Draw(bg)
            for y in range(0, im.height, sq):
                for x in range(0, im.width, sq):
                    if (x // sq + y // sq) % 2:
                        d.rectangle([x, y, x + sq, y + sq], fill=(225, 225, 225))
            prev = bg.copy()
            prev.paste(im, mask=im.split()[-1])
            printable = T.on_background(im)
        else:
            prev = printable = im
        mm = self.target.value() * 10

        def render(i, dpi):
            if dpi <= 90:
                return fit_on_sheet(prev, "A4", dpi)
            land = printable.width > printable.height
            cv = Canvas("A4", dpi, land)
            w = min(mm, cv.W - 10)
            h = w * printable.height / printable.width
            if h > cv.H - 10:
                h = cv.H - 10
                w = h * printable.width / printable.height
            cv.p.setRenderHint(QPainter.SmoothPixmapTransform)
            cv.p.drawImage(QRectF((cv.W - w) / 2, (cv.H - h) / 2, w, h), pil_q(printable))
            return cv.done()
        return 1, render, "A4", os.path.basename(self.path), self.path


# =================================================================== ИИ-картинка
AI_STYLES = [
    ("", "Без стиля — как написано"),
    ("Фотореалистичный референс для художника: нейтральный студийный свет, чёткие формы, однотонный светлый фон, "
     "без текста.", "Референс для рисования (поза, натура)"),
    ("Чёрно-белая раскраска: только чистые чёрные контуры одинаковой толщины, без теней и заливки, белый фон, "
     "без текста.", "Раскраска (контуры)"),
    ("Бесшовный декоративный узор для печати на бумаге, плоские цвета, без текста.", "Узор / бумага для поделок"),
    ("Иллюстрация в стиле вырубной наклейки: яркие плоские цвета, толстая белая обводка, простой однотонный фон.",
     "Наклейка"),
    ("Акварельная иллюстрация на белой бумаге, мягкие переходы, видимая текстура бумаги.", "Акварель"),
    ("Анатомический учебный рисунок: подписи не нужны, светлый фон, классическая академическая манера.",
     "Анатомия (учебный рисунок)"),
]


class AITab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.images = []          # (PIL, prompt, path)
        self.ref = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.addWidget(label("Нейросеть нарисует картинку по описанию — референс, раскраску, узор, наклейку. "
                          "Нужен ключ Gemini (бесплатный) или OpenAI в Настройках.", "Muted", wrap=True))
        from PySide6.QtWidgets import QPlainTextEdit
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText("Например: «девушка сидит на стуле, вид в три четверти, руки на коленях» "
                                       "или «рыжий кот спит на подоконнике»")
        self.prompt.setMaximumHeight(110)
        v.addWidget(self.prompt)
        self.style = combo([(a, b) for a, b in AI_STYLES], AI_STYLES[1][0])
        v.addWidget(field("Стиль", self.style))
        self.aspect = Seg(["3:4", "1:1", "4:3", "2:3"], 0)
        v.addWidget(field("Формат", self.aspect))
        refb = button("Взять за основу фото…", tip="Нейросеть изменит ваше фото по описанию")
        refb.clicked.connect(self.pick_ref)
        self.ref_lbl = label("", "Hint")
        clr = button("Убрать")
        clr.clicked.connect(lambda: (setattr(self, "ref", None), self.ref_lbl.setText("")))
        v.addWidget(hbox(refb, self.ref_lbl, None, clr))
        self.go = button("Нарисовать", primary=True, icon_name="star")
        self.go.clicked.connect(self.generate)
        v.addWidget(hbox(self.go, None))
        self.busy = BusyBar()
        self.busy.hide()
        v.addWidget(self.busy)
        self.list = QListWidget()
        self.list.setViewMode(QListWidget.IconMode)
        self.list.setIconSize(QSize(80, 80))
        self.list.setFixedHeight(110)
        self.list.setFlow(QListWidget.LeftToRight)
        self.list.currentRowChanged.connect(lambda *_: page.refresh())
        v.addWidget(self.list)
        b1 = button("В «Фото»", icon_name="photo")
        b1.clicked.connect(lambda: self.send("photo"))
        b2 = button("В наклейки")
        b2.clicked.connect(lambda: self.send("stickers"))
        b3 = button("В контур")
        b3.clicked.connect(lambda: self.send("contour"))
        b4 = button("Сохранить…", icon_name="save")
        b4.clicked.connect(self.save)
        v.addWidget(hbox(b1, b2, b3, None, b4))
        v.addWidget(label("Картинки сохраняются в папку «ИИ-картинки» рядом с вашими сканами.", "Hint", wrap=True))
        v.addStretch(1)

    def pick_ref(self):
        ps = open_files(self, "Фото-основа", IMG_FILTER)
        if ps:
            im = load_pil(ps[0]).convert("RGB")
            im.thumbnail((1536, 1536))
            import io
            b = io.BytesIO()
            im.save(b, "JPEG", quality=90)
            self.ref = b.getvalue()
            self.ref_lbl.setText(os.path.basename(ps[0]))

    def generate(self):
        t = self.prompt.toPlainText().strip()
        if not t:
            warn(self, "Опишите, что нарисовать.")
            return
        full = t + ("\n\n" + self.style.currentData() if self.style.currentData() else "")
        from . import ai
        self.go.setEnabled(False)
        self.go.setText("Рисую… (10–40 сек)")
        self.busy.show()
        self.busy.start()

        def done(data):
            self.busy.stop()
            self.busy.hide()
            self.go.setEnabled(True)
            self.go.setText("Нарисовать")
            import io
            im = Image.open(io.BytesIO(data))
            im.load()
            d = os.path.join(core.settings()["save_dir"] or core.default_save_dir(), "ИИ-картинки")
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, time.strftime("%Y%m%d_%H%M%S") + ".png")
            im.save(path)
            self.images.append((im.convert("RGB"), t, path))
            it = QListWidgetItem(thumb_icon(pil_q(im.convert("RGB")), 80), "")
            it.setToolTip(t)
            self.list.addItem(it)
            self.list.setCurrentRow(self.list.count() - 1)

        def fail(e):
            self.busy.stop()
            self.busy.hide()
            self.go.setEnabled(True)
            self.go.setText("Нарисовать")
            warn(self, f"Не получилось: {e}")
        run_async(ai.generate_image, done, fail, full, self.aspect.text(), self.ref)

    def current(self):
        r = self.list.currentRow()
        return self.images[r] if 0 <= r < len(self.images) else None

    def send(self, where):
        c = self.current()
        if not c:
            return
        p = c[2]
        if where == "photo":
            self.page.fix.send_to_photo([p])
        elif where == "stickers":
            self.page.stickers.add([p])
            self.page.tab.set_index(3)
            self.page.switch(3)
        else:
            self.page.tab.set_index(1)
            self.page.switch(1)
            self.page.contour.open(p)

    def save(self):
        c = self.current()
        if c:
            p = save_file(self, "Сохранить картинку", os.path.basename(c[2]), "PNG (*.png)")
            if p:
                c[0].save(p)

    def build(self):
        c = self.current()
        if not c:
            return 0, None, "A4", "ИИ-картинка", ""
        return 1, (lambda i, dpi: fit_on_sheet(c[0], "A4", dpi)), "A4", c[1][:60], c[2]


# =================================================================== страница
class ArtPage(Page):
    title = "Творчество"

    def __init__(self, send_to_photo=None):
        super().__init__()
        self.count, self.renderer, self.sheet = 0, None, 0
        self.paper, self.job_title, self.source = "A4", "", ""
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        left.setContentsMargins(16, 14, 8, 10)
        self.tab = Seg(["Постер", "Контур", "Практика", "Наклейки", "Фото", "ИИ"], 0)
        self.tab.changed.connect(self.switch)
        left.addWidget(self.tab)
        self.stack = QStackedWidget()
        self.poster = PosterTab(self)
        self.contour = ContourTab(self)
        self.practice = PracticeTab(self)
        self.stickers = StickerTab(self)
        self.fix = PhotoFixTab(self, send_to_photo or (lambda p: None))
        self.aitab = AITab(self)
        self.tabs = [self.poster, self.contour, self.practice, self.stickers, self.fix, self.aitab]
        for t in self.tabs:
            self.stack.addWidget(scroll(t))
        left.addWidget(self.stack, 1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMinimumWidth(400)
        root.addWidget(lw, 5)
        mid = QVBoxLayout()
        mid.setContentsMargins(8, 14, 16, 10)
        self.preview = SheetPreview()
        mid.addWidget(self.preview, 1)
        self.prev_b = button("", icon_name="left")
        self.next_b = button("", icon_name="right")
        self.prev_b.clicked.connect(lambda: self.goto(self.sheet - 1))
        self.next_b.clicked.connect(lambda: self.goto(self.sheet + 1))
        self.sheet_lbl = label("", "Muted")
        mid.addWidget(hbox(None, self.prev_b, self.sheet_lbl, self.next_b, None))
        self.media = combo(core.MEDIA, "Обычная бумага")
        self.media.setMinimumWidth(210)
        pr = button("Печать", primary=True, icon_name="print")
        pr.clicked.connect(self.do_print)
        sv = button("Сохранить PDF", icon_name="save")
        sv.clicked.connect(self.save_pdf)
        mid.addWidget(hbox(label("Бумага:", "Muted"), self.media, None, sv, pr))
        mw = QWidget()
        mw.setLayout(mid)
        root.addWidget(mw, 6)
        self.ready = True
        self.refresh()

    def switch(self, i):
        self.stack.setCurrentIndex(i)
        self.sheet = 0
        self.media.setCurrentText("Фотобумага матовая" if i in (3,) else
                                  ("Фотобумага глянцевая" if i in (4, 5) else "Обычная бумага"))
        self.refresh()

    def accept_files(self, paths):
        imgs = [p for p in paths if p.lower().endswith(core.IMAGE_EXT)]
        if not imgs:
            return False
        t = self.tab.index()
        if t == 0:
            self.poster.open(imgs[0])
        elif t == 1:
            self.contour.open(imgs[0])
        elif t == 3:
            self.stickers.add(imgs)
        elif t == 4:
            self.fix.open(imgs[0])
        else:
            return False
        return True

    def refresh(self, *a):
        if not getattr(self, "ready", False):
            return
        try:
            self.count, self.renderer, self.paper, self.job_title, self.source = self.tabs[self.tab.index()].build()
        except Exception:
            core.log_error("art build")
            self.count, self.renderer = 0, None
        self.goto(min(self.sheet, max(0, self.count - 1)))

    def goto(self, i):
        if not self.renderer or self.count <= 0:
            self.preview.set_image(None)
            self.sheet_lbl.setText("")
            self.prev_b.setEnabled(False)
            self.next_b.setEnabled(False)
            return
        self.sheet = max(0, min(self.count - 1, i))
        try:
            img = self.renderer(self.sheet, 60)
        except Exception:
            core.log_error("art render")
            return
        self.preview.set_image(img)
        self.sheet_lbl.setText(f"{self.sheet + 1} / {self.count}")
        self.prev_b.setEnabled(self.sheet > 0)
        self.next_b.setEnabled(self.sheet < self.count - 1)

    def opts(self):
        im = self.renderer(0, 10)
        t = self.tab.index()
        photo = t in (0, 3, 4, 5) or (t == 1 and self.contour.mode.index() == 4)
        return core.PrintOptions(paper=self.paper, landscape=im.width() > im.height(), title=self.job_title[:80],
                                 kind="photo" if photo else "doc", media=self.media.currentText(),
                                 source=self.source or None, text=self.job_title,
                                 dpi=300, eco=False)   # светлые линии листов экономия стёрла бы

    def do_print(self):
        if not self.renderer or self.count <= 0:
            warn(self, "Нечего печатать — сначала откройте картинку или выберите лист.")
            return
        core.print_pages(self.count, self.renderer, self.opts(), self)

    def save_pdf(self):
        if not self.renderer or self.count <= 0:
            return
        p = save_file(self, "Сохранить PDF", f"{self.job_title}.pdf", PDF_FILTER)
        if p:
            im = self.renderer(0, 10)
            jobs.sheets_to_pdf(p, self.count, self.renderer, 250, self.paper)
            info(self, f"Сохранено:\n{p}")
