"""PrintStudio — общие функции: настройки, тема, печать, учёт чернил, макеты листов."""
import os, sys, json, io, re, math, time, traceback

from PySide6.QtCore import Qt, QRectF, QSizeF, QMarginsF, QByteArray, QPointF, QSize
from PySide6.QtGui import (QImage, QPainter, QColor, QPageSize, QPageLayout, QFont, QIcon,
                           QPixmap, QPainterPath, QPen, QTextDocument)
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo, QPrintDialog
from PySide6.QtWidgets import QMessageBox, QApplication

IS_WIN = sys.platform.startswith("win")
APP_NAME = "PrintStudio"
APP_VERSION = "8.7"

# ----------------------------------------------------------------- пути и настройки
def data_dir():
    base = os.environ.get("APPDATA") if IS_WIN else os.path.expanduser("~/.config")
    d = os.path.join(base or os.path.expanduser("~"), APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def default_save_dir():
    d = os.path.join(os.path.expanduser("~"), "Documents", "PrintStudio")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = os.path.expanduser("~")
    return d


DEFAULTS = {
    "theme": "light",            # light | dark | aquarelle | graphite | sakura
    "accent": "",                # пусто — цвет темы
    "printer_ip": "",            # IP принтера для чтения уровня чернил (пусто — найти самому)
    "ink_dev": {},               # последний ответ принтера об уровне чернил
    "confirm_sheets": 20,        # спрашивать подтверждение, если листов больше (0 — не спрашивать)
    "win_geom": "",              # размер и положение окна
    "sheet_cost": 0,             # цена одного листа для отчёта о расходах
    "ui_scale": 1.0,             # размер интерфейса
    "auto_theme": False,         # тёмная тема вечером, светлая днём
    "restore_page": False,       # открывать на последнем разделе
    "last_page": "home",
    "effects": True,             # 3D-анимации плиток, переходы страниц
    "icons3d": True,             # объёмные иконки
    "bg_anim": True,             # живой фон на главной
    "sounds": True,              # тихие звуки интерфейса
    "printer": "",
    "paper": "A4",
    "save_dir": "",
    "driver_dialog": False,
    "margin_mm": 5.0,
    "ai_provider": "gemini",
    "ai_keys": {"gemini": "", "openai": "", "deepseek": "", "claude": "", "kimi": ""},
    "ai_models": {"gemini": "gemini-3.8-flash", "openai": "gpt-4o-mini", "deepseek": "deepseek-chat",
                  "claude": "claude-haiku-5-5", "kimi": "moonshot-v1-8k-vision-preview"},
    "ink": {"K": 100.0, "C": 100.0, "M": 100.0, "Y": 100.0},
    "stats": {"sheets": 0, "photos": 0, "scans": 0, "copies": 0},
    "scan_dpi": 300,
    "recent": [],
    "eco": True,                 # экономия для документов (фото не трогаем)
    "eco_draft": True,           # в экономии — черновое качество драйвера
    "page_check": True,          # проверять пустые и тёмные страницы перед печатью
    "hidden_pages": [],          # скрытые разделы меню
    "paper_auto": True,          # выставлять тип бумаги в драйвере Canon
    "base_dir": "",              # общая база с телефоном (пусто — Документы/PrintStudio/Общая база)
}


class Settings:
    def __init__(self):
        self.path = os.path.join(data_dir(), "settings.json")
        self.data = json.loads(json.dumps(DEFAULTS))
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            for k, v in saved.items():
                if isinstance(v, dict) and isinstance(self.data.get(k), dict):
                    self.data[k].update(v)
                else:
                    self.data[k] = v
        except Exception:
            pass
        if not self.data.get("v76"):        # 7.6: экономия для документов включена по умолчанию
            self.data["v76"] = True
            self.data["eco"] = True
        if not self.data.get("v79"):        # 7.9: приложение на телефоне — сервер всегда включён
            self.data["v79"] = True
            self.data["phone_always"] = True
        if not self.data.get("v84"):        # 8.4: уважать системную настройку «отключить анимации»
            self.data["v84"] = True
            try:
                if os.name == "nt":
                    import ctypes
                    on = ctypes.c_int(1)
                    if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0) and not on.value:
                        self.data["effects"] = False
            except Exception:
                pass
        if not self.data.get("v80"):        # 8.0: темы со своим акцентом
            self.data["v80"] = True
            if self.data.get("accent") == "#2F6FED":
                self.data["accent"] = ""
        if not self.data.get("save_dir"):
            self.data["save_dir"] = default_save_dir()
        # переход со старых версий: снятые с поддержки и ошибочно введённые модели Gemini
        gm = (self.data.get("ai_models") or {}).get("gemini", "")
        if gm in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash", "") or " " in gm.strip():
            self.data["ai_models"]["gemini"] = DEFAULTS["ai_models"]["gemini"]

    def __getitem__(self, k):
        return self.data.get(k)

    def __setitem__(self, k, v):
        self.data[k] = v
        self.save()

    def get(self, k, default=None):
        return self.data.get(k, default)

    def setdefault(self, k, default):
        return self.data.setdefault(k, default)

    def save(self):
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except Exception:
            log_error("save settings")

    def add_recent(self, path):
        r = [p for p in self.data.get("recent", []) if p != path]
        r.insert(0, path)
        self.data["recent"] = r[:12]
        self.save()


SETTINGS = None


def settings():
    global SETTINGS
    if SETTINGS is None:
        SETTINGS = Settings()
    return SETTINGS


