"""Анимации интерфейса 8.0: 3D-плитки (подъём, наклон за курсором, переворот, пружина), скользящий индикатор
меню, переход страниц, «волна» на кнопках, живой фон и тихие звуки. Всё выключается в Настройках."""
import math, os, sys, random, struct, wave, time

from PySide6.QtCore import (Qt, QObject, QEvent, QRectF, QPointF, QRect, QTimer, Signal, QVariantAnimation,
                            QEasingCurve, QPropertyAnimation)
from PySide6.QtGui import (QPainter, QColor, QFont, QPixmap, QTransform, QLinearGradient, QRadialGradient,
                           QPainterPath, QPen, QBrush)
from PySide6.QtWidgets import QWidget, QPushButton, QApplication, QAbstractButton

from . import core, icons3d


def on(key="effects"):
    return bool(core.settings().get(key, True))


# ----------------------------------------------------------------- плавное значение
class Tween:
    def __init__(self, owner, value=0.0):
        self.v = float(value)
        self.owner = owner
        self.anim = QVariantAnimation(owner)
        self.anim.valueChanged.connect(self._set)

    def _set(self, v):
        self.v = float(v)
        self.owner.update()

    def to(self, target, ms=200, curve=QEasingCurve.OutCubic):
        target = float(target)
        self.anim.stop()
        if not on() or ms <= 0 or abs(self.v - target) < 1e-4:
            self.v = target
            self.owner.update()
            return
        self.anim.setStartValue(self.v)
        self.anim.setEndValue(target)
        self.anim.setDuration(ms)
        self.anim.setEasingCurve(curve)
        self.anim.start()


def _elastic():
    c = QEasingCurve(QEasingCurve.OutElastic)
    c.setAmplitude(1.0)
    c.setPeriod(0.42)
    return c


def rounded(r, rad):
    path = QPainterPath()
    path.addRoundedRect(r, rad, rad)
    return path


def soft_shadow(p, r, rad, lift, color=QColor(20, 30, 60)):
    """Мягкая тень из нескольких полупрозрачных слоёв (без графических эффектов)."""
    p.save()
    p.setPen(Qt.NoPen)
    dy = 2 + 7 * lift
    for i in range(7):
        k = i / 6
        c = QColor(color)
        c.setAlpha(int((16 + 10 * lift) * (1 - k) ** 1.6))
        g = 1 + k * (6 + 8 * lift)
        p.setBrush(c)
        p.drawRoundedRect(r.adjusted(-g + 2, -g + dy + 2, g - 2, g + dy), rad + g, rad + g)
    p.restore()


