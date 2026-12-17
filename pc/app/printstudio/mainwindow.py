"""Главное окно PrintStudio."""
import os, sys
from PySide6.QtCore import Qt, QTimer, QSize, QAbstractNativeEventFilter
from PySide6.QtGui import QKeySequence, QShortcut, QIcon, QPixmap, QPainter, QColor
from PySide6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QStackedWidget, QPushButton,
                               QButtonGroup, QLabel, QApplication, QMessageBox, QMenu, QInputDialog)

from . import core, jobs
from .widgets import label, hbox, vbox, button, snapshot, crossfade, collect_state, apply_state, info, warn, ask
from .pages_photo import QuickPage, PhotoPage, CollagePage, PHOTO_LAYOUTS
from .pages_docs import DocsPage
from .editor import EditorPage
from .scan import ScanPage
from .pages_study import StudyPage
from .pages_art import ArtPage
from .pages_remote import RemotePage
from .pages_misc import AIPage, PrinterPage, SettingsPage, InkWidget
from . import fx, icons3d, extras
from .pages_draw import DrawPage
from .pages_home import HomePage, ArchivePage, CommandPalette, ClipboardDialog, reprint

NAV = [("home", "Главная"), ("quick", "Быстрая печать"), ("photo", "Фото"), ("collage", "Коллажи"),
       ("docs", "Документы и PDF"), ("edit", "Редактор PDF"), ("scan", "Сканер и копия"), ("study", "Учёба"), ("art", "Творчество"), ("draw", "Рисование"), ("ai", "Текст и ИИ"), ("remote", "Удалённая печать"),
       ("archive", "Очередь и архив"), ("printer", "Принтер"), ("settings", "Настройки")]
KEYS = [k for k, _ in NAV]
PRESET_PAGES = ("quick", "photo", "collage", "docs", "scan", "study")
QUEUE_PAGES = ("quick", "photo", "collage", "docs", "study", "art", "draw")
HOTKEY_ID = 0x5053


def app_icon():
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(core.palette()["accent"]))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(0, 0, 64, 64, 16, 16)
    p.drawPixmap(12, 12, core.icon("printer", "white", 20).pixmap(40, 40))
    p.end()
    return QIcon(pm)