def log_error(where=""):
    try:
        with open(os.path.join(data_dir(), "error.log"), "a", encoding="utf-8") as f:
            f.write(f"\n--- {time.ctime()} {where}\n{traceback.format_exc()}")
    except Exception:
        pass


# ----------------------------------------------------------------- тема
_LIGHT_STATE = dict(ok_bg="#E7F6EC", ok="#16723A", warn_bg="#FFF4D6", warn="#8A5A00", err_bg="#FDE8E8", err="#B42318")
_DARK_STATE = dict(ok_bg="#173322", ok="#7FDCA0", warn_bg="#3A2E10", warn="#F2C46B", err_bg="#3C1A1A", err="#FF9B91")
PALETTES = {
    "light": dict(bg="#F4F6FA", panel="#FFFFFF", panel2="#F0F2F6", border="#E3E7EE", border2="#D5DAE3",
                  text="#16181D", text2="#5B6372", text3="#3A404C", sel="#E8EFFE", seltext="#1F4FB8",
                  canvas="#E4E8EF", input="#FFFFFF", accent_def="#2F6FED", dark=False, **_LIGHT_STATE),
    "dark": dict(bg="#121419", panel="#1A1D24", panel2="#22262F", border="#2A2E38", border2="#343947",
                 text="#E8EAF0", text2="#9AA1B0", text3="#C3C8D3", sel="#22314F", seltext="#B8CEFF",
                 canvas="#0D0F13", input="#22262F", accent_def="#4C82F7", dark=True, **_DARK_STATE),
    "aquarelle": dict(bg="#EDF5F6", panel="#FBFEFE", panel2="#E4F0F1", border="#D3E4E7", border2="#BFD5D9",
                      text="#132429", text2="#55707A", text3="#2D4950", sel="#D9EFF0", seltext="#0B6670",
                      canvas="#D9E7EA", input="#FFFFFF", accent_def="#1C98A5", dark=False, **_LIGHT_STATE),
    "graphite": dict(bg="#161719", panel="#1E1F22", panel2="#292A2E", border="#2D2F33", border2="#3A3C42",
                     text="#ECECEE", text2="#9B9EA5", text3="#C8CACF", sel="#34363C", seltext="#FFD9A0",
                     canvas="#0F1012", input="#292A2E", accent_def="#E8A33D", dark=True, **_DARK_STATE),
    "sakura": dict(bg="#FBF2F5", panel="#FFFFFF", panel2="#F8E8EE", border="#F0DCE3", border2="#E5C9D3",
                   text="#2A1A20", text2="#7A5B66", text3="#4D3440", sel="#FBE1E9", seltext="#AE2F5D",
                   canvas="#F0E1E7", input="#FFFFFF", accent_def="#DE5580", dark=False, **_LIGHT_STATE),
}
THEME_NAMES = [("light", "Светлая"), ("dark", "Тёмная"), ("aquarelle", "Акварель"), ("graphite", "Графит"),
               ("sakura", "Сакура")]


def is_dark():
    return PALETTES.get(settings()["theme"], PALETTES["light"])["dark"]


def palette():
    p = dict(PALETTES.get(settings()["theme"], PALETTES["light"]))
    p["accent"] = settings()["accent"] or p["accent_def"]
    c = QColor(p["accent"])
    p["accent_hover"] = c.darker(115).name()
    return p


def apply_palette(app):
    from PySide6.QtGui import QPalette
    p = palette()
    pal = QPalette()
    for role, key in ((QPalette.Window, "bg"), (QPalette.Base, "input"), (QPalette.AlternateBase, "panel2"),
                      (QPalette.Button, "panel"), (QPalette.Text, "text"), (QPalette.WindowText, "text"),
                      (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "panel"), (QPalette.ToolTipText, "text"),
                      (QPalette.PlaceholderText, "text2"), (QPalette.Highlight, "accent")):
        pal.setColor(role, QColor(p[key]))
    pal.setColor(QPalette.HighlightedText, QColor("white"))
    app.setPalette(pal)


def _arrow_png(color, up):
    """Маленькая стрелка для кнопок счётчика (файл создаётся один раз на цвет)."""
    d = os.path.join(data_dir(), "arrows")
    os.makedirs(d, exist_ok=True)
    fn = os.path.join(d, f"{'up' if up else 'dn'}_{color.lstrip('#')}.png")
    if not os.path.exists(fn):
        from PySide6.QtGui import QPixmap, QPainter, QPolygonF
        from PySide6.QtCore import QPointF
        pm = QPixmap(20, 20)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        pts = [(4, 13), (10, 6), (16, 13)] if up else [(4, 7), (10, 14), (16, 7)]
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        p.end()
        pm.save(fn)
    return fn.replace("\\", "/")