# ----------------------------------------------------------------- 3D-плитка
class AnimTile(QWidget):
    """Плитка с объёмной иконкой. Наведение — подъём и наклон за курсором, нажатие — пружина,
    правая кнопка или «⋯» — переворот на обратную сторону с быстрыми действиями."""
    clicked = Signal()
    M = 10       # поле под тень и подъём

    def __init__(self, icon_name, title, sub, back=None, min_h=134):
        super().__init__()
        self.icon_name, self.title, self.sub = icon_name, title, sub
        self.back = list(back or [])          # [(текст, функция)]
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(min_h)
        self.setMinimumWidth(200)
        from PySide6.QtWidgets import QSizePolicy
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.lift, self.press, self.flip = Tween(self), Tween(self), Tween(self)
        self.rx, self.ry = Tween(self), Tween(self)
        self.mouse = QPointF(-1, -1)
        self.hover = False
        self.flipped = False
        self._down = False
        self.num = 0

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(260, self.minimumHeight())

    # ----- геометрия лица
    def face_rect(self):
        m = self.M
        return QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)

    def _dots_rect(self):
        f = self.face_rect()
        return QRectF(f.right() - 34, f.top() + 6, 28, 22)

    def _action_rects(self):
        f = self.face_rect()
        n = max(1, len(self.back))
        top = f.top() + 36
        gap = 5
        h = min(30, (f.height() - 44 - gap * (n - 1)) / n)
        return [QRectF(f.left() + 12, top + i * (h + gap), f.width() - 24, h) for i in range(n)]

    # ----- события
    def enterEvent(self, e):
        self.hover = True
        self.lift.to(1, 220)
        self.update()

    def leaveEvent(self, e):
        self.hover = False
        self.mouse = QPointF(-1, -1)
        self.lift.to(0, 260)
        self.rx.to(0, 420, QEasingCurve.OutBack)
        self.ry.to(0, 420, QEasingCurve.OutBack)
        if self.flipped:
            self.set_flipped(False)
        self.update()

    def mouseMoveEvent(self, e):
        self.mouse = e.position()
        if on():
            f = self.face_rect()
            nx = max(-1, min(1, (self.mouse.x() - f.center().x()) / (f.width() / 2)))
            ny = max(-1, min(1, (self.mouse.y() - f.center().y()) / (f.height() / 2)))
            self.ry.to(nx * 9, 90)
            self.rx.to(-ny * 9, 90)
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton and self.back:
            self.set_flipped(not self.flipped)
            return
        if e.button() == Qt.LeftButton:
            self._down = True
            self.press.to(1, 90)

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or not self._down:
            return
        self._down = False
        self.press.to(0, 650, _elastic())
        if not self.rect().contains(e.position().toPoint()):
            return
        pos = e.position()
        if self.flipped:
            for r, (_, fn) in zip(self._action_rects(), self.back):
                if r.contains(pos):
                    play("tap")
                    QTimer.singleShot(60, fn)
                    return
            self.set_flipped(False)
            return
        if self.back and self._dots_rect().contains(pos):
            self.set_flipped(True)
            return
        play("tap")
        QTimer.singleShot(40, self.clicked.emit)

    def set_flipped(self, v):
        if v == self.flipped:
            return
        self.flipped = v
        play("flip")
        self.flip.to(180 if v else 0, 520, QEasingCurve.OutBack if on() else QEasingCurve.Linear)

    # ----- рисование
    def _paint_front(self, p, w, h, pal):
        col = QColor(icons3d.color_for(self.icon_name))
        r = QRectF(0, 0, w, h)
        g = QLinearGradient(0, 0, 0, h)
        top = QColor(pal["panel"])
        bot = QColor(pal["panel"]).darker(103 if not core.is_dark() else 92)
        g.setColorAt(0, top)
        g.setColorAt(1, bot)
        p.setPen(QPen(QColor(col if self.hover else QColor(pal["border"])), 1.2 if self.hover else 1))
        p.setBrush(g)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)
        # цветная дымка в углу
        rg = QRadialGradient(QPointF(w * 0.05, h * 0.1), w * 0.7)
        c1 = QColor(col)
        c1.setAlpha(34 if self.hover else 18)
        rg.setColorAt(0, c1)
        c1.setAlpha(0)
        rg.setColorAt(1, c1)
        p.setPen(Qt.NoPen)
        p.setBrush(rg)
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 16, 16)
        # блик за курсором
        if self.hover and self.mouse.x() >= 0 and on():
            f = self.face_rect()
            mp = QPointF(self.mouse.x() - f.left(), self.mouse.y() - f.top())
            gl = QRadialGradient(mp, w * 0.55)
            gl.setColorAt(0, QColor(255, 255, 255, 70 if not core.is_dark() else 26))
            gl.setColorAt(1, QColor(255, 255, 255, 0))
            p.setBrush(gl)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 16, 16)
        isz = 52 if h >= 100 else 42
        if on("icons3d"):
            p.drawPixmap(QPointF(12, (h - isz) / 2 - 2), icons3d.pixmap(self.icon_name, isz, "badge"))
        else:
            c = QColor(col)
            c.setAlpha(40)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(16, (h - 44) / 2, 44, 44), 12, 12)
            p.drawPixmap(QPointF(26, (h - 24) / 2), core.icon(self.icon_name, col.name(), 24).pixmap(24, 24))
            isz = 52
        x = 12 + isz + 12
        p.setPen(QColor(pal["text"]))
        f = QFont(self.font())
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 1.5)
        p.setFont(f)
        from PySide6.QtGui import QFontMetrics
        tw = int(w - x - 36)
        p.drawText(QRectF(x, 16, tw, 26), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetrics(f).elidedText(self.title, Qt.ElideRight, tw))
        f.setBold(False)
        f.setPointSizeF(f.pointSizeF() - 2)
        p.setFont(f)
        p.setPen(QColor(pal["text2"]))
        p.drawText(QRectF(x, 44, w - x - 12, h - 50), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, self.sub)
        if self.num and self.hover:
            nb = QRectF(w - 28, h - 26, 18, 18)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(pal["panel2"]))
            p.drawRoundedRect(nb, 5, 5)
            p.setPen(QColor(pal["text2"]))
            p.drawText(nb, Qt.AlignCenter, str(self.num))
        if self.back and self.hover:
            dr = self._dots_rect().translated(-self.M, -self.M)
            p.setBrush(QColor(pal["panel2"]))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(dr, 8, 8)
            p.setBrush(QColor(pal["text2"]))
            for i in range(3):
                p.drawEllipse(QPointF(dr.center().x() - 6 + 6 * i, dr.center().y()), 1.8, 1.8)

    def _paint_back(self, p, w, h, pal):
        col = QColor(icons3d.color_for(self.icon_name))
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0, col.lighter(118))
        g.setColorAt(1, col.darker(118))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(QRectF(0, 0, w, h), 16, 16)
        p.setPen(QColor(255, 255, 255, 235))
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(14, 8, w - 28, 26), Qt.AlignLeft | Qt.AlignVCenter, self.title + " — быстро")
        f.setBold(False)
        p.setFont(f)
        for r, (text, _) in zip(self._action_rects(), self.back):
            r = r.translated(-self.M, -self.M)
            hot = r.translated(self.M, self.M).contains(self.mouse)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 80 if hot else 44))
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            p.setPen(QColor("white"))
            p.drawText(r.adjusted(14, 0, -10, 0), Qt.AlignLeft | Qt.AlignVCenter, "›  " + text)

    def paintEvent(self, e):
        pal = core.palette()
        f = self.face_rect()
        w, h = int(f.width()), int(f.height())
        if w < 10 or h < 10:
            return
        dpr = self.devicePixelRatioF()
        ang = self.flip.v
        back_side = ang > 90
        face = QPixmap(int(w * dpr), int(h * dpr))
        face.setDevicePixelRatio(dpr)
        face.fill(Qt.transparent)
        fp = QPainter(face)
        fp.setRenderHint(QPainter.Antialiasing)
        fp.setRenderHint(QPainter.TextAntialiasing)
        (self._paint_back if back_side else self._paint_front)(fp, w, h, pal)
        fp.end()

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        lift = self.lift.v if on() else 0
        sq = abs(math.cos(math.radians(ang)))
        sr = QRectF(f.center().x() - f.width() * sq / 2, f.top() - 3 * lift, f.width() * sq, f.height())
        soft_shadow(p, sr, 16, lift if self.hover or lift > 0.01 else 0,
                    QColor(0, 0, 0) if core.is_dark() else QColor(30, 40, 80))
        s = 1 + 0.025 * lift - 0.045 * self.press.v
        t = QTransform()
        t.translate(f.center().x(), f.center().y() - 3 * lift)
        t.rotate(self.rx.v, Qt.XAxis)
        t.rotate(self.ry.v + (ang - 180 if back_side else ang), Qt.YAxis)
        t.scale(s, s)
        t.translate(-w / 2, -h / 2)
        p.setTransform(t)
        p.drawPixmap(0, 0, face)


