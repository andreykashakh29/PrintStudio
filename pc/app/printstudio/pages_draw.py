"""Раздел «Рисование»: листы по анатомии и план занятий от ИИ."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QStackedWidget, QLineEdit, QGridLayout,
                               QListWidget, QListWidgetItem, QComboBox)

import os
from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QDoubleSpinBox
from . import core, jobs, anatomy, drawplan, booklet, prints
from .pages_photo import Page
from .pages_study import ACCENTS
from .widgets import (label, hbox, button, Seg, field, toggle, spin, combo, paper_combo, SheetPreview, scroll,
                      info, warn, ask, save_file, open_files, run_async, BusyBar, PDF_FILTER, paper_chips,
                      paper_chip_media)

IMG_FILTER = "Картинки и PDF (*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff *.heic *.pdf)"


class FileList(QWidget):
    """Список картинок/страниц PDF с кнопками."""

    def __init__(self, on_change, pdf=True):
        super().__init__()
        self.items = []           # (QImage-функция, имя)
        self.on_change = on_change
        self.pdf = pdf
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setMinimumHeight(120)
        self.list.setMaximumHeight(170)
        v.addWidget(self.list)
        add = button("+ Добавить")
        add.clicked.connect(self.pick)
        up = button("", icon_name="up", tip="Выше")
        up.clicked.connect(lambda: self.move(-1))
        dn = button("", icon_name="down", tip="Ниже")
        dn.clicked.connect(lambda: self.move(1))
        rm = button("", icon_name="trash", tip="Убрать")
        rm.clicked.connect(self.remove)
        v.addWidget(hbox(add, up, dn, rm, None))

    def pick(self):
        f = open_files(self, "Добавить", IMG_FILTER)
        if f:
            self.add(f)

    def add(self, paths):
        import fitz
        for path in paths:
            low = path.lower()
            try:
                if low.endswith(".pdf"):
                    if not self.pdf:
                        continue
                    doc = fitz.open(path)
                    for i in range(min(doc.page_count, 200)):
                        self.items.append(((lambda dpi, d=doc, i=i: core.render_pdf_page(d, i, min(dpi, 220))),
                                           f"{os.path.basename(path)} · стр. {i + 1}"))
                elif low.endswith(core.IMAGE_EXT) or low.endswith((".heic", ".heif")):
                    img = core.load_image(path)
                    if img is not None and not img.isNull():
                        self.items.append(((lambda dpi, im=img: im), os.path.basename(path)))
            except Exception:
                core.log_error("filelist add")
        self.refresh()

    def refresh(self):
        self.list.clear()
        for n, (_, name) in enumerate(self.items):
            self.list.addItem(f"{n + 1}. {name}")
        self.on_change()

    def move(self, d):
        r = self.list.currentRow()
        j = r + d
        if 0 <= r < len(self.items) and 0 <= j < len(self.items):
            self.items[r], self.items[j] = self.items[j], self.items[r]
            self.refresh()
            self.list.setCurrentRow(j)

    def remove(self):
        r = self.list.currentRow()
        if 0 <= r < len(self.items):
            del self.items[r]
            self.refresh()


class SketchTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.duplex = True
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.setSpacing(9)
        self.mode = Seg(["Скетчбук", "Зин из картинок", "Мини-зин"], 0)
        v.addWidget(self.mode)
        self.how = label("", "Muted", wrap=True)
        v.addWidget(self.how)
        # скетчбук
        self.sk = QWidget()
        sl = QVBoxLayout(self.sk)
        sl.setContentsMargins(0, 0, 0, 0)
        self.kind = combo(booklet.PAGE_KINDS, "blank")
        sl.addWidget(field("Страницы", self.kind))
        self.sheets = spin(6, 1, 40, " л. A4")
        self.per_sig = spin(4, 1, 10, " л.")
        self.per_sig.setToolTip("Сколько листов A4 вкладывается друг в друга и сшивается в одну тетрадку")
        sl.addWidget(hbox(field("Сколько листов", self.sheets), field("В тетрадке", self.per_sig)))
        self.pages_lbl = label("", "Hint")
        sl.addWidget(self.pages_lbl)
        v.addWidget(self.sk)
        # зин
        self.zn = QWidget()
        zl = QVBoxLayout(self.zn)
        zl.setContentsMargins(0, 0, 0, 0)
        self.files = FileList(self.page_refresh)
        zl.addWidget(field("Картинки и страницы PDF по порядку (первая — обложка)", self.files))
        self.fill = toggle("Картинки на всю страницу (без полей)", False)
        zl.addWidget(self.fill)
        v.addWidget(self.zn)
        # общее
        self.cover = toggle("Обложка с названием", True)
        self.title = QLineEdit()
        self.title.setPlaceholderText("Название: «Скетчбук. Анатомия», «Зин №1»…")
        self.author = QLineEdit(core.settings().get("artist_name", ""))
        self.author.setPlaceholderText("Автор")
        self.author.textChanged.connect(lambda t: core.settings().__setitem__("artist_name", t))
        v.addWidget(self.cover)
        v.addWidget(hbox(self.title, self.author))
        self.numbers = toggle("Номера страниц", True)
        self.holes = toggle("Отметки для прокола (сшивка)", True)
        v.addWidget(hbox(self.numbers, self.holes, None))
        self.color = combo(ACCENTS, ACCENTS[0][0])
        v.addWidget(field("Цвет обложки и линий", self.color))
        v.addWidget(label("Печать двусторонняя: сначала лицевые стороны, потом программа подскажет, как перевернуть "
                          "стопку. Сложите листы пополам, вложите друг в друга и прошейте по меткам.", "Hint", wrap=True))
        v.addStretch(1)
        self.mode.changed.connect(self.mode_changed)
        for w in (self.kind, self.color):
            w.currentIndexChanged.connect(page.refresh)
        for w in (self.sheets, self.per_sig):
            w.valueChanged.connect(page.refresh)
        for w in (self.fill, self.cover, self.numbers, self.holes):
            w.toggled.connect(page.refresh)
        self.title.textChanged.connect(page.refresh)
        self.author.textChanged.connect(page.refresh)
        self.mode_changed()

    def page_refresh(self):
        self.page.refresh()

    def mode_changed(self, *a):
        m = self.mode.index()
        self.sk.setVisible(m != 1)
        self.zn.setVisible(m != 0)
        self.duplex = m != 2
        self.how.setText(["Тетрадь A5 из листов A4: чистые, в точку, в клетку или раскадровка.",
                          "Ваши рисунки или PDF собираются в брошюру A5 — для печати с двух сторон и сгиба.",
                          "8 маленьких страниц на одном листе: сложить, сделать один разрез по красной линии, "
                          "сложить книжечкой. Если картинок нет — страницы по выбранному виду."][m])
        self.page.refresh()

    def _pages(self):
        """Список функций страниц A5 (dpi) -> QImage | None."""
        m = self.mode.index()
        color = self.color.currentData()
        kind = self.kind.currentData()
        title, author = self.title.text().strip(), self.author.text().strip()
        cover = self.cover.isChecked()
        nums = self.numbers.isChecked()
        pages = []
        if m == 0:
            n = self.sheets.value() * 4
            for i in range(n):
                if cover and i == 0:
                    pages.append(lambda dpi: booklet.cover_page(dpi, title or "Скетчбук", author, color))
                elif cover and i == n - 1:
                    pages.append(lambda dpi: booklet.cover_page(dpi, "", "", color, back=True))
                else:
                    k = kind
                    if kind == "mixed":
                        k = "blank" if i % 2 else "dots"
                    num = (i + (0 if cover else 1)) if nums else None
                    pages.append(lambda dpi, k=k, num=num, i=i: booklet.content_page(k, dpi, num, color, i % 2 == 0))
            return pages
        items = self.files.items
        fill = self.fill.isChecked()
        for j, (getimg, name) in enumerate(items):
            if j == 0 and cover and title:
                def cov(dpi, g=getimg):
                    img = booklet.image_page(g(dpi), dpi, True)
                    cv_t = title
                    p = QPainter(img)
                    from PySide6.QtGui import QColor, QFont
                    W, H = img.width(), img.height()
                    p.fillRect(QRectF(0, H * 0.78, W, H * 0.22), QColor(0, 0, 0, 120))
                    f = QFont("Segoe UI")
                    f.setBold(True)
                    f.setPixelSize(int(H * 0.055))
                    p.setFont(f)
                    p.setPen(QColor("#fff"))
                    p.drawText(QRectF(W * 0.06, H * 0.79, W * 0.88, H * 0.12), Qt.AlignCenter | Qt.TextWordWrap, cv_t)
                    if author:
                        f.setBold(False)
                        f.setPixelSize(int(H * 0.028))
                        p.setFont(f)
                        p.drawText(QRectF(W * 0.06, H * 0.9, W * 0.88, H * 0.07), Qt.AlignCenter, author)
                    p.end()
                    return img
                pages.append(cov)
            else:
                pages.append(lambda dpi, g=getimg, j=j: booklet.image_page(g(dpi), dpi, fill or j == 0))
        return pages

    def build(self):
        m = self.mode.index()
        color = self.color.currentData()
        pages = self._pages()
        if m == 2:
            if not pages:
                kind = self.kind.currentData()
                pages = [(lambda dpi, i=i: booklet.content_page("blank" if kind == "mixed" and i % 2 else
                                                                ("dots" if kind == "mixed" else kind), dpi, None, color))
                         for i in range(8)]
                if self.cover.isChecked():
                    t, a = self.title.text().strip() or "Мини-зин", self.author.text().strip()
                    pages[0] = lambda dpi: booklet.cover_page(dpi, t, a, color)
            pages = (pages + [None] * 8)[:8]

            def pf(i, dpi):
                f = pages[i]
                return f(dpi) if f else None
            return 1, (lambda i, dpi: booklet.mini_zine(pf, dpi)), "A4", self.title.text().strip() or "Мини-зин"
        if not pages:
            return 0, None, "A4", "Зин"
        while len(pages) % 4:
            pages.insert(len(pages) - 1 if m == 1 and len(pages) > 1 else len(pages), None)
        n = len(pages)
        if m == 1 and n > 40:
            per_sig = 10
        else:
            per_sig = self.per_sig.value() if m == 0 else max(1, n // 4)
        sides = booklet.impose(n, per_sig)
        if m == 0:
            sigs = -(-self.sheets.value() // per_sig)
            self.pages_lbl.setText(f"{n} страниц A5 · тетрадок: {sigs} · бумаги: {self.sheets.value()} л.")

        def pf(i, dpi):
            f = pages[i] if 0 <= i < len(pages) else None
            return f(dpi) if f else None
        holes = 3 if self.holes.isChecked() else 0

        def render(i, dpi):
            l, r, _, front, _, inner = sides[i]
            return booklet.side_sheet(l, r, pf, dpi, inner, front, holes)
        t = self.title.text().strip() or ("Скетчбук" if m == 0 else "Зин")
        return len(sides), render, "A4", t

    def side_caption(self, i):
        m = self.mode.index()
        if m == 2:
            return "Сложите вдоль, разрежьте по красной линии, сложите книжечкой"
        return ("лицевая" if i % 2 == 0 else "оборот") + f" листа {i // 2 + 1}"


class PrintsTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.duplex = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.setSpacing(9)
        self.view = Seg(["Лист для печати", "В раме на стене"], 0)
        v.addWidget(self.view)
        self.files = FileList(page.refresh, pdf=False)
        v.addWidget(field("Работы (сканы или фото рисунков)", self.files))
        self.fmt = combo([(k, t) for k, t, _, _ in prints.FORMATS], "10x15")
        self.orient = Seg(["Авто", "Книжная", "Альбомная"], 0)
        v.addWidget(hbox(field("Формат", self.fmt), field("Ориентация", self.orient)))
        self.cw = QDoubleSpinBox()
        self.cw.setRange(30, 290)
        self.cw.setValue(120)
        self.cw.setSuffix(" мм")
        self.ch = QDoubleSpinBox()
        self.ch.setRange(30, 290)
        self.ch.setValue(170)
        self.ch.setSuffix(" мм")
        self.custom = hbox(field("Ширина", self.cw), field("Высота", self.ch))
        v.addWidget(self.custom)
        self.mat = spin(8, 0, 60, " мм")
        self.mat.setToolTip("Белые поля вокруг рисунка, как паспарту")
        self.wide_bottom = toggle("Снизу шире — под подпись", True)
        v.addWidget(hbox(field("Паспарту (поля)", self.mat), self.wide_bottom))
        self.line = toggle("Тонкая линия вокруг рисунка", False)
        self.fill = toggle("Рисунок заполняет окно (обрезать края)", False)
        v.addWidget(self.line)
        v.addWidget(self.fill)
        self.cap = toggle("Подпись под работой", True)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Название, техника — «Утро. Акварель»")
        self.sign = QLineEdit(core.settings().get("artist_name", ""))
        self.sign.setPlaceholderText("Подпись (имя)")
        self.sign.textChanged.connect(lambda t: core.settings().__setitem__("artist_name", t))
        self.year = spin(core_year(), 1950, 2100)
        self.year.setMinimumWidth(84)
        v.addWidget(self.cap)
        v.addWidget(hbox(self.name, self.sign, self.year))
        self.sheet = combo([("A4", "Лист A4 с метками реза"), ("fmt", "Бумага по размеру формата")], "A4")
        v.addWidget(field("Бумага", self.sheet))
        self.fill_sheet = toggle("Заполнить лист копиями", True)
        self.marks = toggle("Метки реза", True)
        self.back = toggle("Оборот открытки (адрес и марка)", False)
        self.back.setToolTip("Печать с двух сторон: лицо — рисунок, оборот — линии для адреса")
        v.addWidget(hbox(self.fill_sheet, self.marks, None))
        v.addWidget(self.back)
        self.media = paper_chips("Фотобумага матовая")
        v.addWidget(field("Тип бумаги", self.media))
        # рама
        self.fr = QWidget()
        fl = QVBoxLayout(self.fr)
        fl.setContentsMargins(0, 6, 0, 0)
        fl.addWidget(label("Примерка в раме", "H2"))
        self.frame = combo([(k, t) for k, t, _ in prints.FRAMES], "black")
        self.matc = combo([(k, t) for k, t, _ in prints.MATS], "white")
        fl.addWidget(hbox(field("Рама", self.frame), field("Паспарту", self.matc)))
        self.wall = combo([(k, t) for k, t, _ in prints.WALLS], "white")
        self.frame_w = spin(25, 5, 80, " мм")
        self.mat_w = spin(50, 0, 150, " мм")
        fl.addWidget(hbox(field("Стена", self.wall), field("Ширина рамы", self.frame_w), field("Паспарту", self.mat_w)))
        self.sofa = toggle("Показать в комнате (с диваном)", False)
        save_b = button("Сохранить картинку…", icon_name="save")
        save_b.clicked.connect(self.save_scene)
        fl.addWidget(hbox(self.sofa, None, save_b))
        v.insertWidget(2, self.fr)          # примерка — сразу под списком работ
        v.addStretch(1)
        for w in (self.fmt, self.sheet, self.frame, self.matc, self.wall):
            w.currentIndexChanged.connect(self.changed)
        for w in (self.cw, self.ch, self.mat, self.year, self.frame_w, self.mat_w):
            w.valueChanged.connect(self.changed)
        for w in (self.wide_bottom, self.line, self.fill, self.cap, self.fill_sheet, self.marks, self.back, self.sofa):
            w.toggled.connect(self.changed)
        self.orient.changed.connect(self.changed)
        self.view.changed.connect(self.changed)
        self.name.textChanged.connect(self.changed)
        self.sign.textChanged.connect(self.changed)
        self.changed()

    def changed(self, *a):
        self.custom.setVisible(self.fmt.currentData() == "custom")
        self.fr.setVisible(self.view.index() == 1)
        self.duplex = self.back.isChecked() and self.view.index() == 0
        self.page.refresh()

    def caption(self):
        if not self.cap.isChecked():
            return ("", "")
        right = " · ".join(x for x in (self.sign.text().strip(), str(self.year.value())) if x)
        return (self.name.text().strip(), right)

    def size_for(self, img):
        o = self.orient.index()
        land = (img.width() > img.height()) if (o == 0 and img is not None) else o == 2
        return prints.item_size(self.fmt.currentData(), self.cw.value(), self.ch.value(), land)

    def media_name(self):
        return paper_chip_media(self.media)

    # ---- предпросмотр в раме
    def preview_count(self):
        return len(self.files.items) if self.view.index() == 1 else None

    def preview(self, i, dpi):
        if self.view.index() != 1 or not self.files.items:
            return None
        img = self.files.items[i][0](150)
        w, h = self.size_for(img)
        return prints.frame_scene(img, w, h, self.mat_w.value(), self.frame_w.value(), self.frame.currentData(),
                                  self.matc.currentData(), self.wall.currentData(), 1400, self.sofa.isChecked())

    def save_scene(self):
        if not self.files.items:
            warn(self, "Сначала добавьте работу.")
            return
        p = save_file(self, "Сохранить картинку", "В раме.png", "PNG (*.png)")
        if p:
            img = self.files.items[max(0, self.page.sheet)][0](200)
            w, h = self.size_for(img)
            prints.frame_scene(img, w, h, self.mat_w.value(), self.frame_w.value(), self.frame.currentData(),
                               self.matc.currentData(), self.wall.currentData(), 2400, self.sofa.isChecked()).save(p)
            info(self, f"Сохранено:\n{p}")

    # ---- листы
    def build(self):
        items = self.files.items
        if not items:
            return 0, None, "A4", "Принты"
        imgs = [g for g, _ in items]
        mat = float(self.mat.value())
        bottom = mat * 0.6 if self.wide_bottom.isChecked() and mat > 0 else 0
        cap = self.caption()
        fill, line = self.fill.isChecked(), self.line.isChecked()
        fmt = self.fmt.currentData()
        sheet_key = self.sheet.currentData()
        sizes = []
        for g in imgs:
            im = g(40)
            sizes.append(self.size_for(im))
        pages = []                        # [(paper, landscape, [(img_index, x, y, w, h, rot)])]
        if sheet_key == "fmt" and fmt in ("10x15", "A6", "13x18", "A5", "A4"):
            for n, (w, h) in enumerate(sizes):
                pages.append((fmt, w > h, [(n, 0, 0, w, h, False)], False))
        else:
            for n, (w, h) in enumerate(sizes):
                pos, rot = prints.layout(210, 297, w, h, 8 if self.marks.isChecked() else 4)
                if not pos:
                    pos, rot = [((210 - min(w, 200)) / 2, (297 - min(h, 287)) / 2)], False
                    w, h = min(w, 200), min(h, 287)
                if not self.fill_sheet.isChecked():
                    pos = pos[:1]
                pages.append(("A4", False, [(n, x, y, w, h, rot) for x, y in pos], True))
        back = self.back.isChecked()

        def render_front(pi, dpi):
            paper, land, cells, marks = pages[pi]
            sheet = core.new_sheet(paper, land, dpi)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            k = dpi / 25.4
            img = None
            for (n, x, y, w, h, rot) in cells:
                if img is None:
                    img = imgs[n](dpi)
                if rot:
                    r = QRectF(x * k, y * k, h * k, w * k)
                    p.save()
                    p.translate(r.center())
                    p.rotate(90)
                    rr = QRectF(-w * k / 2, -h * k / 2, w * k, h * k)
                    prints.draw_item(p, rr, img, k, mat, bottom, cap, fill, line)
                    p.restore()
                else:
                    r = QRectF(x * k, y * k, w * k, h * k)
                    prints.draw_item(p, r, img, k, mat, bottom, cap, fill, line)
                if marks and self.marks.isChecked():
                    prints.crop_marks(p, r, k)
            p.end()
            return sheet

        def render_back(pi, dpi):
            paper, land, cells, marks = pages[pi]
            sheet = core.new_sheet(paper, land, dpi)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.Antialiasing)
            k = dpi / 25.4
            Wmm = core.paper_size_mm(paper)[1 if land else 0]
            for (n, x, y, w, h, rot) in cells:
                ww, hh = (h, w) if rot else (w, h)
                mx = Wmm - x - ww                       # зеркально по длинной стороне
                r = QRectF(mx * k, y * k, ww * k, hh * k)
                prints.postcard_back(p, r, k, " · ".join(x2 for x2 in cap if x2))
                if marks and self.marks.isChecked():
                    prints.crop_marks(p, r, k)
            p.end()
            return sheet

        if back:
            def render(i, dpi):
                return render_front(i // 2, dpi) if i % 2 == 0 else render_back(i // 2, dpi)
            return len(pages) * 2, render, pages[0][0], "Открытки"
        title = cap[0] or ("Открытки" if fmt in ("10x15", "A6") else "Принты")
        return len(pages), render_front, pages[0][0], title


def core_year():
    import datetime
    return datetime.date.today().year


class AnatomyTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.seed = 0
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.addWidget(label("Схемы для изучения и тренировки. Распечатайте эталон, обводите светлые линии "
                          "или срисовывайте в пустую рамку рядом.", "Muted", wrap=True))
        self.kind = combo(anatomy.KINDS, "mannequin")
        v.addWidget(field("Лист", self.kind))
        self.mode = Seg([t for _, t in anatomy.MODES], 0)
        v.addWidget(field("Вариант", self.mode))
        self.body = Seg(["Мужская фигура", "Женская фигура"], 0)
        self.body_f = field("Манекен", self.body)
        v.addWidget(self.body_f)
        self.pages = spin(1, 1, 6, " листов")
        self.shuffle = button("Другие позы", icon_name="rotate", tip="Перемешать позы на листах")
        self.shuffle.clicked.connect(self.reshuffle)
        self.pages_row = hbox(field("Сколько листов", self.pages), self.shuffle)
        v.addWidget(self.pages_row)
        self.paper = paper_combo("A4")
        self.color = combo(ACCENTS + [("#222222", "Чёрный")], "#222222")
        v.addWidget(hbox(field("Бумага", self.paper), field("Цвет линий", self.color)))
        self.tip = label("", "Hint", wrap=True)
        v.addWidget(self.tip)
        v.addStretch(1)
        self.kind.currentIndexChanged.connect(self.changed)
        self.mode.changed.connect(self.changed)
        self.body.changed.connect(page.refresh)
        self.pages.valueChanged.connect(page.refresh)
        self.paper.currentIndexChanged.connect(page.refresh)
        self.color.currentIndexChanged.connect(page.refresh)
        self.changed()

    TIPS = {
        "mannequin": "16 поз. Начинайте с линии действия, потом объёмы. «Каркас позы» — только палочки и суставы: "
                     "постройте объёмы сами.",
        "proportions": "Измеряйте натуру карандашом на вытянутой руке: сколько голов укладывается в рост.",
        "head": "Нарисуйте 20 шаров со срезом в разных поворотах — это основа любого ракурса головы.",
        "skull": "Знание черепа помогает в портрете: скулы, глазницы и челюсть видны под кожей.",
        "hands": "Сначала блок ладони, потом пальцы цилиндрами. Тренируйтесь на своей левой руке.",
        "feet": "Стопа — клин. Внутренняя лодыжка всегда выше наружной.",
    }

    def changed(self, *a):
        k = self.kind.currentData()
        man = k == "mannequin"
        self.body_f.setVisible(man)
        self.pages_row.setVisible(man)
        if not man and self.mode.index() == 3:
            self.mode.set_index(1)
        self.tip.setText(self.TIPS.get(k, ""))
        self.page.refresh()

    def reshuffle(self):
        import random
        self.seed = random.randint(1, 10 ** 6)
        self.page.refresh()

    def build(self):
        k = self.kind.currentData()
        mode = anatomy.MODES[self.mode.index()][0]
        n = anatomy.page_count(k, mode, self.pages.value())
        paper, color, seed = self.paper.currentData(), self.color.currentData(), self.seed
        body = "m" if self.body.index() == 0 else "f"
        title = self.kind.currentText().split(" (")[0]
        return n, (lambda i, dpi: anatomy.render(k, i, paper, dpi, color, mode, seed, body)), paper, title


class PlanTab(QWidget):
    def __init__(self, page):
        super().__init__()
        self.page = page
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 0)
        v.setSpacing(10)
        v.addWidget(label("ИИ составит программу занятий, на каждый день печатается лист-задание с местом для "
                          "рисунка. Отмечайте сделанное — программа подскажет следующее.", "Muted", wrap=True))
        self.form = QWidget()
        fl = QVBoxLayout(self.form)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(8)
        self.goal = QLineEdit()
        self.goal.setPlaceholderText("Например: уверенно рисовать фигуру человека в движении")
        fl.addWidget(field("Цель", self.goal))
        self.weeks = spin(4, 1, 8, " нед.")
        self.per = Seg(["5", "6", "7"], 0)
        self.per.setToolTip("Занятий в неделю")
        fl.addWidget(hbox(field("Срок", self.weeks), field("Занятий в неделю", self.per)))
        self.minutes = combo([(15, "15 мин"), (30, "30 мин"), (45, "45 мин"), (60, "1 час"), (90, "1,5 часа"),
                              (120, "2 часа")], 45)
        self.level = Seg(drawplan.LEVELS, 0)
        fl.addWidget(hbox(field("Время в день", self.minutes), field("Уровень", self.level)))
        fl.addWidget(label("Направления", "Muted"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        self.focus = []
        for n, f in enumerate(drawplan.FOCUS):
            c = toggle(f, f in ("Анатомия и фигура", "Наброски с натуры", "Голова и портрет"))
            grid.addWidget(c, n // 2, n % 2)
            self.focus.append(c)
        gw = QWidget()
        gw.setLayout(grid)
        fl.addWidget(gw)
        self.make_b = button("Составить план", primary=True, icon_name="ai")
        self.make_b.clicked.connect(self.make)
        self.offline_b = button("Без интернета", tip="Встроенный план из библиотеки заданий")
        self.offline_b.clicked.connect(lambda: self.make(False))
        fl.addWidget(hbox(self.make_b, self.offline_b, None))
        self.busy = BusyBar()
        fl.addWidget(self.busy)
        v.addWidget(self.form)

        self.plan_w = QWidget()
        pl = QVBoxLayout(self.plan_w)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(8)
        self.plan_title = label("", "H2", wrap=True)
        self.progress = label("", "Muted")
        pl.addWidget(self.plan_title)
        pl.addWidget(self.progress)
        self.list = QListWidget()
        self.list.setMinimumHeight(260)
        pal = core.palette()
        self.list.setStyleSheet(
            f"QListWidget::indicator {{ width: 15px; height: 15px; border: 1.5px solid {pal['border2']}; "
            f"border-radius: 4px; background: {pal['panel']}; }}"
            f"QListWidget::indicator:checked {{ background: {pal['accent']}; border-color: {pal['accent']}; }}")
        self.list.itemChanged.connect(self.item_changed)
        self.list.currentRowChanged.connect(lambda *_: self.page.refresh())
        pl.addWidget(self.list, 1)
        self.what = Seg(["Следующее", "Выбранное", "Неделя", "Обзор плана"], 0)
        self.what.changed.connect(lambda *_: self.page.refresh())
        pl.addWidget(field("Что печатать", self.what))
        self.color = combo(ACCENTS, ACCENTS[0][0])
        self.color.currentIndexChanged.connect(lambda *_: self.page.refresh())
        done_b = button("Отметить следующее сделанным", icon_name="star")
        done_b.clicked.connect(self.mark_next)
        new_b = button("Новый план")
        new_b.clicked.connect(self.new_plan)
        pl.addWidget(hbox(field("Цвет", self.color), None))
        pl.addWidget(hbox(done_b, new_b, None))
        v.addWidget(self.plan_w, 1)
        self.load()

    # ------------------------------------------------------------ план
    def load(self):
        plan = drawplan.current()
        has = bool(plan and plan.get("days"))
        self.form.setVisible(not has)
        self.plan_w.setVisible(has)
        if not has:
            return
        self.list.blockSignals(True)
        self.list.clear()
        done = set(plan.get("done") or [])
        per = int(plan.get("per_week", 7))
        for i, d in enumerate(plan["days"]):
            dt = drawplan.fmt_date(drawplan.day_date(plan, i))
            it = QListWidgetItem(f"{i + 1}. {d['theme']}    ·  нед. {i // per + 1}, {dt}")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if i in done else Qt.Unchecked)
            it.setToolTip(d.get("task", ""))
            self.list.addItem(it)
        self.list.blockSignals(False)
        nxt = drawplan.next_day(plan)
        self.plan_title.setText(plan.get("title", "План занятий"))
        self.progress.setText(f"Сделано {len(done)} из {len(plan['days'])}" +
                              (f" · следующее: занятие {nxt + 1}" if nxt is not None else " · план выполнен 🎉"))
        if nxt is not None:
            self.list.setCurrentRow(nxt)

    def make(self, use_ai=True):
        focus = [c.text() for c in self.focus if c.isChecked()]
        if not focus:
            warn(self, "Выберите хотя бы одно направление.")
            return
        args = (self.goal.text().strip(), self.weeks.value(), self.minutes.currentData(),
                self.level.text(), focus, int(self.per.text()), use_ai)
        if use_ai and not (core.settings().get("ai_keys") or {}).get(core.settings().get("ai_provider", "gemini")):
            if not ask(self, "Ключ нейросети не задан (Настройки → Нейросети).\n"
                             "Составить встроенный план без интернета?"):
                return
            args = args[:-1] + (False,)
        self.make_b.setEnabled(False)
        self.busy.start()

        def done(res):
            self.busy.stop()
            self.make_b.setEnabled(True)
            plan, how = res
            drawplan.save(plan)
            self.load()
            self.page.refresh()
            self.page.window().statusBar().showMessage(f"План готов: {how}", 6000)

        def fail(e):
            self.busy.stop()
            self.make_b.setEnabled(True)
            warn(self, f"Не получилось: {e}")
        run_async(drawplan.make_plan, done, fail, *args)

    def new_plan(self):
        plan = drawplan.current()
        if plan and not ask(self, "Начать новый план? Отметки текущего плана пропадут."):
            return
        if plan:
            self.goal.setText(plan.get("goal", ""))
        core.settings()["draw_plan"] = None
        core.settings().save()
        self.load()
        self.page.refresh()

    def item_changed(self, it):
        plan = drawplan.current()
        if not plan:
            return
        i = self.list.row(it)
        done = set(plan.get("done") or [])
        if it.checkState() == Qt.Checked:
            done.add(i)
        else:
            done.discard(i)
        plan["done"] = sorted(done)
        drawplan.save(plan)
        row = self.list.currentRow()
        self.load()
        self.list.setCurrentRow(row)

    def mark_next(self):
        plan = drawplan.current()
        i = drawplan.next_day(plan)
        if i is None:
            info(self, "Все занятия плана выполнены!")
            return
        plan["done"] = sorted(set(plan.get("done") or []) | {i})
        drawplan.save(plan)
        self.load()
        self.page.refresh()

    def indices(self):
        plan = drawplan.current()
        if not plan:
            return []
        w = self.what.index()
        if w == 0:
            i = drawplan.next_day(plan)
            return [] if i is None else [i]
        if w == 1:
            r = self.list.currentRow()
            return [r] if r >= 0 else []
        if w == 2:
            i = drawplan.next_day(plan)
            if i is None:
                i = max(0, self.list.currentRow())
            per = int(plan.get("per_week", 7))
            s = (i // per) * per
            return list(range(s, min(len(plan["days"]), s + per)))
        return ["overview"]

    def build(self):
        plan = drawplan.current()
        idx = self.indices()
        if not plan or not idx:
            return 0, None, "A4", "План занятий"
        color = self.color.currentData()

        def render(n, dpi):
            i = idx[n]
            if i == "overview":
                return drawplan.overview_sheet(plan, "A4", dpi, color)
            return drawplan.day_sheet(plan, i, "A4", dpi, color)
        title = "Обзор плана" if idx == ["overview"] else f"Рисование: занятие {idx[0] + 1}" + \
            (f"–{idx[-1] + 1}" if len(idx) > 1 else "")
        return len(idx), render, "A4", title


class DrawPage(Page):
    title = "Рисование"

    def __init__(self):
        super().__init__()
        self.count, self.renderer, self.sheet = 0, None, 0
        self.paper, self.job_title = "A4", ""
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        left.setContentsMargins(16, 14, 8, 10)
        self.tab = Seg(["Анатомия", "План занятий", "Скетчбук", "Принты"], 0)
        self.tab.changed.connect(self.switch)
        left.addWidget(self.tab)
        self.stack = QStackedWidget()
        self.anatomy = AnatomyTab(self)
        self.plan = PlanTab(self)
        self.ready = False
        self.sketch = SketchTab(self)
        self.prints = PrintsTab(self)
        self.tabs = [self.anatomy, self.plan, self.sketch, self.prints]
        for t in self.tabs:
            self.stack.addWidget(scroll(t))
        left.addWidget(self.stack, 1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMinimumWidth(420)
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
        self.copies = spin(1, 1, 50)
        pr = button("Печать", primary=True, icon_name="print")
        pr.clicked.connect(self.do_print)
        sv = button("Сохранить PDF", icon_name="save")
        sv.clicked.connect(self.save_pdf)
        mid.addWidget(hbox(label("Копии:", "Muted"), self.copies, None, sv, pr))
        mw = QWidget()
        mw.setLayout(mid)
        root.addWidget(mw, 6)
        self.ready = True
        self.ready = True
        self.refresh()

    def switch(self, i):
        self.stack.setCurrentIndex(i)
        self.sheet = 0
        self.refresh()

    def on_show(self):
        self.plan.load()
        self.refresh()

    def refresh(self, *a):
        if not getattr(self, "ready", False):
            return
        try:
            self.count, self.renderer, self.paper, self.job_title = self.tabs[self.tab.index()].build()
        except Exception:
            core.log_error("draw build")
            self.count, self.renderer = 0, None
        self.goto(min(self.sheet, max(0, self.count - 1)))

    def accept_files(self, paths):
        t = self.tab.index()
        if t in (2, 3):
            tab = self.tabs[t]
            if t == 2 and tab.mode.index() == 0:
                tab.mode.set_index(1)
                tab.mode_changed()
            tab.files.add(paths)
            return True
        return False

    def goto(self, i):
        tab = self.tabs[self.tab.index()]
        pc = tab.preview_count() if hasattr(tab, "preview_count") else None
        if pc is not None:
            self.sheet = max(0, min(max(0, pc - 1), i))
            img = tab.preview(self.sheet, 60) if pc else None
            self.preview.set_image(img, "Примерка: так работа будет смотреться на стене" if img else
                                   "Добавьте работу, чтобы примерить раму")
            self.sheet_lbl.setText(f"{self.sheet + 1} / {pc}" if pc else "")
            self.prev_b.setEnabled(self.sheet > 0)
            self.next_b.setEnabled(self.sheet < pc - 1)
            return
        if not self.renderer or self.count <= 0:
            hints = {1: "Составьте план занятий слева", 2: "Добавьте картинки для зина",
                     3: "Добавьте рисунок — скан или фото работы"}
            self.preview.set_image(None, hints.get(self.tab.index(), ""))
            self.sheet_lbl.setText("")
            self.prev_b.setEnabled(False)
            self.next_b.setEnabled(False)
            return
        self.sheet = max(0, min(self.count - 1, i))
        try:
            img = self.renderer(self.sheet, 60)
        except Exception:
            core.log_error("draw render")
            return
        cap = tab.side_caption(self.sheet) if hasattr(tab, "side_caption") else ""
        self.preview.set_image(img, cap)
        self.sheet_lbl.setText(f"{self.sheet + 1} / {self.count}")
        self.prev_b.setEnabled(self.sheet > 0)
        self.next_b.setEnabled(self.sheet < self.count - 1)

    def opts(self):
        im = self.renderer(0, 10)
        tab = self.tabs[self.tab.index()]
        photo = tab is self.prints
        # тонкие светлые линии: экономия их стёрла бы — печатаем как есть
        return core.PrintOptions(paper=self.paper, landscape=im.width() > im.height(), copies=self.copies.value(),
                                 title=self.job_title[:80], kind="photo" if photo else "doc", text=self.job_title,
                                 dpi=300, eco=False,
                                 media=tab.media_name() if photo else "Обычная бумага")

    def do_print(self):
        if not self.renderer or self.count <= 0:
            warn(self, "Нечего печатать.")
            return
        o = self.opts()
        o.no_check = True
        if getattr(self.tabs[self.tab.index()], "duplex", False) and self.count > 1:
            jobs.duplex_print(self.count, self.renderer, o, self)
        else:
            core.print_pages(self.count, self.renderer, o, self)

    def save_pdf(self):
        if not self.renderer or self.count <= 0:
            return
        p = save_file(self, "Сохранить PDF", f"{self.job_title}.pdf", PDF_FILTER)
        if p:
            jobs.sheets_to_pdf(p, self.count, self.renderer, 250, self.paper)
            info(self, f"Сохранено:\n{p}")