def build_qss():
    p = palette()
    return f"""
    QWidget {{ color: {p['text']}; font-family: 'Segoe UI', 'Inter', sans-serif; font-size: 10pt; }}
    QMainWindow, QDialog, QMessageBox, QStackedWidget {{ background: {p['bg']}; }}
    QToolTip {{ background: {p['panel']}; color: {p['text']}; border: 1px solid {p['border2']}; padding: 4px; }}
    #Sidebar, #Header, #Panel, #RightPanel {{ background: {p['panel']}; }}
    #Sidebar {{ border-right: 1px solid {p['border']}; }}
    #Header {{ border-bottom: 1px solid {p['border']}; }}
    #RightPanel {{ border-left: 1px solid {p['border']}; }}
    #Panel {{ border: 1px solid {p['border']}; border-radius: 10px; }}
    #Canvas {{ background: {p['canvas']}; border: none; }}
    QLabel {{ background: transparent; }}
    QLabel#Title {{ font-size: 15pt; font-weight: 700; }}
    QLabel#Hero {{ font-size: 22pt; font-weight: 700; }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 1px solid {p['accent']}; }}
    QComboBox:hover, QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {p['border2']}; }}
    QPushButton:focus {{ border: 1px solid {p['accent']}; }}
    QListWidget::item:hover:!selected {{ background: {p['panel2']}; }}
    QTabBar::tab:hover:!selected {{ color: {p['text']}; }}
    QCheckBox:focus {{ color: {p['seltext']}; }}
    QLabel#H2 {{ font-size: 11pt; font-weight: 700; }}
    QLabel#Muted {{ color: {p['text2']}; }}
    QLabel#Brand {{ font-size: 12pt; font-weight: 700; }}
    QLabel#Chip {{ background: {p['ok_bg']}; color: {p['ok']}; border-radius: 12px; padding: 4px 12px; font-weight: 600; }}
    QLabel#ChipWarn {{ background: {p['warn_bg']}; color: {p['warn']}; border-radius: 12px; padding: 4px 12px; font-weight: 600; }}
    QLabel#ChipErr {{ background: {p['err_bg']}; color: {p['err']}; border-radius: 12px; padding: 4px 12px; font-weight: 600; }}
    QLabel#Hint {{ background: {p['panel2']}; border-radius: 8px; padding: 10px; color: {p['text3']}; }}
    QDialog#Palette {{ background: {p['panel']}; border: 1px solid {p['border2']}; border-radius: 12px; }}
    QPushButton#Nav {{ text-align: left; padding: 9px 12px; border: none; border-radius: 8px; background: transparent; color: {p['text3']}; }}
    QPushButton#Nav:hover {{ background: {p['panel2']}; }}
    QSpinBox, QDoubleSpinBox {{ min-height: 20px; padding-right: 22px; }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 20px; border: none; background: transparent; margin: 2px 2px 0 0; }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 20px; border: none; background: transparent; margin: 0 2px 2px 0; }}
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover, QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: {p['panel2']}; border-radius: 4px; }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({_arrow_png(p['text2'], True)}); width: 10px; height: 10px; }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({_arrow_png(p['text2'], False)}); width: 10px; height: 10px; }}
    QPushButton#Nav:checked {{ background: transparent; color: {p['seltext']}; font-weight: 600; }}
    QPushButton {{ background: {p['panel']}; border: 1px solid {p['border2']}; border-radius: 8px; padding: 7px 14px; color: {p['text']}; }}
    QPushButton:hover {{ background: {p['panel2']}; }}
    QPushButton:disabled {{ color: {p['text2']}; }}
    QPushButton#Primary {{ background: {p['accent']}; color: white; border: none; font-weight: 600; padding: 10px 18px; }}
    QPushButton#Primary:hover {{ background: {p['accent_hover']}; }}
    QPushButton#Primary:disabled {{ background: {p['border2']}; }}
    QPushButton#Seg {{ border: none; border-radius: 6px; background: transparent; padding: 6px 4px; }}
    QPushButton#Seg:checked {{ background: {p['panel']}; font-weight: 600; border: 1px solid {p['border2']}; }}
    QPushButton#Tool {{ border: none; border-radius: 7px; background: transparent; padding: 6px 10px; color: {p['text3']}; }}
    QPushButton#Tool:hover {{ background: {p['panel2']}; }}
    QPushButton#Tool:checked {{ background: {p['sel']}; color: {p['seltext']}; font-weight: 600; }}
    QPushButton#Big {{ padding: 18px; font-size: 11pt; font-weight: 600; border-radius: 12px; text-align: left; }}
    QFrame#SegBox {{ background: {p['panel2']}; border-radius: 9px; }}
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {p['input']}; border: 1px solid {p['border2']}; border-radius: 7px; padding: 5px 8px; color: {p['text']}; selection-background-color: {p['accent']}; }}
    QComboBox QAbstractItemView {{ background: {p['panel']}; color: {p['text']}; selection-background-color: {p['sel']}; selection-color: {p['seltext']}; }}
    QComboBox::drop-down {{ border: none; width: 22px; }}
    QCheckBox {{ background: transparent; spacing: 8px; }}
    QCheckBox::indicator {{ width: 34px; height: 18px; border-radius: 9px; background: {p['border2']}; }}
    QCheckBox::indicator:checked {{ background: {p['accent']}; }}
    QListWidget {{ background: transparent; border: none; outline: none; }}
    QListWidget::item {{ border-radius: 8px; padding: 4px; color: {p['text']}; }}
    QListWidget::item:selected {{ background: {p['sel']}; color: {p['seltext']}; }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; }}
    QScrollBar::handle:vertical {{ background: {p['border2']}; border-radius: 5px; min-height: 30px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; }}
    QScrollBar::handle:horizontal {{ background: {p['border2']}; border-radius: 5px; min-width: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QProgressBar {{ background: {p['panel2']}; border: none; border-radius: 5px; height: 10px; text-align: center; color: transparent; }}
    QProgressBar::chunk {{ background: {p['accent']}; border-radius: 5px; }}
    QSlider::groove:horizontal {{ height: 4px; background: {p['border2']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {p['accent']}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
    QMenu {{ background: {p['panel']}; border: 1px solid {p['border2']}; padding: 4px; }}
    QMenu::item {{ padding: 6px 18px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {p['sel']}; color: {p['seltext']}; }}
    QTabWidget::pane {{ border: none; }}
    QTabBar::tab {{ background: transparent; padding: 8px 14px; color: {p['text2']}; }}
    QTabBar::tab:selected {{ color: {p['text']}; border-bottom: 2px solid {p['accent']}; font-weight: 600; }}
    QGraphicsView {{ border: none; }}
    """