# ----------------------------------------------------------------- индикатор меню
class NavIndicator(QWidget):
    """Подложка выбранного пункта меню, плавно переезжающая к новому пункту."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.anim = QPropertyAnimation(self, b"geometry", self)
        self.anim.setDuration(340)
        self.anim.setEasingCurve(QEasingCurve.OutBack)
        self.target = None
        self.lower()

    def move_to(self, btn, animate=True):
        self.target = btn
        if btn is None or not btn.isVisible():
            self.hide()
            return
        from PySide6.QtCore import QPoint
        g = QRect(btn.mapTo(self.parentWidget(), QPoint(0, 0)), btn.size())
        self.show()
        self.lower()
        if animate and on() and self.geometry().isValid() and self.width() > 0:
            self.anim.stop()
            self.anim.setStartValue(self.geometry())
            self.anim.setEndValue(g)
            self.anim.start()
        else:
            self.setGeometry(g)

    def resnap(self):
        if self.target is not None and self.anim.state() != QPropertyAnimation.Running:
            self.move_to(self.target, False)

    def paintEvent(self, e):
        pal = core.palette()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal["sel"]))
        p.drawRoundedRect(r, 9, 9)
        p.setBrush(QColor(pal["accent"]))
        p.drawRoundedRect(QRectF(2, r.height() * 0.22, 4, r.height() * 0.56), 2, 2)


# ----------------------------------------------------------------- переход страниц
class SlideOverlay(QWidget):
    """Старая страница уезжает и гаснет, новая выезжает навстречу. Рисуется поверх, мышь не перехватывает."""

    def __init__(self, parent, old, new, direction, ms=300):
        super().__init__(parent)
        self.old, self.new, self.d = old, new, direction
        self.t = 0.0
        self.bg = QColor(core.palette()["bg"])
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setGeometry(parent.rect())
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setDuration(ms)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(self._v)
        self.anim.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        self.anim.start()

    def _v(self, v):
        self.t = float(v)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), self.bg)
        t, d = self.t, self.d
        dist = 46
        p.setOpacity(max(0.0, 1 - t * 1.4))
        p.drawPixmap(QPointF(-d * dist * t, 0), self.old)
        p.setOpacity(t)
        p.drawPixmap(QPointF(d * dist * (1 - t), 0), self.new)


def slide(container, old_pm, direction):
    if old_pm is None or old_pm.isNull() or not on():
        return
    new_pm = container.grab()
    SlideOverlay(container, old_pm, new_pm, 1 if direction >= 0 else -1)


# ----------------------------------------------------------------- «волна» и пружина на кнопках
class _Ripple(QWidget):
    def __init__(self, btn, pos, color):
        super().__init__(btn)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setGeometry(btn.rect())
        self.pos, self.color, self.t = QPointF(pos), QColor(color), 0.0
        self.rmax = math.hypot(max(pos.x(), btn.width() - pos.x()), max(pos.y(), btn.height() - pos.y())) + 4
        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setDuration(480)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.valueChanged.connect(self._v)
        self.anim.finished.connect(self.deleteLater)
        self.show()
        self.anim.start()

    def _v(self, v):
        self.t = float(v)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setClipPath(rounded(QRectF(self.rect()), 8))
        c = QColor(self.color)
        c.setAlpha(int(70 * (1 - self.t)))
        p.setPen(Qt.NoPen)
        p.setBrush(c)
        p.drawEllipse(self.pos, self.rmax * self.t, self.rmax * self.t)


class ButtonFx(QObject):
    """Фильтр событий приложения: «волна» от точки нажатия на всех кнопках и тихий щелчок."""

    def eventFilter(self, obj, e):
        try:
            if e.type() == QEvent.MouseButtonPress and isinstance(obj, QPushButton) and obj.isEnabled() \
                    and e.button() == Qt.LeftButton:
                if on():
                    prim = obj.objectName() == "Primary"
                    _Ripple(obj, e.position().toPoint(), "#FFFFFF" if prim else core.palette()["accent"])
                play("tap")
        except Exception:
            pass
        return False


_fx = None


def install(app):
    global _fx
    if _fx is None:
        _fx = ButtonFx(app)
        app.installEventFilter(_fx)


# ----------------------------------------------------------------- живой фон
class LiveBackground(QWidget):
    """Медленно плывущие акварельные пятна цветов темы. Работает только пока виден."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_StyledBackground, False)
        rnd = random.Random(7)
        self.blobs = [(rnd.random(), rnd.random(), 0.18 + rnd.random() * 0.22, rnd.random() * 6.28,
                       0.05 + rnd.random() * 0.08, i) for i in range(5)]
        self.t0 = time.time()
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self._tick)

    def _tick(self):
        if not self.isVisible() or not on("bg_anim"):
            self.timer.stop()
            return
        self.update()

    def showEvent(self, e):
        if on("bg_anim"):
            self.timer.start()

    def hideEvent(self, e):
        self.timer.stop()

    def restart(self):
        if self.isVisible() and on("bg_anim"):
            self.timer.start()
        self.update()

    def paintEvent(self, e):
        pal = core.palette()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(pal["bg"]))
        if not on("bg_anim"):
            return
        cols = [pal["accent"], icons3d.COLORS["photo"], icons3d.COLORS["scan"], icons3d.COLORS["collage"],
                icons3d.COLORS["clip"]]
        t = time.time() - self.t0
        W, H = self.width(), max(self.height(), 600)
        p.setPen(Qt.NoPen)
        a = 30 if core.is_dark() else 42
        for (x, y, r, ph, sp, i) in self.blobs:
            cx = (x + 0.12 * math.sin(t * sp + ph)) * W
            cy = (y * 0.7 + 0.1 * math.cos(t * sp * 0.8 + ph)) * H
            rad = r * max(W, 700) * (1 + 0.08 * math.sin(t * sp * 1.3 + i))
            g = QRadialGradient(QPointF(cx, cy), rad)
            c = QColor(cols[i % len(cols)])
            c.setAlpha(a)
            g.setColorAt(0, c)
            c.setAlpha(0)
            g.setColorAt(1, c)
            p.setBrush(g)
            p.drawEllipse(QPointF(cx, cy), rad, rad)


