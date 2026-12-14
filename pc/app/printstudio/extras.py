"""Пачка мелких улучшений 8.4: горячие клавиши, история переходов, автотема, масштаб интерфейса,
справка по клавишам, повтор последней печати, быстрые папки."""
import os, sys, time, subprocess

from PySide6.QtCore import Qt, QTimer, QEvent, QObject, QUrl
from PySide6.QtGui import QKeySequence, QShortcut, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QApplication, QDialog, QVBoxLayout, QLabel, QPushButton, QMessageBox, QFrame)

from . import core, fx

HOTKEYS = [
    ("Ctrl+1 … Ctrl+9, Ctrl+0", "Перейти в раздел по номеру / на главную"),
    ("Ctrl+K", "Поиск по разделам и действиям"),
    ("Ctrl+P", "Печать текущего задания"),
    ("Ctrl+Shift+P", "Добавить в очередь"),
    ("Ctrl+R", "Повторить последнюю печать"),
    ("Ctrl+Shift+V", "Напечатать буфер обмена"),
    ("Ctrl+O / Ctrl+S / Ctrl+Z", "Открыть / сохранить / отменить"),
    ("Alt+← / Alt+→", "Назад / вперёд по разделам (как в браузере)"),
    ("Ctrl+Shift+T", "Сменить тему оформления"),
    ("Ctrl+Shift+E", "Включить или выключить анимации"),
    ("Ctrl+, ", "Настройки"),
    ("Ctrl + колесо мыши", "Размер интерфейса (во всех разделах)"),
    ("Ctrl+Shift+A", "Закрепить окно поверх остальных (удобно перетаскивать файлы)"),
    ("F11", "Полный экран"),
    ("F1", "Эта справка"),
    ("1 … 9 на главной", "Открыть плитку по номеру"),
    ("Правая кнопка на плитке", "Перевернуть плитку: быстрые действия"),
]

SCALES = [("Мелкий", 0.9), ("Обычный", 1.0), ("Крупный", 1.12), ("Очень крупный", 1.28)]
_base_pt = {}


# ----------------------------------------------------------------- масштаб интерфейса
def apply_scale():
    app = QApplication.instance()
    f = app.font()
    if "pt" not in _base_pt:
        _base_pt["pt"] = f.pointSizeF() if f.pointSizeF() > 0 else 10.0
    k = float(core.settings().get("ui_scale", 1.0) or 1.0)
    f.setPointSizeF(round(_base_pt["pt"] * k, 1))
    app.setFont(f)


# ----------------------------------------------------------------- автотема по времени
def auto_theme_due():
    """'dark' вечером и ночью, 'light' днём; None, если автотема выключена."""
    if not core.settings().get("auto_theme", False):
        return None
    h = time.localtime().tm_hour
    return "dark" if (h >= 20 or h < 7) else "light"


# ----------------------------------------------------------------- справка по клавишам
class HelpDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Справка — горячие клавиши")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(6)
        t = QLabel(f"PrintStudio {core.APP_VERSION}")
        t.setObjectName("Title")
        lay.addWidget(t)
        sub = QLabel("Проект открыт: github.com/andreykashakh29/PrintStudio")
        sub.setObjectName("Muted")
        lay.addWidget(sub)
        lay.addSpacing(8)
        pal = core.palette()
        for keys, what in HOTKEYS:
            row = QFrame()
            from PySide6.QtWidgets import QHBoxLayout
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 2, 0, 2)
            k = QLabel(keys.strip())
            k.setMinimumWidth(190)
            k.setStyleSheet(f"font-weight:700; color:{pal['seltext']}; background:{pal['sel']}; "
                            "border-radius:6px; padding:3px 8px;")
            w = QLabel(what)
            w.setWordWrap(True)
            h.addWidget(k)
            h.addWidget(w, 1)
            lay.addWidget(row)
        lay.addSpacing(8)
        b = QPushButton("Закрыть")
        b.setObjectName("Primary")
        b.clicked.connect(self.accept)
        lay.addWidget(b, 0, Qt.AlignRight)


