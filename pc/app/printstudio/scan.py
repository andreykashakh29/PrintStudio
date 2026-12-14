"""Сканер (WIA): многостраничный скан в PDF, копия, копия удостоверения."""
import os, io, time, tempfile
from PySide6.QtCore import Qt, QRectF, QSize
from PySide6.QtGui import QPainter, QKeySequence, QShortcut, QColor, QTransform
from PySide6.QtWidgets import (QApplication, QWidget, QHBoxLayout, QVBoxLayout, QListWidgetItem, QLineEdit, QStackedWidget,
                               QComboBox)

from . import core, ai
from .widgets import (BusyBar, label, hbox, vbox, button, Seg, field, toggle, spin, combo, SheetPreview, ThumbList,
                      thumb_icon, open_files, save_file, IMG_FILTER, RightPanel, info, warn, ask, run_async)
from .pages_photo import Page

WIA_JPEG = "{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}"
WIA_BMP = "{B96B3CAB-0728-11D3-9D7B-0000F81EF32E}"


# ---------------------------------------------------------------- WIA
def _iter(coll):
    try:
        return list(coll)
    except Exception:
        out = []
        for i in range(1, coll.Count + 1):
            out.append(coll.Item(i))
        return out


def _prop(props, name):
    for p in _iter(props):
        try:
            if p.Name == name:
                return p.Value
        except Exception:
            pass
    return None


def list_scanners():
    if not core.IS_WIN:
        return []
    import comtypes, comtypes.client as cc
    comtypes.CoInitialize()
    try:
        dm = cc.CreateObject("WIA.DeviceManager", dynamic=True)
        res = []
        for di in _iter(dm.DeviceInfos):
            if di.Type == 1:
                res.append((di.DeviceID, _prop(di.Properties, "Name") or "Сканер"))
        return res
    finally:
        comtypes.CoUninitialize()


def wia_scan(device_id, dpi, intent, use_ui=False):
    """Сканирует один лист со стекла. Возвращает байты изображения."""
    import comtypes, comtypes.client as cc
    comtypes.CoInitialize()
    try:
        tmp = os.path.join(tempfile.gettempdir(), f"ps_scan_{int(time.time() * 1000)}.jpg")
        if use_ui:
            dlg = cc.CreateObject("WIA.CommonDialog", dynamic=True)
            img = dlg.ShowAcquireImage(1, intent, 131072, WIA_JPEG, False, True, False)
            if img is None:
                return None
        else:
            dm = cc.CreateObject("WIA.DeviceManager", dynamic=True)
            info = None
            for di in _iter(dm.DeviceInfos):
                if di.DeviceID == device_id:
                    info = di
            if info is None:
                raise RuntimeError("сканер не найден — проверьте, что принтер включён")
            dev = info.Connect()
            item = _iter(dev.Items)[0]

            def setp(pid, val=None, use_max=False):
                for pr in _iter(item.Properties):
                    try:
                        if pr.PropertyID == pid:
                            v = val
                            if use_max:
                                try:
                                    v = pr.SubTypeMax
                                except Exception:
                                    v = val
                            pr.Value = v
                            return
                    except Exception:
                        pass
            setp(6146, intent)       # тип: 1 цвет, 2 серый, 4 текст
            setp(6147, dpi)          # разрешение по горизонтали
            setp(6148, dpi)
            setp(6149, 0)
            setp(6150, 0)
            setp(6151, int(8.27 * dpi), use_max=True)
            setp(6152, int(11.69 * dpi), use_max=True)
            img = item.Transfer(WIA_JPEG)
        if os.path.exists(tmp):
            os.remove(tmp)
        img.SaveFile(tmp)
        with open(tmp, "rb") as f:
            data = f.read()
        try:
            os.remove(tmp)
        except Exception:
            pass
        return data
    finally:
        comtypes.CoUninitialize()


# ---------------------------------------------------------------- обработка
def postprocess(data, color_mode, autocrop, dpi):
    from PIL import Image, ImageOps, ImageFilter
    im = Image.open(io.BytesIO(data))
    im.load()
    im = im.convert("RGB")
    if autocrop:
        im = crop_content(im, dpi)
    if color_mode == 1:
        im = ImageOps.autocontrast(im.convert("L"), cutoff=0.5).convert("RGB")
    elif color_mode == 2:
        g = ImageOps.autocontrast(im.convert("L"), cutoff=1)
        im = g.point(lambda v: 255 if v > 165 else 0).convert("RGB")
    return im


