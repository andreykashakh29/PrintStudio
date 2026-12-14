"""Цвет: поправки под каждый тип бумаги, ICC-профили, тестовая таблица, «как будет на бумаге»."""
import os, glob, io

import numpy as np
from PySide6.QtCore import Qt, QRectF, QPointF
from PySide6.QtGui import QImage, QPainter, QColor, QLinearGradient, QFont, QConicalGradient, QRadialGradient
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QSlider, QWidget, QGridLayout, QLabel)

from . import core

DEFAULT = {"bright": 0, "contrast": 0, "sat": 0, "warm": 0, "gamma": 100, "icc": ""}
SLIDERS = [("bright", "Яркость", -30, 30), ("contrast", "Контраст", -30, 30), ("sat", "Насыщенность", -50, 50),
           ("warm", "Тепло ↔ холод", -30, 30), ("gamma", "Средние тона (гамма)", 70, 140)]
# как бумага «съедает» картинку: (насыщенность, чёрная точка, белая точка RGB)
PAPER_SIM = {
    "Обычная бумага": (0.72, 46, (246, 245, 240)),
    "Фотобумага глянцевая": (1.0, 8, (252, 252, 252)),
    "Фотобумага матовая": (0.88, 26, (250, 249, 245)),
    "Плотная / открытки": (0.84, 30, (248, 246, 240)),
    "Конверт": (0.7, 50, (244, 242, 235)),
}


def profiles():
    return core.settings().setdefault("paper_profiles", {})


def profile(media):
    p = dict(DEFAULT)
    p.update(profiles().get(media or "", {}))
    return p


def is_neutral(p):
    return all(p[k] == DEFAULT[k] for k in ("bright", "contrast", "sat", "warm", "gamma")) and not p.get("icc")


def qimg_to_np(img):
    img = img.convertToFormat(QImage.Format_RGB32)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)
    return a[:, :img.width(), :3][:, :, ::-1].astype(np.float32)        # BGRA → RGB


def np_to_qimg(a):
    a = np.clip(a, 0, 255).astype(np.uint8)
    h, w = a.shape[:2]
    rgba = np.empty((h, w, 4), np.uint8)
    rgba[:, :, :3] = a[:, :, ::-1]
    rgba[:, :, 3] = 255
    return QImage(rgba.tobytes(), w, h, w * 4, QImage.Format_RGB32).copy()


def adjust(a, p):
    if p["gamma"] != 100:
        a = 255 * (a / 255) ** (100 / p["gamma"])
    if p["contrast"]:
        a = (a - 128) * (1 + p["contrast"] / 100) + 128
    if p["bright"]:
        a = a + p["bright"] * 2.2
    if p["sat"]:
        g = a.mean(axis=2, keepdims=True)
        a = g + (a - g) * (1 + p["sat"] / 100)
    if p["warm"]:
        w = p["warm"] * 0.6
        a = a + np.array([w, w * 0.25, -w], np.float32)
    return a


def apply_icc(img, path):
    try:
        from PIL import Image, ImageCms
        pil = core.qimage_to_pil(img).convert("RGB")
        src = ImageCms.createProfile("sRGB")
        out = ImageCms.profileToProfile(pil, src, path, renderingIntent=ImageCms.Intent.PERCEPTUAL, outputMode="RGB")
        return core.pil_to_qimage(out)
    except Exception:
        core.log_error("icc")
        return img


def apply(img, media):
    """Поправки профиля бумаги перед печатью фото."""
    p = profile(media)
    if is_neutral(p):
        return img
    if any(p[k] != DEFAULT[k] for k in ("bright", "contrast", "sat", "warm", "gamma")):
        img = np_to_qimg(adjust(qimg_to_np(img), p))
    if p.get("icc") and os.path.exists(p["icc"]):
        img = apply_icc(img, p["icc"])
    return img


def soft_proof(img, media):
    """Примерно как картинка будет выглядеть на этой бумаге (с поправками профиля)."""
    img = apply(img, media)
    sat, black, white = PAPER_SIM.get(media, PAPER_SIM["Обычная бумага"])
    a = qimg_to_np(img)
    g = a.mean(axis=2, keepdims=True)
    a = g + (a - g) * sat
    wv = np.array(white, np.float32)
    a = black + a / 255 * (wv - black)
    return np_to_qimg(a)


def find_icc():
    """ICC-профили Canon, которые ставит драйвер Windows."""
    if not core.IS_WIN:
        return []
    root = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "spool", "drivers", "color")
    out = []
    for ext in ("*.icc", "*.icm", "*.ICC", "*.ICM"):
        out += glob.glob(os.path.join(root, ext))
    canon = [p for p in out if "canon" in os.path.basename(p).lower() or "g3" in os.path.basename(p).lower()]
    return sorted(set(canon or out))


