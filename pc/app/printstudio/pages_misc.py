"""ИИ-помощник, Принтер (чернила, обслуживание), Настройки."""
import os, io, time
from PySide6.QtCore import Qt, QRectF, QTimer, QUrl
from PySide6.QtGui import QPainter, QColor, QFont, QDesktopServices, QGuiApplication, QPen, QLinearGradient
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QPlainTextEdit, QLineEdit, QGridLayout,
                               QFileDialog, QPushButton, QDoubleSpinBox, QSpinBox, QFrame, QComboBox)

from . import core, ai, offline
from .spell import SpellEdit
from .widgets import (label, hbox, vbox, button, Seg, field, toggle, spin, combo, paper_combo, SheetPreview,
                      open_files, save_file, IMG_FILTER, RightPanel, info, warn, ask, run_async, scroll,
                      BusyBar, progress_dialog)
from .pages_photo import Page


# =================================================================== ИИ-помощник
class AIPage(Page):
    title = "Текст: распознавание, перевод, ИИ"

    def __init__(self):
        super().__init__()
        self.image = None          # JPEG для нейросети
        self.src_images = []       # QImage страниц для офлайн-распознавания
        root = QHBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(16)
        left = QVBoxLayout()
        left.addWidget(label("Исходный текст или фото документа", "H2"))
        self.inp = SpellEdit()
        self.inp.setPlaceholderText("Вставьте текст сюда…\n\nИли прикрепите фото/скан/PDF — программа распознает "
                                    "текст без интернета, проверит орфографию и переведёт RU ↔ EN.")
        self.inp.set_spellcheck(True)
        left.addWidget(self.inp, 1)
        att = button("Прикрепить фото / PDF", icon_name="photo")
        att.clicked.connect(self.attach)
        self.att_lbl = label("", "Muted")
        clr = button("Убрать")
        clr.clicked.connect(self.detach)
        left.addWidget(hbox(att, self.att_lbl, None, clr))
        lw = QWidget()
        lw.setLayout(left)
        root.addWidget(lw, 1)

        mid = QVBoxLayout()
        mid.setSpacing(7)
        mid.addWidget(label("Без интернета", "H2"))
        b = button("Распознать текст", primary=True, icon_name="scan")
        b.setToolTip("Офлайн-распознавание русского и английского текста с фото, скана или PDF")
        b.clicked.connect(self.offline_ocr)
        mid.addWidget(b)
        b = button("Исправить орфографию")
        b.setToolTip("Исправляет явные опечатки. Остальные ошибки подчёркнуты — правый клик покажет варианты")
        b.clicked.connect(self.offline_spell)
        mid.addWidget(b)
        tr1 = button("RU → EN")
        tr1.clicked.connect(lambda: self.offline_translate("en"))
        tr2 = button("EN → RU")
        tr2.clicked.connect(lambda: self.offline_translate("ru"))
        mid.addWidget(label("Перевод", "Muted"))
        mid.addWidget(hbox(tr1, tr2))
        self.tr_lbl = label("", "Hint", wrap=True)
        mid.addWidget(self.tr_lbl)
        self.busy = BusyBar()
        mid.addWidget(self.busy)
        mid.addSpacing(10)

        mid.addWidget(label("Нейросеть (интернет)", "H2"))
        self.prov_lbl = label("", "Muted", wrap=True)
        mid.addWidget(self.prov_lbl)
        tasks = [("Исправить ошибки", "Исправить ошибки"), ("Переписать проще", "Переписать проще"),
                 ("Деловой стиль", "Деловой стиль"), ("Сократить", "Сократить"), ("Краткое резюме", "Резюме"),
                 ("Распознать сложный скан", "ocr")]
        for name, t in tasks:
            b = button(name)
            b.clicked.connect(lambda _=False, t=t: self.run(t))
            mid.addWidget(b)
        self.lang = combo(["английский", "русский", "казахский", "немецкий", "турецкий", "китайский"], "английский")
        tr = button("Перевести")
        tr.clicked.connect(lambda: self.run("Перевести", self.lang.currentText()))
        mid.addWidget(hbox(self.lang, tr))
        self.custom = QPlainTextEdit()
        self.custom.setPlaceholderText("Своя команда, например: напиши поздравление для открытки")
        self.custom.setFixedHeight(64)
        mid.addWidget(self.custom)
        go = button("Выполнить")
        go.clicked.connect(lambda: self.run("custom", self.custom.toPlainText()))
        mid.addWidget(go)
        mid.addStretch(1)
        mw = QWidget()
        mw.setLayout(mid)
        midw = scroll(mw)
        midw.setFixedWidth(250)
        midw.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root.addWidget(midw)

        right = QVBoxLayout()
        right.addWidget(label("Результат", "H2"))
        self.out = SpellEdit()
        self.out.setPlaceholderText("Здесь появится результат. Его можно править вручную.")
        self.out.set_spellcheck(True)
        right.addWidget(self.out, 1)
        cp = button("Копировать", icon_name="copy")
        cp.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.out.toPlainText()))
        use = button("← В исходный", tip="Перенести результат в исходный текст для следующего шага")
        use.clicked.connect(lambda: self.inp.setPlainText(self.out.toPlainText()))
        pdf = button("PDF", icon_name="save")
        pdf.clicked.connect(self.save_pdf)
        pr = button("Печать", primary=True)
        pr.clicked.connect(self.print_out)
        right.addWidget(hbox(cp, use, None, pdf, pr))
        self.status = label("", "Muted")
        right.addWidget(self.status)
        rw = QWidget()
        rw.setLayout(right)
        root.addWidget(rw, 1)

    def on_show(self):
        prov = core.settings()["ai_provider"]
        key = core.settings()["ai_keys"].get(prov, "")
        self.prov_lbl.setText(f"{ai.PROVIDERS[prov]['name']}" + ("" if key else " — ключ не задан (Настройки)"))
        self.tr_lbl.setText("" if offline.translator_ready() else
                            "Переводчик скачается один раз (~200 МБ), дальше работает без интернета.")

    def attach(self):
        f = open_files(self, "Фото или PDF", "Фото и PDF (*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff *.pdf)")
        if f:
            self.accept_files(f)

    def accept_files(self, paths):
        imgs = []
        names = []
        for p in paths:
            try:
                if p.lower().endswith(".pdf"):
                    import fitz
                    doc = fitz.open(p)
                    for i in range(min(doc.page_count, 30)):
                        imgs.append(core.render_pdf_page(doc, i, 300))
                elif p.lower().endswith(core.IMAGE_EXT):
                    imgs.append(core.load_image(p))
                else:
                    continue
                names.append(os.path.basename(p))
            except Exception:
                warn(self, f"Не удалось открыть {os.path.basename(p)}.")
        if not imgs:
            return False
        self.src_images = imgs
        q = imgs[0]
        if max(q.width(), q.height()) > 2400:
            q = q.scaled(2400, 2400, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.image = core.qimage_jpg_bytes(q, 85)
        self.att_lbl.setText(f"{', '.join(names)[:40]} · стр.: {len(imgs)}")
        return True

    def detach(self):
        self.image = None
        self.src_images = []
        self.att_lbl.setText("")

    # ---------- офлайн
    def _bg(self, text, fn, done, *args):
        self.status.setText(text)
        self.busy.start()

        def ok(res):
            self.busy.stop()
            done(res)

        def fail(err):
            self.busy.stop()
            self.status.setText("")
            warn(self, err)
        run_async(fn, ok, fail, *args)

    def offline_ocr(self):
        if not self.src_images:
            self.attach()
            if not self.src_images:
                return
        imgs = list(self.src_images)

        def job():
            parts = []
            for i, q in enumerate(imgs):
                t = offline.ocr_qimage(q)
                parts.append(t if len(imgs) == 1 else f"— Страница {i + 1} —\n{t}")
            return "\n\n".join(parts)

        def done(res):
            self.out.setPlainText(res or "(текст не найден)")
            self.status.setText(f"Распознано без интернета: {len(res)} символов. Ошибки подчёркнуты красным.")
        self._bg("Распознаю текст…", job, done)

    def _text(self):
        t = self.inp.toPlainText().strip()
        if not t:
            t = self.out.toPlainText().strip()
            if t:
                self.inp.setPlainText(t)
        if not t:
            info(self, "Введите текст слева или распознайте его с фото.")
        return t

    def offline_spell(self):
        t = self._text()
        if not t:
            return

        def done(res):
            text, n = res
            self.out.setPlainText(text)
            self.status.setText(f"Исправлено слов: {n}. Спорные места подчёркнуты — правый клик для вариантов.")
        self._bg("Проверяю орфографию…", offline.autocorrect, done, t)

    def offline_translate(self, to):
        t = self._text()
        if not t:
            return
        pair = ("ru_en" if to == "en" else "en_ru")
        if not offline.translator_ready(pair):
            if not ask(self, "Офлайн-переводчик ещё не установлен.\nСкачать его сейчас (~100 МБ на направление)? "
                             "Это нужно один раз — потом перевод работает без интернета."):
                return
            dlg = progress_dialog(self, "Скачиваю переводчик… это займёт пару минут", 0)
            dlg.setValue(0)

            def job():
                for p in ("ru_en", "en_ru"):
                    if not offline.translator_ready(p):
                        offline.install_model(p)
                return True

            def done(_):
                dlg.close()
                self.on_show()
                self.offline_translate(to)

            def fail(err):
                dlg.close()
                warn(self, err + "\n\nМожно установить из файла .argosmodel: Настройки → Офлайн-библиотека.")
            run_async(job, done, fail)
            return

        def done(res):
            self.out.setPlainText(res)
            self.status.setText("Переведено без интернета.")
        self._bg("Перевожу…", offline.translate, done, t, to)

    # ---------- нейросеть
    def run(self, task, extra=""):
        text = self.inp.toPlainText().strip()
        if task == "ocr" or (not text and self.image is not None and task != "custom"):
            if self.image is None:
                info(self, "Прикрепите фото или скан документа.")
                return
            fn, args = ai.ocr_image, (self.image,)
        elif task == "custom":
            if not extra.strip():
                return
            prompt = extra + (f"\n\nТекст:\n{text}" if text else "")
            fn, args = ai.ask_ai, (prompt, self.image)
        else:
            if not text:
                info(self, "Введите или вставьте текст слева.")
                return
            fn, args = ai.ask_ai, (ai.task_prompt(task, text, extra),)

        def done(res):
            self.out.setPlainText(res)
            self.status.setText("Готово.")
        self._bg("Нейросеть работает…", fn, done, *args)

    def print_out(self):
        t = self.out.toPlainText().strip() or self.inp.toPlainText().strip()
        if not t:
            return
        n, r = core.text_to_sheets(t, "A4")
        core.print_pages(n, r, core.PrintOptions(title=t.strip().split("\n")[0][:60] or "Текст", gray=True, kind="text", text=t), self)

    def save_pdf(self):
        t = self.out.toPlainText().strip()
        if not t:
            return
        path = save_file(self, "Сохранить текст в PDF", "Текст.pdf")
        if path:
            import fitz
            doc = fitz.open()
            n, r = core.text_to_sheets(t, "A4")
            # текстовый PDF (с выделяемым текстом)
            ff = core.font_file("Arial")
            rest = t
            while rest:
                page = doc.new_page(width=595, height=842)
                rect = fitz.Rect(50, 50, 545, 792)
                # подбираем, сколько строк влезает
                lines = rest.split("\n")
                lo, hi = 1, len(lines)
                fit = 1
                while lo <= hi:
                    mid = (lo + hi) // 2
                    chunk = "\n".join(lines[:mid])
                    tmp = fitz.open()
                    tp = tmp.new_page(width=595, height=842)
                    kw = dict(fontsize=11)
                    if ff:
                        kw.update(fontfile=ff, fontname="Fa")
                    if tp.insert_textbox(rect, chunk, **kw) >= 0:
                        fit = mid
                        lo = mid + 1
                    else:
                        hi = mid - 1
                kw = dict(fontsize=11)
                if ff:
                    kw.update(fontfile=ff, fontname="Fa")
                page.insert_textbox(rect, "\n".join(lines[:fit]), **kw)
                rest = "\n".join(lines[fit:])
            doc.save(path, garbage=3, deflate=True)
            core.open_path(path)


# =================================================================== Принтер
class InkWidget(QWidget):
    def __init__(self, compact=False):
        super().__init__()
        self.compact = compact
        self.setMinimumHeight(48 if compact else 170)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        from . import inklevel
        ink = inklevel.levels()
        if not ink:
            return
        cols = [("K", "#22252B", "Чёрный"), ("C", "#14A3C7", "Голубой"), ("M", "#C7287A", "Пурпурный"),
                ("Y", "#E5B800", "Жёлтый")]
        pal = core.palette()
        n = len(cols)
        gap = 6 if self.compact else 18
        cap = 0 if self.compact else 40
        w = (self.width() - gap * (n - 1)) / n
        h = self.height() - cap
        for i, (k, c, name) in enumerate(cols):
            x = i * (w + gap)
            if k not in ink:
                continue
            v = max(0.0, min(100.0, ink[k]))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(pal["panel2"]))
            p.drawRoundedRect(QRectF(x, 0, w, h), 4, 4)
            p.setBrush(QColor(c))
            hh = h * v / 100
            p.drawRoundedRect(QRectF(x, h - hh, w, hh), 4, 4)
            if not self.compact:
                p.setPen(QColor(pal["text"]))
                p.drawText(QRectF(x, h + 4, w, 18), Qt.AlignCenter, f"{v:.0f}%")
                p.setPen(QColor(pal["text2"]))
                p.drawText(QRectF(x, h + 20, w, 18), Qt.AlignCenter, name)
                if v < 15:
                    p.setPen(QColor(pal["err"]))
                    p.drawText(QRectF(x, 4, w, 18), Qt.AlignCenter, "долить")


