"""Инструменты PDF: сжатие, пароль, водяной знак, номера страниц."""
import io, os, math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget, QLineEdit, QLabel,
                               QPushButton, QCheckBox, QFormLayout)

from . import core
from .widgets import label, hbox, button, Seg, field, toggle, spin, combo, info, warn, save_file, PDF_FILTER


def compress(doc, dpi=150, quality=70, gray=False, progress=None):
    """Пересжимает картинки внутри PDF. Возвращает новый документ (bytes)."""
    import fitz
    from PIL import Image
    seen = set()
    for pno, page in enumerate(doc):
        if progress:
            progress(pno, doc.page_count)
        for info_ in page.get_image_info(xrefs=True):
            xref = info_.get("xref")
            if not xref or xref in seen:
                continue
            seen.add(xref)
            try:
                bbox = fitz.Rect(info_["bbox"])
                if bbox.width < 1 or bbox.height < 1:
                    continue
                w, h = info_["width"], info_["height"]
                cur_dpi = w / (bbox.width / 72)
                pix = fitz.Pixmap(doc, xref)
                if pix.alpha or pix.n > 4:
                    continue          # прозрачные картинки не трогаем
                if cur_dpi <= dpi * 1.15 and not gray:
                    # уже маленькая — только пережмём JPEG, если выгодно
                    pass
                if pix.n == 4:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                im = Image.frombytes("RGB" if pix.n >= 3 else "L", (pix.width, pix.height), pix.samples)
                if cur_dpi > dpi * 1.15:
                    k = dpi / cur_dpi
                    im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
                if gray:
                    im = im.convert("L")
                b = io.BytesIO()
                im.save(b, "JPEG", quality=quality, optimize=True)
                old = len(doc.xref_stream_raw(xref) or b"")
                if len(b.getvalue()) < old * 0.9 or gray:
                    page.replace_image(xref, stream=b.getvalue())
            except Exception:
                continue
    out = io.BytesIO()
    doc.save(out, garbage=4, deflate=True, clean=True, deflate_images=True, deflate_fonts=True)
    return out.getvalue()


def add_watermark(doc, text, opacity=0.15, size=60, color=(0.6, 0.6, 0.6), angle=45):
    import fitz
    for page in doc:
        r = page.rect
        fs = size
        tl = fitz.get_text_length(text, fontname="helv", fontsize=fs)
        # шрифт с кириллицей
        font = core.font_file("Arial", True)
        page.insert_font(fontname="wm", fontfile=font)
        f = fitz.Font(fontfile=font)
        tl = f.text_length(text, fontsize=fs)
        diag = math.hypot(r.width, r.height) * 0.8
        if tl > diag:
            fs = fs * diag / tl
            tl = diag
        c = fitz.Point(r.width / 2, r.height / 2)
        a = math.radians(angle)
        start = fitz.Point(c.x - math.cos(a) * tl / 2, c.y + math.sin(a) * tl / 2 + fs * 0.35)
        m = fitz.Matrix(angle)
        page.insert_text(start, text, fontname="wm", fontsize=fs, color=color,
                         fill_opacity=opacity, stroke_opacity=opacity, morph=(start, m), overlay=True)


def add_page_numbers(doc, fmt="{n} / {total}", pos="bottom-center", size=10, start=1, skip_first=False):
    import fitz
    font = core.font_file("Arial", False)
    total = doc.page_count
    for i, page in enumerate(doc):
        if skip_first and i == 0:
            continue
        r = page.rect
        t = fmt.format(n=i + start, total=total + start - 1)
        page.insert_font(fontname="pn", fontfile=font)
        tl = fitz.Font(fontfile=font).text_length(t, fontsize=size)
        y = r.height - 22 if pos.startswith("bottom") else 26
        if pos.endswith("center"):
            x = (r.width - tl) / 2
        elif pos.endswith("right"):
            x = r.width - tl - 36
        else:
            x = 36
        page.insert_text((x, y), t, fontname="pn", fontsize=size, color=(0.25, 0.25, 0.25))