def crop_content(im, dpi, tight=True):
    """Обрезает белое поле крышки сканера вокруг фото/документа.
    Игнорирует тёмные полосы и тени по краям стекла, пыль и мелкий мусор."""
    import numpy as np
    from PIL import ImageFilter
    W, H = im.size
    k = max(1, max(W, H) // 700)
    sm = im.resize((max(1, W // k), max(1, H // k)))
    a = np.asarray(sm.convert("RGB")).astype(np.int16)
    g = a.mean(axis=2)
    sat = a.max(axis=2) - a.min(axis=2)
    h, w = g.shape
    # фон = самые светлые участки (крышка сканера)
    bg = float(np.percentile(g, 97))
    bg = max(bg, 200.0)
    mask = ((bg - g) > 22) | (sat > 28)
    # края стекла: тень/полоса шириной ~2% — не считаем содержимым
    ex, ey = max(2, int(w * 0.02)), max(2, int(h * 0.02))
    core_m = mask.copy()
    core_m[:ey, :] = False; core_m[-ey:, :] = False
    core_m[:, :ex] = False; core_m[:, -ex:] = False
    # убираем пыль: медианный фильтр
    from PIL import Image as _I
    mimg = _I.fromarray((core_m * 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(5))
    mimg = mimg.filter(ImageFilter.MaxFilter(7))          # склеиваем строки текста/детали фото
    m = np.asarray(mimg) > 0
    rows = m.sum(axis=1); cols = m.sum(axis=0)
    rt = max(2, int(w * 0.01)); ct = max(2, int(h * 0.01))
    ry = np.where(rows >= rt)[0]; cx = np.where(cols >= ct)[0]
    if len(ry) == 0 or len(cx) == 0:
        return im
    y0, y1 = int(ry[0]), int(ry[-1]) + 1
    x0, x1 = int(cx[0]), int(cx[-1]) + 1
    # если содержимое упирается в зону края — фото лежит в углу, доводим до кромки
    if x0 <= ex + 1: x0 = 0
    if y0 <= ey + 1: y0 = 0
    if x1 >= w - ex - 1: x1 = w
    if y1 >= h - ey - 1: y1 = h
    if (x1 - x0) * (y1 - y0) > 0.97 * w * h:
        return im
    if (x1 - x0) < w * 0.04 or (y1 - y0) < h * 0.04:
        return im
    # фото режем строго по краю (+1 мм внутрь, чтобы не было белой кромки), документ — с полем 4 мм
    region = a[y0:y1, x0:x1]
    is_photo = float(((bg - region.mean(axis=2)) > 22).mean()) > 0.55
    X0, Y0, X1, Y1 = x0 * k, y0 * k, min(W, x1 * k), min(H, y1 * k)
    if is_photo and tight:
        X0, Y0, X1, Y1 = refine_edges(im, (X0, Y0, X1, Y1), bg, k)
        inset = int(dpi / 25.4 * 0.6)
        X0 += inset if X0 > 0 else 0; Y0 += inset if Y0 > 0 else 0
        X1 -= inset if X1 < W else 0; Y1 -= inset if Y1 < H else 0
    else:
        pad = int(dpi / 25.4 * 4)
        X0, Y0 = max(0, X0 - pad), max(0, Y0 - pad)
        X1, Y1 = min(W, X1 + pad), min(H, Y1 + pad)
    return im.crop((X0, Y0, X1, Y1))


def refine_edges(im, box, bg, k):
    """Уточняет границы фото на полном разрешении (точность до пикселя)."""
    import numpy as np
    X0, Y0, X1, Y1 = box
    W, H = im.size
    m = 6 * k + 6
    bx0, by0 = max(0, X0 - m), max(0, Y0 - m)
    bx1, by1 = min(W, X1 + m), min(H, Y1 + m)
    g = np.asarray(im.crop((bx0, by0, bx1, by1)).convert("L")).astype(np.int16)
    content = (bg - g) > 22
    rows = content.mean(axis=1); cols = content.mean(axis=0)
    ry = np.where(rows > 0.35)[0]; cx = np.where(cols > 0.35)[0]
    if len(ry) and len(cx):
        nX0, nY0 = bx0 + int(cx[0]), by0 + int(ry[0])
        nX1, nY1 = bx0 + int(cx[-1]) + 1, by0 + int(ry[-1]) + 1
        if abs(nX0 - X0) <= m and abs(nX1 - X1) <= m and abs(nY0 - Y0) <= m and abs(nY1 - Y1) <= m:
            return nX0, nY0, nX1, nY1
    return box


def build_pdf(pages, path, ocr=False, progress=None):
    """pages: список (PIL.Image, dpi, bw). ocr=True — PDF с поиском по тексту (офлайн, RU+EN)."""
    import fitz
    from . import offline
    doc = fitz.open()
    for n, (im, dpi, bw) in enumerate(pages):
        if progress:
            progress(n, len(pages))
        if ocr and offline.ocr_available():
            try:
                src = im.convert("L").convert("RGB") if bw else im
                one = fitz.open("pdf", offline.ocr_pdf_bytes(src, dpi))
                doc.insert_pdf(one)
                continue
            except Exception:
                core.log_error("ocr page")
        w = im.width / dpi * 72
        h = im.height / dpi * 72
        page = doc.new_page(width=w, height=h)
        b = io.BytesIO()
        if bw:
            im.convert("1").save(b, "PNG", optimize=True)
        else:
            im.save(b, "JPEG", quality=85, optimize=True)
        page.insert_image(page.rect, stream=b.getvalue())
    if path:
        doc.save(path, garbage=3, deflate=True)
    return doc


# ---------------------------------------------------------------- страница
class ScanPage(Page):
    title = "Сканер и копия"

    def __init__(self, open_in_editor=None):
        super().__init__()
        self.open_in_editor = open_in_editor
        self.pages = []  # dict(im, dpi, bw)
        self.last_copy = None
        self.id_sides = [None, None]
        self.scanners = []
        self.busy = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        main = QVBoxLayout()
        main.setContentsMargins(18, 14, 18, 14)
        main.setSpacing(10)
        self.mode = Seg(["Скан в PDF", "Копия", "Копия удостоверения"], 0)
        self.mode.changed.connect(self.on_mode)
        self.scanner_cb = QComboBox()
        self.scanner_cb.setMinimumWidth(220)
        ref = button("Найти сканер")
        ref.clicked.connect(self.find_scanners)
        main.addWidget(hbox(self.mode, None, self.scanner_cb, ref))
        self.state = label("", "Hint", wrap=True)
        main.addWidget(self.state)
        self.busy_bar = BusyBar(5)
        main.addWidget(self.busy_bar)

        self.stack = QStackedWidget()
        # --- скан в PDF
        pdfw = QWidget()
        pl = QVBoxLayout(pdfw)
        pl.setContentsMargins(0, 0, 0, 0)
        self.pages_lbl = label("Страницы будущего PDF · 0", "H2")
        rot = button("", icon_name="rotate", tip="Повернуть выбранные")
        rot.clicked.connect(self.rotate_sel)
        dele = button("", icon_name="trash", tip="Удалить выбранные")
        dele.clicked.connect(self.delete_sel)
        imp = button("Из файлов…", tip="Добавить фото документов (например, с телефона)")
        imp.clicked.connect(lambda: self.accept_files(open_files(self, "Фото страниц", IMG_FILTER)))
        docb = button("Документ с фото…", tip="Фото листа с телефона под углом → ровный скан")
        docb.clicked.connect(self.doc_from_photo)
        multi = button("Несколько фото на стекле", tip="Положите 2–4 фото на стекло — программа вырежет и выровняет каждое")
        multi.clicked.connect(self.scan_multi)
        pl.addWidget(hbox(self.pages_lbl, None, imp, rot, dele))
        pl.addWidget(hbox(docb, multi, None))
        self.thumbs = ThumbList(170)
        self.thumbs.filesDropped.connect(self.accept_files)
        self.thumbs.reordered.connect(self.sync_order)
        pl.addWidget(self.thumbs, 1)
        self.scan_more = button("+ Сканировать страницу  (Пробел)", primary=True)
        self.scan_more.setMinimumHeight(52)
        self.scan_more.clicked.connect(self.scan_page)
        pl.addWidget(self.scan_more)
        self.stack.addWidget(pdfw)
        # --- копия
        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.setContentsMargins(0, 0, 0, 0)
        self.copy_prev = SheetPreview()
        cl.addWidget(self.copy_prev, 1)
        self.stack.addWidget(cw)
        # --- удостоверение
        iw = QWidget()
        il = QVBoxLayout(iw)
        il.setContentsMargins(0, 0, 0, 0)
        self.id_prev = SheetPreview()
        il.addWidget(self.id_prev, 1)
        b1 = button("1. Сканировать лицевую сторону")
        b1.clicked.connect(lambda: self.scan_id(0))
        b2 = button("2. Сканировать обратную сторону")
        b2.clicked.connect(lambda: self.scan_id(1))
        il.addWidget(hbox(b1, b2, None))
        self.stack.addWidget(iw)
        main.addWidget(self.stack, 1)
        mw = QWidget()
        mw.setLayout(main)
        root.addWidget(mw, 1)

        rp = RightPanel("Параметры скана")
        self.color = Seg(["Цвет", "Серый", "Ч/Б"], 0)
        rp.add(field("Режим", self.color))
        self.dpi = combo([(150, "150 dpi — быстро"), (200, "200 dpi"), (300, "300 dpi — документы"),
                          (600, "600 dpi — фото")], core.settings()["scan_dpi"])
        rp.add(field("Разрешение", self.dpi))
        self.crop = toggle("Обрезать по содержимому", False, "Для фото, чеков, карточек — убирает пустое поле стекла")
        rp.add(self.crop)
        self.use_ui = toggle("Окно драйвера сканера", False, "Если прямое сканирование не работает")
        rp.add(self.use_ui)
        # pdf
        self.pdf_box = vbox(spacing=10)
        self.name_ed = QLineEdit(time.strftime("Скан_%Y-%m-%d_%H-%M"))
        self.pdf_box.layout().addWidget(field("Имя файла", self.name_ed))
        self.ocr = toggle("Распознать текст в PDF", True, "Без интернета: в PDF можно будет искать и копировать текст")
        self.pdf_box.layout().addWidget(self.ocr)
        rp.add(self.pdf_box)
        # copy
        self.copy_box = vbox(spacing=10)
        self.copies = spin(1, 1, 99)
        self.copy_box.layout().addWidget(field("Копии", self.copies))
        self.scale = Seg(["100%", "Вписать", "Увеличить ×1.41"], 0)
        self.copy_box.layout().addWidget(field("Масштаб", self.scale))
        rp.add(self.copy_box)
        rp.finish()
        self.foot_pdf = vbox(spacing=8)
        clr = button("Очистить")
        clr.clicked.connect(self.clear)
        edb = button("В редактор")
        edb.clicked.connect(self.to_editor)
        self.foot_pdf.layout().addWidget(hbox(clr, edb))
        self.save_b = button("Сохранить PDF", primary=True)
        self.save_b.clicked.connect(self.save_pdf)
        self.foot_pdf.layout().addWidget(self.save_b)
        rp.foot.addWidget(self.foot_pdf)
        self.foot_copy = vbox(spacing=8)
        again = button("Напечатать ещё раз")
        again.clicked.connect(lambda: self.print_copy(self.last_copy))
        self.copy_b = button("Копировать", primary=True)
        self.copy_b.setMinimumHeight(48)
        self.copy_b.clicked.connect(self.do_copy)
        self.foot_copy.layout().addWidget(again)
        self.foot_copy.layout().addWidget(self.copy_b)
        rp.foot.addWidget(self.foot_copy)
        root.addWidget(rp)

        sc = QShortcut(QKeySequence(Qt.Key_Space), self)
        sc.setContext(Qt.WidgetWithChildrenShortcut)
        sc.activated.connect(self.space)
        self.dpi.currentIndexChanged.connect(lambda: core.settings().__setitem__("scan_dpi", self.dpi.currentData()))
        self.on_mode(0)
        self._found = False
        self.update_pages()

    def on_show(self):
        if not self._found:
            self._found = True
            self.find_scanners()

    # ---------- сканер
    def find_scanners(self):
        if not core.IS_WIN:
            self.state.setText("Сканирование работает в Windows. Здесь можно добавить фото страниц «Из файлов…».")
            return
        self.state.setText("Ищу сканер…")

        def done(res):
            self.scanners = res or []
            self.scanner_cb.clear()
            for did, name in self.scanners:
                self.scanner_cb.addItem(name, did)
            for i, (did, name) in enumerate(self.scanners):
                if "canon" in name.lower():
                    self.scanner_cb.setCurrentIndex(i)
            if self.scanners:
                self.state.setText("Положите лист на стекло лицом вниз, к углу со стрелкой, и нажмите кнопку.")
            else:
                self.state.setText("Сканер не найден. Включите принтер, проверьте Wi-Fi/USB и установите драйвер "
                                   "сканера Canon (MP Drivers / ScanGear). Можно включить «Окно драйвера сканера».")

        def fail(err):
            self.state.setText("Не удалось получить список сканеров: " + err)
        run_async(list_scanners, done, fail)

    def _scan(self, on_image, dpi=None, photo=False):
        if self.busy:
            return
        if not core.IS_WIN:
            warn(self, "Сканирование доступно в Windows.")
            return
        did = self.scanner_cb.currentData()
        if not did and not self.use_ui.isChecked():
            warn(self, "Сканер не найден. Нажмите «Найти сканер» или включите «Окно драйвера сканера».")
            return
        dpi = dpi or self.dpi.currentData()
        intent = {0: 1, 1: 2, 2: 4}[self.color.index()]
        self.busy = True
        self.state.setText("Сканирую… не открывайте крышку.")
        self.busy_bar.start()
        cm, crop = self.color.index(), self.crop.isChecked()
        if photo:
            intent, cm, crop = 1, 0, False

        def job():
            data = wia_scan(did, dpi, intent, self.use_ui.isChecked())
            if data is None:
                return None
            return postprocess(data, cm, crop, dpi)

        def done(im):
            self.busy = False
            self.busy_bar.stop()
            if im is None:
                self.state.setText("Сканирование отменено.")
                return
            st = core.settings()["stats"]
            st["scans"] = st.get("scans", 0) + 1
            core.settings().save()
            self.state.setText("Готово. Положите следующий лист и нажмите Пробел.")
            on_image(im, dpi)

        def fail(err):
            self.busy = False
            self.busy_bar.stop()
            self.state.setText("Ошибка сканирования: " + err + "\nПопробуйте включить «Окно драйвера сканера».")
        run_async(job, done, fail)

    def space(self):
        m = self.mode.index()
        if m == 0:
            self.scan_page()
        elif m == 1:
            self.do_copy()

    def on_mode(self, i):
        self.stack.setCurrentIndex(i)
        self.pdf_box.setVisible(i == 0)
        self.copy_box.setVisible(i in (1, 2))
        self.foot_pdf.setVisible(i == 0)
        self.foot_copy.setVisible(i in (1, 2))
        self.copy_b.setText("Копировать" if i == 1 else "Напечатать удостоверение")
        if i == 2:
            self.update_id_preview()

    # ---------- скан в PDF
    def scan_page(self):
        self._scan(lambda im, dpi: self.add_page(im, dpi))

    def doc_from_photo(self, path=None):
        from .docscan import DocScanDialog
        d = DocScanDialog(self, path)
        if d.src is None and not d.open():
            return
        if d.exec() and d.result_img is not None:
            self.pages.append({"im": d.result_img, "dpi": 300, "bw": d.mode.index() == 2})
            self.mode.set_index(0)
            self.on_mode(0)
            self.update_pages()

    def scan_multi(self):
        def got(im, dpi):
            self.split_image(im)
        self._scan(got, dpi=300, photo=True)

    def split_image(self, im):
        from PIL import Image
        from .docscan import SplitDialog
        from . import imgtools as T
        if not isinstance(im, Image.Image):
            im = core.qimage_to_pil(im)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            photos = T.split_photos(im)
        finally:
            QApplication.restoreOverrideCursor()
        if not photos:
            warn(self, "Фото на скане не найдены. Положите фото с промежутками 5–10 мм и не закрывайте крышку "
                       "тёмным предметом.")
            return
        SplitDialog(self, photos, getattr(self, "send_to_photo", None)).exec()

    def add_page(self, im, dpi):
        self.pages.append({"im": im, "dpi": dpi, "bw": self.color.index() == 2})
        self.update_pages()

    def accept_files(self, paths):
        from PIL import Image, ImageOps
        ok = False
        for p in paths:
            if p.lower().endswith(core.IMAGE_EXT):
                try:
                    im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
                    dpi = 200 if max(im.size) < 3000 else 300
                    self.pages.append({"im": im, "dpi": dpi, "bw": False})
                    ok = True
                except Exception:
                    core.log_error("scan import")
        if ok:
            self.mode.set_index(0)
            self.on_mode(0)
            self.update_pages()
        return ok

    def ordered(self):
        return [self.pages[self.thumbs.item(i).data(Qt.UserRole)] for i in range(self.thumbs.count())]

    def sync_order(self, *a):
        self.pages = self.ordered()
        for i in range(self.thumbs.count()):
            self.thumbs.item(i).setData(Qt.UserRole, i)
            self.thumbs.item(i).setText(f"Стр. {i + 1}")

    def update_pages(self):
        self.thumbs.clear()
        for i, pg in enumerate(self.pages):
            q = core.pil_to_qimage(pg["im"].copy().resize((max(1, pg["im"].width // 8), max(1, pg["im"].height // 8))))
            it = QListWidgetItem(thumb_icon(q, 300), f"Стр. {i + 1}")
            it.setData(Qt.UserRole, i)
            self.thumbs.addItem(it)
        self.pages_lbl.setText(f"Страницы будущего PDF · {len(self.pages)}")
        self.save_b.setText(f"Сохранить PDF ({len(self.pages)} стр.)")
        self.save_b.setEnabled(bool(self.pages))

    def rotate_sel(self):
        order = self.ordered()
        for it in self.thumbs.selectedItems():
            pg = order[self.thumbs.row(it)]
            pg["im"] = pg["im"].rotate(-90, expand=True)
        self.pages = order
        self.update_pages()

    def delete_sel(self):
        order = self.ordered()
        rows = {self.thumbs.row(it) for it in self.thumbs.selectedItems()}
        self.pages = [p for i, p in enumerate(order) if i not in rows]
        self.thumbs.clear()
        self.update_pages()

    def clear(self):
        if self.pages and not ask(self, "Удалить все отсканированные страницы?"):
            return
        self.pages = []
        self.thumbs.clear()
        self.update_pages()
        self.name_ed.setText(time.strftime("Скан_%Y-%m-%d_%H-%M"))

    def _pdf_pages(self):
        return [(p["im"], p["dpi"], p["bw"]) for p in self.ordered()]

    def save_pdf(self):
        if not self.pages:
            return
        name = self.name_ed.text().strip() or "Скан"
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        path = os.path.join(core.settings()["save_dir"], name)
        if os.path.exists(path) and not ask(self, f"Файл {name} уже есть. Заменить?"):
            path = save_file(self, "Сохранить PDF", name)
            if not path:
                return
        pages = self._pdf_pages()
        ocr = self.ocr.isChecked()
        self.state.setText("Распознаю текст (без интернета)…" if ocr else "Сохраняю…")
        self.busy_bar.start()

        def job():
            return build_pdf(pages, path, ocr)

        def done(_):
            self.busy_bar.stop()
            self._finish_pdf(path)

        def fail(err):
            self.busy_bar.stop()
            warn(self, "Не удалось сохранить PDF: " + err)
        run_async(job, done, fail)

    def _finish_pdf(self, path):
        core.settings().add_recent(path)
        try:
            import fitz
            from . import jobs
            d = fitz.open(path)
            jobs.archive_add(os.path.basename(path), "scan", None, " ".join(p.get_text() for p in d),
                             path, d.page_count)
            d.close()
        except Exception:
            core.log_error("archive scan")
        self.state.setText(f"Сохранено: {path}")
        if ask(self, f"PDF сохранён:\n{path}\n\nОткрыть папку?"):
            core.open_path(os.path.dirname(path))

    def to_editor(self):
        if not self.pages or not self.open_in_editor:
            return
        import fitz
        tmp = os.path.join(tempfile.gettempdir(), "ps_scan_tmp.pdf")
        doc = build_pdf(self._pdf_pages(), tmp)
        self.open_in_editor(fitz.open("pdf", doc.tobytes()), (self.name_ed.text() or "Скан") + ".pdf")

    # ---------- копия
    def do_copy(self):
        if self.mode.index() == 2:
            self.print_id()
            return
        self._scan(self._copy_scanned, dpi=300 if self.dpi.currentData() >= 300 else self.dpi.currentData())

    def _copy_scanned(self, im, dpi):
        self.last_copy = (im, dpi)
        self.copy_prev.set_image(self._copy_sheet(im, dpi, 50), "Копия")
        self.print_copy(self.last_copy)

    def _copy_sheet(self, im, dpi, out_dpi):
        sheet = core.new_sheet("A4", False, out_dpi)
        p = QPainter(sheet)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        q = core.pil_to_qimage(im)
        k = out_dpi / dpi
        sc = self.scale.index()
        if sc == 1:
            m = core.mm2px(core.settings()["margin_mm"], out_dpi)
            core.draw_image_in(p, q, QRectF(m, m, sheet.width() - 2 * m, sheet.height() - 2 * m), "fit", 0, False)
        else:
            f = 1.0 if sc == 0 else 1.414
            w, h = q.width() * k * f, q.height() * k * f
            x = 0 if not self.crop.isChecked() else (sheet.width() - w) / 2
            y = 0 if not self.crop.isChecked() else core.mm2px(10, out_dpi)
            p.drawImage(QRectF(x, y, w, h), q)
        p.end()
        return sheet

    def print_copy(self, data):
        if not data:
            return
        im, dpi = data
        opts = core.PrintOptions(paper="A4", copies=self.copies.value(), gray=self.color.index() > 0, kind="scan",
                                 dpi=300, title="Копия")
        if core.print_pages(1, lambda i, d: self._copy_sheet(im, dpi, d), opts, self):
            st = core.settings()["stats"]
            st["copies"] = st.get("copies", 0) + self.copies.value()
            core.settings().save()
            self.state.setText("Копия отправлена на печать.")

    # ---------- удостоверение
    def scan_id(self, side):
        def got(im, dpi):
            from PIL import Image
            self.id_sides[side] = (crop_content(im, dpi), dpi)
            self.update_id_preview()
            if side == 0:
                self.state.setText("Переверните документ и нажмите «2. Сканировать обратную сторону».")
        self._scan(got)

    def _id_sheet(self, out_dpi):
        sheet = core.new_sheet("A4", False, out_dpi)
        p = QPainter(sheet)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        y = core.mm2px(20, out_dpi)
        for n, s in enumerate(self.id_sides):
            if s is None:
                h = core.mm2px(55, out_dpi)
                p.setPen(QColor(180, 180, 180))
                p.drawRect(QRectF(core.mm2px(62, out_dpi), y, core.mm2px(86, out_dpi), h))
                p.drawText(QRectF(core.mm2px(62, out_dpi), y, core.mm2px(86, out_dpi), h), Qt.AlignCenter,
                           "лицевая" if n == 0 else "обратная")
            else:
                im, dpi = s
                q = core.pil_to_qimage(im)
                k = out_dpi / dpi
                w, h = q.width() * k, q.height() * k
                p.drawImage(QRectF((sheet.width() - w) / 2, y, w, h), q)
            y += h + core.mm2px(15, out_dpi)
        p.end()
        return sheet

    def update_id_preview(self):
        self.id_prev.set_image(self._id_sheet(50), "Обе стороны на одном листе A4 в натуральную величину")

    def print_id(self):
        if self.id_sides[0] is None:
            warn(self, "Сначала отсканируйте лицевую сторону.")
            return
        opts = core.PrintOptions(paper="A4", copies=self.copies.value(), gray=self.color.index() > 0, kind="scan", dpi=300,
                                 title="Копия удостоверения")
        if core.print_pages(1, lambda i, d: self._id_sheet(d), opts, self):
            self.state.setText("Отправлено на печать.")
