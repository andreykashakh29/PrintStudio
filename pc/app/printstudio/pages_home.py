"""Главный экран, очередь и архив, поиск команд (Ctrl+K), печать из буфера обмена."""
import os, time

from PySide6.QtCore import Qt, QSize, QRectF, QTimer, Signal
from PySide6.QtGui import QPainter, QColor, QIcon, QPixmap, QImage, QGuiApplication, QFont, QKeySequence
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QGridLayout, QLabel, QPushButton, QListWidget,
                               QListWidgetItem, QLineEdit, QDialog, QFrame, QStackedWidget, QSpinBox,
                               QAbstractItemView, QInputDialog, QMenu, QSizePolicy)

from . import core, jobs
from .widgets import (label, hbox, vbox, button, Seg, field, toggle, spin, combo, SheetPreview, info, warn, ask,
                      scroll, open_files, save_file, ALL_FILTER, progress_dialog, snapshot, crossfade)
from .pages_photo import Page
from . import fx


def greeting():
    h = time.localtime().tm_hour
    return "Доброй ночи" if h < 5 else "Доброе утро" if h < 12 else "Добрый день" if h < 18 else "Добрый вечер"


MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
          "ноября", "декабря"]
DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def today_text():
    t = time.localtime()
    return f"{DAYS[t.tm_wday]}, {t.tm_mday} {MONTHS[t.tm_mon - 1]}"


_thumbs = {}


def file_thumb(path, size=120):
    """Миниатюра PDF/картинки (кэшируется)."""
    key = (path, size, os.path.getmtime(path) if path and os.path.exists(path) else 0)
    if key in _thumbs:
        return _thumbs[key]
    img = QImage()
    try:
        if path.lower().endswith(".pdf"):
            import fitz
            d = fitz.open(path)
            img = core.render_pdf_page(d, 0, 24)
            d.close()
        elif path.lower().endswith(core.IMAGE_EXT):
            from PySide6.QtGui import QImageReader
            r = QImageReader(path)
            r.setAutoTransform(True)
            s = r.size()
            if s.isValid():
                s.scale(size * 2, size * 2, Qt.KeepAspectRatio)
                r.setScaledSize(s)
            img = r.read()
    except Exception:
        pass
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    if not img.isNull():
        sc = min(size / img.width(), size / img.height())
        w, h = img.width() * sc, img.height() * sc
        r = QRectF((size - w) / 2, (size - h) / 2, w, h)
        p.fillRect(r.adjusted(1, 1, 1, 1), QColor(0, 0, 0, 40))
        p.drawImage(r, img)
    else:
        p.setPen(QColor(core.palette()["text2"]))
        p.drawText(pm.rect(), Qt.AlignCenter, "нет\nфайла")
    p.end()
    ic = QIcon(pm)
    _thumbs[key] = ic
    return ic


# =================================================================== плитка действия
class Tile(QPushButton):
    def __init__(self, icon_name, title, sub):
        super().__init__()
        self.setObjectName("Tile")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(86)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.icon_name, self.title, self.sub = icon_name, title, sub

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = core.palette()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        hover = self.underMouse()
        p.setPen(QColor(pal["accent"] if hover else pal["border"]))
        p.setBrush(QColor(pal["sel"] if hover else pal["panel"]))
        p.drawRoundedRect(r, 14, 14)
        acc = QColor(pal["accent"])
        p.setPen(Qt.NoPen)
        c = QColor(acc)
        c.setAlpha(36)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(14, 16, 40, 40), 11, 11)
        p.drawPixmap(22, 24, core.icon(self.icon_name, acc.name(), 24).pixmap(24, 24))
        p.setPen(QColor(pal["text"]))
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 1)
        p.setFont(f)
        p.drawText(QRectF(66, 14, r.width() - 72, 24), Qt.AlignLeft | Qt.AlignVCenter, self.title)
        f.setBold(False)
        f.setPointSizeF(f.pointSizeF() - 1.5)
        p.setFont(f)
        p.setPen(QColor(pal["text2"]))
        p.drawText(QRectF(66, 38, r.width() - 72, 40), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, self.sub)

    def enterEvent(self, e):
        self.update()

    def leaveEvent(self, e):
        self.update()


class DropZone(QFrame):
    dropped = Signal(list)
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setMinimumHeight(110)
        self.hot = False
        self.setCursor(Qt.PointingHandCursor)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            self.hot = True
            self.update()
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.hot = False
        self.update()

    def dropEvent(self, e):
        self.hot = False
        self.update()
        self.dropped.emit([u.toLocalFile() for u in e.mimeData().urls()])

    def mousePressEvent(self, e):
        self.clicked.emit()

    def paintEvent(self, e):
        from PySide6.QtGui import QPen
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = core.palette()
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        pen = QPen(QColor(pal["accent"] if self.hot else pal["border2"]), 2, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(QColor(pal["sel"] if self.hot else pal["panel"]))
        p.drawRoundedRect(r, 16, 16)
        p.drawPixmap(int(r.center().x() - 16), int(r.y() + 18),
                     core.icon("open", pal["accent"], 32).pixmap(32, 32))
        p.setPen(QColor(pal["text"]))
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(r.x(), r.y() + 56, r.width(), 22), Qt.AlignCenter,
                   "Перетащите сюда файлы — фото, PDF, Word, Excel, текст")
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(pal["text2"]))
        p.drawText(QRectF(r.x(), r.y() + 78, r.width(), 22), Qt.AlignCenter,
                   "или нажмите, чтобы выбрать. Программа сама откроет нужный раздел.")