def encrypt_bytes(doc, user_pw, owner_pw=None, allow_print=True, allow_copy=False):
    import fitz
    perm = fitz.PDF_PERM_ACCESSIBILITY
    if allow_print:
        perm |= fitz.PDF_PERM_PRINT | fitz.PDF_PERM_PRINT_HQ
    if allow_copy:
        perm |= fitz.PDF_PERM_COPY
    out = io.BytesIO()
    doc.save(out, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=user_pw or "",
             owner_pw=owner_pw or (user_pw + "_owner_" if user_pw else "ps_owner"), permissions=perm,
             garbage=3, deflate=True)
    return out.getvalue()


def open_pdf(path, parent=None):
    """Открывает PDF; если он под паролем — спрашивает пароль."""
    import fitz
    from PySide6.QtWidgets import QInputDialog
    d = fitz.open(path)
    tries = 0
    while d.needs_pass and tries < 3:
        pw, ok = QInputDialog.getText(parent, "PDF под паролем",
                                      f"«{os.path.basename(path)}» защищён паролем. Введите пароль:",
                                      QLineEdit.Password)
        if not ok:
            raise RuntimeError("файл защищён паролем")
        if d.authenticate(pw):
            break
        tries += 1
    if d.needs_pass:
        raise RuntimeError("неверный пароль")
    if d.is_encrypted:
        # снимаем защиту в памяти, чтобы можно было печатать и редактировать
        b = d.tobytes(encryption=fitz.PDF_ENCRYPT_NONE)
        d = fitz.open("pdf", b)
    return d