# ----------------------------------------------------------------- иконки
ICONS = {
    "mail": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3.5 6.5L12 13l8.5-6.5"/>',
    "remote": '<path d="M5 12.5a10 10 0 0 1 14 0"/><path d="M8.5 15.5a5 5 0 0 1 7 0"/><circle cx="12" cy="19" r="1.2"/><path d="M2 9a14.5 14.5 0 0 1 20 0"/>',
    "draw": '<path d="M3 21l3.5-1 11-11-2.5-2.5-11 11z"/><path d="M14 5.5l2.5 2.5M16 3.5l4.5 4.5-1.5 1.5L14.5 5z"/><path d="M3 21c2-3 5-3 7-2"/>',
    "art": '<path d="M12 3a9 9 0 1 0 0 18c1.5 0 2-1 2-2s-1-1.5-1-2.5 1-2 2.5-2H18a3 3 0 0 0 3-3c0-4.5-4-8.5-9-8.5z"/><circle cx="7.5" cy="11" r="1.2"/><circle cx="10.5" cy="7" r="1.2"/><circle cx="15" cy="7.5" r="1.2"/>',
    "color": '<circle cx="9" cy="9" r="5"/><circle cx="15" cy="9" r="5"/><circle cx="12" cy="14.5" r="5"/>',
    "study": '<path d="M2 8l10-5 10 5-10 5z"/><path d="M6 10.5V16c0 1.5 3 3 6 3s6-1.5 6-3v-5.5"/><path d="M22 8v6"/>',
    "web": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18"/>',
    "tools": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4z"/>',
    "home": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h5v-6h4v6h5V10"/>',
    "clip": '<rect x="6" y="4" width="12" height="17" rx="2"/><path d="M9 4h6v3H9z"/><path d="M9 12h6M9 16h4"/>',
    "queue": '<path d="M4 6h16M4 12h16M4 18h10"/><path d="M18 16l3 2-3 2z"/>',
    "archive": '<rect x="3" y="4" width="18" height="5" rx="1"/><path d="M5 9v11h14V9M10 13h4"/>',
    "star": '<path d="M12 3l2.8 5.7 6.2.9-4.5 4.4 1.1 6.2L12 17.3 6.4 20.2l1.1-6.2L3 9.6l6.2-.9z"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
    "leaf": '<path d="M5 19c0-9 6-14 15-14 0 9-5 15-14 15"/><path d="M5 19l7-7"/>',
    "phone": '<rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M11 18h2"/>',
    "quick": '<path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>',
    "photo": '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/>',
    "collage": '<rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/>',
    "docs": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8M10 9H8"/>',
    "edit": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "scan": '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M7 12h10"/>',
    "ai": '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
    "printer": '<path d="M6 9V3h12v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M7 14h10v7H7z"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "moon": '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
    "add": '<path d="M12 5v14M5 12h14"/>',
    "open": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "save": '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><path d="M17 21v-8H7v8M7 3v5h8"/>',
    "trash": '<path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/>',
    "rotate": '<path d="M21 2v6h-6"/><path d="M21 13a9 9 0 1 1-3-7.7L21 8"/>',
    "up": '<path d="M12 19V5M5 12l7-7 7 7"/>',
    "down": '<path d="M12 5v14M19 12l-7 7-7-7"/>',
    "left": '<path d="M15 18l-6-6 6-6"/>',
    "right": '<path d="M9 18l6-6-6-6"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    "copy": '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "zoomin": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M11 8v6M8 11h6"/>',
    "zoomout": '<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3M8 11h6"/>',
}


def icon(name, color=None, size=20):
    from PySide6.QtSvg import QSvgRenderer
    color = color or palette()["text3"]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS.get(name, "")}</svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    r.render(p)
    p.end()
    return QIcon(pm)


# ----------------------------------------------------------------- бумага
PAPERS = [
    ("A4", "A4 (210×297)", QPageSize.A4),
    ("A5", "A5 (148×210)", QPageSize.A5),
    ("A6", "A6 (105×148)", QPageSize.A6),
    ("10x15", "Фото 10×15", None),
    ("13x18", "Фото 13×18", None),
    ("Letter", "Letter", QPageSize.Letter),
    ("B5", "B5 (182×257)", QPageSize.B5),
    ("Env", "Конверт DL", QPageSize.DLE),
]
CUSTOM_MM = {"10x15": (101.6, 152.4), "13x18": (127.0, 177.8)}


def paper_size_mm(key):
    if key in CUSTOM_MM:
        return CUSTOM_MM[key]
    for k, _, pid in PAPERS:
        if k == key and pid is not None:
            s = QPageSize(pid).size(QPageSize.Millimeter)
            return (s.width(), s.height())
    return (210.0, 297.0)


def qpagesize(key):
    if key in CUSTOM_MM:
        w, h = CUSTOM_MM[key]
        return QPageSize(QSizeF(w, h), QPageSize.Millimeter, key)
    for k, _, pid in PAPERS:
        if k == key and pid is not None:
            return QPageSize(pid)
    return QPageSize(QPageSize.A4)