# =================================================================== главный экран
class HomePage(Page):
    title = "Главная"

    def __init__(self, actions):
        """actions: dict ключ → функция (photo, docs, scan, copy, phone, clipboard, ocr, queue, archive,
        open_files(list), preset(dict), reprint(item))."""
        super().__init__()
        self.actions = actions
        inner = self.bg = fx.LiveBackground()
        root = QVBoxLayout(inner)
        root.setContentsMargins(26, 22, 26, 24)
        root.setSpacing(16)

        top = QHBoxLayout()
        top.setSpacing(14)
        self.hello = label("", "Hero")
        self.date = label("", "Muted")
        top.addWidget(vbox(self.hello, self.date, spacing=2))
        top.addStretch(1)
        # живая сводка: чернила, очередь, режим экономии
        from .pages_misc import InkWidget
        self.status = QFrame()
        self.status.setObjectName("Panel")
        self.status.setAttribute(Qt.WA_StyledBackground, True)
        sl = QHBoxLayout(self.status)
        sl.setContentsMargins(14, 8, 14, 8)
        sl.setSpacing(14)
        self.ink = InkWidget(compact=True)
        self.ink.setFixedSize(150, 40)
        self.ink.setToolTip("Оценка уровня чернил — подробнее в разделе «Принтер»")
        self.ink_box = vbox(label("Чернила", "Muted"), self.ink, spacing=0)
        sl.addWidget(self.ink_box)
        self.qinfo = label("", "H2")
        self.qinfo.setCursor(Qt.PointingHandCursor)
        self.qinfo.mousePressEvent = lambda e: self.actions["queue"]()
        sl.addWidget(vbox(label("Очередь", "Muted"), self.qinfo, spacing=2))
        self.eco = toggle("Экономия чернил", core.settings().get("eco", False),
                          "Документы печатаются чёрным, черновым качеством, светлый фон убирается. "
                          "Фото не меняются. В разделе «Документы» можно выключить для отдельного задания.")
        self.eco.toggled.connect(lambda v: core.settings().__setitem__("eco", v))
        sl.addWidget(self.eco)
        self.today = label("", "H2")
        sl.addWidget(vbox(label("Сегодня", "Muted"), self.today, spacing=2))
        rep = button("Повторить", icon_name="rotate", tip="Напечатать последнее ещё раз · Ctrl+R")
        rep.clicked.connect(lambda: self.actions["reprint_last"]())
        sl.addWidget(rep)
        top.addWidget(self.status)
        root.addLayout(top)

        self.drop = DropZone()
        self.drop.dropped.connect(lambda f: actions["open_files"](f))
        self.drop.clicked.connect(self._pick)
        root.addWidget(self.drop)

        self.grid = grid = QGridLayout()
        grid.setSpacing(2)
        A = actions
        tiles = [("photo", "Печать фото", "Шаблоны: 1–12 на лист, 10×15, документы", "photo",
                  [("Выбрать файлы…", self._pick), ("Из буфера обмена", A["clipboard"]), ("С телефона", A["phone"])]),
                 ("docs", "Документ / PDF", "2 на лист, буклет, двусторонняя", "docs",
                  [("Выбрать файлы…", self._pick), ("Из буфера обмена", A["clipboard"])]),
                 ("scan", "Скан в PDF", "С распознаванием текста", "scan",
                  [("Скан в PDF", A["scan"]), ("Копия", A["copy"]), ("Распознать текст", A["ocr"])]),
                 ("copy", "Копия", "Документ или удостоверение", "copy",
                  [("Сделать копию", A["copy"]), ("Скан в PDF", A["scan"])]),
                 ("phone", "С телефона", "Общая база, QR-код, Google Фото", "phone",
                  [("Открыть", A["phone"]), ("Очередь с телефона", A["queue"])]),
                 ("clip", "Из буфера обмена", "Скопировали — напечатали · Ctrl+Alt+P", "clipboard",
                  [("Напечатать буфер", A["clipboard"])]),
                 ("ai", "Текст и перевод", "Без интернета, RU ↔ EN", "ocr",
                  [("Открыть", A["ocr"]), ("Сначала отсканировать", A["scan"])]),
                 ("queue", "Очередь печати", "", "queue",
                  [("Открыть очередь", A["queue"]), ("Архив", A["archive"])]),
                 ("archive", "Архив", "Поиск по всем распечаткам и сканам", "archive",
                  [("Открыть архив", A["archive"]), ("Очередь", A["queue"])]),
                 ("mail", "Конверты и этикетки", "Адрес, наклейки на лист A4", "labels",
                  [("Открыть", A["labels"])]),
                 ("study", "Шаблоны для уроков", "Словарь, карточки, ЭКГ-сетка, Корнелл", "lessons",
                  [("Открыть", A["lessons"])]),
                 ("edit", "Мои подписи и печати", "Ставятся на листы одним кликом", "signs",
                  [("Открыть", A["signs"])])]
        self.tiles = {}
        for n, (ic, t, sub, key, back) in enumerate(tiles):
            tl = fx.AnimTile(ic, t, sub, back)
            tl.num = n + 1
            tl.clicked.connect(lambda k=key: self.actions[k]())
            tl.setToolTip(f"Клавиша {n + 1} — открыть · правая кнопка или «⋯» — быстрые действия")
            grid.addWidget(tl, n // 3, n % 3)
            self.tiles[key] = tl
        gw = QWidget()
        gw.setLayout(grid)
        root.addWidget(gw)

        low = QHBoxLayout()
        low.setSpacing(16)
        rec = QVBoxLayout()
        rec.addWidget(label("Недавнее", "H2"))
        self.recent = QListWidget()
        self.recent.setViewMode(QListWidget.IconMode)
        self.recent.setIconSize(QSize(92, 92))
        self.recent.setGridSize(QSize(124, 140))
        self.recent.setMovement(QListWidget.Static)
        self.recent.setWordWrap(True)
        self.recent.setFlow(QListWidget.LeftToRight)
        self.recent.setWrapping(False)
        self.recent.setFixedHeight(160)
        self.recent.itemDoubleClicked.connect(self._recent_open)
        self.recent.setContextMenuPolicy(Qt.CustomContextMenu)
        self.recent.customContextMenuRequested.connect(self._recent_menu)
        rec.addWidget(self.recent)
        self.recent_empty = label("Здесь появятся ваши распечатки и сканы — напечатайте что-нибудь, и они "
                                  "окажутся под рукой.", "Muted", wrap=True)
        rec.addWidget(self.recent_empty)
        rec.addWidget(label("Двойной щелчок — открыть, правый — напечатать снова", "Hint"))
        rec.addStretch(1)
        rw = QFrame()
        rw.setObjectName("Panel")
        rw.setAttribute(Qt.WA_StyledBackground, True)
        rec.setContentsMargins(14, 12, 14, 12)
        rw.setLayout(rec)
        low.addWidget(rw, 3)
        pre = QVBoxLayout()
        pre.addWidget(label("Мои пресеты", "H2"))
        self.presets = QListWidget()
        self.presets.setFixedHeight(160)
        self.presets.setWordWrap(True)
        self.presets.itemClicked.connect(lambda it: self.actions["preset"](it.data(Qt.UserRole)))
        pre.addWidget(self.presets)
        pre.addWidget(label("Сохраняются кнопкой «Пресеты» вверху любого раздела", "Hint"))
        pw = QFrame()
        pw.setObjectName("Panel")
        pw.setAttribute(Qt.WA_StyledBackground, True)
        pre.setContentsMargins(14, 12, 14, 12)
        pw.setLayout(pre)
        low.addWidget(pw, 2)
        root.addLayout(low)
        self.tip = label("", "Hint", wrap=True)
        root.addWidget(self.tip)
        root.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll(inner))
        jobs.bus.queueChanged.connect(self.refresh)
        jobs.bus.archiveChanged.connect(self.refresh)

    TILE_PAGE = {"photo": "photo", "docs": "docs", "scan": "scan", "copy": "scan", "ocr": "ai",
                 "queue": "archive", "archive": "archive", "phone": "remote"}

    def apply_hidden(self, hidden):
        n = 0
        for key, tl in self.tiles.items():
            self.grid.removeWidget(tl)
            vis = self.TILE_PAGE.get(key) not in hidden
            tl.setVisible(vis)
            if vis:
                self.grid.addWidget(tl, n // 3, n % 3)
                n += 1

    def _pick(self):
        f = open_files(self, "Открыть файлы", ALL_FILTER)
        if f:
            self.actions["open_files"](f)

    TIPS = ["Ctrl+K — быстрый поиск любой функции: напишите «наклейки», «2 на лист», «скан».",
            "Скопируйте картинку или текст в любой программе и нажмите Ctrl+Alt+P — откроется печать.",
            "Кнопка «В очередь» вверху собирает задания, чтобы напечатать всё одним разом.",
            "Колесо мыши в предпросмотре увеличивает лист, двойной щелчок — весь лист.",
            "Раз в неделю печатайте что-нибудь цветное — сопла не засохнут.",
            "Сканы с распознаванием попадают в архив — их можно найти по любому слову из текста."]

    def refresh(self, *a):
        self.hello.setText(greeting())
        self.date.setText(today_text().capitalize())
        self.eco.blockSignals(True)
        self.eco.setChecked(core.settings().get("eco", False))
        self.eco.blockSignals(False)
        nq = len(jobs.queue())
        self.qinfo.setText(f"{nq} " + ("задание" if nq % 10 == 1 and nq % 100 != 11 else
                                       "задания" if 2 <= nq % 10 <= 4 and not 12 <= nq % 100 <= 14 else "заданий"))
        self.ink.update()
        t0 = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        n_today = sum(int(it.get("pages") or 0) * max(1, int(it.get("copies") or 1))
                      for it in jobs.archive_items() if it.get("kind") == "print" and it.get("time", 0) >= t0)
        self.today.setText(f"{n_today} стр.")
        self.tiles["queue"].sub = f"Заданий: {nq}" + (" — нажмите, чтобы напечатать" if nq else " · пусто")
        self.tiles["queue"].update()
        self.recent.clear()
        seen = set()
        for it in jobs.archive_items()[:40]:
            f = jobs.archive_file(it)
            if not f or f in seen:
                continue
            seen.add(f)
            w = QListWidgetItem(file_thumb(f, 92), (it["title"] or os.path.basename(f))[:34])
            w.setToolTip(f"{it['title']}\n{time.strftime('%d.%m.%Y %H:%M', time.localtime(it['time']))}\n{f}")
            w.setData(Qt.UserRole, it)
            self.recent.addItem(w)
            if self.recent.count() >= 12:
                break
        empty = not self.recent.count()
        self.recent.setVisible(not empty)
        self.recent_empty.setVisible(empty)
        self.presets.clear()
        for pr in core.settings().get("presets", []):
            w = QListWidgetItem(core.icon(pr["page"], core.palette()["accent"]), pr["name"])
            w.setData(Qt.UserRole, pr)
            self.presets.addItem(w)
        if not self.presets.count():
            w = QListWidgetItem("Пока нет пресетов — сохраните настройки кнопкой «Пресеты»")
            w.setFlags(Qt.NoItemFlags)
            self.presets.addItem(w)
        from . import drawplan
        hint = "" if "draw" in (core.settings().get("hidden_pages") or []) else drawplan.today_hint()
        prints = [it.get("time", 0) for it in jobs.archive_items() if it.get("kind") == "print"]
        idle = int((time.time() - max(prints)) // 86400) if prints else 0
        if idle >= 5:
            self.tip.setText(f"🖨 Принтер не печатал уже {idle} дн. Чернила в дюзах подсыхают — напечатайте тестовую "
                             "страницу цветов (раздел «Принтер»), чтобы головка не засохла.")
        else:
            self.tip.setText(("✏️ " + hint + " — раздел «Рисование»") if hint else
                             "💡 " + self.TIPS[int(time.time() // 3600) % len(self.TIPS)])

    def on_show(self):
        self.refresh()
        self.bg.restart()

    def restyle(self):
        self.bg.restart()
        for t in self.tiles.values():
            t.update()

    def accept_files(self, paths):
        return False

    def _recent_open(self, w):
        it = w.data(Qt.UserRole)
        if it:
            f = jobs.archive_file(it)
            if f:
                self.actions["open_files"]([f])

    def _recent_menu(self, pos):
        w = self.recent.itemAt(pos)
        if not w or not w.data(Qt.UserRole):
            return
        it = w.data(Qt.UserRole)
        m = QMenu(self)
        m.addAction("Напечатать снова", lambda: self.actions["reprint"](it))
        m.addAction("Открыть", lambda: self._recent_open(w))
        f = jobs.archive_file(it)
        if f:
            m.addAction("Показать в папке", lambda: core.open_path(os.path.dirname(f)))
        m.exec(self.recent.mapToGlobal(pos))


# =================================================================== очередь и архив
class ArchivePage(Page):
    title = "Очередь и архив"

    def __init__(self, actions):
        super().__init__()
        self.actions = actions
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 14, 20, 16)
        root.setSpacing(10)
        self.tab = Seg(["Очередь печати", "Архив"], 0)
        self.tab.changed.connect(self._tab)
        root.addWidget(hbox(self.tab, None))
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # ---- очередь
        q = QWidget()
        ql = QVBoxLayout(q)
        ql.setContentsMargins(0, 0, 0, 0)
        ql.addWidget(label("Добавляйте задания кнопкой «В очередь» вверху любого раздела — и печатайте всё разом. "
                           "Очередь сохраняется, даже если закрыть программу.", "Muted", wrap=True))
        self.qlist = QListWidget()
        self.qlist.setIconSize(QSize(64, 64))
        self.qlist.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.qlist.currentRowChanged.connect(self._q_sel)
        ql.addWidget(self.qlist, 1)
        up = button("", icon_name="up", tip="Выше")
        up.clicked.connect(lambda: self._q_move(-1))
        dn = button("", icon_name="down", tip="Ниже")
        dn.clicked.connect(lambda: self._q_move(1))
        rm = button("Убрать", icon_name="trash")
        rm.clicked.connect(self._q_remove)
        clq = button("Очистить", tip="Убрать из очереди все задания")
        clq.clicked.connect(self._q_clear)
        from PySide6.QtGui import QShortcut, QKeySequence
        dq = QShortcut(QKeySequence(Qt.Key_Delete), self.qlist)
        dq.setContext(Qt.WidgetShortcut)
        dq.activated.connect(self._q_remove)
        self.qcopies = spin(1, 1, 99)
        self.qcopies.setMinimumWidth(70)
        self.qcopies.valueChanged.connect(self._q_copies)
        self.qsum = label("", "Muted")
        sel = button("Печатать выбранные")
        sel.clicked.connect(lambda: self._q_print(True))
        allb = button("Печатать всё", primary=True, icon_name="printer")
        allb.clicked.connect(lambda: self._q_print(False))
        ql.addWidget(hbox(up, dn, rm, clq, label("Копии:"), self.qcopies, None, self.qsum, sel, allb))
        self.stack.addWidget(q)

        # ---- архив
        a = QWidget()
        al = QHBoxLayout(a)
        al.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по названию, дате (28.11) или любому слову из текста…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda: self._t.start(250))
        self.kind = combo([("", "Всё"), ("print", "Печать"), ("scan", "Сканы")], "")
        self.kind.currentIndexChanged.connect(self.fill_archive)
        self.period = combo([(0, "За всё время"), (1, "Сегодня"), (7, "7 дней"), (30, "30 дней")], 0)
        self.period.currentIndexChanged.connect(self.fill_archive)
        left.addWidget(hbox(self.search, self.kind, self.period))
        self.alist = QListWidget()
        self.alist.setViewMode(QListWidget.IconMode)
        self.alist.setIconSize(QSize(110, 110))
        self.alist.setGridSize(QSize(150, 168))
        self.alist.setResizeMode(QListWidget.Adjust)
        self.alist.setMovement(QListWidget.Static)
        self.alist.setWordWrap(True)
        self.alist.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.alist.currentItemChanged.connect(self._a_sel)
        self.alist.itemDoubleClicked.connect(lambda w: self._a_open())
        left.addWidget(self.alist, 1)
        self.acount = label("", "Muted")
        left.addWidget(self.acount)
        lw = QWidget()
        lw.setLayout(left)
        al.addWidget(lw, 1)
        right = QVBoxLayout()
        self.apv = SheetPreview()
        self.apv.setMinimumWidth(300)
        right.addWidget(self.apv, 1)
        self.ainfo = label("", "Muted", wrap=True)
        right.addWidget(self.ainfo)
        rp = button("Напечатать снова", primary=True, icon_name="printer")
        rp.clicked.connect(self._a_reprint)
        op = button("Открыть")
        op.clicked.connect(self._a_open)
        fo = button("Папка")
        fo.clicked.connect(self._a_folder)
        de = button("", icon_name="trash", tip="Удалить из архива")
        de.clicked.connect(self._a_delete)
        right.addWidget(rp)
        right.addWidget(hbox(op, fo, None, de))
        ez = button("Выбранное в ZIP…", icon_name="save", tip="Собрать копии выбранных записей в один архив")
        ez.clicked.connect(self._a_zip)
        co = button("Очистить старше…", tip="Удалить из архива записи старше выбранного срока")
        co.clicked.connect(self._a_clean_old)
        right.addWidget(hbox(ez, co, None))
        from PySide6.QtGui import QShortcut, QKeySequence
        ds = QShortcut(QKeySequence(Qt.Key_Delete), self.alist)
        ds.setContext(Qt.WidgetShortcut)
        ds.activated.connect(self._a_delete)
        self.arch_on = toggle("Сохранять копии распечаток в архив", core.settings().get("archive_on", True))
        self.arch_on.toggled.connect(lambda v: core.settings().__setitem__("archive_on", v))
        right.addWidget(self.arch_on)
        self.asize = label("", "Hint", wrap=True)
        right.addWidget(self.asize)
        rw = QWidget()
        rw.setLayout(right)
        rw.setFixedWidth(340)
        al.addWidget(rw)
        self.stack.addWidget(a)

        self._t = QTimer(self)
        self._t.setSingleShot(True)
        self._t.timeout.connect(self.fill_archive)
        jobs.bus.queueChanged.connect(self.fill_queue)
        jobs.bus.archiveChanged.connect(lambda: self.fill_archive() if self.isVisible() else None)

    def show_tab(self, i):
        self.tab.set_index(i)
        self._tab(i)

    def _tab(self, i):
        old = snapshot(self.stack) if self.stack.isVisible() else None
        self.stack.setCurrentIndex(i)
        crossfade(self.stack, old, 160)
        (self.fill_queue if i == 0 else self.fill_archive)()

    def on_show(self):
        self._tab(self.tab.index())

    # ---- очередь
    def fill_queue(self, *a):
        cur = self.qlist.currentRow()
        self.qlist.clear()
        total = 0
        for j in jobs.queue():
            o = j["opts"]
            sheets = j["pages"] * max(1, o.get("copies", 1))
            total += sheets
            extra = []
            if o.get("duplex"):
                extra.append("двусторонняя")
            if o.get("gray"):
                extra.append("ч/б")
            if o.get("eco"):
                extra.append("эко")
            t = (f"{j['title']}\n{o.get('paper')} · {j['pages']} стр. × {o.get('copies', 1)} коп. · "
                 f"{o.get('media')}" + (" · " + ", ".join(extra) if extra else ""))
            w = QListWidgetItem(file_thumb(j["pdf"], 64), t)
            w.setData(Qt.UserRole, j["id"])
            self.qlist.addItem(w)
        self.qsum.setText(f"Заданий: {self.qlist.count()} · листов ≈ {total}")
        if self.qlist.count():
            self.qlist.setCurrentRow(max(0, min(cur, self.qlist.count() - 1)))

    def _q_ids(self, selected=True):
        items = self.qlist.selectedItems() if selected else [self.qlist.item(i) for i in range(self.qlist.count())]
        return [w.data(Qt.UserRole) for w in items]

    def _q_sel(self, row):
        if row < 0:
            return
        jid = self.qlist.item(row).data(Qt.UserRole)
        j = next((x for x in jobs.queue() if x["id"] == jid), None)
        if j:
            self.qcopies.blockSignals(True)
            self.qcopies.setValue(j["opts"].get("copies", 1))
            self.qcopies.blockSignals(False)

    def _q_move(self, d):
        ids = self._q_ids()
        if ids:
            jobs.queue_move(ids[0], d)
            row = self.qlist.currentRow() + d
            self.qlist.setCurrentRow(max(0, min(row, self.qlist.count() - 1)))

    def _q_remove(self):
        for jid in self._q_ids():
            jobs.queue_remove(jid)

    def _q_clear(self):
        ids = [j["id"] for j in jobs.queue()]
        if ids and ask(self, f"Убрать из очереди все задания ({len(ids)})?"):
            for jid in ids:
                jobs.queue_remove(jid)

    def _q_copies(self, v):
        for jid in self._q_ids():
            jobs.queue_set_copies(jid, v)
        self.fill_queue()

    def _q_print(self, selected):
        ids = self._q_ids(selected) if selected else None
        if selected and not ids:
            return
        if not jobs.queue():
            info(self, "Очередь пуста.")
            return
        n = jobs.print_queue(self, ids)
        if n:
            info(self, f"Напечатано заданий: {n}.")

    # ---- архив
    def reindex_archive(self):
        try:
            n = jobs.archive_reindex()
            if n:
                self.fill_archive()
            if n >= 15:
                QTimer.singleShot(1500, self.reindex_archive)
        except Exception:
            core.log_error("reindex")

    def fill_archive(self, *a):
        if not getattr(self, "_reindex_started", False):
            self._reindex_started = True
            QTimer.singleShot(1200, self.reindex_archive)
        items = jobs.archive_search(self.search.text(), self.kind.currentData() or None)
        days = self.period.currentData() or 0
        if days:
            t0 = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1)) - (days - 1) * 86400
            items = [it for it in items if it.get("time", 0) >= t0]
        self.alist.clear()
        for it in items[:300]:
            f = jobs.archive_file(it)
            t = time.strftime("%d.%m %H:%M", time.localtime(it["time"]))
            icon = file_thumb(f, 110) if f else QIcon()
            sn = jobs.archive_snippet(it, self.search.text()) if self.search.text().strip() else ""
            w = QListWidgetItem(icon, f"{(it['title'] or '')[:40]}\n{t}")
            if sn:
                w.setToolTip("Найдено в тексте: " + sn)
            w.setData(Qt.UserRole, it)
            self.alist.addItem(w)
        self.acount.setText(f"Найдено: {len(items)}" + (" (показаны первые 300)" if len(items) > 300 else "")
                            + (" · наведите курсор — увидите, где слово в тексте" if self.search.text().strip() and items else ""))
        size = 0
        for root_, _, files in os.walk(jobs.archive_dir()):
            for fn in files:
                size += os.path.getsize(os.path.join(root_, fn))
        self.asize.setText(f"Архив занимает {core.human_size(size)} (лимит "
                           f"{core.settings().get('archive_limit_mb', 2000) // 1000} ГБ — старые копии удаляются сами).")
        if self.alist.count():
            self.alist.setCurrentRow(0)
        else:
            self.apv.set_image(None)
            self.ainfo.setText("")

    def _cur(self):
        w = self.alist.currentItem()
        return w.data(Qt.UserRole) if w else None

    def _a_sel(self, *a):
        it = self._cur()
        if not it:
            return
        f = jobs.archive_file(it)
        img = None
        try:
            if f and f.lower().endswith(".pdf"):
                import fitz
                d = fitz.open(f)
                img = core.render_pdf_page(d, 0, 50)
                d.close()
            elif f:
                img = core.load_image(f).scaled(900, 900, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        except Exception:
            img = None
        self.apv.set_image(img, os.path.basename(f) if f else "файл удалён")
        kind = {"print": "Печать", "scan": "Скан", "save": "Сохранение"}.get(it["kind"], it["kind"])
        t = time.strftime("%d.%m.%Y %H:%M", time.localtime(it["time"]))
        txt = (it.get("text") or "").strip().replace("\n", " ")
        self.ainfo.setText(f"<b>{it['title']}</b><br>{kind} · {t} · стр.: {it.get('pages', 0)} · копий: "
                           f"{it.get('copies', 1)}" + (f"<br><i>{txt[:160]}…</i>" if len(txt) > 20 else ""))

    def _a_open(self):
        it = self._cur()
        f = jobs.archive_file(it) if it else None
        if f:
            self.actions["open_files"]([f])
        elif it:
            warn(self, "Файл больше не существует.")

    def _a_folder(self):
        it = self._cur()
        f = jobs.archive_file(it) if it else None
        if f:
            core.open_path(os.path.dirname(f))

    def _a_delete(self):
        ids = [w.data(Qt.UserRole)["id"] for w in self.alist.selectedItems()]
        if ids and ask(self, f"Удалить из архива записей: {len(ids)}?\nВаши исходные файлы не удаляются."):
            jobs.archive_delete(ids)
            self.fill_archive()

    def _a_zip(self):
        import zipfile
        sel = [w.data(Qt.UserRole) for w in self.alist.selectedItems()] or ([self._cur()] if self._cur() else [])
        files = [(it, jobs.archive_file(it)) for it in sel]
        files = [(it, f) for it, f in files if f and os.path.exists(f)]
        if not files:
            info(self, "Выберите записи, у которых есть сохранённая копия.")
            return
        fn = save_file(self, "Архив ZIP", f"Печать_{time.strftime('%Y-%m-%d')}.zip", "ZIP (*.zip)")
        if not fn:
            return
        with zipfile.ZipFile(fn, "w", zipfile.ZIP_DEFLATED) as z:
            used = set()
            for it, f in files:
                base = f"{time.strftime('%Y-%m-%d_%H%M', time.localtime(it['time']))}_{os.path.basename(f)}"
                while base in used:
                    base = "_" + base
                used.add(base)
                z.write(f, base)
        info(self, f"Сохранено файлов: {len(files)}.")

    def _a_clean_old(self):
        from PySide6.QtWidgets import QInputDialog
        d, ok = QInputDialog.getInt(self, core.APP_NAME, "Удалить записи старше (дней):", 90, 7, 3650)
        if not ok:
            return
        t0 = time.time() - d * 86400
        ids = [it["id"] for it in jobs.archive_items() if it.get("time", 0) < t0]
        if not ids:
            info(self, "Старых записей нет.")
        elif ask(self, f"Удалить из архива записей: {len(ids)}? Исходные файлы не затрагиваются."):
            jobs.archive_delete(ids)
            self.fill_archive()

    def _a_reprint(self):
        it = self._cur()
        if it:
            self.actions["reprint"](it)


def reprint(item, parent, open_files):
    """Печать из архива: копия листов — сразу с прежними настройками; исходный файл — через «Быструю печать»."""
    pdf = item.get("pdf")
    if pdf and os.path.exists(pdf):
        n, render, doc = jobs.pdf_renderer(pdf)
        o = jobs.dict_to_opts(item.get("opts") or {}) if item.get("opts") else core.PrintOptions()
        o.no_archive = True
        o.duplex = False
        copies, ok = QInputDialog.getInt(parent, "Напечатать снова", f"«{item['title']}» — {n} л.\nСколько копий?",
                                         int(o.copies or 1), 1, 99)
        if not ok:
            return
        o.copies = copies
        dlg = progress_dialog(parent, "Печать…", n)
        core.print_pages(n, render, o, parent, lambda a, b: dlg.setValue(a))
        dlg.close()
        return
    f = jobs.archive_file(item)
    if f:
        open_files([f])
    else:
        warn(parent, "Файл больше не существует.")


# =================================================================== поиск команд Ctrl+K
class CommandPalette(QDialog):
    def __init__(self, parent, commands):
        """commands: список (название, подсказка, ключевые слова, функция)."""
        super().__init__(parent)
        self.setWindowTitle("Поиск команд")
        self.setWindowFlag(Qt.FramelessWindowHint)
        self.setObjectName("Palette")
        self.commands = commands
        self.resize(620, 440)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        self.ed = QLineEdit()
        self.ed.setPlaceholderText("Что сделать? Например: наклейки, 2 на лист, скан, буфер, перевод…")
        self.ed.setMinimumHeight(40)
        f = self.ed.font()
        f.setPointSizeF(f.pointSizeF() + 2)
        self.ed.setFont(f)
        self.ed.textChanged.connect(self.filter)
        self.ed.installEventFilter(self)
        lay.addWidget(self.ed)
        self.list = QListWidget()
        self.list.itemActivated.connect(self.run)
        self.list.itemClicked.connect(self.run)
        lay.addWidget(self.list, 1)
        lay.addWidget(label("↑↓ — выбрать · Enter — выполнить · Esc — закрыть", "Hint"))
        self.filter("")
        if parent:
            g = parent.geometry()
            self.move(g.x() + (g.width() - self.width()) // 2, g.y() + 90)

    def eventFilter(self, obj, e):
        from PySide6.QtCore import QEvent
        if obj is self.ed and e.type() == QEvent.KeyPress:
            k = e.key()
            if k in (Qt.Key_Down, Qt.Key_Up):
                r = self.list.currentRow() + (1 if k == Qt.Key_Down else -1)
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, r)))
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                if self.list.currentItem():
                    self.run(self.list.currentItem())
                return True
        return super().eventFilter(obj, e)

    def filter(self, text):
        words = [w for w in text.lower().replace("ё", "е").split() if w]
        self.list.clear()
        scored = []
        for n, (title, hint, kw, fn) in enumerate(self.commands):
            hay = f"{title} {hint} {kw}".lower().replace("ё", "е")
            if all(w in hay for w in words):
                score = sum(3 if w in title.lower() else 1 for w in words) - n * 0.001
                scored.append((score, n))
        scored.sort(reverse=True)
        for _, n in scored[:60]:
            title, hint, kw, fn = self.commands[n]
            w = QListWidgetItem(f"{title}" + (f"   —   {hint}" if hint else ""))
            w.setData(Qt.UserRole, n)
            self.list.addItem(w)
        if self.list.count():
            self.list.setCurrentRow(0)

    def run(self, w):
        n = w.data(Qt.UserRole)
        self.accept()
        QTimer.singleShot(0, self.commands[n][3])


