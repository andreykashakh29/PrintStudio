"""Документы и PDF: печать с выбором страниц, 2/4 на листе, буклет, ручная двусторонняя печать, сборка PDF."""
import os
from PySide6.QtCore import Qt, QRectF, QTimer, QSize
from PySide6.QtGui import QPainter, QColor, QTransform, QPen
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QListWidget, QListWidgetItem, QLineEdit, QMessageBox

from . import core
from .widgets import (paper_chips, paper_chip_media, label, hbox, vbox, button, Seg, field, toggle, spin, combo, paper_combo, SheetPreview,
                      ThumbList, thumb_icon, open_files, save_file, ALL_FILTER, RightPanel, info, warn, ask,
                      progress_dialog)
from .pages_photo import Page

MODES = ["Обычная", "2 на листе", "4 на листе", "Буклет"]


class DocsPage(Page):
    title = "Документы и PDF"

    def __init__(self, open_in_editor=None):
        super().__init__()
        import fitz
        self.fitz = fitz
        self.doc = fitz.open()
        self.names = []
        self.sheet = 0
        self.open_in_editor = open_in_editor
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        mid = QVBoxLayout()
        mid.setContentsMargins(16, 14, 16, 10)
        mid.setSpacing(10)
        add = button("Открыть / добавить", icon_name="open")
        add.clicked.connect(lambda: self.accept_files(open_files(self, "PDF или фото", ALL_FILTER)))
        save_b = button("Сохранить PDF", icon_name="save", tip="Сохранить все добавленные файлы одним PDF")
        save_b.clicked.connect(self.save_all)
        ed = button("В редактор", icon_name="edit")
        ed.clicked.connect(self.to_editor)
        rot = button("", icon_name="rotate", tip="Повернуть выбранные страницы")
        rot.clicked.connect(self.rotate_sel)
        dele = button("", icon_name="trash", tip="Удалить выбранные страницы")
        dele.clicked.connect(self.delete_sel)
        clr = button("Очистить")
        clr.clicked.connect(self.clear)
        web = button("Веб-страница", icon_name="web", tip="Напечатать статью по ссылке — без рекламы и меню")
        web.clicked.connect(self.open_url)
        tools = button("Инструменты PDF", icon_name="tools", tip="Сжать, поставить пароль, водяной знак, номера страниц")
        tools.clicked.connect(self.pdf_tools)
        mid.addWidget(hbox(add, web, None, rot, dele, clr))
        mid.addWidget(hbox(save_b, ed, tools, None))
        self.files_lbl = label("Откройте PDF или фото — несколько файлов объединятся в один документ.", "Muted",
                               wrap=True)
        mid.addWidget(self.files_lbl)
        self.thumbs = ThumbList(90, horizontal=True)
        self.thumbs.setFixedHeight(150)
        self.thumbs.filesDropped.connect(self.accept_files)
        self.thumbs.reordered.connect(self.reorder_from_list)
        mid.addWidget(self.thumbs)
        self.preview = SheetPreview()
        mid.addWidget(self.preview, 1)
        self.prev_b = button("", icon_name="left")
        self.next_b = button("", icon_name="right")
        self.prev_b.clicked.connect(lambda: self.goto(self.sheet - 1))
        self.next_b.clicked.connect(lambda: self.goto(self.sheet + 1))
        self.sheet_lbl = label("", "Muted")
        mid.addWidget(hbox(None, self.prev_b, self.sheet_lbl, self.next_b, None))
        mw = QWidget()
        mw.setLayout(mid)
        root.addWidget(mw, 1)

        rp = RightPanel("Печать документа")
        self.mode = combo(MODES, "Обычная")
        rp.add(field("Режим", self.mode))
        self.range_ed = QLineEdit()
        self.range_ed.setPlaceholderText("все, или 1-4,7")
        rp.add(field("Страницы", self.range_ed))
        self.paper_cb = paper_combo("A4")
        rp.add(field("Бумага", self.paper_cb))
        self.scale = Seg(["Вписать в поля", "100%"], 0)
        self.scale.setToolTip("100% — без уменьшения; края у самой кромки листа могут не пропечататься")
        rp.add(field("Масштаб (обычный режим)", self.scale))
        self.duplex = toggle("Двусторонняя (ручная)", tip="G3470 печатает одну сторону: программа напечатает "
                                                          "лицевые, попросит перевернуть стопку и напечатает обороты")
        rp.add(self.duplex)
        self.reverse = toggle("Обороты в обратном порядке", False)
        rp.add(self.reverse)
        tb = button("Пробный лист двусторонней печати")
        tb.setToolTip("Один лист с надписями «ЛИЦО» и «ОБОРОТ» — чтобы раз и навсегда понять, как класть бумагу")
        tb.clicked.connect(lambda: __import__("printstudio.jobs", fromlist=["jobs"]).duplex_test(self))
        rp.add(tb)
        self.borders = toggle("Рамка вокруг страниц (2/4 на листе)", False)
        rp.add(self.borders)
        self.gray = toggle("Чёрно-белая печать")
        rp.add(self.gray)
        self.media_seg = paper_chips("Обычная бумага")
        rp.add(field("Тип бумаги", self.media_seg))
        self.eco_t = toggle("Экономно: Ч/Б и черновик", core.settings().get("eco", True),
                            "Чёрный текст, светлый фон убирается, черновое качество драйвера. "
                            "По умолчанию берётся из переключателя на главной.")
        rp.add(self.eco_t)
        self.media_seg.changed.connect(lambda i: self.eco_t.setChecked(False) if i else None)
        self.q_seg = Seg(list(core.QUALITY.keys()), 1)
        rp.add(field("Качество", self.q_seg))
        self.copies = spin(1, 1, 99)
        rp.add(field("Копии", self.copies))
        rp.add(label("Буклет: листы A4 сгибаются пополам — получается брошюра A5. Печатается в два прохода.",
                     "Hint", wrap=True))
        rp.finish()
        self.sum_lbl = label("", "Muted", wrap=True)
        rp.foot.addWidget(self.sum_lbl)
        pdf_b = button("Макет в PDF")
        pdf_b.clicked.connect(self.save_layout_pdf)
        self.print_b = button("Печать · Ctrl+P", primary=True)
        self.print_b.clicked.connect(self.do_print)
        book_b = button("Как книжка…", tip="Листать документ разворотами — как будет выглядеть брошюра")
        book_b.clicked.connect(self.show_book)
        rp.foot.addWidget(hbox(book_b, pdf_b))
        rp.foot.addWidget(self.print_b)
        root.addWidget(rp)

        self.mode.currentIndexChanged.connect(self.refresh)
        self.paper_cb.currentIndexChanged.connect(self.refresh)
        self.range_ed.textChanged.connect(self.refresh)
        for t in (self.duplex, self.gray, self.borders):
            t.toggled.connect(self.refresh)
        self.copies.valueChanged.connect(self.refresh)
        self.scale.changed.connect(self.refresh)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._render_preview)
        self.refresh()

    # ---------- документ
    def accept_files(self, paths):
        fitz = self.fitz
        added = 0
        for p in paths:
            low = p.lower()
            try:
                from . import convert
                from .pdftools import open_pdf
                if convert.needs_convert(p):
                    conv = convert.convert_ui(self, p)
                    if not conv:
                        continue
                    self.doc.insert_pdf(fitz.open(conv))
                elif low.endswith(".pdf"):
                    try:
                        src = open_pdf(p, self)
                    except RuntimeError as ex:
                        warn(self, f"{os.path.basename(p)}: {ex}")
                        continue
                    self.doc.insert_pdf(src)
                elif low.endswith(core.IMAGE_EXT):
                    img = core.load_image(p)
                    pil = core.qimage_to_pil(img)
                    import io
                    b = io.BytesIO()
                    pil.save(b, "JPEG", quality=90)
                    w_mm, h_mm = 210, 297
                    if img.width() > img.height():
                        w_mm, h_mm = h_mm, w_mm
                    page = self.doc.new_page(width=w_mm / 25.4 * 72, height=h_mm / 25.4 * 72)
                    m = 28
                    page.insert_image(self.fitz.Rect(m, m, page.rect.width - m, page.rect.height - m),
                                      stream=b.getvalue())
                else:
                    continue
                self.names.append(os.path.basename(p))
                core.settings().add_recent(p)
                added += 1
            except Exception:
                core.log_error("docs add")
                warn(self, f"Не удалось открыть {os.path.basename(p)}")
        if added:
            self.rebuild_thumbs()
            self.refresh()
        return bool(added)

    def pdf_tools(self):
        if not self.doc or not self.doc.page_count:
            warn(self, "Сначала откройте документ.")
            return
        from .pdftools import PdfToolsDialog
        PdfToolsDialog(self, self.doc, self.names[0] if self.names else "Документ.pdf",
                       lambda: (self.rebuild_thumbs(), self.refresh())).exec()

    def open_url(self, url=None):
        from .webdialog import WebDialog
        dlg = WebDialog(self, url or "")
        if dlg.exec() and dlg.result_pdf:
            import fitz
            self.doc.insert_pdf(fitz.open(dlg.result_pdf))
            self.names.append(dlg.result_title[:60] or "Веб-страница")
            self.rebuild_thumbs()
            self.refresh()

    def set_document(self, doc, name):
        self.doc = doc
        self.names = [name]
        self.rebuild_thumbs()
        self.refresh()

    def rebuild_thumbs(self):
        self.thumbs.clear()
        for i in range(self.doc.page_count):
            it = QListWidgetItem(thumb_icon(core.render_pdf_page(self.doc, i, 24), 160), str(i + 1))
            it.setData(Qt.UserRole, i)
            self.thumbs.addItem(it)
        self.files_lbl.setText(f"{', '.join(self.names)} · {self.doc.page_count} стр."
                               if self.names else "Откройте PDF или фото — несколько файлов объединятся в один документ.")

    def reorder_from_list(self, *a):
        order = [self.thumbs.item(i).data(Qt.UserRole) for i in range(self.thumbs.count())]
        if order != list(range(len(order))):
            self.doc.select(order)
            self.rebuild_thumbs()
            self.refresh()

    def selected_pages(self):
        return sorted(self.thumbs.row(i) for i in self.thumbs.selectedItems())

    def rotate_sel(self):
        for i in self.selected_pages() or []:
            pg = self.doc[i]
            pg.set_rotation((pg.rotation + 90) % 360)
        self.rebuild_thumbs()
        self.refresh()

    def delete_sel(self):
        sel = self.selected_pages()
        if sel and len(sel) < self.doc.page_count:
            self.doc.delete_pages(sel)
            self.rebuild_thumbs()
            self.refresh()

    def clear(self):
        self.doc = self.fitz.open()
        self.names = []
        self.rebuild_thumbs()
        self.refresh()

    def save_all(self):
        if not self.doc.page_count:
            return
        path = save_file(self, "Сохранить PDF", "Документ.pdf")
        if path:
            self.doc.save(path, garbage=3, deflate=True)
            info(self, "Сохранено.")

    def to_editor(self):
        if self.doc.page_count and self.open_in_editor:
            self.open_in_editor(self.fitz.open("pdf", self.doc.tobytes()), self.names[0] if self.names else "Документ.pdf")

    # ---------- раскладка
    def pages(self):
        return core.parse_ranges(self.range_ed.text(), self.doc.page_count)

    def sides(self):
        """Список «сторон» листа: каждая — (ориентация, [индексы страниц или None])."""
        pages = self.pages()
        mode = self.mode.currentIndex()
        if mode == 0:
            return [("auto", [p]) for p in pages]
        if mode == 1:
            return [("land", pages[i:i + 2]) for i in range(0, len(pages), 2)]
        if mode == 2:
            return [("port", pages[i:i + 4]) for i in range(0, len(pages), 4)]
        # буклет
        seq = list(pages)
        while len(seq) % 4:
            seq.append(None)
        n = len(seq)
        out = []
        for s in range(n // 4):
            out.append(("land", [seq[n - 1 - 2 * s], seq[2 * s]]))
            out.append(("land", [seq[2 * s + 1], seq[n - 2 - 2 * s]]))
        return out

    def render_side(self, side, dpi):
        orient, idxs = side
        paper = self.paper_cb.currentData()
        n = len(idxs)
        if orient == "auto":
            idx = idxs[0]
            r = self.doc[idx].rect
            land = r.width > r.height * 1.05
            sheet = core.new_sheet(paper, land, dpi)
            p = QPainter(sheet)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            m = core.mm2px(core.settings()["margin_mm"], dpi)
            pimg = core.render_pdf_page(self.doc, idx, dpi, self.gray.isChecked())
            if self.scale.index() == 1:
                p.drawImage(QRectF((sheet.width() - pimg.width()) / 2, (sheet.height() - pimg.height()) / 2,
                                   pimg.width(), pimg.height()), pimg)
            else:
                core.draw_image_in(p, pimg, QRectF(m, m, sheet.width() - 2 * m, sheet.height() - 2 * m), "fit", 0, False)
            p.end()
            return sheet
        land = orient == "land"
        sheet = core.new_sheet(paper, land, dpi)
        p = QPainter(sheet)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        W, H = sheet.width(), sheet.height()
        m = core.mm2px(core.settings()["margin_mm"], dpi)
        booklet = self.mode.currentIndex() == 3
        if land:
            cells = [QRectF(m, m, W / 2 - 1.5 * m, H - 2 * m), QRectF(W / 2 + 0.5 * m, m, W / 2 - 1.5 * m, H - 2 * m)]
        else:
            cw, ch = (W - 3 * m) / 2, (H - 3 * m) / 2
            cells = [QRectF(m, m, cw, ch), QRectF(2 * m + cw, m, cw, ch),
                     QRectF(m, 2 * m + ch, cw, ch), QRectF(2 * m + cw, 2 * m + ch, cw, ch)]
        rdpi = dpi * 0.75 if not booklet else dpi
        for cell, idx in zip(cells, idxs):
            if idx is None:
                continue
            img = core.render_pdf_page(self.doc, idx, rdpi, self.gray.isChecked())
            core.draw_image_in(p, img, cell, "fit", 0, False)
            if self.borders.isChecked():
                p.setPen(QPen(QColor(150, 150, 150), max(1, dpi / 200)))
                p.drawRect(cell)
        if booklet:
            p.setPen(QPen(QColor(200, 200, 200), max(1, dpi / 300), Qt.DashLine))
            p.drawLine(int(W / 2), 0, int(W / 2), int(m * 0.6))
            p.drawLine(int(W / 2), int(H - m * 0.6), int(W / 2), int(H))
        p.end()
        return sheet

    # ---------- превью
    def refresh(self, *a):
        sides = self.sides() if self.doc.page_count else []
        self.sheet = min(self.sheet, max(0, len(sides) - 1))
        two = self.duplex.isChecked() or self.mode.currentIndex() == 3
        paper_sheets = (len(sides) + 1) // 2 if two else len(sides)
        self.sum_lbl.setText(f"Сторон: {len(sides)} · листов бумаги: {paper_sheets * self.copies.value()}"
                             if sides else "Нет страниц")
        self.print_b.setEnabled(bool(sides))
        self._timer.start(150)

    def goto(self, i):
        if 0 <= i < len(self.sides()):
            self.sheet = i
            self._render_preview()

    def _render_preview(self):
        sides = self.sides() if self.doc.page_count else []
        self.prev_b.setEnabled(self.sheet > 0)
        self.next_b.setEnabled(self.sheet < len(sides) - 1)
        if not sides:
            self.preview.set_image(None)
            self.sheet_lbl.setText("")
            return
        try:
            img = self.render_side(sides[self.sheet], 50)
        except Exception:
            core.log_error("docs preview")
            return
        cap = MODES[self.mode.currentIndex()]
        if self.mode.currentIndex() == 3:
            cap += " · " + ("лицевая" if self.sheet % 2 == 0 else "оборот") + f" листа {self.sheet // 2 + 1}"
        self.preview.set_image(img, cap)
        self.sheet_lbl.setText(f"сторона {self.sheet + 1} из {len(sides)}")

    def on_show(self):
        if self.media_seg.index() == 0:
            self.eco_t.setChecked(core.settings().get("eco", True))

    # ---------- печать
    def opts(self):
        try:
            text = " ".join(pg.get_text() for pg in self.doc)[:20000]
        except Exception:
            text = ""
        o = core.PrintOptions(paper=self.paper_cb.currentData(), copies=self.copies.value(),
                              gray=self.gray.isChecked(), dpi=core.QUALITY[self.q_seg.text()],
                              title=", ".join(self.names)[:80] or "Документ", kind="doc",
                              text=" ".join(self.names) + " " + text,
                              media=paper_chip_media(self.media_seg), eco=self.eco_t.isChecked())
        o.flip_short = self.mode.currentIndex() in (1, 3)
        return o

    def show_book(self):
        if not self.doc.page_count:
            return
        from .bookview import BookView
        BookView(self.doc, self).exec()

    def do_print(self):
        sides = self.sides() if self.doc.page_count else []
        if not sides:
            return
        opts = self.opts()
        two = self.duplex.isChecked() or self.mode.currentIndex() == 3
        if not two:
            dlg = progress_dialog(self, "Печать…", len(sides))
            ok = core.print_pages(len(sides), lambda i, d: self.render_side(sides[i], d), opts, self,
                                  lambda a, b: dlg.setValue(a))
            dlg.close()
            if ok:
                info(self, "Отправлено на печать.")
            return
        from . import jobs
        paper = self.paper_cb.currentData()
        land = self.mode.currentIndex() in (1, 3)
        if self.reverse.isChecked():
            core.settings()["duplex_reverse"] = True
        if jobs.duplex_print(len(sides), lambda i, d: self.render_side(sides[i], d), opts, self,
                             blank=lambda d: core.new_sheet(paper, land, d)):
            info(self, "Готово! Двусторонняя печать отправлена.")

    def save_layout_pdf(self):
        sides = self.sides() if self.doc.page_count else []
        if not sides:
            return
        path = save_file(self, "Сохранить макет печати", "Макет.pdf")
        if not path:
            return
        fitz = self.fitz
        out = fitz.open()
        for s in sides:
            img = self.render_side(s, 200)
            w = img.width() / 200 * 72
            h = img.height() / 200 * 72
            pg = out.new_page(width=w, height=h)
            pg.insert_image(pg.rect, stream=core.qimage_jpg_bytes(img, 90))
        out.save(path, garbage=3, deflate=True)
        core.open_path(path)