MEDIA = ["Обычная бумага", "Фотобумага глянцевая", "Фотобумага матовая", "Плотная / открытки", "Конверт"]
QUALITY = {"Черновик": 150, "Стандарт": 300, "Высокое": 600}


def mm2px(mm, dpi):
    return mm / 25.4 * dpi


def new_sheet(paper_key, landscape=False, dpi=150, bg="white"):
    w, h = paper_size_mm(paper_key)
    if landscape:
        w, h = h, w
    img = QImage(max(1, int(round(mm2px(w, dpi)))), max(1, int(round(mm2px(h, dpi)))), QImage.Format_RGB32)
    img.fill(QColor(bg))
    return img


# ----------------------------------------------------------------- изображения
def load_image(path, enhance=False):
    """Загружает фото с учётом поворота EXIF, возвращает QImage."""
    from PIL import Image, ImageOps, ImageEnhance
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    im = im.convert("RGB")
    if enhance:
        im = enhance_pil(im)
    return pil_to_qimage(im)


def enhance_pil(im):
    from PIL import ImageOps, ImageEnhance
    im = ImageOps.autocontrast(im, cutoff=0.5)
    im = ImageEnhance.Color(im).enhance(1.12)
    im = ImageEnhance.Sharpness(im).enhance(1.25)
    return im


def pil_to_qimage(im):
    if im.mode in ("RGBA", "LA", "PA"):
        im = im.convert("RGBA")
        data = im.tobytes("raw", "RGBA")
        return QImage(data, im.width, im.height, im.width * 4, QImage.Format_RGBA8888).copy()
    im = im.convert("RGB")
    data = im.tobytes("raw", "RGB")
    q = QImage(data, im.width, im.height, im.width * 3, QImage.Format_RGB888)
    return q.copy()


def qimage_to_pil(q):
    from PIL import Image
    q = q.convertToFormat(QImage.Format_RGB888)
    w, h = q.width(), q.height()
    bpl = q.bytesPerLine()
    raw = bytes(q.constBits())[: bpl * h]
    return Image.frombuffer("RGB", (w, h), raw, "raw", "RGB", bpl, 1).copy()


def qimage_png_bytes(q):
    from PySide6.QtCore import QBuffer, QIODevice
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    q.save(buf, "PNG")
    return bytes(ba)


def qimage_jpg_bytes(q, quality=88):
    from PySide6.QtCore import QBuffer, QIODevice
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    q.convertToFormat(QImage.Format_RGB888).save(buf, "JPG", quality)
    return bytes(ba)


def draw_image_in(painter, img, rect, mode="fill", radius=0.0, rotate_to_fit=True):
    """Рисует img в rect: fill — заполнить с обрезкой, fit — вписать целиком."""
    if img is None or img.isNull() or rect.width() < 1 or rect.height() < 1:
        return
    if rotate_to_fit and ((img.width() > img.height()) != (rect.width() > rect.height())) \
            and abs(img.width() - img.height()) > 0.05 * max(img.width(), img.height()) \
            and abs(rect.width() - rect.height()) > 0.05 * max(rect.width(), rect.height()):
        from PySide6.QtGui import QTransform
        img = img.transformed(QTransform().rotate(90), Qt.SmoothTransformation)
    iw, ih = img.width(), img.height()
    painter.save()
    if radius > 0:
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.setClipPath(path)
    if mode == "fill":
        s = max(rect.width() / iw, rect.height() / ih)
        sw, sh = rect.width() / s, rect.height() / s
        src = QRectF((iw - sw) / 2, (ih - sh) / 2, sw, sh)
        painter.drawImage(rect, img, src)
    else:
        s = min(rect.width() / iw, rect.height() / ih)
        w, h = iw * s, ih * s
        tgt = QRectF(rect.x() + (rect.width() - w) / 2, rect.y() + (rect.height() - h) / 2, w, h)
        painter.drawImage(tgt, img)
    painter.restore()


def to_gray(img):
    return img.convertToFormat(QImage.Format_Grayscale8).convertToFormat(QImage.Format_RGB32)


# ----------------------------------------------------------------- принтер
def printer_names():
    return [p.printerName() for p in QPrinterInfo.availablePrinters()]


def guess_printer():
    s = settings()["printer"]
    names = printer_names()
    if s and s in names:
        return s
    for n in names:
        if re.search(r"G3470|G3070|G3[0-9]{3}|Canon", n, re.I):
            return n
    d = QPrinterInfo.defaultPrinter()
    return d.printerName() if not d.isNull() else (names[0] if names else "")


def printer_state(name):
    """Возвращает (текст, тип) для индикатора: тип ok|warn|err."""
    if not name:
        return ("Принтер не найден", "err")
    info = QPrinterInfo.printerInfo(name)
    if info.isNull():
        return ("Принтер не найден", "err")
    st = info.state()
    short = "Canon G3470" if re.search("G3470", name, re.I) else name[:28]
    if st == QPrinter.PrinterState.Idle:
        return (f"{short} · Готов", "ok")
    if st == QPrinter.PrinterState.Active:
        return (f"{short} · Печатает", "warn")
    if st == QPrinter.PrinterState.Aborted:
        return (f"{short} · Отменено", "warn")
    return (f"{short} · Ошибка / нет связи", "err")