# ----------------------------------------------------------------- звуки
_SOUNDS = {}


def _make_wav(path, kind):
    sr = 22050
    rnd = random.Random(3)
    if kind == "tap":
        n = int(sr * 0.035)
        s = [math.sin(2 * math.pi * 1650 * i / sr) * math.exp(-i / (sr * 0.006)) for i in range(n)]
        vol = 0.16
    elif kind == "flip":
        n = int(sr * 0.16)
        s, lp = [], 0.0
        for i in range(n):
            lp += (rnd.uniform(-1, 1) - lp) * 0.25
            env = math.sin(math.pi * i / n) ** 2
            s.append(lp * env * 2.2)
        vol = 0.22
    elif kind == "page":
        n = int(sr * 0.09)
        s = [(math.sin(2 * math.pi * 880 * i / sr) + 0.5 * math.sin(2 * math.pi * 1320 * i / sr))
             * math.exp(-i / (sr * 0.025)) for i in range(n)]
        vol = 0.07
    else:   # done — мягкий двухнотный звон
        n = int(sr * 0.5)
        s = []
        for i in range(n):
            tt = i / sr
            v = math.sin(2 * math.pi * 784 * tt) * math.exp(-tt * 7)
            if tt > 0.11:
                v += math.sin(2 * math.pi * 1175 * (tt - 0.11)) * math.exp(-(tt - 0.11) * 6)
            s.append(v * 0.6)
        vol = 0.2
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, x * vol)) * 32767)) for x in s))


_last = {}


def play(kind):
    if not on("sounds") or sys.platform != "win32":
        return
    now = time.time()
    if now - _last.get(kind, 0) < 0.06:
        return
    _last[kind] = now
    try:
        import winsound
        path = _SOUNDS.get(kind)
        if not path:
            d = os.path.join(core.data_dir(), "sounds")
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, f"{kind}_v1.wav")
            if not os.path.exists(path):
                _make_wav(path, kind)
            _SOUNDS[kind] = path
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        pass