def test_chart(dpi=150, paper="A4"):
    """Тестовая таблица: серая шкала, градиенты, основные цвета, тона кожи, тени."""
    w_mm, h_mm = core.paper_size_mm(paper)
    k = dpi / 25.4
    img = QImage(int(w_mm * k), int(h_mm * k), QImage.Format_RGB32)
    img.fill(Qt.white)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(k, k)
    m = 12
    W = w_mm - 2 * m

    def txt(x, y, s, pt=9, bold=False, col="#222"):
        p.save()
        p.scale(0.01, 0.01)
        f = QFont("Segoe UI")
        f.setPixelSize(int(pt * 35.28))
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(col))
        p.drawText(QPointF(x * 100, y * 100), s)
        p.restore()
    txt(m, m + 4, "PrintStudio — тестовая таблица цвета", 15, True)
    txt(m, m + 10, "Сравните с экраном при дневном свете. Подвиньте ползунки в программе и напечатайте снова.", 8.5,
        col="#666")
    y = m + 16
    # серая шкала 0..100%
    n = 11
    cw = W / n
    for i in range(n):
        v = int(255 * (1 - i / (n - 1)))
        p.fillRect(QRectF(m + i * cw, y, cw, 14), QColor(v, v, v))
        txt(m + i * cw + 1, y + 18, f"{i * 10}%", 7, col="#555")
    y += 23
    # плавные градиенты
    for cols in ([(255, 255, 255), (0, 0, 0)], [(255, 255, 255), (0, 174, 239)], [(255, 255, 255), (236, 0, 140)],
                 [(255, 255, 255), (255, 242, 0)], [(255, 0, 0), (255, 255, 0), (0, 255, 0), (0, 255, 255),
                                                    (0, 0, 255), (255, 0, 255), (255, 0, 0)]):
        g = QLinearGradient(m, 0, m + W, 0)
        for j, c in enumerate(cols):
            g.setColorAt(j / (len(cols) - 1), QColor(*c))
        p.fillRect(QRectF(m, y, W, 8), g)
        y += 9.5
    y += 4
    # основные цвета
    prim = [("Голубой", (0, 174, 239)), ("Пурпурный", (236, 0, 140)), ("Жёлтый", (255, 242, 0)),
            ("Красный", (237, 28, 36)), ("Зелёный", (0, 166, 81)), ("Синий", (46, 49, 146)),
            ("Оранжевый", (247, 148, 29)), ("Фиолетовый", (102, 45, 145))]
    cw = W / len(prim)
    for i, (nm, c) in enumerate(prim):
        p.fillRect(QRectF(m + i * cw + 1, y, cw - 2, 18), QColor(*c))
        txt(m + i * cw + 1, y + 22, nm, 6.8, col="#555")
    y += 28
    # тона кожи
    skin = [(255, 224, 196), (241, 194, 160), (224, 172, 128), (198, 134, 98), (161, 102, 70), (110, 70, 50),
            (70, 45, 35)]
    txt(m, y + 3, "Тона кожи", 8.5, True)
    cw = W / len(skin)
    for i, c in enumerate(skin):
        p.fillRect(QRectF(m + i * cw + 1, y + 6, cw - 2, 16), QColor(*c))
    y += 28
    # тени: различимость тёмных
    txt(m, y + 3, "Тени: должны различаться все квадраты", 8.5, True)
    sh = [0, 10, 20, 32, 45, 60, 80, 100]
    cw = W / len(sh)
    for i, v in enumerate(sh):
        p.fillRect(QRectF(m + i * cw + 1, y + 6, cw - 2, 14), QColor(v, v, v))
    y += 26
    txt(m, y + 3, "Света: должны различаться все квадраты", 8.5, True)
    li = [255, 250, 244, 236, 226, 214, 200, 185]
    for i, v in enumerate(li):
        p.setPen(QColor("#ddd"))
        p.setBrush(QColor(v, v, v))
        p.drawRect(QRectF(m + i * cw + 1, y + 6, cw - 2, 14))
    p.setBrush(Qt.NoBrush)
    y += 27
    # «фото»: небо, закат, листва
    h = min(70, h_mm - m - y - 4)
    if h > 20:
        sky = QLinearGradient(0, y, 0, y + h)
        sky.setColorAt(0, QColor(40, 90, 170))
        sky.setColorAt(0.55, QColor(250, 170, 110))
        sky.setColorAt(1, QColor(255, 225, 170))
        p.fillRect(QRectF(m, y, W / 2 - 2, h), sky)
        cx, cy = m + W * 0.75, y + h / 2
        cg = QConicalGradient(QPointF(cx, cy), 0)
        for j, c in enumerate([(255, 0, 0), (255, 255, 0), (0, 255, 0), (0, 255, 255), (0, 0, 255), (255, 0, 255),
                               (255, 0, 0)]):
            cg.setColorAt(j / 6, QColor(*c))
        p.setPen(Qt.NoPen)
        p.setBrush(cg)
        r = h / 2 - 1
        p.drawEllipse(QPointF(cx, cy), r, r)
        rg = QRadialGradient(QPointF(cx, cy), r)
        rg.setColorAt(0, QColor(255, 255, 255, 255))
        rg.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(rg)
        p.drawEllipse(QPointF(cx, cy), r, r)
    p.end()
    return img