class PrintOptions:
    def __init__(self, paper="A4", landscape=False, copies=1, gray=False, dpi=300,
                 borderless=False, dialog=None, media="Обычная бумага", title="PrintStudio",
                 kind="doc", text="", source=None, eco=None):
        self.kind = kind            # doc | photo | text | scan
        self.text = text            # текст для поиска в архиве
        self.source = source        # исходный файл (для повторной печати из архива)
        self.eco = settings().get("eco", False) if eco is None else eco
        self.duplex = False
        self.no_check = False       # не проверять пустые/тёмные страницы
        self.keep_blank = False     # не выбрасывать пустые (двусторонняя печать)
        self.flip_short = landscape
        self.no_archive = False
        self.paper = paper
        self.landscape = landscape
        self.copies = copies
        self.gray = gray
        self.dpi = dpi
        self.borderless = borderless
        self.dialog = settings()["driver_dialog"] if dialog is None else dialog
        self.media = media
        self.title = title


def make_printer(opts):
    printer = QPrinter(QPrinter.HighResolution)
    name = guess_printer()
    if name:
        printer.setPrinterName(name)
    printer.setDocName(opts.title)
    ps = qpagesize(opts.paper)
    # если у драйвера есть вариант «без полей» для этой бумаги — берём его
    if opts.borderless and name:
        info = QPrinterInfo.printerInfo(name)
        base = ps.size(QPageSize.Millimeter)
        for cand in info.supportedPageSizes():
            n = cand.name().lower()
            if ("borderless" in n or "без полей" in n) and \
                    abs(cand.size(QPageSize.Millimeter).width() - base.width()) < 3:
                ps = cand
                break
    printer.setPageSize(ps)
    printer.setPageOrientation(QPageLayout.Landscape if opts.landscape else QPageLayout.Portrait)
    printer.setFullPage(True)
    printer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter)
    printer.setCopyCount(max(1, int(opts.copies)))
    printer.setColorMode(QPrinter.GrayScale if opts.gray else QPrinter.Color)
    try:
        printer.setResolution(int(opts.dpi))
    except Exception:
        pass
    return printer