class PdfToolsDialog(QDialog):
    """Окно инструментов для текущего документа раздела «Документы»."""

    def __init__(self, parent, doc, name, on_changed):
        super().__init__(parent)
        self.doc = doc
        self.name = os.path.splitext(name or "документ")[0]
        self.on_changed = on_changed
        self.setWindowTitle("Инструменты PDF")
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        size = len(doc.tobytes(garbage=1))
        lay.addWidget(label(f"<b>{name}</b> · {doc.page_count} стр. · ≈ {core.human_size(size)}", "Muted"))
        tabs = QTabWidget()
        lay.addWidget(tabs)

        # --- сжатие
        t = QWidget()
        f = QVBoxLayout(t)
        f.addWidget(label("Уменьшает размер файла для отправки по почте или в мессенджер. "
                          "Текст остаётся чётким, сжимаются картинки и сканы.", "Muted", wrap=True))
        self.level = Seg(["Слабо", "Средне", "Сильно"], 1)
        f.addWidget(field("Сжатие", self.level))
        self.c_gray = toggle("Сделать чёрно-белым (ещё меньше)")
        f.addWidget(self.c_gray)
        f.addStretch(1)
        b = button("Сжать и сохранить…", primary=True)
        b.clicked.connect(self.do_compress)
        f.addWidget(b)
        tabs.addTab(t, "Сжать")

        # --- пароль
        t = QWidget()
        f = QVBoxLayout(t)
        f.addWidget(label("Файл откроется только с паролем. Шифрование AES-256.", "Muted", wrap=True))
        self.pw1 = QLineEdit()
        self.pw1.setEchoMode(QLineEdit.Password)
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.Password)
        f.addWidget(field("Пароль", self.pw1))
        f.addWidget(field("Ещё раз", self.pw2))
        self.p_print = toggle("Разрешить печать", True)
        self.p_copy = toggle("Разрешить копировать текст", False)
        f.addWidget(self.p_print)
        f.addWidget(self.p_copy)
        f.addStretch(1)
        b = button("Защитить и сохранить…", primary=True)
        b.clicked.connect(self.do_encrypt)
        f.addWidget(b)
        tabs.addTab(t, "Пароль")

        # --- водяной знак
        t = QWidget()
        f = QVBoxLayout(t)
        self.wm = QLineEdit("КОПИЯ")
        f.addWidget(field("Текст", self.wm))
        self.wm_op = Seg(["Едва заметно", "Заметно", "Ярко"], 0)
        f.addWidget(field("Прозрачность", self.wm_op))
        self.wm_col = combo([("gray", "Серый"), ("red", "Красный"), ("blue", "Синий")], "gray")
        f.addWidget(field("Цвет", self.wm_col))
        f.addWidget(label("Знак добавляется в документ — видно в предпросмотре, при печати и сохранении. "
                          "Отменить: Ctrl+Z нет, поэтому сохраните исходник.", "Hint", wrap=True))
        f.addStretch(1)
        b = button("Добавить водяной знак", primary=True)
        b.clicked.connect(self.do_watermark)
        f.addWidget(b)
        tabs.addTab(t, "Водяной знак")

        # --- номера
        t = QWidget()
        f = QVBoxLayout(t)
        self.pn_fmt = combo([("{n}", "1"), ("{n} / {total}", "1 / 10"), ("Стр. {n}", "Стр. 1"),
                             ("— {n} —", "— 1 —")], "{n} / {total}")
        f.addWidget(field("Вид", self.pn_fmt))
        self.pn_pos = combo([("bottom-center", "Внизу по центру"), ("bottom-right", "Внизу справа"),
                             ("top-right", "Вверху справа")], "bottom-center")
        f.addWidget(field("Где", self.pn_pos))
        self.pn_skip = toggle("Без номера на первой странице (обложка)")
        f.addWidget(self.pn_skip)
        f.addStretch(1)
        b = button("Пронумеровать", primary=True)
        b.clicked.connect(self.do_numbers)
        f.addWidget(b)
        tabs.addTab(t, "Номера страниц")

        close = button("Закрыть")
        close.clicked.connect(self.accept)
        lay.addWidget(hbox(None, close))

    def _save_bytes(self, data, suffix):
        path = save_file(self, "Сохранить PDF", f"{self.name}{suffix}.pdf", PDF_FILTER)
        if not path:
            return None
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def do_compress(self):
        import fitz
        dpi, q = [(200, 82), (150, 70), (100, 55)][self.level.index()]
        before = len(self.doc.tobytes(garbage=1))
        copy = fitz.open("pdf", self.doc.tobytes())
        data = compress(copy, dpi, q, self.c_gray.isChecked())
        p = self._save_bytes(data, "_сжатый")
        if p:
            info(self, f"Готово: {core.human_size(before)} → {core.human_size(len(data))} "
                       f"({100 - len(data) * 100 // max(1, before)}% меньше).\n{p}")

    def do_encrypt(self):
        a, b = self.pw1.text(), self.pw2.text()
        if not a:
            warn(self, "Введите пароль.")
            return
        if a != b:
            warn(self, "Пароли не совпадают.")
            return
        p = self._save_bytes(encrypt_bytes(self.doc, a, None, self.p_print.isChecked(), self.p_copy.isChecked()),
                             "_защищён")
        if p:
            info(self, f"Файл защищён паролем:\n{p}\n\nНе забудьте пароль — восстановить его нельзя.")

    def do_watermark(self):
        t = self.wm.text().strip()
        if not t:
            return
        op = [0.12, 0.22, 0.4][self.wm_op.index()]
        col = {"gray": (0.5, 0.5, 0.5), "red": (0.8, 0.1, 0.1), "blue": (0.1, 0.3, 0.8)}[self.wm_col.currentData()]
        add_watermark(self.doc, t, op, 120, col)
        self.on_changed()
        info(self, "Водяной знак добавлен на все страницы.")

    def do_numbers(self):
        add_page_numbers(self.doc, self.pn_fmt.currentData(), self.pn_pos.currentData(),
                         skip_first=self.pn_skip.isChecked())
        self.on_changed()
        info(self, "Страницы пронумерованы.")
