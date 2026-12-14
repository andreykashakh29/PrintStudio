"""Раздел «Удалённая печать»: телефон, папки и Google Диск, Telegram-бот, журнал."""
import os, sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFrame, QLineEdit, QListWidget,
                               QListWidgetItem, QFileDialog, QLabel)

from . import core, remote
from .pages_photo import Page
from .widgets import label, hbox, vbox, button, field, toggle, combo, spin, info, warn, ask, scroll


def panel(title, *widgets):
    f = QFrame()
    f.setObjectName("Panel")
    v = QVBoxLayout(f)
    v.setContentsMargins(18, 14, 18, 14)
    v.setSpacing(8)
    v.addWidget(label(title, "H2"))
    for w in widgets:
        if w is not None:
            v.addWidget(w)
    return f, v


AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_enabled():
    if not core.IS_WIN:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as k:
            winreg.QueryValueEx(k, "PrintStudio")
            return True
    except Exception:
        return False


def set_autostart(on):
    if not core.IS_WIN:
        return False
    import winreg
    exe = sys.executable
    launcher = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            "PrintStudio.exe")
    cmd = f'"{launcher}" --tray' if os.path.exists(launcher) else f'"{exe}" "{os.path.abspath(sys.argv[0])}" --tray'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "PrintStudio", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, "PrintStudio")
            except FileNotFoundError:
                pass
    return True