def print_pages(count, render, opts, parent=None, progress=None):
    """render(i, dpi) -> QImage листа целиком (вся бумага). Возвращает True при успехе."""
    if count <= 0:
        return False
    from . import jobs
    if jobs.capturing():
        return jobs.capture(count, render, opts, parent, progress)
    if not guess_printer():
        QMessageBox.warning(parent, APP_NAME, "Не найден ни один принтер.\nПодключите Canon G3470 и установите драйвер.")
        return False
    limit = int(settings().get("confirm_sheets", 20) or 0)
    total = count * max(1, int(getattr(opts, "copies", 1) or 1))
    if limit and total > limit and not getattr(opts, "no_confirm", False):
        if QMessageBox.question(parent, APP_NAME, f"Будет напечатано до {total} листов. Продолжить?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return False
    doc_eco = opts.eco and opts.kind != "photo"
    skip, invert = set(), set()
    checked = False
    if not opts.no_check and opts.kind != "photo" and settings().get("page_check", True):
        res = check_pages(count, render, parent)
        if res is None:
            return False
        skip, invert = res
        checked = True
        if len(skip) >= count:
            QMessageBox.information(parent, APP_NAME, "Все страницы отмечены как пропущенные — печатать нечего.")
            return False
    if opts.keep_blank:
        skip = set()
    from . import winprint
    media = opts.media if settings().get("paper_auto", True) else None
    draft = doc_eco and settings().get("eco_draft", True)
    with winprint.driver_settings(guess_printer(), media, draft) as drv:
        printer = make_printer(opts)
        if draft:
            try:
                printer.setResolution(300)
            except Exception:
                pass
        if opts.dialog:
            dlg = QPrintDialog(printer, parent)
            dlg.setWindowTitle("Печать — настройки драйвера")
            if dlg.exec() != QPrintDialog.Accepted:
                return False
        painter = QPainter()
        if not painter.begin(printer):
            QMessageBox.warning(parent, APP_NAME, "Не удалось начать печать. Проверьте, что принтер включён.")
            return False
    if drv.get("note"):
        settings()["last_driver"] = drv["note"]
    rec = jobs.Recorder(opts)
    printed = 0
    skipped = 0
    try:
        for i in range(count):
            if i in skip:
                skipped += 1
                if progress:
                    progress(i + 1, count)
                continue
            img = render(i, min(opts.dpi, 300) if draft else opts.dpi)
            if i in invert:
                img = img.convertToFormat(QImage.Format_RGB32)
                img.invertPixels()
            if opts.eco:
                if not opts.keep_blank and not checked and is_blank(img):
                    skipped += 1
                    if progress:
                        progress(i + 1, count)
                    continue
                if opts.kind != "photo":
                    img = eco_image(img)
            if opts.kind == "photo" and not opts.gray:
                from . import color
                img = color.apply(img, opts.media)
            if printed:
                printer.newPage()
            printed += 1
            rec.add(img)
            if opts.gray or (opts.eco and opts.kind != "photo"):
                img = to_gray(img)
            target = printer.paperRect(QPrinter.DevicePixel)
            target = QRectF(0, 0, target.width(), target.height())
            if (img.width() > img.height()) != (target.width() > target.height()) and \
                    abs(img.width() - img.height()) > 2:
                from PySide6.QtGui import QTransform
                img = img.transformed(QTransform().rotate(90))
            painter.drawImage(target, img)
            if progress:
                progress(i + 1, count)
            QApplication.processEvents()
    except Exception:
        log_error("print")
        painter.end()
        QMessageBox.warning(parent, APP_NAME, "Ошибка во время печати. Подробности в error.log.")
        return False
    if not printed:
        printer.abort()
        painter.end()
        QMessageBox.information(parent, APP_NAME, "Все листы пустые — печатать нечего.")
        return False
    painter.end()
    rec.finish(True)
    st = settings()["stats"]
    st["sheets"] = st.get("sheets", 0) + printed * max(1, opts.copies)
    if skipped:
        st["eco_saved"] = st.get("eco_saved", 0) + skipped * max(1, opts.copies)
    settings().save()
    try:
        from . import fx
        fx.play("done")
    except Exception:
        pass
    return True


def _qimg_array(img):
    import numpy as np
    img = img.convertToFormat(QImage.Format_RGB32)
    ptr = img.constBits()
    a = np.frombuffer(ptr, dtype=np.uint8, count=img.sizeInBytes()).reshape(img.height(), img.bytesPerLine())
    return img, a[:, :img.width() * 4].reshape(img.height(), img.width(), 4)


def dark_share(img):
    """Доля листа, залитая тёмным (0…1)."""
    small = img.scaled(200, 200, Qt.KeepAspectRatio, Qt.FastTransformation)
    try:
        _, a = _qimg_array(small)
        return float((a[:, :, :3].mean(axis=2) < 90).mean())
    except Exception:
        return 0.0


DARK_LIMIT = 0.45


def scan_pages(count, render, dpi=24, progress=None):
    """[(i, 'blank'|'dark', share)] — подозрительные страницы."""
    out = []
    for i in range(count):
        try:
            img = render(i, dpi)
        except Exception:
            continue
        if is_blank(img):
            out.append((i, "blank", 0.0))
        else:
            d = dark_share(img)
            if d >= DARK_LIMIT:
                out.append((i, "dark", d))
        if progress and progress(i + 1, count) is False:
            break
    return out


def check_pages(count, render, parent=None):
    """Проверка перед печатью. None — отмена; иначе (пропустить, инвертировать)."""
    if count > 400:
        return set(), set()
    from PySide6.QtCore import QElapsedTimer
    t = QElapsedTimer()
    t.start()
    dlg = None

    def prog(a, b):
        nonlocal dlg
        if dlg is None and t.elapsed() > 700 and parent is not None:
            from .widgets import progress_dialog
            dlg = progress_dialog(parent, "Проверяю страницы…", b)
        if dlg is not None:
            dlg.setValue(a)
            QApplication.processEvents()
            if dlg.wasCanceled():
                return False
    found = scan_pages(count, render, progress=prog)
    if dlg is not None:
        dlg.close()
    if not found:
        return set(), set()
    if parent is None:
        return {i for i, k, _ in found if k == "blank"}, set()
    from .widgets import PageCheckDialog
    d = PageCheckDialog(parent, count, render, found)
    if d.exec() != d.Accepted:
        return None
    return d.result_sets()


def is_blank(img):
    """Пустой лист: почти нет пикселей темнее фона."""
    small = img.scaled(300, 300, Qt.KeepAspectRatio, Qt.FastTransformation)
    try:
        _, a = _qimg_array(small)
        g = a[:, :, :3].min(axis=2)
        return float((g < 215).mean()) < 0.0008
    except Exception:
        return False


def eco_image(img):
    """Экономия чернил: светлый фон (серость сканов, подложки) становится белым, заливки — светлее."""
    import numpy as np
    try:
        src, a = _qimg_array(img)
        rgb = a[:, :, :3].astype(np.int16)
        light = rgb.min(axis=2) >= 200                     # почти белый фон → белый
        out = rgb.copy()
        out[light] = 255
        # средние тона (заливки, плашки) осветляем на 25 %, текст (тёмное) не трогаем
        lum = rgb.mean(axis=2)
        mid = (~light) & (lum > 110)
        out[mid] = (out[mid] + (255 - out[mid]) * 0.25).astype(np.int16)
        res = np.empty_like(a)
        res[:, :, :3] = out.astype(np.uint8)
        res[:, :, 3] = 255
        q = QImage(res.data, src.width(), src.height(), src.width() * 4, QImage.Format_RGB32)
        return q.copy()
    except Exception:
        log_error("eco")
        return img


def export_pdf(path, count, render, opts, dpi=200):
    """Сохраняет листы в PDF (как картинки, 1 в 1 как при печати)."""
    import fitz
    doc = fitz.open()
    w, h = paper_size_mm(opts.paper)
    if opts.landscape:
        w, h = h, w
    for i in range(count):
        img = render(i, dpi)
        if opts.gray:
            img = to_gray(img)
        pw, ph = w / 25.4 * 72, h / 25.4 * 72
        if (img.width() > img.height()) != (pw > ph):
            pw, ph = ph, pw
        page = doc.new_page(width=pw, height=ph)
        page.insert_image(page.rect, stream=qimage_jpg_bytes(img, 90))
    doc.save(path, garbage=3, deflate=True)
    doc.close()


# ----------------------------------------------------------------- учёт чернил (оценка)
# Ёмкость заправки в «страницах при 100% заливке»: чёрный ~6000 стр при 5%, цветные ~7700 стр при ~1.7% каждый
INK_CAP = {"K": 300.0, "C": 130.0, "M": 130.0, "Y": 130.0}


def coverage(img):
    small = img.scaled(48, 64, Qt.IgnoreAspectRatio, Qt.FastTransformation).convertToFormat(QImage.Format_RGB32)
    c = m = y = k = 0.0
    n = small.width() * small.height()
    for yy in range(small.height()):
        for xx in range(small.width()):
            col = small.pixelColor(xx, yy)
            r, g, b = col.redF(), col.greenF(), col.blueF()
            kk = 1 - max(r, g, b)
            if kk < 1:
                c += (1 - r - kk) / (1 - kk) * (1 - kk)
                m += (1 - g - kk) / (1 - kk) * (1 - kk)
                y += (1 - b - kk) / (1 - kk) * (1 - kk)
            k += kk
    return {"C": c / n, "M": m / n, "Y": y / n, "K": k / n}


def track_ink(img, copies=1, gray=False):
    try:
        cov = coverage(img)
        ink = settings()["ink"]
        for ch, val in cov.items():
            if gray and ch != "K":
                continue
            used = val * max(1, copies) / INK_CAP[ch] * 100.0
            ink[ch] = max(0.0, ink.get(ch, 100.0) - used)
        settings().save()
    except Exception:
        log_error("ink")


def ink_estimate_text(img, copies=1):
    cov = coverage(img)
    tot = sum(cov.values()) / 4 * 100
    return f"заливка ≈ {tot:.0f}%"


# ----------------------------------------------------------------- PDF / документы
def render_pdf_page(doc, index, dpi=150, gray=False):
    import fitz
    page = doc[index]
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    pix = page.get_pixmap(matrix=mat, alpha=False, colorspace=fitz.csGRAY if gray else fitz.csRGB)
    fmt = QImage.Format_Grayscale8 if gray else QImage.Format_RGB888
    q = QImage(pix.samples, pix.width, pix.height, pix.stride, fmt).copy()
    return q.convertToFormat(QImage.Format_RGB32)


def parse_ranges(text, total):
    """'1-3,5' → [0,1,2,4]. Пусто → все."""
    text = (text or "").replace(" ", "")
    if not text:
        return list(range(total))
    out = []
    for part in text.split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            a = int(a) if a else 1
            b = int(b) if b else total
            if a <= b:
                out.extend(range(a - 1, b))
            else:
                out.extend(range(a - 1, b - 2, -1))
        else:
            out.append(int(part) - 1)
    return [i for i in out if 0 <= i < total]


def font_file(family="Arial", bold=False):
    win = os.environ.get("WINDIR", r"C:\Windows")
    table = {
        "Arial": ("arial.ttf", "arialbd.ttf"), "Times New Roman": ("times.ttf", "timesbd.ttf"),
        "Calibri": ("calibri.ttf", "calibrib.ttf"), "Georgia": ("georgia.ttf", "georgiab.ttf"),
        "Verdana": ("verdana.ttf", "verdanab.ttf"), "Segoe UI": ("segoeui.ttf", "segoeuib.ttf"),
        "Courier New": ("cour.ttf", "courbd.ttf"), "Tahoma": ("tahoma.ttf", "tahomabd.ttf"),
    }
    names = table.get(family, table["Arial"])
    cand = [os.path.join(win, "Fonts", names[1 if bold else 0]), os.path.join(win, "Fonts", names[0]),
            os.path.join(win, "Fonts", "arial.ttf")]
    cand += ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
             "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for c in cand:
        if os.path.exists(c):
            return c
    return None


FONT_FAMILIES = ["Arial", "Times New Roman", "Calibri", "Georgia", "Verdana", "Segoe UI", "Tahoma", "Courier New"]


def text_to_sheets(text, paper="A4", font_pt=11, dpi=150, family="Arial"):
    """Простая вёрстка текста на листы (для печати текста/ответов ИИ)."""
    w, h = paper_size_mm(paper)
    m = 18
    doc = QTextDocument()
    f = QFont(family)
    f.setPointSizeF(font_pt)
    doc.setDefaultFont(f)
    doc.setPlainText(text)
    # вёрстка в «точках» (72 dpi), потом масштабируем
    page_w = (w - 2 * m) / 25.4 * 72
    page_h = (h - 2 * m) / 25.4 * 72
    doc.setPageSize(QSizeF(page_w, page_h))
    pages = max(1, doc.pageCount())

    def render(i, rdpi):
        img = new_sheet(paper, False, rdpi)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        s = rdpi / 72.0
        p.translate(mm2px(m, rdpi), mm2px(m, rdpi))
        p.scale(s, s)
        p.translate(0, -i * page_h)
        p.setClipRect(QRectF(0, i * page_h, page_w, page_h))
        doc.drawContents(p, QRectF(0, i * page_h, page_w, page_h))
        p.end()
        return img
    return pages, render


def human_size(n):
    for u in ["Б", "КБ", "МБ", "ГБ"]:
        if n < 1024:
            return f"{n:.0f} {u}"
        n /= 1024
    return f"{n:.1f} ТБ"


IMAGE_EXT = (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".webp", ".tif", ".tiff", ".heic")
PDF_EXT = (".pdf",)
TEXT_EXT = (".txt", ".md", ".csv", ".log")


def open_path(path):
    try:
        if IS_WIN:
            os.startfile(path)
        else:
            import subprocess
            subprocess.Popen(["xdg-open", path])
    except Exception:
        log_error("open_path")


def shell_print(path):
    """Печать через связанную программу Windows (Word, Excel и т.п.)."""
    if IS_WIN:
        os.startfile(path, "print")
        return True
    return False


def run_hidden(args):
    import subprocess
    flags = 0x08000000 if IS_WIN else 0
    try:
        subprocess.Popen(args, creationflags=flags)
        return True
    except Exception:
        log_error("run_hidden")
        return False