class PrinterPage(Page):
    title = "Принтер и обслуживание"

    def __init__(self, on_printer_changed=None):
        super().__init__()
        self.on_printer_changed = on_printer_changed
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(16)
        self.printer_cb = QComboBox()
        self.printer_cb.setMinimumWidth(320)
        self.printer_cb.currentIndexChanged.connect(self.printer_changed)
        ref = button("Обновить")
        ref.clicked.connect(self.reload)
        self.state = label("", "Chip")
        root.addWidget(hbox(label("Принтер", "H2"), self.printer_cb, ref, self.state, None))

        grid = QGridLayout()
        grid.setSpacing(16)
        # чернила
        ink_box = QFrame()
        ink_box.setObjectName("Panel")
        il = QVBoxLayout(ink_box)
        il.setContentsMargins(18, 14, 18, 14)
        il.addWidget(label("Чернила — данные самого принтера", "H2"))
        self.ink = InkWidget()
        il.addWidget(self.ink)
        self.ink_note = label("", "Muted", wrap=True)
        il.addWidget(self.ink_note)
        self.ink_ip = QLineEdit(core.settings().get("printer_ip", ""))
        self.ink_ip.setPlaceholderText("IP принтера (необязательно)")
        self.ink_ip.setMaximumWidth(190)
        upd = button("Обновить", icon_name="rotate", tip="Спросить уровень у принтера; если адрес неизвестен — "
                                                          "поискать принтер в сети")
        upd.clicked.connect(self.ink_refresh)
        il.addWidget(hbox(upd, self.ink_ip, None))
        from . import inklevel
        inklevel.bus.changed.connect(self.ink_show)
        grid.addWidget(ink_box, 0, 0)
        # обслуживание
        mb = QFrame()
        mb.setObjectName("Panel")
        ml = QVBoxLayout(mb)
        ml.setContentsMargins(18, 14, 18, 14)
        ml.setSpacing(8)
        ml.addWidget(label("Обслуживание", "H2"))
        items = [
            ("Тестовая страница цветов", "Проверить, все ли цвета печатают ровно, без полос", self.test_page),
            ("Цвет под бумагу (калибровка)", "Поправки яркости, насыщенности и оттенка для каждой бумаги",
             lambda: __import__("printstudio.color", fromlist=["ColorDialog"]).ColorDialog(self).exec()),
            ("Проверка дюз и чистка (драйвер Canon)", "Откроет настройки драйвера → вкладка «Обслуживание»",
             lambda: self.printui("/e")),
            ("Очередь печати", "Посмотреть и отменить задания", lambda: self.printui("/o")),
            ("Свойства принтера", "Порт, общий доступ, драйвер", lambda: self.printui("/p")),
        ]
        items.append(("Веб-страница принтера", "Сетевая панель Canon: уровень чернил, обновления, сеть",
                      self.open_printer_web))
        for name, tip, fn in items:
            b = button(name)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            ml.addWidget(b)
            ml.addWidget(label(tip, "Muted"))
        ml.addStretch(1)
        grid.addWidget(mb, 0, 1)
        # статистика
        sb = QFrame()
        sb.setObjectName("Panel")
        sl = QVBoxLayout(sb)
        sl.setContentsMargins(18, 14, 18, 14)
        sl.addWidget(label("Статистика", "H2"))
        self.stats = label("", None, wrap=True)
        sl.addWidget(self.stats)
        self.cost = QDoubleSpinBox()
        self.cost.setRange(0, 1000)
        self.cost.setDecimals(2)
        self.cost.setMinimumWidth(110)
        self.cost.setValue(float(core.settings().get("sheet_cost", 0)))
        self.cost.setToolTip("Сколько в среднем стоит один лист (бумага + чернила). Нужно только для оценки расходов.")
        self.cost.valueChanged.connect(lambda v: (core.settings().__setitem__("sheet_cost", v), self.stats_show()))
        rep = button("Отчёт CSV…", icon_name="save", tip="Сохранить список напечатанного за всё время (для Excel)")
        rep.clicked.connect(self.report_csv)
        sl.addWidget(hbox(label("Цена листа:"), self.cost, rep, None))
        grid.addWidget(sb, 1, 0)
        tb = QFrame()
        tb.setObjectName("Panel")
        tl = QVBoxLayout(tb)
        tl.setContentsMargins(18, 14, 18, 14)
        tl.addWidget(label("Подсказки по G3470", "H2"))
        tl.addWidget(label(
            "• Бумага — в задний лоток, стороной для печати к себе, до 100 листов A4.\n"
            "• Фотобумага — блестящей стороной к себе, в драйвере выберите тот же тип бумаги.\n"
            "• Полосы на печати — сделайте «Проверку дюз», затем «Чистку». Глубокую чистку — не чаще раза в сутки.\n"
            "• Двусторонняя печать — ручная: в «Документах» включите «Двусторонняя», программа подскажет.\n"
            "• Если принтер «Не в сети» — перезапустите его и роутер, проверьте Wi-Fi лампу.",
            "Muted", wrap=True))
        grid.addWidget(tb, 1, 1)
        gw = QWidget()
        gw.setLayout(grid)
        root.addWidget(gw)
        root.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll(inner))
        self.reload()

    def reload(self):
        self.printer_cb.blockSignals(True)
        self.printer_cb.clear()
        names = core.printer_names()
        for n in names:
            self.printer_cb.addItem(n)
        cur = core.guess_printer()
        i = self.printer_cb.findText(cur)
        if i >= 0:
            self.printer_cb.setCurrentIndex(i)
        self.printer_cb.blockSignals(False)
        self.on_show()

    def printer_changed(self):
        core.settings()["printer"] = self.printer_cb.currentText()
        self.on_show()
        if self.on_printer_changed:
            self.on_printer_changed()

    def on_show(self):
        text, kind = core.printer_state(core.guess_printer())
        self.state.setText(text)
        self.state.setObjectName({"ok": "Chip", "warn": "ChipWarn", "err": "ChipErr"}[kind])
        self.state.setStyleSheet("")
        self.ink_show()
        self.stats_show()

    def month_sheets(self, days=30):
        from . import jobs
        t0 = time.time() - days * 86400
        return sum(int(it.get("pages") or 0) * max(1, int(it.get("copies") or 1))
                   for it in jobs.archive_items() if it.get("kind") == "print" and it.get("time", 0) >= t0)

    def stats_show(self):
        st = core.settings()["stats"]
        n = self.month_sheets()
        price = float(core.settings().get("sheet_cost", 0) or 0)
        extra = f"\nЗа 30 дней: {n} стр." + (f" ≈ {n * price:.0f} (по {price:g} за лист)" if price else "")
        self.stats.setText(f"Напечатано листов: {st.get('sheets', 0)}\nФотографий: {st.get('photos', 0)}\n"
                           f"Сканов: {st.get('scans', 0)}\nКопий: {st.get('copies', 0)}" + extra)

    def report_csv(self):
        import csv
        from . import jobs
        from .widgets import save_file
        fn = save_file(self, "Отчёт о печати", f"Отчёт_печать_{time.strftime('%Y-%m-%d')}.csv", "CSV (*.csv)")
        if not fn:
            return
        price = float(core.settings().get("sheet_cost", 0) or 0)
        with open(fn, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow(["Дата", "Название", "Тип", "Страниц", "Копий", "Листов всего", "Стоимость"])
            for it in reversed(jobs.archive_items()):
                pg, cp = int(it.get("pages") or 0), max(1, int(it.get("copies") or 1))
                w.writerow([time.strftime("%d.%m.%Y %H:%M", time.localtime(it.get("time", 0))), it.get("title", ""),
                            {"print": "печать", "scan": "скан", "save": "сохранено"}.get(it.get("kind"), it.get("kind")),
                            pg, cp, pg * cp, round(pg * cp * price, 2) if it.get("kind") == "print" and price else ""])

    def open_printer_web(self):
        from . import inklevel
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        host = (core.settings().get("printer_ip") or "").strip() or inklevel.state().get("host") or ""
        if not host:
            info(self, "Адрес принтера пока неизвестен. Нажмите «Обновить» рядом с уровнем чернил или впишите IP.")
            return
        QDesktopServices.openUrl(QUrl(f"http://{host}/"))

    def ink_refresh(self):
        from . import inklevel
        core.settings()["printer_ip"] = self.ink_ip.text().strip()
        core.settings().save()
        self.ink_note.setText("Спрашиваю принтер… (поиск в сети может занять до минуты)")
        inklevel.refresh(core.guess_printer(), deep=True)

    def ink_show(self):
        from . import inklevel
        st = inklevel.state()
        lv = inklevel.levels()
        self.ink.setVisible(bool(lv))
        if lv:
            t = time.strftime("%d.%m %H:%M", time.localtime(st.get("time", 0)))
            self.ink_note.setText(f"Принтер {st.get('host', '')} сообщил уровень {t}. Это оценка самого "
                                  "принтера: после заправки сбросьте счётчик на принтере, как в инструкции Canon.")
        else:
            why = st.get("why") or "Уровень ещё не запрашивался."
            self.ink_note.setText(why + " Индикатор скрыт, чтобы не показывать неверные цифры — смотрите на "
                                  "окошки баков спереди. Если принтер подключён по Wi-Fi, укажите его IP "
                                  "(напечатайте страницу сетевых настроек) и нажмите «Обновить».")
        self.ink.update()

    def printui(self, flag):
        name = core.guess_printer()
        if not name:
            warn(self, "Принтер не найден.")
            return
        if not core.IS_WIN:
            warn(self, "Доступно в Windows.")
            return
        core.run_hidden(["rundll32", "printui.dll,PrintUIEntry", flag, "/n", name])

    def test_page(self):
        def render(i, dpi):
            img = core.new_sheet("A4", False, dpi)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            k = dpi / 25.4
            f = QFont("Segoe UI")
            f.setPixelSize(int(6 * k))
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#000"))
            p.drawText(QRectF(15 * k, 12 * k, 180 * k, 10 * k), Qt.AlignLeft, "PrintStudio — тест цветов Canon G3470")
            cols = ["#000000", "#00AEEF", "#EC008C", "#FFF200", "#FF0000", "#00A651", "#2E3192", "#808080"]
            for n, c in enumerate(cols):
                p.fillRect(QRectF(15 * k + n * 22.5 * k, 30 * k, 20 * k, 40 * k), QColor(c))
            for row, c in enumerate(["#000000", "#00AEEF", "#EC008C", "#FFF200"]):
                g = QLinearGradient(15 * k, 0, 195 * k, 0)
                g.setColorAt(0, QColor("#FFFFFF"))
                g.setColorAt(1, QColor(c))
                p.fillRect(QRectF(15 * k, (80 + row * 18) * k, 180 * k, 14 * k), g)
            p.setPen(QPen(QColor("#000"), max(1, dpi / 300)))
            for n in range(60):
                x = (15 + n * 3) * k
                p.drawLine(int(x), int(160 * k), int(x + 20 * k), int(200 * k))
            f.setBold(False)
            f.setPixelSize(int(3.2 * k))
            p.setFont(f)
            p.drawText(QRectF(15 * k, 210 * k, 180 * k, 60 * k), Qt.TextWordWrap,
                       "Если в полосах цвета есть белые линии или пропуски — выполните «Проверку дюз» и «Чистку» "
                       "в разделе «Обслуживание». Наклонные линии должны быть ровными, без ступенек.\n"
                       "Съешь же ещё этих мягких французских булок, да выпей чаю. 0123456789")
            p.end()
            return img
        core.print_pages(1, render, core.PrintOptions(title="Тест цветов", dpi=300, kind="photo", eco=False), self)


# =================================================================== Настройки
class SettingsPage(Page):
    title = "Настройки"

    def __init__(self, apply_theme=None):
        super().__init__()
        self.apply_theme = apply_theme
        s = core.settings()
        inner = QWidget()
        root = QVBoxLayout(inner)
        root.setContentsMargins(24, 18, 24, 24)
        root.setSpacing(14)

        root.addWidget(label("Внешний вид", "H2"))
        keys = [k for k, _ in core.THEME_NAMES]
        self.theme = Seg([n for _, n in core.THEME_NAMES], keys.index(s["theme"]) if s["theme"] in keys else 0)
        self.theme.changed.connect(self.theme_changed)
        root.addWidget(hbox(label("Тема:"), self.theme, None))
        sw = []
        auto = QPushButton("Цвет темы")
        auto.setToolTip("Акцент, подобранный к выбранной теме")
        auto.clicked.connect(lambda: self.accent(""))
        sw.append(auto)
        for c in ("#2F6FED", "#1C98A5", "#2FB35A", "#E8A33D", "#E0662B", "#DE5580", "#7A4FE0", "#5A6B85"):
            b = QPushButton()
            b.setFixedSize(30, 30)
            b.setStyleSheet(f"background:{c}; border-radius:15px; border:2px solid rgba(255,255,255,0.7);")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, c=c: self.accent(c))
            sw.append(b)
        own = QPushButton("Свой цвет…")
        own.clicked.connect(self.accent_custom)
        sw.append(own)
        root.addWidget(hbox(label("Акцент:"), *sw, None))
        from . import extras
        sc_names = [n for n, _ in extras.SCALES]
        cur = float(s.get("ui_scale", 1.0))
        self.scale_seg = Seg(sc_names, min(range(len(extras.SCALES)), key=lambda i: abs(extras.SCALES[i][1] - cur)))
        self.scale_seg.changed.connect(self.scale_changed)
        root.addWidget(hbox(label("Размер интерфейса:"), self.scale_seg, None))
        self.auto_theme = toggle("Автотема: тёмная вечером и ночью (с 20:00 до 7:00), светлая днём", s.get("auto_theme", False))
        self.auto_theme.toggled.connect(lambda v: (core.settings().__setitem__("auto_theme", v), core.settings().save()))
        self.restore_page = toggle("Открывать на том разделе, где закончили", s.get("restore_page", False))
        self.restore_page.toggled.connect(lambda v: (core.settings().__setitem__("restore_page", v), core.settings().save()))
        root.addWidget(self.auto_theme)
        root.addWidget(self.restore_page)
        helpb = button("Справка и горячие клавиши (F1)", icon_name="star")
        helpb.clicked.connect(lambda: extras.HelpDialog(self).exec())
        datab = button("Папка данных", icon_name="open", tip="Настройки, архив, журнал ошибок")
        datab.clicked.connect(lambda: extras.open_folder(core.data_dir()))
        logb = button("Журнал ошибок", tip="Файл, который стоит прислать, если что-то работает неправильно")
        logb.clicked.connect(self.open_log)
        resetb = button("Сбросить вид", tip="Тема, акцент, размер и эффекты вернутся к начальным")
        resetb.clicked.connect(self.reset_look)
        root.addWidget(hbox(helpb, datab, logb, resetb, None))
        self.fx_effects = toggle("3D-анимации: подъём, наклон, переворот плиток, переходы страниц",
                                 s.get("effects", True), "Выключите на слабом компьютере")
        self.fx_icons = toggle("Объёмные иконки", s.get("icons3d", True))
        self.fx_bg = toggle("Живой фон на главной", s.get("bg_anim", True))
        self.fx_snd = toggle("Тихие звуки интерфейса", s.get("sounds", True))
        for w, k in ((self.fx_effects, "effects"), (self.fx_icons, "icons3d"), (self.fx_bg, "bg_anim"),
                     (self.fx_snd, "sounds")):
            w.toggled.connect(lambda v, k=k: self.fx_set(k, v))
        root.addWidget(hbox(self.fx_effects, 20, self.fx_icons, None))
        root.addWidget(hbox(self.fx_bg, 20, self.fx_snd, None))

        root.addWidget(label("Печать", "H2"))
        self.margin = QDoubleSpinBox()
        self.margin.setRange(0, 20)
        self.margin.setValue(s["margin_mm"])
        self.margin.setSuffix(" мм")
        self.margin.setMinimumWidth(112)
        self.margin.valueChanged.connect(lambda v: core.settings().__setitem__("margin_mm", v))
        self.confirm = QSpinBox()
        self.confirm.setRange(0, 500)
        self.confirm.setSpecialValueText("не спрашивать")
        self.confirm.setSuffix(" листов")
        self.confirm.setMinimumWidth(140)
        self.confirm.setValue(int(s.get("confirm_sheets", 20)))
        self.confirm.setToolTip("Если задание больше этого числа листов, программа переспросит перед печатью")
        self.confirm.valueChanged.connect(lambda v: core.settings().__setitem__("confirm_sheets", v))
        root.addWidget(hbox(label("Поля по умолчанию"), self.margin, 20, label("Подтверждать печать больше"),
                            self.confirm, None))
        self.drv = toggle("Показывать окно драйвера перед каждой печатью (тип бумаги, без полей, качество)",
                          s["driver_dialog"])
        self.drv.toggled.connect(lambda v: core.settings().__setitem__("driver_dialog", v))
        root.addWidget(self.drv)
        for key, text, tip in (
                ("paper_auto", "Сам выставлять тип бумаги в драйвере Canon (обычная, глянец, матовая)",
                 "Перед печатью выбранный в программе тип бумаги передаётся драйверу, после — возвращается прежний"),
                ("eco_draft", "В режиме экономии печатать документы черновым качеством",
                 "Быстрее и меньше чернил. Фото печатаются как обычно"),
                ("page_check", "Перед печатью искать пустые и почти целиком тёмные страницы",
                 "Покажет найденные страницы и предложит пропустить или осветлить их")):
            t = toggle(text, s.get(key, True), tip)
            t.toggled.connect(lambda v, k=key: (core.settings().__setitem__(k, v), core.settings().save()))
            root.addWidget(t)
            setattr(self, "t_" + key, t)
        self.dir_lbl = label(s["save_dir"], "Muted")
        ch = button("Изменить папку")
        ch.clicked.connect(self.choose_dir)
        op = button("Открыть")
        op.clicked.connect(lambda: core.open_path(core.settings()["save_dir"]))
        root.addWidget(hbox(label("Папка для сканов и PDF:"), self.dir_lbl, ch, op, None))

        root.addWidget(label("Меню", "H2"))
        root.addWidget(label("Снимите галочки с разделов, которыми не пользуетесь, — они пропадут из меню слева. "
                             "Открыть скрытый раздел всё равно можно через поиск Ctrl+K.", "Muted", wrap=True))
        self.nav_box = QGridLayout()
        self.nav_box.setHorizontalSpacing(24)
        nw = QWidget()
        nw.setLayout(self.nav_box)
        root.addWidget(nw)
        self.nav_checks = {}

        root.addWidget(label("Резервная копия", "H2"))
        root.addWidget(label("Сохраняет темы, пресеты, калибровки и настройки печати в один файл — чтобы перенести "
                             "программу на другой компьютер. Ключи нейросетей в файл не попадают.", "Muted", wrap=True))
        bk = button("Сохранить настройки в файл…", icon_name="save")
        bk.clicked.connect(self.backup_save)
        rs = button("Загрузить из файла…", icon_name="open")
        rs.clicked.connect(self.backup_load)
        root.addWidget(hbox(bk, rs, None))

        root.addWidget(label("Нейросети", "H2"))
        root.addWidget(label("Основная — Gemini (бесплатный ключ в Google AI Studio). Остальные — по желанию. "
                             "Ключи хранятся только на этом компьютере.", "Muted", wrap=True))
        self.prov = combo([(k, v["name"]) for k, v in ai.PROVIDERS.items()], s["ai_provider"])
        self.prov.currentIndexChanged.connect(lambda: core.settings().__setitem__("ai_provider", self.prov.currentData()))
        test = button("Проверить")
        test.clicked.connect(self.test_ai)
        root.addWidget(hbox(label("Использовать:"), self.prov, test, None))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.addWidget(label("Сервис", "Muted"), 0, 0)
        grid.addWidget(label("Ключ API", "Muted"), 0, 1)
        grid.addWidget(label("Модель", "Muted"), 0, 2)
        self.keys = {}
        self.models = {}
        for r, (k, v) in enumerate(ai.PROVIDERS.items(), start=1):
            grid.addWidget(label(v["name"]), r, 0)
            ke = QLineEdit(s["ai_keys"].get(k, ""))
            ke.setEchoMode(QLineEdit.Password)
            ke.setPlaceholderText("вставьте ключ")
            ke.textChanged.connect(lambda t, k=k: self.set_key(k, t))
            me = QLineEdit(s["ai_models"].get(k, ""))
            me.textChanged.connect(lambda t, k=k: self.set_model(k, t))
            get = button("Получить ключ")
            get.clicked.connect(lambda _=False, url=v["site"]: QDesktopServices.openUrl(QUrl(url)))
            grid.addWidget(ke, r, 1)
            grid.addWidget(me, r, 2)
            grid.addWidget(get, r, 3)
            self.keys[k] = ke
            self.models[k] = me
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 1)
        gw = QWidget()
        gw.setLayout(grid)
        root.addWidget(gw)

        root.addWidget(label("Офлайн-библиотека (русский + английский)", "H2"))
        self.off_lbl = label("", "Muted", wrap=True)
        root.addWidget(self.off_lbl)
        dl = button("Скачать переводчик (~200 МБ)")
        dl.clicked.connect(self.download_translator)
        ff = button("Установить из файла .argosmodel")
        ff.clicked.connect(self.install_translator_file)
        root.addWidget(hbox(dl, ff, None))
        self.off_busy = BusyBar()
        root.addWidget(self.off_busy)

        root.addWidget(label("О программе", "H2"))
        root.addWidget(label(f"{core.APP_NAME} {core.APP_VERSION} для Canon PIXMA G3470. Горячие клавиши: Ctrl+P — печать, "
                             "Ctrl+O — открыть, Ctrl+1…9 — разделы, Ctrl+S — сохранить, Ctrl+Z — отменить, "
                             "Пробел — следующий скан.", "Muted", wrap=True))
        lg = button("Открыть журнал ошибок")
        lg.clicked.connect(lambda: core.open_path(os.path.join(core.data_dir(), "error.log")))
        root.addWidget(hbox(lg, None))
        root.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll(inner))

    def set_nav(self, nav, apply):
        """nav: [(key, name)]; apply() — перестроить меню."""
        hidden = set(core.settings().get("hidden_pages") or [])
        n = 0
        for key, name in nav:
            if key in ("home", "settings"):
                continue
            c = toggle(name, key not in hidden)
            c.toggled.connect(lambda v, k=key: self._nav_toggle(k, v, apply))
            self.nav_box.addWidget(c, n % 5, n // 5)
            self.nav_checks[key] = c
            n += 1

    def _nav_toggle(self, key, visible, apply):
        h = [k for k in (core.settings().get("hidden_pages") or []) if k != key]
        if not visible:
            h.append(key)
        core.settings()["hidden_pages"] = h
        core.settings().save()
        apply()

    def scale_changed(self, i):
        from . import extras
        core.settings()["ui_scale"] = extras.SCALES[i][1]
        core.settings().save()
        extras.apply_scale()

    def open_log(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        fn = os.path.join(core.data_dir(), "error.log")
        if not os.path.exists(fn):
            info(self, "Журнал пуст — ошибок не было.")
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(fn))

    def reset_look(self):
        if not ask(self, "Вернуть тему, акцент, размер интерфейса и эффекты к начальным значениям?"):
            return
        for k in ("theme", "accent", "ui_scale", "effects", "icons3d", "bg_anim", "sounds", "auto_theme"):
            core.settings()[k] = core.DEFAULTS[k]
        core.settings().save()
        from . import extras
        extras.apply_scale()
        if self.apply_theme:
            self.apply_theme()
        info(self, "Вид сброшен.")

    SECRET = ("ai_keys", "ink_dev", "win_geom", "phone_token", "phone_pairs", "tokens")

    def backup_save(self):
        import json
        from .widgets import save_file
        fn = save_file(self, "Сохранить настройки", f"PrintStudio_настройки_{time.strftime('%Y-%m-%d')}.json",
                       "Настройки (*.json)")
        if not fn:
            return
        data = {k: v for k, v in core.settings().data.items() if k not in self.SECRET}
        data["_app"] = "PrintStudio"
        with open(fn, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        info(self, "Настройки сохранены в файл.")

    def backup_load(self):
        import json
        from .widgets import open_files
        f = open_files(self, "Файл настроек", "Настройки (*.json)")
        if not f:
            return
        try:
            with open(f[0], encoding="utf-8") as fh:
                data = json.load(fh)
            if data.get("_app") != "PrintStudio":
                raise ValueError
        except Exception:
            warn(self, "Это не файл настроек PrintStudio.")
            return
        for k, v in data.items():
            if k != "_app" and k not in self.SECRET and k in core.DEFAULTS:
                core.settings()[k] = v
        core.settings().save()
        if self.apply_theme:
            self.apply_theme()
        info(self, "Настройки загружены. Некоторые изменения заработают после перезапуска программы.")

    def theme_changed(self, i):
        core.settings()["theme"] = core.THEME_NAMES[i][0]
        core.settings()["accent"] = ""
        if self.apply_theme:
            self.apply_theme()

    def accent_custom(self):
        from PySide6.QtWidgets import QColorDialog
        from PySide6.QtGui import QColor
        c = QColorDialog.getColor(QColor(core.palette()["accent"]), self, "Свой цвет акцента")
        if c.isValid():
            self.accent(c.name())

    def fx_set(self, key, v):
        core.settings()[key] = bool(v)
        core.settings().save()
        if self.apply_theme:
            self.apply_theme()

    def accent(self, c):
        core.settings()["accent"] = c
        if self.apply_theme:
            self.apply_theme()

    def choose_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Папка для сохранения", core.settings()["save_dir"])
        if d:
            core.settings()["save_dir"] = d
            self.dir_lbl.setText(d)

    def set_key(self, k, t):
        core.settings()["ai_keys"][k] = t.strip()
        core.settings().save()

    def set_model(self, k, t):
        core.settings()["ai_models"][k] = t.strip()
        core.settings().save()

    def update_offline(self):
        ocr = "✓ Распознавание текста — встроено" if offline.ocr_available() else "✗ Распознавание — нет языковых файлов"
        tr = ("✓ Перевод RU ↔ EN — установлен" if offline.translator_ready() else
              "• Перевод RU ↔ EN — скачайте один раз, дальше работает без интернета")
        self.off_lbl.setText(f"{ocr}\n✓ Проверка орфографии — встроена\n{tr}")

    def download_translator(self):
        self.off_busy.start()
        self.off_lbl.setText("Скачиваю модели перевода… можно продолжать работу.")

        def job():
            for p in ("ru_en", "en_ru"):
                if not offline.translator_ready(p):
                    offline.install_model(p)
            return True

        def done(_):
            self.off_busy.stop()
            self.update_offline()
            info(self, "Переводчик установлен ✓ Теперь перевод работает без интернета.")

        def fail(e):
            self.off_busy.stop()
            self.update_offline()
            warn(self, e)
        run_async(job, done, fail)

    def install_translator_file(self):
        files = open_files(self, "Файлы моделей перевода", "Модели Argos (*.argosmodel *.zip)")
        if not files:
            return
        try:
            for f in files:
                n = os.path.basename(f).lower()
                pair = "en_ru" if ("en_ru" in n or "en-ru" in n) else "ru_en"
                offline.install_model(pair, src_file=f)
            self.update_offline()
            info(self, "Готово ✓")
        except Exception as ex:
            warn(self, f"Не удалось установить: {ex}")

    def test_ai(self):
        def done(r):
            info(self, "Связь с нейросетью есть ✓\nОтвет: " + r[:200])

        def fail(e):
            warn(self, "Не работает: " + e)
        run_async(ai.ask_ai, done, fail, "Ответь одним словом: работает?")

    def on_show(self):
        keys = [k for k, _ in core.THEME_NAMES]
        t = core.settings()["theme"]
        self.theme.set_index(keys.index(t) if t in keys else 0)
        self.update_offline()