class RemotePage(Page):
    title = "Удалённая печать"

    def __init__(self, open_phone=None):
        super().__init__()
        self.open_phone = open_phone
        s = core.settings()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        root = QVBoxLayout(body)
        root.setContentsMargins(24, 16, 24, 16)
        root.setSpacing(14)
        root.addWidget(label("Печатайте из дома, с работы или с дивана: файлы с телефона, из папки на компьютере, "
                             "из Google Диска или через Telegram печатаются сами. Компьютер и принтер должны быть "
                             "включены, программа — запущена (можно свернуть в трей).", "Muted", wrap=True))

        # ---------------- телефон
        ph = button("Показать QR-код для телефона", primary=True, icon_name="phone")
        ph.clicked.connect(lambda: self.open_phone and self.open_phone())
        self.phone_print = toggle("Разрешить печать сразу с телефона", s.get("phone_print", True))
        self.phone_print.toggled.connect(lambda v: (s.__setitem__("phone_print", v), s.save()))
        self.phone_keep = toggle("Держать страницу всегда включённой", s.get("phone_always", False),
                                 "Адрес не меняется — добавьте его в закладки телефона")
        self.phone_keep.toggled.connect(self.phone_always)
        p1, _ = panel("📱 С телефона по Wi-Fi",
                      label("На странице телефона выберите: открыть в программе, напечатать сразу или в очередь; "
                            "формат (A4, 10×15, 2 или 4 на листе, документ-скан), копии, ч/б.", "Muted", wrap=True),
                      ph, self.phone_print, self.phone_keep)
        root.addWidget(p1)

        # ---------------- общая база с приложением
        from . import base
        self.base_path = label("", "Muted", wrap=True)
        self.base_count = label("", "Chip")
        bo = button("Открыть папку", icon_name="open")
        bo.clicked.connect(lambda: core.open_path(base.base_dir()))
        bc = button("Изменить…")
        bc.clicked.connect(self.base_change)
        bs = button("Положить файлы для телефона…", primary=True, icon_name="phone")
        bs.clicked.connect(self.base_send)
        bn = button("Телефон не находит компьютер?", icon_name="settings")
        bn.clicked.connect(lambda: NetDialog(self).exec())
        p0, _ = panel("🔄 Общая база с приложением для Android",
                      label("Папка на компьютере, которую видит приложение PrintStudio на телефоне: с телефона файлы "
                            "попадают в «С телефона», а то, что вы положите сюда, — сразу доступно в телефоне "
                            "(смотреть, скачать, печатать). Подключение: в приложении нажмите «Найти компьютер» "
                            "и подтвердите здесь.", "Muted", wrap=True),
                      hbox(self.base_path, None, self.base_count), hbox(bs, bo, bc, None, bn))
        root.addWidget(p0)
        self.base_refresh()

        # ---------------- папки
        self.folders = QListWidget()
        self.folders.setFixedHeight(80)
        add = button("+ Папка…")
        add.clicked.connect(self.add_folder)
        gd = button("Подключить Google Диск", icon_name="star")
        gd.clicked.connect(self.add_gdrive)
        rm = button("", icon_name="trash", tip="Убрать папку из списка")
        rm.clicked.connect(self.remove_folder)
        self.f_action = combo(remote.ACTIONS, "print")
        self.f_tpl = combo(remote.TEMPLATES, "a4")
        self.f_action.currentIndexChanged.connect(self.folder_opts)
        self.f_tpl.currentIndexChanged.connect(self.folder_opts)
        self.folders.currentRowChanged.connect(self.folder_selected)
        p2, _ = panel("📁 Папки и Google Диск",
                      label("Положите файл в папку — он напечатается и переместится в подпапку «Напечатано». "
                            "В имени файла можно написать «чб», «x2», «10x15».", "Muted", wrap=True),
                      self.folders, hbox(add, gd, None, rm),
                      hbox(field("Что делать", self.f_action), field("Как печатать фото", self.f_tpl)),
                      label("Google Диск: установите «Google Диск для компьютера», нажмите «Подключить» — "
                            "появится папка «Печать». С телефона: приложение Google Диск → «Печать» → «+» → "
                            "загрузить фото или файл.", "Hint", wrap=True))
        root.addWidget(p2)

        # ---------------- Telegram
        self.tg_token = QLineEdit(s.get("tg_token", ""))
        self.tg_token.setEchoMode(QLineEdit.Password)
        self.tg_token.setPlaceholderText("123456789:AA…")
        self.tg_on = toggle("Бот включён", s.get("tg_enabled", False))
        self.tg_on.toggled.connect(self.tg_toggle)
        self.tg_state = label(remote.services().tg_text, "Chip")
        remote.services().tgStatus.connect(self.tg_status)
        self.tg_code = label("", "H2")
        self.tg_chats = QListWidget()
        self.tg_chats.setMaximumHeight(70)
        unp = button("Отключить выбранного")
        unp.clicked.connect(self.unpair)
        self.tg_action = combo(remote.ACTIONS[:2], s.get("tg_action", "print"))
        self.tg_tpl = combo(remote.TEMPLATES, s.get("tg_template", "a4"))
        self.tg_action.currentIndexChanged.connect(lambda: (s.__setitem__("tg_action", self.tg_action.currentData()), s.save()))
        self.tg_tpl.currentIndexChanged.connect(lambda: (s.__setitem__("tg_template", self.tg_tpl.currentData()), s.save()))
        steps = label("1. В Telegram откройте <b>@BotFather</b> → /newbot → придумайте имя → скопируйте токен.<br>"
                      "2. Вставьте токен сюда и включите бота.<br>"
                      "3. Напишите своему боту код подключения (ниже). Чужие люди печатать не смогут.<br>"
                      "4. Присылайте фото, PDF, Word или ссылку. Подпись: «2 копии», «чб», «10x15», «скан».",
                      "Muted", wrap=True)
        steps.setTextFormat(Qt.RichText)
        p3, _ = panel("✈️ Telegram-бот", steps, field("Токен бота", self.tg_token),
                      hbox(self.tg_on, self.tg_state, None),
                      hbox(label("Код подключения:", "Muted"), self.tg_code, None),
                      field("Подключённые", self.tg_chats), hbox(unp, None),
                      hbox(field("Что делать", self.tg_action), field("Фото по умолчанию", self.tg_tpl)))
        root.addWidget(p3)

        # ---------------- фон и журнал
        self.autostart = toggle("Запускать вместе с Windows (в трее)", autostart_enabled())
        self.autostart.toggled.connect(self.toggle_autostart)
        self.tray = toggle("Крестик сворачивает в трей", s.get("tray", False),
                           "Удалённая печать продолжит работать; выход — правый клик по значку у часов")
        self.tray.toggled.connect(lambda v: (s.__setitem__("tray", v), s.save()))
        self.log = QListWidget()
        self.log.setFixedHeight(170)
        remote.hub().logChanged.connect(self.refresh_log)
        clr = button("Очистить журнал")
        clr.clicked.connect(lambda: (s.__setitem__("remote_log", []), s.save(), self.refresh_log()))
        p4, _ = panel("⚙️ Работа в фоне и журнал", self.autostart, self.tray, self.log, hbox(None, clr))
        root.addWidget(p4)
        root.addStretch(1)
        body.setMaximumWidth(980)
        body.setMinimumWidth(760)
        holder = QWidget()
        hl = QHBoxLayout(holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(body)
        hl.addStretch(1)
        outer.addWidget(scroll(holder))
        self.reload_folders()
        self.reload_chats()
        self.refresh_log()
        self.update_code()

    # ---------- телефон
    def base_refresh(self):
        from . import base
        d = base.base_dir()
        n = 0
        for _r, _d, fs in os.walk(d):
            n += sum(1 for f in fs if not f.startswith(".") and f not in base.SKIP)
        self.base_path.setText(d)
        self.base_count.setText(f"файлов: {n}")

    def base_change(self):
        from PySide6.QtWidgets import QFileDialog
        from . import base
        d = QFileDialog.getExistingDirectory(self, "Папка общей базы", base.base_dir())
        if d:
            core.settings()["base_dir"] = d
            self.base_refresh()

    def base_send(self):
        from PySide6.QtWidgets import QFileDialog
        from . import base
        fs, _ = QFileDialog.getOpenFileNames(self, "Файлы для телефона", os.path.expanduser("~"))
        if fs:
            out = base.add_files(fs)
            self.base_refresh()
            info(self, f"Скопировано в общую базу: {len(out)}. На телефоне — папка «{base.FROM_PC}».")

    def on_show(self):
        try:
            self.base_refresh()
        except Exception:
            pass

    def phone_always(self, v):
        s = core.settings()
        s["phone_always"] = v
        s.save()
        if v:
            from . import phone
            try:
                phone.server().start()
            except Exception:
                core.log_error("phone start")

    # ---------- папки
    def reload_folders(self):
        self.folders.blockSignals(True)
        self.folders.clear()
        names = dict(remote.ACTIONS)
        for f in core.settings().get("watch_folders", []):
            ok = os.path.isdir(f["path"])
            it = QListWidgetItem(("" if ok else "⚠ ") + f["path"] + f"   —   {names.get(f.get('action', 'print'), '')}")
            self.folders.addItem(it)
        self.folders.blockSignals(False)
        if self.folders.count():
            self.folders.setCurrentRow(0)

    def _add(self, path):
        s = core.settings()
        lst = s.setdefault("watch_folders", [])
        if any(os.path.normcase(f["path"]) == os.path.normcase(path) for f in lst):
            info(self, "Эта папка уже подключена.")
            return
        lst.append({"path": path, "action": "print", "template": "a4", "on": True, "move": True})
        s.save()
        remote.services().restart_watcher()
        self.reload_folders()

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Папка для печати", core.settings()["save_dir"] or core.default_save_dir())
        if d:
            self._add(d)

    def add_gdrive(self):
        root = remote.find_google_drive()
        if not root:
            warn(self, "Google Диск на этом компьютере не найден.\n\nУстановите «Google Диск для компьютера» "
                       "(google.com/drive/download), войдите в свой аккаунт и нажмите кнопку ещё раз.\n"
                       "Или выберите папку Google Диска вручную кнопкой «+ Папка…».")
            return
        p = os.path.join(root, "Печать")
        os.makedirs(p, exist_ok=True)
        self._add(p)
        info(self, f"Готово! Папка «Печать» в вашем Google Диске:\n{p}\n\nТеперь всё, что вы загрузите в неё "
                   "с телефона или другого компьютера, напечатается дома.")

    def remove_folder(self):
        r = self.folders.currentRow()
        lst = core.settings().get("watch_folders", [])
        if 0 <= r < len(lst):
            lst.pop(r)
            core.settings().save()
            remote.services().restart_watcher()
            self.reload_folders()

    def folder_selected(self, r):
        lst = core.settings().get("watch_folders", [])
        if 0 <= r < len(lst):
            for cb, key, dflt in ((self.f_action, "action", "print"), (self.f_tpl, "template", "a4")):
                cb.blockSignals(True)
                cb.setCurrentIndex(max(0, cb.findData(lst[r].get(key, dflt))))
                cb.blockSignals(False)

    def folder_opts(self, *a):
        r = self.folders.currentRow()
        lst = core.settings().get("watch_folders", [])
        if 0 <= r < len(lst):
            lst[r]["action"] = self.f_action.currentData()
            lst[r]["template"] = self.f_tpl.currentData()
            core.settings().save()
            self.reload_folders()
            self.folders.setCurrentRow(r)

    # ---------- Telegram
    def update_code(self):
        s = core.settings()
        self.tg_code.setText(s.get("tg_code", "") or "— включите бота —")

    def tg_toggle(self, on):
        s = core.settings()
        if on and not self.tg_token.text().strip():
            warn(self, "Сначала вставьте токен бота от @BotFather.")
            self.tg_on.setChecked(False)
            return
        s["tg_token"] = self.tg_token.text().strip()
        s["tg_enabled"] = on
        s.save()
        if on:
            remote.services().start_bot()
        else:
            remote.services().stop_bot()
        self.update_code()

    def tg_status(self, t):
        self.tg_state.setText(t)
        self.reload_chats()

    def reload_chats(self):
        self.tg_chats.clear()
        for c in core.settings().get("tg_chats", []):
            self.tg_chats.addItem(f"{c.get('name', '')}  (id {c['id']})")

    def unpair(self):
        r = self.tg_chats.currentRow()
        lst = core.settings().get("tg_chats", [])
        if 0 <= r < len(lst):
            lst.pop(r)
            core.settings().save()
            self.reload_chats()

    # ---------- фон
    def toggle_autostart(self, v):
        try:
            if not set_autostart(v):
                warn(self, "Доступно только в Windows.")
        except Exception as ex:
            warn(self, f"Не удалось: {ex}")

    def refresh_log(self):
        self.log.clear()
        for line in core.settings().get("remote_log", []):
            self.log.addItem(line)
        if not self.log.count():
            self.log.addItem("Пока ничего не печаталось удалённо.")


class NetDialog(QDialog):
    """Проверка: почему приложение на телефоне не видит компьютер, и исправление в один клик."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from . import phone
        self.setWindowTitle("Подключение телефона")
        self.setMinimumWidth(560)
        self.srv = phone.server()
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(10)
        v.addWidget(label("Подключение телефона", "H2"))
        self.box = QVBoxLayout()
        self.box.setSpacing(6)
        v.addLayout(self.box)
        self.manual = label("", "Muted", wrap=True)
        self.manual.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.manual)
        v.addWidget(label("Если всё зелёное, а телефон не находит компьютер: выключите VPN на телефоне и проверьте, что "
                          "телефон подключён к той же сети Wi-Fi, а не к гостевой (в гостевой сети роутер прячет "
                          "устройства друг от друга).", "Muted", wrap=True))
        self.fixb = button("Исправить автоматически", primary=True, icon_name="settings")
        self.fixb.clicked.connect(self.fix)
        again = button("Проверить снова", icon_name="rotate")
        again.clicked.connect(self.check)
        close = button("Закрыть")
        close.clicked.connect(self.accept)
        v.addWidget(hbox(self.fixb, again, None, close))
        self.check()

    def check(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QCursor
        from . import netfix, phone
        if core.settings().get("phone_always") and not self.srv.httpd:
            try:
                self.srv.start()
            except Exception:
                pass
        QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
        try:
            res = netfix.diagnose(self.srv)
        finally:
            QApplication.restoreOverrideCursor()
        while self.box.count():
            w = self.box.takeAt(0).widget()
            if w:
                w.deleteLater()
        bad = False
        for ok, text in res:
            mark = "✅" if ok is True else "❌" if ok is False else "•"
            bad = bad or ok is False
            self.box.addWidget(label(f"{mark}  {text}", wrap=True))
        self.fixb.setEnabled(os.name == "nt")
        ip = phone.lan_ip()
        if self.srv.httpd:
            self.manual.setText(f"Подключить вручную (в приложении: Настройки → Подключить вручную):\n"
                                f"адрес {ip}   порт {self.srv.port}   код {self.srv.token}")
        else:
            self.manual.setText("")

    def fix(self):
        from . import netfix
        if netfix.fix():
            info(self, "Готово: PrintStudio разрешена в брандмауэре, сеть отмечена как частная.\n"
                       "Теперь в приложении на телефоне нажмите «Найти компьютер».")
        else:
            warn(self, "Исправление не выполнено — нужно подтвердить запрос Windows «Разрешить этому приложению вносить "
                       "изменения?» кнопкой «Да».")
        self.check()