# =================================================================== печать из буфера обмена
class ClipboardDialog(QDialog):
    def __init__(self, parent, open_files):
        super().__init__(parent)
        self.setWindowTitle("Печать из буфера обмена")
        self.resize(720, 620)
        self.open_files = open_files
        self.kind = None
        self.img = None
        self.text = ""
        md = QGuiApplication.clipboard().mimeData()
        lay = QHBoxLayout(self)
        self.pv = SheetPreview()
        lay.addWidget(self.pv, 1)
        side = QVBoxLayout()
        self.what = label("", "H2")
        side.addWidget(self.what)
        self.fit = Seg(["Вписать", "Во весь лист"], 0)
        self.fit.changed.connect(self.refresh)
        side.addWidget(field("Размер", self.fit))
        self.gray = toggle("Чёрно-белая")
        self.gray.toggled.connect(self.refresh)
        side.addWidget(self.gray)
        self.copies = spin(1, 1, 99)
        side.addWidget(field("Копии", self.copies))
        side.addStretch(1)
        q = button("В очередь")
        q.clicked.connect(lambda: self.go(True))
        pr = button("Печать", primary=True, icon_name="printer")
        pr.clicked.connect(lambda: self.go(False))
        side.addWidget(hbox(q, pr))
        sw = QWidget()
        sw.setLayout(side)
        sw.setFixedWidth(220)
        lay.addWidget(sw)

        files = [u.toLocalFile() for u in md.urls() if u.isLocalFile()] if md.hasUrls() else []
        if files:
            self.kind = "files"
        elif md.hasImage():
            img = QImage(md.imageData())
            if not img.isNull():
                self.kind, self.img = "img", img
        if self.kind is None and md.hasText() and md.text().strip():
            self.kind, self.text = "text", md.text()
            import re as _re
            t = self.text.strip()
            if _re.fullmatch(r"https?://\S+", t):
                self.kind, self.url = "url", t
            elif md.hasHtml() and _re.search(r"<(h[1-6]|ul|ol|table|b|strong|li)\b", md.html(), _re.I):
                self.kind, self.html = "html", md.html()
                self.fmt = toggle("С оформлением (заголовки, списки, таблицы)", True)
                self.fmt.toggled.connect(self.refresh)
                side.insertWidget(1, self.fmt)
        self.files = files
        self.refresh()

    def valid(self):
        return self.kind is not None

    def html_pages(self):
        if getattr(self, "_hp", None) is None:
            from . import convert
            import re as _re
            body = _re.sub(r"(?is).*?<body[^>]*>|</body>.*", "", self.html)
            body = _re.sub(r"(?is)<!--.*?-->", "", body)
            body = _re.sub(r'(?i)\s(style|class)="[^"]*"', "", body)
            out = convert.tmp_pdf("clipboard.html")
            from PySide6.QtWidgets import QApplication
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                convert.html_to_pdf(convert.wrap_html(body), out)
            finally:
                QApplication.restoreOverrideCursor()
            self._hp = jobs.pdf_renderer(out)
        return self._hp

    def formatted(self):
        return self.kind == "html" and self.fmt.isChecked()

    def render(self, i, dpi):
        if self.formatted():
            return self.html_pages()[1](i, dpi)
        if self.kind == "img":
            land = self.img.width() > self.img.height()
            sheet = core.new_sheet("A4", land, dpi)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            m = 0 if self.fit.index() == 1 else core.mm2px(core.settings()["margin_mm"], dpi)
            core.draw_image_in(p, self.img, QRectF(m, m, sheet.width() - 2 * m, sheet.height() - 2 * m),
                               "fit" if self.fit.index() == 0 else "fill")
            p.end()
            return sheet
        return self._tr(i, dpi)

    def refresh(self, *a):
        if self.kind == "img":
            self.what.setText(f"Картинка {self.img.width()}×{self.img.height()}")
            self.n = 1
        elif self.formatted():
            self.n = self.html_pages()[0]
            self.what.setText(f"Текст с оформлением · {self.n} стр.")
        elif self.kind in ("text", "html"):
            self.n, self._tr = core.text_to_sheets(self.text, "A4")
            self.what.setText(f"Текст · {len(self.text)} симв. · {self.n} стр.")
        elif self.kind == "url":
            self.what.setText("Ссылка на веб-страницу")
            self.pv.set_image(None)
            return
        elif self.kind == "files":
            self.what.setText(f"Файлов: {len(self.files)}")
            self.pv.set_image(None)
            return
        else:
            self.what.setText("Буфер обмена пуст")
            return
        img = self.render(0, 40)
        if self.gray.isChecked():
            img = core.to_gray(img)
        self.pv.set_image(img, "лист 1")

    def go(self, to_queue):
        if self.kind == "files":
            self.accept()
            self.open_files(self.files)
            return
        if not self.kind:
            return
        if self.kind == "url":
            self.accept()
            mw = self.parent()
            mw.go("docs")
            mw.page["docs"].open_url(self.url)
            return
        o = core.PrintOptions(paper="A4", landscape=bool(self.kind == "img" and self.img.width() > self.img.height()),
                              copies=self.copies.value(), gray=self.gray.isChecked(),
                              kind="photo" if self.kind == "img" else ("doc" if self.formatted() else "text"),
                              title="Из буфера: " + ("картинка" if self.kind == "img" else self.text.strip()[:50]),
                              text=self.text)
        if to_queue:
            with jobs.capture_mode():
                core.print_pages(self.n, self.render, o, self)
            self.accept()
            return
        if core.print_pages(self.n, self.render, o, self):
            self.accept()