class ColorDialog(QDialog):
    """Настройка цвета под тип бумаги."""

    def __init__(self, parent=None, media=None):
        super().__init__(parent)
        from .widgets import label, hbox, button, combo, field, toggle, SheetPreview
        self.setWindowTitle("Цвет под бумагу")
        self.resize(1000, 680)
        self.chart = test_chart(60)
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        self.pv = SheetPreview()
        left.addWidget(self.pv, 1)
        self.proof = toggle("Показать, как будет на бумаге (примерно)", True)
        self.proof.toggled.connect(self.update_pv)
        left.addWidget(self.proof)
        lay.addLayout(left, 3)
        side = QVBoxLayout()
        side.addWidget(label("Если отпечатки темнее, бледнее или «желтят» по сравнению с экраном, "
                             "поправьте это один раз для каждой бумаги. Поправки применяются ко всем фото "
                             "на этой бумаге.", "Muted", wrap=True))
        self.media = combo(core.MEDIA, media or "Фотобумага глянцевая")
        self.media.currentIndexChanged.connect(self.load)
        side.addWidget(field("Бумага", self.media))
        self.sl = {}
        for key, name, lo, hi in SLIDERS:
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            v = QLabel("0")
            v.setMinimumWidth(34)
            s.valueChanged.connect(lambda val, v=v, key=key: (v.setText(str(val) if key != "gamma" else f"{val / 100:.2f}"),
                                                                self.update_pv()))
            self.sl[key] = s
            side.addWidget(field(name, hbox(s, v)))
        icc_items = [("", "Нет (рекомендуется)")] + [(pth, os.path.basename(pth)) for pth in find_icc()]
        self.icc = combo(icc_items, "")
        self.icc.currentIndexChanged.connect(self.update_pv)
        side.addWidget(field("ICC-профиль Canon (для опытных)", self.icc))
        side.addWidget(label("Если выбираете ICC, в окне драйвера отключите его цветокоррекцию: "
                             "«Цвет/интенсивность» → «Вручную» → «Нет».", "Hint", wrap=True))
        side.addStretch(1)
        rs = button("Сбросить")
        rs.clicked.connect(lambda: self.set_vals(DEFAULT))
        pr = button("Напечатать таблицу", icon_name="printer")
        pr.clicked.connect(self.print_chart)
        side.addWidget(hbox(rs, None, pr))
        ok = button("Сохранить", primary=True)
        ok.clicked.connect(self.save)
        cancel = button("Отмена")
        cancel.clicked.connect(self.reject)
        side.addWidget(hbox(None, cancel, ok))
        sw = QWidget()
        sw.setLayout(side)
        sw.setFixedWidth(330)
        lay.addWidget(sw)
        self.load()

    def vals(self):
        p = {k: s.value() for k, s in self.sl.items()}
        p["icc"] = self.icc.currentData() or ""
        return p

    def set_vals(self, p):
        for k, s in self.sl.items():
            s.blockSignals(True)
            s.setValue(int(p.get(k, DEFAULT[k])))
            s.blockSignals(False)
            s.valueChanged.emit(s.value())
        i = self.icc.findData(p.get("icc", ""))
        self.icc.setCurrentIndex(max(0, i))
        self.update_pv()

    def load(self, *a):
        self.set_vals(profile(self.media.currentText()))

    def update_pv(self, *a):
        if not hasattr(self, "icc"):
            return
        media = self.media.currentText()
        old = profiles().get(media)
        profiles()[media] = self.vals()           # временно, для предпросмотра
        try:
            img = soft_proof(self.chart, media) if self.proof.isChecked() else apply(self.chart, media)
        finally:
            if old is None:
                profiles().pop(media, None)
            else:
                profiles()[media] = old
        self.pv.set_image(img, media)

    def save(self):
        profiles()[self.media.currentText()] = self.vals()
        core.settings().save()
        self.accept()

    def print_chart(self):
        self.save_temp = self.vals()
        media = self.media.currentText()
        old = profiles().get(media)
        profiles()[media] = self.vals()
        try:
            core.print_pages(1, lambda i, d: test_chart(d), core.PrintOptions(
                title=f"Тестовая таблица — {media}", kind="photo", media=media, eco=False, dpi=300), self)
        finally:
            if old is None:
                profiles().pop(media, None)
            else:
                profiles()[media] = old