class HotkeyFilter(QAbstractNativeEventFilter):
    """Глобальная клавиша Ctrl+Alt+P (Windows): печать из буфера обмена из любой программы."""

    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, etype, message):
        try:
            if etype in (b"windows_generic_MSG", "windows_generic_MSG"):
                import ctypes.wintypes
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == 0x0312 and msg.wParam == HOTKEY_ID:
                    QTimer.singleShot(0, self.callback)
                    return True, 0
        except Exception:
            pass
        return False, 0


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{core.APP_NAME} — Canon G3470")
        self.resize(1360, 880)
        self.setMinimumSize(1120, 720)
        self.setAcceptDrops(True)

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------- боковое меню
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setAttribute(Qt.WA_StyledBackground, True)
        side.setFixedWidth(220)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 14, 12, 12)
        sl.setSpacing(2)
        self.logo = QLabel()
        brand = QWidget()
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(6, 0, 0, 10)
        bl.addWidget(self.logo)
        bl.addWidget(label(f"<b>{core.APP_NAME}</b><br><span style='font-size:8pt'>Canon PIXMA G3470</span>", "Brand"))
        bl.addStretch(1)
        sl.addWidget(brand)
        self.nav_group = QButtonGroup(self)
        self.nav_buttons = {}
        for i, (key, name) in enumerate(NAV):
            b = QPushButton("  " + name)
            b.setObjectName("Nav")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIconSize(QSize(18, 18))
            b.setToolTip(name + (f"  (Ctrl+{i})" if 0 < i < 10 else ""))
            self.nav_group.addButton(b, i)
            self.nav_buttons[key] = b
            if key == "printer":
                sl.addStretch(1)
                self.ink_mini = InkWidget(compact=True)
                self.ink_mini.setFixedHeight(40)
                self.ink_mini.setToolTip("Уровень чернил по данным принтера — подробнее в разделе «Принтер»")
                self.ink_side = vbox(label("Чернила", "Muted"), self.ink_mini, spacing=2)
                sl.addWidget(self.ink_side)
                sl.addSpacing(6)
            sl.addWidget(b)
        self.nav_group.idClicked.connect(self.go)
        self.nav_ind = fx.NavIndicator(side)
        self.side = side
        root.addWidget(side)
        fx.install(QApplication.instance())

        # ---------- шапка
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        header = QWidget()
        header.setObjectName("Header")
        header.setAttribute(Qt.WA_StyledBackground, True)
        header.setFixedHeight(58)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 0, 16, 0)
        hl.setSpacing(6)
        self.title_lbl = label("", "Title")
        hl.addWidget(self.title_lbl)
        hl.addStretch(1)

        def hb(text, tip, fn):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedHeight(34)
            b.clicked.connect(fn)
            hl.addWidget(b)
            return b
        self.search_b = hb("  Поиск   Ctrl+K", "Найти любую функцию", self.open_palette)
        self.preset_b = hb("  Пресеты", "Сохранить или применить набор настроек этого раздела", self.preset_menu)
        self.queue_b = hb("  В очередь", "Добавить задание в очередь вместо печати (Ctrl+Shift+P)", self.add_to_queue)
        self.phone_b = hb("  С телефона", "Принять фото со смартфона по Wi-Fi (QR-код)", self.open_phone)
        hl.addSpacing(4)
        self.chip = label("", "Chip")
        self.chip.setFixedHeight(30)
        self.chip.setCursor(Qt.PointingHandCursor)
        self.chip.mousePressEvent = lambda e: self.go("printer")
        hl.addWidget(self.chip)
        self.theme_b = QPushButton()
        self.theme_b.setFixedSize(36, 36)
        self.theme_b.setToolTip("Светлая / тёмная тема")
        self.theme_b.setCursor(Qt.PointingHandCursor)
        self.theme_b.clicked.connect(self.toggle_theme)
        hl.addWidget(self.theme_b)
        right.addWidget(header)

        # ---------- страницы
        acts = {
            "photo": lambda: self.go("photo"), "docs": lambda: self.go("docs"),
            "scan": lambda: self.scan_mode(0), "copy": lambda: self.scan_mode(1),
            "phone": self.open_phone, "clipboard": self.print_clipboard,
            "ocr": lambda: self.go("ai"), "queue": lambda: self.open_archive(0),
            "archive": lambda: self.open_archive(1), "open_files": self.route_files,
            "reprint_last": lambda: self.reprint_last(),
            "labels": lambda: self.open_labels(),
            "lessons": lambda: self.open_lessons(),
            "signs": lambda: self.open_signs(),
            "preset": self.apply_preset, "reprint": lambda it: reprint(it, self, self.route_files),
        }
        self.stack = QStackedWidget()
        self.page = {
            "home": HomePage(acts), "quick": QuickPage(), "photo": PhotoPage(), "collage": CollagePage(),
            "docs": DocsPage(open_in_editor=self.open_in_editor),
            "edit": EditorPage(send_to_print=self.send_to_docs),
            "scan": ScanPage(open_in_editor=self.open_in_editor), "study": StudyPage(), "art": ArtPage(send_to_photo=self.send_to_photo), "draw": DrawPage(), "ai": AIPage(),
            "remote": RemotePage(open_phone=self.open_phone),
            "archive": ArchivePage(acts),
            "printer": PrinterPage(on_printer_changed=self.update_status),
            "settings": SettingsPage(apply_theme=self.apply_theme),
        }
        self.pages = [self.page[k] for k in KEYS]
        for p in self.pages:
            self.stack.addWidget(p)
        right.addWidget(self.stack, 1)
        rw = QWidget()
        rw.setLayout(right)
        root.addWidget(rw, 1)

        # ---------- горячие клавиши
        for i in range(1, 10):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda i=i: self.go(i))
        QShortcut(QKeySequence("Ctrl+0"), self, activated=lambda: self.go("home"))
        QShortcut(QKeySequence("Ctrl+P"), self, activated=lambda: self.current().do_print())
        QShortcut(QKeySequence("Ctrl+Shift+P"), self, activated=self.add_to_queue)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        QShortcut(QKeySequence("Ctrl+Shift+V"), self, activated=self.print_clipboard)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.open_current)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_current)
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=self.undo_current)

        jobs.bus.queueChanged.connect(self.update_queue_badge)
        from . import inklevel
        inklevel.bus.changed.connect(self.ink_changed)
        QTimer.singleShot(2500, lambda: inklevel.refresh(core.guess_printer()))
        self.ink_timer = QTimer(self)
        self.ink_timer.timeout.connect(lambda: inklevel.refresh(core.guess_printer()))
        self.ink_timer.start(20 * 60 * 1000)
        self.apply_theme()
        self.go("home")
        try:
            g = core.settings().get("win_geom")
            if g:
                from PySide6.QtCore import QByteArray
                self.restoreGeometry(QByteArray.fromBase64(g.encode()))
        except Exception:
            core.log_error("win_geom")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_status)
        self.timer.start(6000)
        self.update_status()
        self.update_queue_badge()
        QTimer.singleShot(500, self.register_hotkey)
        self.page["scan"].send_to_photo = self.send_to_photo
        self.page["settings"].set_nav(NAV, self.apply_nav)
        self.apply_nav()
        QTimer.singleShot(800, self.start_remote)

    # ---------- навигация
    def current(self):
        return self.stack.currentWidget()

    def current_key(self):
        return KEYS[self.stack.currentIndex()]

    def draw_tab(self, i, kind=None):
        self.go("draw")
        pg = self.page["draw"]
        pg.tab.set_index(i)
        pg.switch(i)
        if kind:
            pg.anatomy.kind.setCurrentIndex(pg.anatomy.kind.findData(kind))

    def apply_nav(self):
        """Скрытые в Настройках разделы убираются из меню и плиток главной."""
        hidden = set(core.settings().get("hidden_pages") or []) - {"home", "settings"}
        for k, b in self.nav_buttons.items():
            b.setVisible(k not in hidden)
        try:
            self.page["home"].apply_hidden(hidden)
        except Exception:
            core.log_error("apply_hidden")
        QTimer.singleShot(0, self.nav_ind.resnap)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self.nav_ind.resnap)

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.nav_ind.resnap)
        QTimer.singleShot(120, self.nav_ind.resnap)

    def go(self, i):
        if isinstance(i, str):
            i = KEYS.index(i)
        prev = self.stack.currentIndex()
        changed = prev != i
        old = snapshot(self.stack) if changed and self.stack.isVisible() else None
        self.stack.setCurrentIndex(i)
        self.nav_group.button(i).setChecked(True)
        try:
            self.hist_record(KEYS[i])
            self.setWindowTitle(f"{core.APP_NAME} — {dict(NAV)[KEYS[i]]}")
            core.settings()["last_page"] = KEYS[i]
        except Exception:
            pass
        self.nav_ind.move_to(self.nav_group.button(i), animate=changed)
        page = self.pages[i]
        self.title_lbl.setText(page.title)
        key = KEYS[i]
        self.preset_b.setVisible(key in PRESET_PAGES)
        self.queue_b.setVisible(key in QUEUE_PAGES)
        try:
            page.on_show()
        except Exception:
            core.log_error("on_show")
        if changed and old is not None:
            if fx.on():
                fx.slide(self.stack, old, i - prev)
                fx.play("page")
            else:
                crossfade(self.stack, old, 160)
        self.ink_mini.update()

    def scan_mode(self, m):
        self.go("scan")
        try:
            self.page["scan"].mode.set_index(m)
            self.page["scan"].mode.changed.emit(m)
        except Exception:
            pass

    def open_archive(self, tab):
        self.go("archive")
        self.page["archive"].show_tab(tab)

    def open_current(self):
        p = self.current()
        for name in ("open_dialog", "add_dialog", "attach"):
            if hasattr(p, name):
                getattr(p, name)()
                return
        from .widgets import open_files, ALL_FILTER
        f = open_files(self, "Открыть", ALL_FILTER)
        if f:
            self.route_files(f)

    def save_current(self):
        p = self.current()
        if isinstance(p, EditorPage):
            p.save()
        elif hasattr(p, "save_pdf"):
            p.save_pdf()

    def undo_current(self):
        p = self.current()
        if isinstance(p, EditorPage):
            p.do_undo()

    def open_in_editor(self, doc, name):
        self.page["edit"].set_document(doc, name)
        self.go("edit")

    def send_to_docs(self, doc, name):
        self.page["docs"].set_document(doc, name)
        self.go("docs")

    # ---------- очередь, пресеты, поиск, буфер
    def add_to_queue(self):
        key = self.current_key()
        if key not in QUEUE_PAGES:
            info(self, "В очередь можно добавлять из разделов «Быстрая печать», «Фото», «Коллажи», «Документы».")
            return
        before = len(jobs.queue())
        with jobs.capture_mode():
            self.current().do_print()
        if len(jobs.queue()) > before:
            self.statusBar().showMessage(f"Добавлено в очередь. Заданий: {len(jobs.queue())}", 5000)

    def update_queue_badge(self):
        n = len(jobs.queue())
        self.nav_buttons["archive"].setText("  Очередь и архив" + (f"  ({n})" if n else ""))
        self.queue_b.setText("  В очередь" + (f" · {n}" if n else ""))
        try:
            if self.tray:
                self.tray.setToolTip(f"{core.APP_NAME} — " + (f"в очереди заданий: {n}" if n else "очередь пуста"))
        except Exception:
            pass

    def preset_menu(self):
        key = self.current_key()
        m = QMenu(self)
        mine = [p for p in core.settings().get("presets", []) if p["page"] == key]
        for pr in mine:
            m.addAction(core.icon("star", core.palette()["accent"]), pr["name"],
                        lambda pr=pr: self.apply_preset(pr))
        if mine:
            m.addSeparator()
        m.addAction("Сохранить текущие настройки как пресет…", self.save_preset)
        if mine:
            dm = m.addMenu("Удалить пресет")
            for pr in mine:
                dm.addAction(pr["name"], lambda pr=pr: self.delete_preset(pr))
        m.exec(self.preset_b.mapToGlobal(self.preset_b.rect().bottomLeft()))

    def save_preset(self):
        key = self.current_key()
        name, ok = QInputDialog.getText(self, "Новый пресет",
                                        "Название (например: «Фото 10×15 глянец», «Учебник 2 на лист ч/б»):")
        if not ok or not name.strip():
            return
        pres = [p for p in core.settings().get("presets", []) if p["name"] != name.strip()]
        pres.append({"name": name.strip(), "page": key, "state": collect_state(self.current())})
        core.settings()["presets"] = pres
        self.statusBar().showMessage(f"Пресет «{name.strip()}» сохранён", 4000)

    def delete_preset(self, pr):
        core.settings()["presets"] = [p for p in core.settings().get("presets", []) if p["name"] != pr["name"]]

    def apply_preset(self, pr):
        if not pr:
            return
        self.go(pr["page"])
        apply_state(self.page[pr["page"]], pr["state"])
        self.statusBar().showMessage(f"Применён пресет «{pr['name']}»", 4000)

    def commands(self):
        c = []
        for i, (k, name) in enumerate(NAV):
            c.append((name, "раздел", k, lambda i=i: self.go(i)))
        c += [
            ("Печать из буфера обмена", "Ctrl+Alt+P", "буфер вставить скопировать clipboard", self.print_clipboard),
            ("Фото с телефона", "QR-код", "телефон смартфон google фото галерея wifi", self.open_phone),
            ("Добавить в очередь", "Ctrl+Shift+P", "очередь потом", self.add_to_queue),
            ("Печатать очередь", "", "очередь печать все", lambda: self.open_archive(0)),
            ("Архив распечаток и сканов", "поиск", "история найти архив", lambda: self.open_archive(1)),
            ("Сканировать в PDF", "", "скан сканер pdf", lambda: self.scan_mode(0)),
            ("Сделать копию", "", "копия ксерокс копировать", lambda: self.scan_mode(1)),
            ("Копия удостоверения", "обе стороны на A4", "паспорт удостоверение id", lambda: self.scan_mode(2)),
            ("Распознать текст с фото / PDF", "без интернета", "ocr распознать текст", lambda: self.go("ai")),
            ("Перевести RU ↔ EN", "без интернета", "перевод translate английский", lambda: self.go("ai")),
            ("Проверить орфографию", "", "ошибки орфография", lambda: self.go("ai")),
            ("Двусторонняя печать", "мастер", "дуплекс две стороны оборот", lambda: self.go("docs")),
            ("Пробный лист двусторонней печати", "понять, как класть бумагу", "дуплекс тест проба",
             lambda: jobs.duplex_test(self)),
            ("Буклет", "брошюра A5", "буклет брошюра", lambda: self.go("docs")),
            ("2 страницы на листе", "экономия бумаги", "2 на лист две", lambda: self.go("docs")),
            ("Режим экономии вкл/выкл", "чернила", "эко экономия чернила",
             lambda: (core.settings().__setitem__("eco", not core.settings().get("eco", False)),
                      self.page["home"].refresh(),
                      self.statusBar().showMessage("Экономия: " + ("вкл" if core.settings()["eco"] else "выкл"), 3000))),
            ("Тёмная / светлая тема", "", "тема ночь цвет", self.toggle_theme),
            ("Повторить последнюю печать", "Ctrl+R", "повтор снова ещё раз последнее", lambda: self.reprint_last()),
            ("Справка и горячие клавиши", "F1", "справка помощь клавиши горячие",
             lambda: extras.HelpDialog(self).exec()),
            ("Открыть папку данных", "настройки, журнал", "папка данные журнал лог",
             lambda: extras.open_folder(core.data_dir())),
            ("Печать папки или ZIP-архива", "быстрая печать", "папка архив zip пакет",
             lambda: (self.go("quick"), self.page["quick"].add_folder())),
            ("Отчёт о расходах (CSV)", "принтер", "отчёт расходы статистика csv цена",
             lambda: (self.go("printer"), self.page["printer"].report_csv())),
            ("Сохранить настройки в файл", "резервная копия", "резервная копия настройки бэкап экспорт",
             lambda: (self.go("settings"), self.page["settings"].backup_save())),
            ("Шаблоны для уроков", "словарь, карточки, ЭКГ, Корнелл", "урок словарь карточки экг конспект корнелл майнд пропись",
             lambda: self.open_lessons()),
            ("Мои подписи и печати", "для документов", "подпись печать штамп", lambda: self.open_signs()),
            ("Просмотр книжкой", "разворот за разворотом", "книжка брошюра разворот буклет",
             lambda: (self.go("docs"), self.page["docs"].show_book())),
            ("Конверты и этикетки", "адрес, наклейки на лист A4", "конверт этикетка наклейка адрес стикер",
             lambda: self.open_labels()),
            ("Назад по разделам", "Alt+←", "назад история", lambda: self.nav_back()),
            ("Открыть файлы…", "Ctrl+O", "открыть файл", self.open_current),
            ("Редактировать PDF", "текст, подпись, таблица", "редактор подпись править", lambda: self.go("edit")),
            ("Тестовая страница цветов", "проверка сопел", "тест сопла полосы", lambda: self.go("printer")),
            ("Офлайн-переводчик: установить", "настройки", "модель скачать", lambda: self.go("settings")),
            ("Напечатать веб-страницу", "без рекламы", "сайт ссылка статья url интернет html урок",
             lambda: (self.go("docs"), self.page["docs"].open_url())),
            ("Инструменты PDF", "сжать, пароль, водяной знак, номера", "сжать уменьшить пароль защита водяной номера",
             lambda: (self.go("docs"), self.page["docs"].pdf_tools())),
            ("Флешкарты", "учёба", "карточки флешкарты слова запоминание", lambda: self.study_tab(0)),
            ("Тест / рабочий лист от ИИ", "учёба", "тест вопросы экзамен рабочий лист", lambda: self.study_tab(1)),
            ("Планер на неделю", "шаблоны", "планер ежедневник неделя", lambda: self.study_tab(2, "week")),
            ("Календарь на месяц", "шаблоны", "календарь месяц", lambda: self.study_tab(2, "month")),
            ("Трекер привычек", "шаблоны", "трекер привычки", lambda: self.study_tab(2, "habits")),
            ("Лист в клетку / линейку / точку", "шаблоны", "клетка линейка точка тетрадь бумага разлинов",
             lambda: self.study_tab(2, "grid")),
            ("Конспект по Корнеллу", "шаблоны", "конспект корнелл заметки", lambda: self.study_tab(2, "cornell")),
            ("Дневник практики рисования", "шаблоны", "рисование скетч практика", lambda: self.study_tab(2, "study")),
            ("Манекены в позах", "анатомия", "манекен позы фигура анатомия наброски", lambda: self.draw_tab(0, "mannequin")),
            ("Пропорции фигуры в головах", "анатомия", "пропорции головы канон фигура рост", lambda: self.draw_tab(0, "proportions")),
            ("Голова: построение", "метод Лумиса", "голова лумис портрет лицо построение", lambda: self.draw_tab(0, "head")),
            ("Череп: схема", "анатомия", "череп кости портрет", lambda: self.draw_tab(0, "skull")),
            ("Кисти рук: построение", "анатомия", "кисти руки пальцы ладонь", lambda: self.draw_tab(0, "hands")),
            ("Стопы: построение", "анатомия", "стопы ноги ступня", lambda: self.draw_tab(0, "feet")),
            ("Скетчбук A5 из листов A4", "тетрадь для сшивки", "скетчбук тетрадь блокнот брошюра сшить", lambda: self.draw_tab(2)),
            ("Зин из рисунков", "брошюра A5", "зин журнал брошюра рисунки", lambda: (self.draw_tab(2), self.page["draw"].sketch.mode.set_index(1), self.page["draw"].sketch.mode_changed())),
            ("Мини-зин из одного листа", "8 страниц", "мини зин книжечка 8 страниц", lambda: (self.draw_tab(2), self.page["draw"].sketch.mode.set_index(2), self.page["draw"].sketch.mode_changed())),
            ("Открытки и принты", "паспарту, подпись, метки реза", "открытка принт паспарту подпись метки реза", lambda: self.draw_tab(3)),
            ("Примерить раму", "работа на стене", "рама стена примерка интерьер", lambda: (self.draw_tab(3), self.page["draw"].prints.view.set_index(1), self.page["draw"].prints.changed())),
            ("План занятий рисованием", "от ИИ", "план занятия уроки рисование программа задание", lambda: self.draw_tab(1)),
            ("Наклейки", "с контуром и белой каймой", "наклейки стикеры этикетки", lambda: self.art_tab(3)),
            ("Постер из листов A4", "склейка", "постер плакат большой несколько листов", lambda: self.art_tab(0)),
            ("Контур с фото", "для перевода рисунка", "контур линии обводка перевод", lambda: self.art_tab(1)),
            ("Раскраска из фото", "", "раскраска", lambda: self.art_tab(1, 2)),
            ("Тональные зоны (нотан)", "светотень", "нотан тон светотень зоны", lambda: self.art_tab(1, 3)),
            ("Сетка для перерисовки", "по клеткам", "сетка клетки перерисовка", lambda: self.art_tab(1, 4)),
            ("Перспективная сетка", "1–3 точки схода", "перспектива точки схода", lambda: self.art_tab(2)),
            ("Пропорции фигуры и лица", "практика", "пропорции фигура лицо голова анатомия", lambda: self.art_tab(2)),
            ("Удалить фон с фото", "без интернета", "фон вырезать удалить прозрачный", lambda: self.art_tab(4)),
            ("Увеличить фото для печати", "", "увеличить разрешение размер апскейл", lambda: self.art_tab(4)),
            ("Удалённая печать", "телефон, папка, Google Диск, Telegram", "удалённо телеграм бот google диск папка",
             lambda: self.go("remote")),
            ("Telegram-бот для печати", "", "телеграм telegram бот", lambda: self.go("remote")),
            ("Несколько фото на стекле", "вырезать и выровнять", "несколько фото сканер стекло нарезка",
             lambda: (self.scan_mode(0), self.page["scan"].scan_multi())),
            ("Документ с фото телефона", "как скан", "документ фото телефон выровнять скан",
             lambda: (self.scan_mode(0), self.page["scan"].doc_from_photo())),
            ("Реставрация старого фото", "пыль, цвет", "реставрация старое фото восстановить", lambda: self.art_tab(4)),
            ("Картинка от ИИ", "Nano Banana", "нарисуй сгенерировать картинка ии", lambda: self.art_tab(5)),
            ("Цвет под бумагу", "калибровка, тестовая таблица", "цвет калибровка профиль icc бледно темно",
             self.color_dialog),
        ]
        for k, t, _ in PHOTO_LAYOUTS:
            c.append((f"Шаблон фото: {t}", "фото на A4", "шаблон фото лист " + k, lambda k=k: self.photo_layout(k)))
        for pr in core.settings().get("presets", []):
            c.append((f"Пресет: {pr['name']}", "", "пресет", lambda pr=pr: self.apply_preset(pr)))
        return c

    def photo_layout(self, k):
        self.go("photo")
        cb = self.page["photo"].layout_cb
        i = cb.findData(k)
        if i >= 0:
            cb.setCurrentIndex(i)

    def open_palette(self):
        CommandPalette(self, self.commands()).exec()

    def art_tab(self, i, mode=None):
        self.go("art")
        p = self.page["art"]
        p.tab.set_index(i)
        p.switch(i)
        if mode is not None:
            p.contour.mode.set_index(mode)
            p.contour.mode_changed(mode)

    def color_dialog(self):
        from .color import ColorDialog
        ColorDialog(self).exec()

    def send_to_photo(self, paths):
        self.go("photo")
        self.page["photo"].accept_files(paths)

    def start_remote(self):
        from . import remote, phone
        hub = remote.hub()
        hub.openFiles.connect(self.route_files)
        hub.logChanged.connect(lambda: self.statusBar().showMessage(
            "Удалённая печать: " + (core.settings().get("remote_log") or [""])[0], 8000))
        srv = phone.server()
        if not getattr(self, "_phone_hooked", False):
            srv.bridge.received.connect(self.phone_received, Qt.QueuedConnection)
            self._phone_hooked = True
        srv.bridge.job.connect(self.phone_job, Qt.QueuedConnection)
        srv.bridge.command.connect(self.phone_command, Qt.QueuedConnection)
        srv.bridge.jobs.connect(self.phone_jobs, Qt.QueuedConnection)
        srv.bridge.stored.connect(self.phone_stored, Qt.QueuedConnection)
        srv.bridge.pair.connect(self.phone_pair, Qt.QueuedConnection)
        if core.settings().get("phone_always"):
            try:
                srv.start()
            except Exception:
                core.log_error("phone start")
            QTimer.singleShot(1500, self.check_firewall)
        try:
            remote.services().start_all()
        except Exception:
            core.log_error("remote start")
        self.setup_tray()

    def check_firewall(self):
        """Один раз: если Windows не пускает телефон к программе — предложить исправить."""
        if os.name != "nt" or core.settings().get("netfix_asked"):
            return
        from . import netfix
        try:
            pub = any(c == "Public" for _n, c, _a in netfix.profiles())
            if netfix.rule_ok() and not pub:
                return
        except Exception:
            return
        core.settings()["netfix_asked"] = True
        r = QMessageBox.question(self, "Подключение телефона",
                                 "Чтобы приложение PrintStudio на телефоне находило этот компьютер, нужно разрешить "
                                 "программу в брандмауэре Windows" + (" и отметить домашнюю сеть как частную" if pub else "") +
                                 ".\n\nСделать это сейчас? Windows попросит подтверждение администратора.")
        if r == QMessageBox.Yes:
            if netfix.fix():
                self.statusBar().showMessage("Готово: телефон теперь может найти компьютер", 10000)

    def phone_command(self, intent):
        import json
        from . import remote
        it = json.loads(intent)
        if it.get("action") == "queue_remove":            # телефон убрал задания из очереди
            for jid in it.get("ids", []):
                jobs.queue_remove(jid)
            self.statusBar().showMessage(f"Телефон убрал из очереди: {len(it.get('ids', []))}", 6000)
            return
        if it.get("action") == "reprint_id":              # «Напечатать снова» из истории на телефоне
            self.phone_reprint(it.get("id"), int(it.get("copies") or 1))
            return
        remote.hub().command(it, "Телефон (голос)",
                             lambda msg: self.statusBar().showMessage("Голосовая команда: " + msg.replace("\n", " · "), 8000))

    def phone_reprint(self, aid, copies):
        from .base import archive_item
        item = archive_item(aid)
        if not item:
            return
        pdf = item.get("pdf")
        if pdf and os.path.exists(pdf):
            n, render, doc = jobs.pdf_renderer(pdf)
            o = jobs.dict_to_opts(item.get("opts") or {}) if item.get("opts") else core.PrintOptions()
            o.no_archive = True
            o.duplex = False
            o.copies = max(1, copies)
            core.print_pages(n, render, o, None)
            self.statusBar().showMessage(f"Телефон: напечатано снова — {item.get('title', '')}", 8000)
            return
        f = jobs.archive_file(item)
        if f:
            from . import remote
            remote.hub().submit([f], {"action": "print", "copies": copies}, "Телефон")

    def phone_job(self, path, opts):
        import json
        from . import remote
        try:
            o = json.loads(opts) if opts else {}
        except Exception:
            o = {}
        remote.hub().submit([path], o, "Телефон")

    def setup_tray(self):
        from PySide6.QtWidgets import QSystemTrayIcon, QMenu
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            return
        self.tray = QSystemTrayIcon(self.windowIcon() if not self.windowIcon().isNull() else core.icon("printer"), self)
        self.tray.setToolTip(f"{core.APP_NAME} — удалённая печать работает")
        m = QMenu()
        m.addAction("Открыть PrintStudio", self.show_from_tray)
        m.addAction("Печать из буфера обмена", self.print_clipboard)
        m.addAction("Повторить последнюю печать", lambda: (self.show_from_tray(), self.reprint_last()))
        m.addAction("Очередь печати", lambda: (self.show_from_tray(), self.open_archive(0)))
        m.addSeparator()
        m.addAction("Выход", self.quit_app)
        self.tray.setContextMenu(m)
        self.tray.activated.connect(lambda r: self.show_from_tray() if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def show_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self._really_quit = True
        self.close()
        from PySide6.QtWidgets import QApplication
        QApplication.quit()

    def study_tab(self, i, tpl=None):
        self.go("study")
        p = self.page["study"]
        p.tab.set_index(i)
        p.switch(i)
        if tpl:
            k = p.p_kind.findData(tpl)
            if k >= 0:
                p.p_kind.setCurrentIndex(k)

    def open_lessons(self):
        from .lessons import LessonsDialog
        LessonsDialog(self).exec()

    def open_signs(self):
        from .stamps import SignLibrary
        SignLibrary(self).exec()

    def open_labels(self):
        from .labels import LabelsDialog
        LabelsDialog(self).exec()

    def print_clipboard(self):
        self.showNormal() if self.isMinimized() else None
        self.raise_()
        self.activateWindow()
        d = ClipboardDialog(self, self.route_files)
        if not d.valid():
            info(self, "В буфере обмена нет картинки, текста или файлов.\nСкопируйте что-нибудь (Ctrl+C) и повторите.")
            return
        d.exec()

    def register_hotkey(self):
        if not core.IS_WIN:
            return
        try:
            import ctypes
            ok = ctypes.windll.user32.RegisterHotKey(int(self.winId()), HOTKEY_ID, 0x0002 | 0x0001 | 0x4000, ord("P"))
            if ok:
                self._hk = HotkeyFilter(self.print_clipboard)
                QApplication.instance().installNativeEventFilter(self._hk)
        except Exception:
            core.log_error("hotkey")

    # ---------- телефон
    def open_phone(self):
        from . import phone
        srv = phone.server()
        if not getattr(self, "_phone_hooked", False):
            srv.bridge.received.connect(self.phone_received, Qt.QueuedConnection)
            self._phone_hooked = True
        phone.PhoneDialog(self).exec()

    def phone_jobs(self, paths, opts):
        import json
        from . import remote
        try:
            o = json.loads(opts) if opts else {}
        except Exception:
            o = {}
        remote.hub().submit(list(paths), o, "Приложение на телефоне")

    def phone_stored(self, path):
        self.statusBar().showMessage(f"В общую базу с телефона: {os.path.basename(path)}", 6000)
        pg = self.page.get("remote")
        if pg and hasattr(pg, "base_refresh"):
            pg.base_refresh()

    def phone_pair(self, device, box, ev):
        try:
            if self.isMinimized() or not self.isVisible():
                self.showNormal()
            self.raise_()
            self.activateWindow()
            r = QMessageBox.question(self, "Подключить телефон",
                                     f"Приложение PrintStudio на устройстве «{device}» хочет подключиться к общей базе "
                                     "и печатать на этом компьютере.\n\nРазрешить?")
            box["ok"] = r == QMessageBox.Yes
            if box["ok"]:
                from . import remote
                remote.hub().log(f"Подключён телефон: {device}")
        finally:
            ev.set()

    def phone_received(self, path):
        if path.lower().endswith(".pdf"):
            self.page["docs"].accept_files([path])
        else:
            if self.current() not in (self.page["photo"], self.page["collage"]):
                self.go("photo")
            self.current().accept_files([path])
        self.statusBar().showMessage(f"Получено с телефона: {os.path.basename(path)}", 5000)

    # ---------- файлы
    def route_files(self, paths):
        paths = [p for p in paths if p and os.path.exists(p)]
        if not paths:
            return
        if any(os.path.isdir(p) or p.lower().endswith(".zip") for p in paths):   # папка или архив → пакет
            self.go("quick")
            self.page["quick"].accept_files(paths)
            return
        cur = self.current()
        if cur not in (self.page["home"], self.page["archive"]):
            try:
                if cur.accept_files(paths):
                    return
            except Exception:
                core.log_error("accept_files")
        imgs = all(p.lower().endswith(core.IMAGE_EXT) for p in paths)
        from . import convert
        pdf = len(paths) == 1 and (paths[0].lower().endswith(".pdf") or convert.needs_convert(paths[0]))
        if imgs:
            self.go("photo")
            self.page["photo"].accept_files(paths)
        elif pdf:
            self.go("docs")
            self.page["docs"].accept_files(paths)
        else:
            self.go("quick")
            self.page["quick"].accept_files(paths)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.route_files([u.toLocalFile() for u in e.mimeData().urls()])

    # ---------- тема и статус
    def apply_theme(self):
        core.apply_palette(QApplication.instance())
        QApplication.instance().setStyleSheet(core.build_qss())
        pal = core.palette()
        for key, b in self.nav_buttons.items():
            b.setIcon(icons3d.qicon(key, 18) if core.settings().get("icons3d", True) else core.icon(key, pal["text3"]))
        for b, ic in ((self.phone_b, "phone"), (self.search_b, "search"), (self.preset_b, "star"),
                      (self.queue_b, "queue")):
            b.setIcon(icons3d.qicon(ic, 18) if core.settings().get("icons3d", True) else core.icon(ic, pal["text3"]))
        self.theme_b.setIcon(core.icon("sun" if core.is_dark() else "moon"))
        self.nav_ind.update()
        extras.apply_scale()
        QTimer.singleShot(0, self.nav_ind.resnap)
        try:
            self.page["home"].restyle()
        except Exception:
            pass
        self.logo.setPixmap(app_icon().pixmap(34, 34))
        self.setWindowIcon(app_icon())
        for w in self.findChildren(QWidget):
            QWidget.update(w)
        self.update_status()
        self.ink_changed()
        extras.install(self)
        if core.settings().get("restore_page") and core.settings().get("last_page") in KEYS:
            QTimer.singleShot(0, lambda: self.go(core.settings()["last_page"]))

    def ink_changed(self):
        from . import inklevel
        has = bool(inklevel.levels())
        self.ink_side.setVisible(has)
        try:
            self.page["home"].ink_box.setVisible(has)
        except Exception:
            pass
        self.ink_mini.update()

    def toggle_theme(self):
        core.settings()["theme"] = "light" if core.is_dark() else "dark"
        core.settings()["accent"] = ""
        self.apply_theme()
        self.page["settings"].on_show()

    def update_status(self):
        text, kind = core.printer_state(core.guess_printer())
        self.chip.setText("●  " + text)
        name = {"ok": "Chip", "warn": "ChipWarn", "err": "ChipErr"}[kind]
        if self.chip.objectName() != name:
            self.chip.setObjectName(name)
            self.chip.setStyleSheet("")
            self.chip.style().unpolish(self.chip)
            self.chip.style().polish(self.chip)
        self.ink_mini.update()

    def _save_window(self):
        try:
            core.settings()["win_geom"] = bytes(self.saveGeometry().toBase64()).decode()
            core.settings().save()
        except Exception:
            pass

    def closeEvent(self, e):
        self._save_window()
        if core.settings().get("tray") and getattr(self, "tray", None) and not getattr(self, "_really_quit", False):
            e.ignore()
            self.hide()
            if not core.settings().get("tray_hint_shown"):
                self.tray.showMessage(core.APP_NAME, "Программа работает в трее — удалённая печать продолжается. "
                                                     "Выход: правый клик по значку → «Выход».")
                core.settings()["tray_hint_shown"] = True
            return
        ed = self.page["edit"]
        if ed.dirty and not (QMessageBox.question(self, core.APP_NAME, "В редакторе PDF есть несохранённые правки. "
                                                                       "Выйти без сохранения?") == QMessageBox.Yes):
            e.ignore()
            return
        if core.IS_WIN:
            try:
                import ctypes
                ctypes.windll.user32.UnregisterHotKey(int(self.winId()), HOTKEY_ID)
            except Exception:
                pass
        core.settings().save()
        e.accept()