# ----------------------------------------------------------------- события окна
class _Keys(QObject):
    """Мышь «назад/вперёд», Ctrl+колесо — масштаб, цифры на главной — плитки."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win

    def eventFilter(self, obj, e):
        t = e.type()
        try:
            if t == QEvent.MouseButtonPress and e.button() in (Qt.BackButton, Qt.ForwardButton) \
                    and self.win.isActiveWindow():
                self.win.nav_back() if e.button() == Qt.BackButton else self.win.nav_forward()
                return True
            if t == QEvent.Wheel and (e.modifiers() & Qt.ControlModifier) and self.win.isActiveWindow() \
                    and not isinstance(obj, QApplication):
                from PySide6.QtWidgets import QAbstractScrollArea
                if isinstance(obj, QObject) and obj.inherits("QWidget") and self.win.isAncestorOf(obj):
                    step = 1 if e.angleDelta().y() > 0 else -1
                    cur = float(core.settings().get("ui_scale", 1.0))
                    vals = [v for _, v in SCALES]
                    i = min(range(len(vals)), key=lambda j: abs(vals[j] - cur))
                    i = max(0, min(len(vals) - 1, i + step))
                    if vals[i] != cur:
                        core.settings()["ui_scale"] = vals[i]
                        apply_scale()
                        self.win.statusBar_msg(f"Размер интерфейса: {SCALES[i][0]}")
                    return True
            if t == QEvent.KeyPress and self.win.current() is self.win.page.get("home") \
                    and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
                fw = QApplication.focusWidget()
                from PySide6.QtWidgets import QLineEdit, QTextEdit
                if not isinstance(fw, (QLineEdit, QTextEdit)) and Qt.Key_1 <= e.key() <= Qt.Key_9:
                    tiles = list(self.win.page["home"].tiles.values())
                    n = e.key() - Qt.Key_1
                    if n < len(tiles) and tiles[n].isVisible():
                        tiles[n].clicked.emit()
                        return True
        except Exception:
            core.log_error("extras.eventFilter")
        return False


# ----------------------------------------------------------------- установка
def install(win):
    win._hist, win._hist_i, win._hist_lock = [], -1, False

    def sc(keys, fn):
        QShortcut(QKeySequence(keys), win, activated=fn)

    # история переходов
    def nav_back():
        if win._hist_i > 0:
            win._hist_i -= 1
            _goto(win._hist[win._hist_i])

    def nav_forward():
        if win._hist_i < len(win._hist) - 1:
            win._hist_i += 1
            _goto(win._hist[win._hist_i])

    def _goto(key):
        win._hist_lock = True
        try:
            win.go(key)
        finally:
            win._hist_lock = False

    def record(key):
        if win._hist_lock:
            return
        if win._hist and win._hist[win._hist_i] == key:
            return
        win._hist = win._hist[:win._hist_i + 1] + [key]
        win._hist_i = len(win._hist) - 1
        if len(win._hist) > 60:
            win._hist = win._hist[-60:]
            win._hist_i = len(win._hist) - 1

    win.nav_back, win.nav_forward, win.hist_record = nav_back, nav_forward, record
    sc("Alt+Left", nav_back)
    sc("Alt+Right", nav_forward)

    def msg(text):
        try:
            win.title_lbl.setToolTip(text)
            win.statusBar().showMessage(text, 2500)
        except Exception:
            pass
    win.statusBar_msg = msg

    # окно и вид
    def fullscreen():
        win.showNormal() if win.isFullScreen() else win.showFullScreen()
    sc("F11", fullscreen)

    def cycle_theme():
        keys = [k for k, _ in core.THEME_NAMES]
        cur = core.settings()["theme"]
        nxt = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0]
        core.settings()["theme"] = nxt
        core.settings()["accent"] = ""
        win.apply_theme()
        msg("Тема: " + dict(core.THEME_NAMES)[nxt])
    sc("Ctrl+Shift+T", cycle_theme)

    def toggle_fx():
        v = not core.settings().get("effects", True)
        core.settings()["effects"] = v
        core.settings().save()
        msg("Анимации " + ("включены" if v else "выключены"))
    sc("Ctrl+Shift+E", toggle_fx)
    sc("Ctrl+,", lambda: win.go("settings"))

    def on_top():
        v = not bool(win.windowFlags() & Qt.WindowStaysOnTopHint)
        geo = win.saveGeometry()
        win.setWindowFlag(Qt.WindowStaysOnTopHint, v)
        win.show()
        win.restoreGeometry(geo)
        msg("Окно закреплено поверх других" if v else "Закрепление снято")
    sc("Ctrl+Shift+A", on_top)
    sc("F1", lambda: HelpDialog(win).exec())

    # повтор последней печати
    def reprint_last():
        from . import jobs
        for it in jobs.archive_items():
            if it.get("kind") == "print" and (it.get("pdf") or it.get("source")):
                try:
                    win.page["home"].actions["reprint"](it)
                except Exception:
                    core.log_error("reprint_last")
                return
        msg("Пока нечего повторять — в архиве нет печати")
    sc("Ctrl+R", reprint_last)
    win.reprint_last = reprint_last

    # фильтр событий
    win._keys = _Keys(win)
    QApplication.instance().installEventFilter(win._keys)

    # автотема раз в 10 минут
    def tick():
        want = auto_theme_due()
        if want and core.settings()["theme"] != want and core.settings()["theme"] in ("light", "dark"):
            core.settings()["theme"] = want
            win.apply_theme()
    win._auto = QTimer(win)
    win._auto.timeout.connect(tick)
    win._auto.start(10 * 60 * 1000)
    QTimer.singleShot(800, tick)

    # подсказки у пунктов меню
    for i, (key, b) in enumerate(win.nav_buttons.items()):
        n = (i + 1) % 10 if i < 9 else None
        base = b.toolTip() or b.text().strip()
        if n is not None and i < 9:
            b.setToolTip(f"{base}  ·  Ctrl+{i + 1}")
        elif key == "home":
            b.setToolTip(f"{base}  ·  Ctrl+0")

    apply_scale()


def open_folder(path):
    os.makedirs(path, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))
