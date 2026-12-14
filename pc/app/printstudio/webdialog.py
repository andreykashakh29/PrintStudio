"""Окно «Напечатать веб-страницу»: ссылка → чистый PDF без рекламы."""
import re
from PySide6.QtWidgets import QDialog, QVBoxLayout, QLineEdit, QApplication

from . import core
from .widgets import label, hbox, button, toggle, field, warn, BusyBar, run_async


def url_from_clipboard():
    t = (QApplication.clipboard().text() or "").strip()
    m = re.search(r"https?://\S+", t)
    return m.group(0) if m else ""


class WebDialog(QDialog):
    def __init__(self, parent, url=""):
        super().__init__(parent)
        self.setWindowTitle("Напечатать веб-страницу")
        self.setMinimumWidth(520)
        self.result_pdf = None
        self.result_title = ""
        lay = QVBoxLayout(self)
        lay.addWidget(label("Вставьте ссылку на статью, урок или рецепт. Программа уберёт рекламу, меню, "
                            "баннеры и комментарии — останется только текст с картинками.", "Muted", wrap=True))
        self.url = QLineEdit(url or url_from_clipboard())
        self.url.setPlaceholderText("https://…")
        lay.addWidget(field("Ссылка", self.url))
        self.reader = toggle("Только статья (без рекламы и меню)", True)
        self.images = toggle("С картинками", True)
        lay.addWidget(self.reader)
        lay.addWidget(self.images)
        lay.addWidget(label("Если страница напечаталась неполной — выключите «Только статья»: "
                            "тогда она напечатается как в браузере.", "Hint", wrap=True))
        self.busy = BusyBar()
        self.busy.hide()
        lay.addWidget(self.busy)
        self.go = button("Открыть", primary=True)
        self.go.clicked.connect(self.start)
        cancel = button("Отмена")
        cancel.clicked.connect(self.reject)
        lay.addWidget(hbox(None, cancel, self.go))

    def start(self):
        u = self.url.text().strip()
        if not u:
            warn(self, "Вставьте ссылку.")
            return
        from . import convert
        self.go.setEnabled(False)
        self.busy.show()
        self.busy.start()
        self.go.setText("Загружаю…")
        run_async(convert.web_to_pdf, self.done_ok, self.failed, u, self.reader.isChecked(), self.images.isChecked())

    def done_ok(self, res):
        self.busy.hide()
        self.result_pdf, self.result_title = res
        self.accept()

    def failed(self, err):
        self.busy.hide()
        self.go.setEnabled(True)
        self.go.setText("Открыть")
        warn(self, f"Не получилось: {err}")
