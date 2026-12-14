"""Редактор PDF: правка существующего текста, текст, карточки, таблицы, изображения, маркер, закраска, подпись."""
import os, io
from PySide6.QtCore import Qt, QRectF, QPointF, QSize, Signal, QTimer
from PySide6.QtGui import (QPainter, QColor, QImage, QPixmap, QPen, QFont, QPainterPath, QBrush, QKeySequence,
                           QShortcut, QTextOption)
from PySide6.QtWidgets import (QCheckBox, QWidget, QHBoxLayout, QVBoxLayout, QGraphicsView, QGraphicsScene,
                               QGraphicsRectItem, QGraphicsPixmapItem, QGraphicsItem, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QDoubleSpinBox, QComboBox, QColorDialog, QButtonGroup, QPushButton,
                               QDialog, QLineEdit, QFrame, QLabel, QMenu)

from . import core, ai
from .widgets import (label, hbox, vbox, button, Seg, field, toggle, spin, combo, thumb_icon, open_files,
                      save_file, IMG_FILTER, ALL_FILTER, RightPanel, info, warn, ask, run_async)
from .pages_photo import Page

S = 2.0  # масштаб сцены: 1 pt PDF = 2 px сцены (страница рендерится в 144 dpi)
HANDLE = 14

KIND_NAMES = {"text": "Текст", "card": "Цветная карточка", "table": "Таблица", "image": "Изображение",
              "highlight": "Маркер", "whiteout": "Закраска", "edit": "Правка текста"}


def hex_rgb(h):
    c = QColor(h)
    return (c.redF(), c.greenF(), c.blueF())


class Box(QGraphicsRectItem):
    """Элемент поверх страницы. Геометрия — в единицах сцены (pt*S)."""

    def __init__(self, kind, rect, **props):
        super().__init__(QRectF(0, 0, rect.width(), rect.height()))
        self.setPos(rect.topLeft())
        self.kind = kind
        self.p = dict(text="", family="Arial", size=12.0, color="#1B1D22", bold=False, align=0,
                      fill=None, radius=6.0, image=None, header="#DCE6FA", border="#7A8090", cover=None)
        self.p.update(props)
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable |
                      QGraphicsItem.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self._resizing = False
        self.setZValue(10)
        self.changed_cb = None

    # ----- геометрия в pt
    def pt_rect(self):
        r = self.rect().translated(self.pos())
        return QRectF(r.x() / S, r.y() / S, r.width() / S, r.height() / S)

    # ----- мышь: изменение размера за правый нижний угол
    def _in_handle(self, pos):
        r = self.rect()
        return pos.x() > r.right() - HANDLE and pos.y() > r.bottom() - HANDLE

    def hoverMoveEvent(self, e):
        self.setCursor(Qt.SizeFDiagCursor if self._in_handle(e.pos()) else Qt.SizeAllCursor)
        super().hoverMoveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self._in_handle(e.pos()):
            self._resizing = True
            self._start = e.pos()
            self._start_rect = QRectF(self.rect())
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._resizing:
            d = e.pos() - self._start
            w = max(12, self._start_rect.width() + d.x())
            h = max(10, self._start_rect.height() + d.y())
            if self.kind == "image" and self.p.get("image") is not None and not (e.modifiers() & Qt.ShiftModifier):
                img = self.p["image"]
                h = w * img.height() / max(1, img.width())
            self.prepareGeometryChange()
            self.setRect(QRectF(0, 0, w, h))
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._resizing = False
        super().mouseReleaseEvent(e)
        if self.changed_cb:
            self.changed_cb(self)

    def mouseDoubleClickEvent(self, e):
        if self.changed_cb:
            self.changed_cb(self, focus=True)

    # ----- рисование (повторяет то, что попадёт в PDF)
    def qfont(self, size_pt=None):
        f = QFont(self.p["family"])
        f.setPixelSize(max(1, int(round((size_pt or self.p["size"]) * S))))
        f.setBold(bool(self.p["bold"]))
        return f

    def paint(self, painter, opt, widget=None):
        r = self.rect()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.TextAntialiasing)
        k = self.kind
        align = [Qt.AlignLeft, Qt.AlignHCenter, Qt.AlignRight][int(self.p["align"])] | Qt.AlignTop
        if k == "whiteout":
            painter.fillRect(r, QColor(self.p["fill"] or "#FFFFFF"))
        elif k == "highlight":
            c = QColor(self.p["fill"] or "#FFE14D")
            c.setAlphaF(0.4)
            painter.fillRect(r, c)
        elif k == "image" and self.p["image"] is not None:
            painter.drawImage(r, self.p["image"])
        elif k in ("text", "edit"):
            if self.p.get("cover"):
                painter.fillRect(r, QColor(self.p["cover"]))
            elif self.p.get("fill"):
                painter.fillRect(r, QColor(self.p["fill"]))
            painter.setFont(self.qfont())
            painter.setPen(QColor(self.p["color"]))
            pad = 1.0 * S
            painter.drawText(r.adjusted(pad, 0, -pad, 0), align | Qt.TextWordWrap, self.p["text"])
        elif k == "card":
            rad = min(self.p["radius"] * S, r.height() / 2, r.width() / 2)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.p["fill"] or "#FFF2C2"))
            painter.drawRoundedRect(r, rad, rad)
            painter.setFont(self.qfont())
            painter.setPen(QColor(self.p["color"]))
            pad = 6 * S
            painter.drawText(r.adjusted(pad, pad * 0.8, -pad, -pad * 0.8), align | Qt.TextWordWrap, self.p["text"])
        elif k == "table":
            rows = table_rows(self.p["text"])
            nr = max(1, len(rows))
            nc = max(1, max(len(x) for x in rows) if rows else 1)
            cw, ch = r.width() / nc, r.height() / nr
            if self.p.get("header"):
                painter.fillRect(QRectF(r.x(), r.y(), r.width(), ch), QColor(self.p["header"]))
            painter.setPen(QPen(QColor(self.p["border"]), max(1.0, 0.7 * S)))
            painter.setBrush(Qt.NoBrush)
            for i in range(nr + 1):
                painter.drawLine(QPointF(r.x(), r.y() + i * ch), QPointF(r.right(), r.y() + i * ch))
            for j in range(nc + 1):
                painter.drawLine(QPointF(r.x() + j * cw, r.y()), QPointF(r.x() + j * cw, r.bottom()))
            painter.setPen(QColor(self.p["color"]))
            for i, row in enumerate(rows):
                f = self.qfont()
                f.setBold(bool(self.p["bold"]) or (i == 0 and bool(self.p.get("header"))))
                painter.setFont(f)
                for j, cell in enumerate(row):
                    cr = QRectF(r.x() + j * cw, r.y() + i * ch, cw, ch).adjusted(3 * S, 2 * S, -3 * S, -2 * S)
                    painter.drawText(cr, Qt.AlignLeft | Qt.AlignVCenter | Qt.TextWordWrap, cell)
        if self.isSelected():
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(core.palette()["accent"]), 1.5, Qt.DashLine))
            painter.drawRect(r)
            painter.fillRect(QRectF(r.right() - HANDLE + 3, r.bottom() - HANDLE + 3, HANDLE - 4, HANDLE - 4),
                             QColor(core.palette()["accent"]))


def table_rows(text):
    return [[c.strip() for c in line.split("|")] for line in (text or "").split("\n") if line.strip() != ""]


# ---------------------------------------------------------------- запись в PDF
def apply_overlays(doc, overlays):
    import fitz
    for pidx, boxes in overlays.items():
        if pidx >= doc.page_count or not boxes:
            continue
        page = doc[pidx]
        derot = page.derotation_matrix
        rot = page.rotation

        def R(b):
            r = b.pt_rect()
            return fitz.Rect(r.x(), r.y(), r.right(), r.bottom()) * derot
        # 1) правка существующего текста — убираем старые буквы (редакция)
        red = False
        for b in boxes:
            if b.kind == "edit":
                rr = R(b)
                inset = fitz.Rect(rr.x0 + 0.5, rr.y0 + min(1.5, rr.height * 0.2), rr.x1 - 0.5,
                                  rr.y1 - min(1.5, rr.height * 0.2))
                page.add_redact_annot(inset, fill=hex_rgb(b.p.get("cover") or "#FFFFFF"))
                red = True
        if red:
            try:
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=0)
            except TypeError:
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE)
        # 2) всё остальное — по порядку слоёв
        for b in sorted(boxes, key=lambda x: x.zValue()):
            rect = R(b)
            k = b.kind
            if k == "whiteout":
                page.draw_rect(rect, color=None, fill=hex_rgb(b.p["fill"] or "#FFFFFF"), overlay=True)
            elif k == "highlight":
                page.draw_rect(rect, color=None, fill=hex_rgb(b.p["fill"] or "#FFE14D"), fill_opacity=0.4,
                               overlay=True)
            elif k == "image" and b.p["image"] is not None:
                page.insert_image(rect, stream=core.qimage_png_bytes(b.p["image"]), keep_proportion=False,
                                  rotate=rot)
            elif k in ("text", "edit"):
                if b.p.get("cover") and k == "text":
                    page.draw_rect(rect, color=None, fill=hex_rgb(b.p["cover"]))
                elif b.p.get("fill") and k == "text":
                    page.draw_rect(rect, color=None, fill=hex_rgb(b.p["fill"]))
                put_text(page, rect, b.p["text"], b.p, rot, pad=1.0)
            elif k == "card":
                rad = min(0.5, b.p["radius"] / max(1, min(rect.width, rect.height)))
                page.draw_rect(rect, color=None, fill=hex_rgb(b.p["fill"] or "#FFF2C2"), radius=rad if rad > 0 else None)
                put_text(page, rect, b.p["text"], b.p, rot, pad=6.0)
            elif k == "table":
                rows = table_rows(b.p["text"])
                nr = max(1, len(rows))
                nc = max(1, max((len(x) for x in rows), default=1))
                r0 = b.pt_rect()
                cw, ch = r0.width() / nc, r0.height() / nr
                if b.p.get("header"):
                    page.draw_rect(fitz.Rect(r0.x(), r0.y(), r0.right(), r0.y() + ch) * derot, color=None,
                                   fill=hex_rgb(b.p["header"]))
                for i in range(nr):
                    for j in range(nc):
                        cell = fitz.Rect(r0.x() + j * cw, r0.y() + i * ch, r0.x() + (j + 1) * cw, r0.y() + (i + 1) * ch)
                        page.draw_rect(cell * derot, color=hex_rgb(b.p["border"]), width=0.7)
                        if i < len(rows) and j < len(rows[i]) and rows[i][j]:
                            pp = dict(b.p)
                            pp["bold"] = b.p["bold"] or (i == 0 and bool(b.p.get("header")))
                            pp["align"] = 0
                            put_text(page, cell * derot, rows[i][j], pp, rot, pad=3.0, vcenter=True)


def put_text(page, rect, text, p, rot, pad=1.0, vcenter=False):
    import fitz
    if not text:
        return
    ff = core.font_file(p["family"], p["bold"])
    fname = ("F" + os.path.splitext(os.path.basename(ff))[0]) if ff else "helv"
    r = fitz.Rect(rect.x0 + pad, rect.y0 + (0 if pad < 3 else pad * 0.8), rect.x1 - pad, rect.y1)
    size = float(p["size"])
    color = hex_rgb(p["color"])
    while size >= 4:
        kw = dict(fontsize=size, fontname=fname, color=color, align=int(p["align"]), rotate=rot)
        if ff:
            kw["fontfile"] = ff
        if vcenter:
            # оценка высоты строки для центрирования
            lines = max(1, text.count("\n") + 1)
            h = lines * size * 1.25
            if h < r.height:
                rr = fitz.Rect(r.x0, r.y0 + (r.height - h) / 2, r.x1, r.y1)
            else:
                rr = r
        else:
            rr = r
        rc = page.insert_textbox(rr, text, **kw)
        if rc >= 0:
            return
        if not vcenter:
            # небольшой запас по высоте/ширине, прежде чем уменьшать шрифт
            big = fitz.Rect(rr.x0, rr.y0, rr.x1 + rr.width * 0.04, rr.y1 + size * 0.6)
            if page.insert_textbox(big, text, **kw) >= 0:
                return
        size -= 0.5
    core.log_error("text did not fit")


# ---------------------------------------------------------------- подпись
class SignaturePad(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Подпись")
        self.resize(620, 300)
        lay = QVBoxLayout(self)
        lay.addWidget(label("Распишитесь мышью или пером в поле ниже", "Muted"))
        self.canvas = _Pad()
        lay.addWidget(self.canvas, 1)
        clr = button("Очистить")
        clr.clicked.connect(self.canvas.clear)
        load = button("Загрузить картинку подписи")
        load.clicked.connect(self.load)
        ok = button("Вставить", primary=True)
        ok.clicked.connect(self.accept)
        mine = button("Мои подписи…", tip="Выбрать сохранённую подпись или печать")
        mine.clicked.connect(self.pick_saved)
        self.keep = QCheckBox("Запомнить в «Мои подписи»")
        self.keep.setChecked(True)
        lay.addWidget(hbox(clr, load, mine, None, self.keep, ok))
        self.loaded = None

    def pick_saved(self):
        from . import stamps
        d = stamps.SignLibrary(self)
        d.lst.itemDoubleClicked.connect(lambda it: (setattr(self, "loaded", QImage(it.data(Qt.UserRole))),
                                                    self.keep.setChecked(False), d.accept(), self.accept()))
        d.exec()

    def done(self, r):
        if r == QDialog.Accepted and self.loaded is None and self.keep.isChecked():
            try:
                from . import stamps
                img = self.canvas.image()
                if img is not None and not img.isNull():
                    stamps.sign_save(img)
            except Exception:
                core.log_error("sign save")
        super().done(r)

    def load(self):
        f = open_files(self, "Картинка подписи", IMG_FILTER)
        if f:
            img = QImage(f[0]).convertToFormat(QImage.Format_ARGB32)
            # белый фон делаем прозрачным
            for y in range(img.height()):
                for x in range(img.width()):
                    c = img.pixelColor(x, y)
                    if c.red() > 225 and c.green() > 225 and c.blue() > 225:
                        img.setPixelColor(x, y, QColor(0, 0, 0, 0))
            self.loaded = img
            self.accept()

    def image(self):
        if self.loaded is not None:
            return self.loaded
        return self.canvas.image()


class _Pad(QWidget):
    def __init__(self):
        super().__init__()
        self.paths = []
        self.setMinimumHeight(200)
        self.setStyleSheet("background: white; border-radius: 8px;")
        self.setAttribute(Qt.WA_StyledBackground, True)

    def clear(self):
        self.paths = []
        self.update()

    def mousePressEvent(self, e):
        path = QPainterPath(e.position())
        self.paths.append(path)

    def mouseMoveEvent(self, e):
        if self.paths:
            self.paths[-1].lineTo(e.position())
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor("white"))
        p.setPen(QPen(QColor("#1a2a6c"), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for path in self.paths:
            p.drawPath(path)

    def image(self):
        if not self.paths:
            return None
        br = QRectF()
        for path in self.paths:
            br = br.united(path.boundingRect())
        br = br.adjusted(-6, -6, 6, 6)
        sc = 3
        img = QImage(int(br.width() * sc), int(br.height() * sc), QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(sc, sc)
        p.translate(-br.topLeft())
        p.setPen(QPen(QColor("#1a2a6c"), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for path in self.paths:
            p.drawPath(path)
        p.end()
        return img


# ---------------------------------------------------------------- вид страницы
class PageView(QGraphicsView):
    def __init__(self, editor):
        super().__init__()
        self.ed = editor
        self.setObjectName("Canvas")
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self._drag_start = None
        self._band = None
        self.setAcceptDrops(True)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(f, f)
        else:
            super().wheelEvent(e)

    def mousePressEvent(self, e):
        tool = self.ed.tool
        pos = self.mapToScene(e.position().toPoint())
        if e.button() == Qt.LeftButton and tool != "select" and self.ed.page_item is not None \
                and self.ed.page_item.sceneBoundingRect().contains(pos):
            if tool == "edit":
                self.ed.edit_text_at(pos)
                return
            if tool in ("image", "signature"):
                self.ed.place_image_tool(pos)
                return
            self._drag_start = pos
            self._band = QGraphicsRectItem(QRectF(pos, pos))
            self._band.setPen(QPen(QColor(core.palette()["accent"]), 1.5, Qt.DashLine))
            self._band.setZValue(100)
            self.scene().addItem(self._band)
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._band is not None:
            pos = self.mapToScene(e.position().toPoint())
            self._band.setRect(QRectF(self._drag_start, pos).normalized())
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._band is not None:
            r = self._band.rect()
            self.scene().removeItem(self._band)
            self._band = None
            self.ed.create_box(r)
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.ed.delete_selected()
            return
        step = 10 if e.modifiers() & Qt.ShiftModifier else 1
        moves = {Qt.Key_Left: (-step, 0), Qt.Key_Right: (step, 0), Qt.Key_Up: (0, -step), Qt.Key_Down: (0, step)}
        if e.key() in moves and self.scene().selectedItems():
            dx, dy = moves[e.key()]
            for it in self.scene().selectedItems():
                it.moveBy(dx * S, dy * S)
            return
        super().keyPressEvent(e)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls()]
        imgs = [p for p in paths if p.lower().endswith(core.IMAGE_EXT)]
        if imgs and self.ed.doc is not None and self.ed.doc.page_count:
            pos = self.mapToScene(e.position().toPoint())
            for p in imgs:
                self.ed.add_image_box(core.load_image(p), pos)
        else:
            self.ed.accept_files(paths)


TOOLS = [("select", "Выбор"), ("edit", "Править текст"), ("text", "Текст"), ("card", "Карточка"),
         ("table", "Таблица"), ("image", "Изображение"), ("highlight", "Маркер"), ("whiteout", "Закрасить"),
         ("signature", "Подпись")]

TOOL_TIPS = {
    "select": "Выделять, двигать, менять размер за угол. Del — удалить, стрелки — сдвиг",
    "edit": "Щёлкните по строке в PDF — она станет редактируемой",
    "text": "Протяните рамку на странице, затем пишите текст справа",
    "card": "Цветная карточка-вставка с текстом",
    "table": "Таблица: строки — с новой строки, ячейки через |",
    "image": "Щёлкните на странице, чтобы вставить картинку",
    "highlight": "Протяните рамку поверх текста",
    "whiteout": "Закрасить лишнее (цвет фона можно выбрать)",
    "signature": "Нарисовать подпись и вставить",
}


class EditorPage(Page):
    title = "Редактор PDF"

    def __init__(self, send_to_print=None):
        super().__init__()
        import fitz
        self.fitz = fitz
        self.doc = None
        self.path = None
        self.cur = 0
        self.overlays = {}
        self.undo = []
        self.tool = "select"
        self.page_item = None
        self.sel_box = None
        self.send_to_print = send_to_print
        self.dirty = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        # панель инструментов
        tb = QWidget()
        tb.setObjectName("Header")
        tb.setAttribute(Qt.WA_StyledBackground, True)
        tl = QHBoxLayout(tb)
        tl.setContentsMargins(12, 6, 12, 6)
        tl.setSpacing(4)
        self.tool_group = QButtonGroup(self)
        for key, name in TOOLS:
            b = QPushButton(name)
            b.setObjectName("Tool")
            b.setCheckable(True)
            b.setToolTip(TOOL_TIPS[key])
            b.setCursor(Qt.PointingHandCursor)
            self.tool_group.addButton(b)
            b.clicked.connect(lambda _=False, k=key: self.set_tool(k))
            tl.addWidget(b)
            if key == "select":
                b.setChecked(True)
                self.select_btn = b
        tl.addStretch(1)
        for name, tip, fn in (("undo", "Отменить (Ctrl+Z)", self.do_undo), ("zoomout", "Уменьшить", lambda: self.zoom(1 / 1.2)),
                              ("zoomin", "Увеличить", lambda: self.zoom(1.2))):
            b = button("", icon_name=name, tip=tip, obj="Tool")
            b.clicked.connect(fn)
            tl.addWidget(b)
        fitb = button("По ширине", obj="Tool")
        fitb.clicked.connect(self.fit_width)
        tl.addWidget(fitb)
        root.addWidget(tb)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        # миниатюры
        left = QWidget()
        left.setFixedWidth(150)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(8, 10, 6, 8)
        self.thumbs = QListWidget()
        self.thumbs.setIconSize(QSize(100, 130))
        self.thumbs.setViewMode(QListWidget.IconMode)
        self.thumbs.setFlow(QListWidget.TopToBottom)
        self.thumbs.setWrapping(False)
        self.thumbs.setMovement(QListWidget.Static)
        self.thumbs.currentRowChanged.connect(self.show_page)
        self.thumbs.setContextMenuPolicy(Qt.CustomContextMenu)
        self.thumbs.customContextMenuRequested.connect(self.thumb_menu)
        ll.addWidget(self.thumbs, 1)
        pb = []
        for name, tip, fn in (("up", "Страницу выше", lambda: self.move_page(-1)),
                              ("down", "Страницу ниже", lambda: self.move_page(1)),
                              ("rotate", "Повернуть", self.rotate_page), ("trash", "Удалить страницу", self.delete_page)):
            b = button("", icon_name=name, tip=tip)
            b.setFixedWidth(30)
            b.clicked.connect(fn)
            pb.append(b)
        ll.addWidget(hbox(*pb, spacing=2))
        addp = button("+ Страница")
        addp.setToolTip("Добавить пустую страницу или страницы из файла")
        addp.clicked.connect(self.add_pages_menu)
        ll.addWidget(addp)
        body.addWidget(left)

        self.scene = QGraphicsScene()
        self.scene.selectionChanged.connect(self.on_selection)
        self.view = PageView(self)
        self.view.setScene(self.scene)
        self.empty = label("Откройте PDF (Ctrl+O) или перетащите файл сюда.\n\n"
                           "«Править текст» — щёлкните по строке документа и исправьте её.\n"
                           "«Текст», «Карточка», «Таблица», «Маркер», «Закрасить» — протяните рамку на странице.",
                           "Muted")
        self.empty.setAlignment(Qt.AlignCenter)
        center = QVBoxLayout()
        center.addWidget(self.view, 1)
        center.addWidget(self.empty, 1)
        cw = QWidget()
        cw.setLayout(center)
        body.addWidget(cw, 1)

        # правая панель
        rp = RightPanel("Свойства", 300)
        self.kind_lbl = label("Ничего не выбрано", "Muted")
        rp.add(self.kind_lbl)
        from .spell import SpellEdit
        self.text_ed = SpellEdit()
        self.text_ed.set_spellcheck(True)
        self.text_ed.setPlaceholderText("Текст выбранного элемента (ошибки подчёркиваются, правый клик — варианты)")
        self.text_ed.setMinimumHeight(110)
        self.text_ed.textChanged.connect(self.on_text_changed)
        rp.add(self.text_ed)
        self.family = combo(core.FONT_FAMILIES, "Arial")
        self.size = QDoubleSpinBox()
        self.size.setRange(4, 200)
        self.size.setValue(12)
        self.size.setSuffix(" pt")
        self.size.setDecimals(1)
        self.size.setFixedWidth(90)
        rp.add(hbox(self.family, self.size))
        self.bold = toggle("Жирный")
        self.align = Seg(["Слева", "Центр", "Справа"], 0)
        rp.add(self.bold)
        rp.add(self.align)
        self.color_b = button("Цвет текста")
        self.fill_b = button("Цвет фона")
        rp.add(hbox(self.color_b, self.fill_b))
        self.color_b.clicked.connect(lambda: self.pick_color("color"))
        self.fill_b.clicked.connect(lambda: self.pick_color("fill"))
        swatches = QWidget()
        sl = QHBoxLayout(swatches)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(4)
        for c in ("#1B1D22", "#C0392B", "#1F5FBF", "#1E8449", "#FFF2C2", "#DCE6FA", "#E4F5E9", "#FDE2E2"):
            b = QPushButton()
            b.setFixedSize(26, 26)
            b.setStyleSheet(f"background:{c}; border-radius:6px; border:1px solid #888888;")
            b.setToolTip("Тёмные — цвет текста, светлые — цвет фона")
            b.clicked.connect(lambda _=False, c=c: self.quick_color(c))
            sl.addWidget(b)
        rp.add(swatches)
        for w in (self.family,):
            w.currentIndexChanged.connect(self.on_props_changed)
        self.size.valueChanged.connect(self.on_props_changed)
        self.bold.toggled.connect(self.on_props_changed)
        self.align.changed.connect(self.on_props_changed)
        dele = button("Удалить элемент", icon_name="trash")
        dele.clicked.connect(self.delete_selected)
        rp.add(dele)
        rp.add(label("Без интернета", "H2"))
        sp = button("Орфография")
        sp.clicked.connect(lambda: self.offline_task("spell"))
        t1 = button("RU→EN")
        t1.clicked.connect(lambda: self.offline_task("en"))
        t2 = button("EN→RU")
        t2.clicked.connect(lambda: self.offline_task("ru"))
        rp.add(hbox(sp, t1, t2))
        rp.add(label("ИИ для текста (интернет)", "H2"))
        self.ai_lbl = label("", "Muted", wrap=True)
        rp.add(self.ai_lbl)
        for task in ("Исправить ошибки", "Переписать проще", "Деловой стиль", "Сократить"):
            b = button(task)
            b.clicked.connect(lambda _=False, t=task: self.ai_task(t))
            rp.add(b)
        self.lang = combo(["русский", "казахский", "английский", "немецкий", "турецкий"], "английский")
        tr = button("Перевести")
        tr.clicked.connect(lambda: self.ai_task("Перевести", self.lang.currentText()))
        rp.add(hbox(self.lang, tr))
        self.custom = QLineEdit()
        self.custom.setPlaceholderText("Своя команда для ИИ…")
        self.custom.returnPressed.connect(lambda: self.ai_task("custom", self.custom.text()))
        rp.add(self.custom)
        rp.finish()
        self.status = label("", "Muted", wrap=True)
        rp.foot.addWidget(self.status)
        openb = button("Открыть", icon_name="open")
        openb.clicked.connect(self.open_dialog)
        saveb = button("Сохранить", icon_name="save")
        saveb.clicked.connect(self.save)
        rp.foot.addWidget(hbox(openb, saveb))
        saveas = button("Сохранить как…")
        saveas.clicked.connect(lambda: self.save(True))
        printb = button("Печать", primary=True)
        printb.clicked.connect(self.do_print)
        rp.foot.addWidget(hbox(saveas, printb))
        body.addWidget(rp)
        bw = QWidget()
        bw.setLayout(body)
        root.addWidget(bw, 1)
        self.update_panel()
        self.refresh_ai_label()
        self.view.hide()

    # ------------------------------------------------ файлы
    def open_dialog(self):
        f = open_files(self, "Открыть PDF или фото", ALL_FILTER)
        if f:
            self.accept_files(f[:1] if f[0].lower().endswith(".pdf") else f)

    def accept_files(self, paths):
        fitz = self.fitz
        pdfs = [p for p in paths if p.lower().endswith(".pdf")]
        imgs = [p for p in paths if p.lower().endswith(core.IMAGE_EXT)]
        if pdfs:
            if self.dirty and not ask(self, "Есть несохранённые изменения. Открыть другой файл?"):
                return True
            try:
                with open(pdfs[0], "rb") as f:
                    doc = fitz.open("pdf", f.read())
                if doc.needs_pass:
                    warn(self, "Файл защищён паролем.")
                    return True
            except Exception:
                core.log_error("editor open")
                warn(self, "Не удалось открыть PDF.")
                return True
            self.load_doc(doc, pdfs[0])
            core.settings().add_recent(pdfs[0])
            return True
        if imgs:
            if self.doc is None or not self.doc.page_count:
                doc = fitz.open()
                doc.new_page(width=595, height=842)
                self.load_doc(doc, None)
            for p in imgs:
                self.add_image_box(core.load_image(p), None)
            return True
        return False

    def load_doc(self, doc, path):
        self.doc = doc
        self.path = path
        self.overlays = {}
        self.undo = []
        self.cur = 0
        self.dirty = False
        self.rebuild_thumbs()
        self.view.show()
        self.empty.hide()
        self.thumbs.setCurrentRow(0)
        self.show_page(0)
        QTimer.singleShot(50, self.fit_width)
        self.set_status()

    def set_document(self, doc, name):
        self.load_doc(doc, None)
        self.suggest_name = name

    def rebuild_thumbs(self):
        self.thumbs.blockSignals(True)
        self.thumbs.clear()
        for i in range(self.doc.page_count):
            it = QListWidgetItem(thumb_icon(core.render_pdf_page(self.doc, i, 22), 140), str(i + 1))
            self.thumbs.addItem(it)
        self.thumbs.setCurrentRow(min(self.cur, self.doc.page_count - 1))
        self.thumbs.blockSignals(False)

    def set_status(self):
        if self.doc is None:
            self.status.setText("")
            return
        n = sum(len(v) for v in self.overlays.values())
        name = os.path.basename(self.path) if self.path else "новый документ"
        self.status.setText(f"{name} · {self.doc.page_count} стр. · правок: {n}" + (" · не сохранено" if self.dirty else ""))

    # ------------------------------------------------ страница
    def show_page(self, idx):
        if self.doc is None or idx < 0 or idx >= self.doc.page_count:
            return
        for b in self.overlays.get(self.cur, []):
            if b.scene() is self.scene:
                self.scene.removeItem(b)
        if self.page_item is not None:
            self.scene.removeItem(self.page_item)
        self.cur = idx
        self.page_img = core.render_pdf_page(self.doc, idx, 72 * S)
        self.page_item = QGraphicsPixmapItem(QPixmap.fromImage(self.page_img))
        self.page_item.setZValue(-1)
        self.scene.addItem(self.page_item)
        for b in self.overlays.get(idx, []):
            self.scene.addItem(b)
        self.scene.setSceneRect(self.page_item.boundingRect().adjusted(-40, -40, 40, 40))
        if self.thumbs.currentRow() != idx:
            self.thumbs.blockSignals(True)
            self.thumbs.setCurrentRow(idx)
            self.thumbs.blockSignals(False)
        self.update_panel()

    def zoom(self, f):
        self.view.scale(f, f)

    def fit_width(self):
        if self.page_item is None:
            return
        self.view.resetTransform()
        w = self.page_item.boundingRect().width() + 60
        f = (self.view.viewport().width() - 10) / w
        f = max(0.2, min(f, 2.0))
        self.view.scale(f, f)
        self.view.centerOn(self.page_item.boundingRect().center().x(), 0)

    # ------------------------------------------------ инструменты
    def set_tool(self, key):
        self.tool = key
        for b in self.tool_group.buttons():
            if b.text() == dict(TOOLS)[key]:
                b.setChecked(True)
        cursor = Qt.ArrowCursor if key == "select" else (Qt.IBeamCursor if key == "edit" else Qt.CrossCursor)
        self.view.viewport().setCursor(cursor)
        if key == "signature" and self.doc is not None:
            pass

    def _register(self, box):
        box.changed_cb = self.on_box_changed
        self.overlays.setdefault(self.cur, []).append(box)
        self.scene.addItem(box)
        self.undo.append(("add", self.cur, box))
        self.scene.clearSelection()
        box.setSelected(True)
        self.dirty = True
        self.set_status()
        self.set_tool("select")

    def create_box(self, r):
        if self.doc is None:
            return
        if r.width() < 8 or r.height() < 8:
            defaults = {"text": (180, 24), "card": (220, 70), "table": (300, 90), "highlight": (160, 14),
                        "whiteout": (120, 20)}
            w, h = defaults.get(self.tool, (150, 30))
            r = QRectF(r.x(), r.y(), w * S, h * S)
        t = self.tool
        props = dict(family=self.family.currentText(), size=self.size.value())
        if t == "text":
            box = Box("text", r, text="Новый текст", **props)
        elif t == "card":
            box = Box("card", r, text="Важно: впишите текст", fill="#FFF2C2", **props)
        elif t == "table":
            box = Box("table", r, text="Столбец 1 | Столбец 2 | Столбец 3\n | | \n | | ", size=10,
                      family=props["family"])
        elif t == "highlight":
            box = Box("highlight", r, fill="#FFE14D")
        elif t == "whiteout":
            box = Box("whiteout", r, fill=self.sample_bg(r))
        else:
            return
        self._register(box)
        if t in ("text", "card", "table"):
            self.text_ed.setFocus()
            self.text_ed.selectAll()

    def sample_bg(self, r):
        try:
            x = int(max(0, r.x() - 3))
            y = int(max(0, r.y() - 3))
            return self.page_img.pixelColor(min(x, self.page_img.width() - 1), min(y, self.page_img.height() - 1)).name()
        except Exception:
            return "#FFFFFF"

    def edit_text_at(self, pos):
        page = self.doc[self.cur]
        pt = self.fitz.Point(pos.x() / S, pos.y() / S)
        rotm = page.rotation_matrix
        best = None
        d = page.get_text("dict")
        for block in d.get("blocks", []):
            for line in block.get("lines", []):
                bb = self.fitz.Rect(line["bbox"]) * rotm
                if bb.contains(pt):
                    best = (line, bb)
                    break
            if best:
                break
        if not best:
            self.status.setText("Здесь нет текста. Если это скан — используйте «Закрасить» и «Текст» или OCR в ИИ-помощнике.")
            return
        line, bb = best
        spans = line.get("spans", [])
        text = "".join(s.get("text", "") for s in spans)
        if not text.strip():
            return
        sp = max(spans, key=lambda s: len(s.get("text", "")))
        fontname = sp.get("font", "")
        fam = "Arial"
        for key, val in (("Times", "Times New Roman"), ("Calibri", "Calibri"), ("Georgia", "Georgia"),
                         ("Verdana", "Verdana"), ("Courier", "Courier New"), ("Tahoma", "Tahoma"), ("Segoe", "Segoe UI")):
            if key.lower() in fontname.lower():
                fam = val
        bold = "bold" in fontname.lower() or bool(sp.get("flags", 0) & 16)
        col = "#%06X" % sp.get("color", 0)
        r = QRectF(bb.x0 * S - 1, bb.y0 * S - 1, (bb.width + 30) * S, bb.height * S + 2)
        cover = self.sample_bg(QRectF(bb.x0 * S, bb.y0 * S, 1, 1))
        box = Box("edit", r, text=text, family=fam, size=round(sp.get("size", 11) * 2) / 2, bold=bold, color=col,
                  cover=cover)
        # рамка правки — по ширине исходной строки (+ запас справа)
        box.setRect(QRectF(0, 0, max(bb.width * S + 2, 40), bb.height * S + 2))
        self._register(box)
        self.text_ed.setFocus()
        self.text_ed.selectAll()

    def place_image_tool(self, pos):
        if self.tool == "signature":
            d = SignaturePad(self)
            if d.exec() == QDialog.Accepted:
                img = d.image()
                if img is not None:
                    self.add_image_box(img, pos, width_pt=150)
        else:
            f = open_files(self, "Изображение", IMG_FILTER)
            if f:
                self.add_image_box(core.load_image(f[0]) if not f[0].lower().endswith(".png")
                                   else QImage(f[0]).convertToFormat(QImage.Format_ARGB32), pos)
        self.set_tool("select")

    def add_image_box(self, img, pos=None, width_pt=220):
        if self.doc is None or img is None or img.isNull():
            return
        if max(img.width(), img.height()) > 2500:
            img = img.scaled(2500, 2500, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        page_r = self.page_item.boundingRect()
        w = min(width_pt * S, page_r.width() * 0.8)
        h = w * img.height() / max(1, img.width())
        if pos is None:
            pos = page_r.center() - QPointF(w / 2, h / 2)
        self._register(Box("image", QRectF(pos.x(), pos.y(), w, h), image=img))

    # ------------------------------------------------ выделение и свойства
    def on_selection(self):
        items = [i for i in self.scene.selectedItems() if isinstance(i, Box)]
        self.sel_box = items[0] if len(items) == 1 else None
        self.update_panel()

    def on_box_changed(self, box, focus=False):
        self.dirty = True
        self.set_status()
        if focus:
            self.text_ed.setFocus()

    def update_panel(self):
        b = self.sel_box
        textual = b is not None and b.kind in ("text", "card", "table", "edit")
        self.kind_lbl.setText(KIND_NAMES.get(b.kind, "") if b else "Ничего не выбрано — выберите инструмент вверху")
        for w in (self.text_ed, self.family, self.size, self.bold, self.align, self.color_b):
            w.setEnabled(textual)
        self.fill_b.setEnabled(b is not None and b.kind in ("text", "card", "table", "highlight", "whiteout"))
        self._loading = True
        if textual:
            self.text_ed.setPlainText(b.p["text"])
            self.family.setCurrentIndex(max(0, self.family.findData(b.p["family"])))
            self.size.setValue(b.p["size"])
            self.bold.setChecked(bool(b.p["bold"]))
            self.align.set_index(int(b.p["align"]))
            self.text_ed.setPlaceholderText("Строки таблицы — с новой строки, ячейки через |" if b.kind == "table"
                                            else "Текст элемента")
        else:
            self.text_ed.setPlainText("")
            self.text_ed.setPlaceholderText("Выберите текст, карточку или таблицу")
        self._loading = False

    def on_text_changed(self):
        if getattr(self, "_loading", False) or self.sel_box is None:
            return
        b = self.sel_box
        b.p["text"] = self.text_ed.toPlainText()
        if b.kind in ("text", "edit"):
            self.autogrow(b)
        b.update()
        self.dirty = True

    def autogrow(self, b):
        """Рамка текста растёт под текст, чтобы шрифт не уменьшался."""
        from PySide6.QtGui import QFontMetricsF
        fm = QFontMetricsF(b.qfont())
        lines = b.p["text"].split("\n") or [""]
        need_w = max(fm.horizontalAdvance(l) for l in lines) + 4 * S
        page_w = self.page_item.boundingRect().width() if self.page_item else 1e9
        max_w = max(40, page_w - b.pos().x() - 10 * S)
        r = b.rect()
        w = min(max(r.width(), need_w), max_w)
        # строки, которые переносятся, тоже учитываем
        n = 0
        for l in lines:
            n += max(1, int(fm.horizontalAdvance(l) // max(1, w - 4 * S)) + 1)
        need_h = n * fm.lineSpacing() + 2
        h = max(r.height(), need_h)
        if w != r.width() or h != r.height():
            b.prepareGeometryChange()
            b.setRect(QRectF(0, 0, w, h))

    def on_props_changed(self, *a):
        if getattr(self, "_loading", False) or self.sel_box is None:
            return
        b = self.sel_box
        b.p["family"] = self.family.currentText()
        b.p["size"] = self.size.value()
        b.p["bold"] = self.bold.isChecked()
        b.p["align"] = self.align.index()
        b.update()
        self.dirty = True

    def pick_color(self, key):
        b = self.sel_box
        if b is None:
            return
        if key == "fill" and b.kind == "table":
            key = "header"
        cur = QColor(b.p.get(key) or b.p.get("cover") or "#FFFFFF")
        c = QColorDialog.getColor(cur, self, "Цвет")
        if c.isValid():
            if key == "fill" and b.kind in ("text", "edit"):
                b.p["cover"] = c.name() if b.kind == "edit" else None
                b.p["fill"] = c.name() if b.kind == "text" else b.p.get("fill")
            b.p[key] = c.name()
            b.update()
            self.dirty = True

    def quick_color(self, c):
        b = self.sel_box
        if b is None:
            return
        light = QColor(c).lightness() > 160
        if light:
            if b.kind == "table":
                b.p["header"] = c
            elif b.kind == "edit":
                b.p["cover"] = c
            else:
                b.p["fill"] = c
        else:
            b.p["color"] = c
        b.update()
        self.dirty = True

    def delete_selected(self):
        for it in list(self.scene.selectedItems()):
            if isinstance(it, Box):
                self.scene.removeItem(it)
                lst = self.overlays.get(self.cur, [])
                if it in lst:
                    lst.remove(it)
                self.undo.append(("del", self.cur, it))
        self.dirty = True
        self.set_status()

    def do_undo(self):
        if not self.undo:
            return
        op = self.undo.pop()
        if op[0] == "add":
            _, pg, box = op
            if box in self.overlays.get(pg, []):
                self.overlays[pg].remove(box)
            if box.scene() is self.scene:
                self.scene.removeItem(box)
        elif op[0] == "del":
            _, pg, box = op
            self.overlays.setdefault(pg, []).append(box)
            if pg == self.cur:
                self.scene.addItem(box)
        elif op[0] == "doc":
            _, data, overlays, cur = op
            self.scene.clear()
            self.page_item = None
            self.doc = self.fitz.open("pdf", data)
            self.overlays = overlays
            self.cur = min(cur, self.doc.page_count - 1)
            self.rebuild_thumbs()
            self.show_page(self.cur)
        self.set_status()

    # ------------------------------------------------ операции со страницами
    def _snapshot(self):
        self.undo.append(("doc", self.doc.tobytes(), {k: list(v) for k, v in self.overlays.items()}, self.cur))

    def _bake(self):
        """Вписывает все правки в документ (перед перестановкой страниц)."""
        for b in self.overlays.get(self.cur, []):
            if b.scene() is self.scene:
                self.scene.removeItem(b)
        apply_overlays(self.doc, self.overlays)
        self.overlays = {}

    def _after_doc_change(self, cur):
        self.scene.clear()
        self.page_item = None
        self.cur = max(0, min(cur, self.doc.page_count - 1))
        self.rebuild_thumbs()
        self.show_page(self.cur)
        self.dirty = True
        self.set_status()

    def move_page(self, d):
        if self.doc is None:
            return
        i, j = self.cur, self.cur + d
        if not (0 <= j < self.doc.page_count):
            return
        self._snapshot()
        self._bake()
        order = list(range(self.doc.page_count))
        order[i], order[j] = order[j], order[i]
        self.doc.select(order)
        self._after_doc_change(j)

    def rotate_page(self):
        if self.doc is None:
            return
        self._snapshot()
        self._bake()
        pg = self.doc[self.cur]
        pg.set_rotation((pg.rotation + 90) % 360)
        self._after_doc_change(self.cur)

    def delete_page(self):
        if self.doc is None or self.doc.page_count < 2:
            return
        if not ask(self, f"Удалить страницу {self.cur + 1}?"):
            return
        self._snapshot()
        self._bake()
        self.doc.delete_page(self.cur)
        self._after_doc_change(self.cur)

    def thumb_menu(self, pos):
        m = QMenu(self)
        m.addAction("Повернуть", self.rotate_page)
        m.addAction("Удалить", self.delete_page)
        m.addAction("Вставить пустую после", self.add_blank)
        m.exec(self.thumbs.mapToGlobal(pos))

    def add_pages_menu(self):
        if self.doc is None:
            doc = self.fitz.open()
            doc.new_page(width=595, height=842)
            self.load_doc(doc, None)
            return
        m = QMenu(self)
        m.addAction("Пустая страница A4", self.add_blank)
        m.addAction("Страницы из PDF или фото…", self.add_from_file)
        m.exec(self.cursor().pos())

    def add_blank(self):
        self._snapshot()
        self._bake()
        r = self.doc[self.cur].rect
        self.doc.new_page(self.cur + 1, width=r.width, height=r.height)
        self._after_doc_change(self.cur + 1)

    def add_from_file(self):
        files = open_files(self, "Добавить страницы", ALL_FILTER)
        if not files:
            return
        self._snapshot()
        self._bake()
        at = self.cur + 1
        for f in files:
            try:
                if f.lower().endswith(".pdf"):
                    src = self.fitz.open(f)
                else:
                    src = self.fitz.open("pdf", self.fitz.open(f).convert_to_pdf())
                self.doc.insert_pdf(src, start_at=at)
                at += src.page_count
            except Exception:
                core.log_error("add pages")
        self._after_doc_change(self.cur + 1)

    # ------------------------------------------------ сохранение / печать
    def baked_copy(self):
        doc = self.fitz.open("pdf", self.doc.tobytes())
        apply_overlays(doc, self.overlays)
        return doc

    def save(self, as_new=False):
        if self.doc is None:
            return
        path = self.path
        if as_new or not path:
            base = os.path.splitext(os.path.basename(path))[0] + "_правка.pdf" if path else \
                getattr(self, "suggest_name", "Документ.pdf")
            path = save_file(self, "Сохранить PDF", base)
            if not path:
                return
        try:
            doc = self.baked_copy()
            tmp = path + ".tmp"
            doc.save(tmp, garbage=3, deflate=True)
            os.replace(tmp, path)
        except Exception:
            core.log_error("editor save")
            warn(self, "Не удалось сохранить. Возможно, файл открыт в другой программе.")
            return
        self.path = path
        core.settings().add_recent(path)
        cur = self.cur
        self.scene.clear()
        self.page_item = None
        self.doc = doc
        self.overlays = {}
        self.undo = []
        self.dirty = False
        self.rebuild_thumbs()
        self.show_page(min(cur, doc.page_count - 1))
        self.set_status()
        self.status.setText(self.status.text() + " · сохранено ✓")

    def do_print(self):
        if self.doc is None or not self.send_to_print:
            return
        self.send_to_print(self.baked_copy(), os.path.basename(self.path) if self.path else "Документ.pdf")

    # ------------------------------------------------ ИИ
    def refresh_ai_label(self):
        prov = core.settings()["ai_provider"]
        key = core.settings()["ai_keys"].get(prov, "")
        self.ai_lbl.setText(f"Модель: {ai.PROVIDERS[prov]['name']}" + ("" if key else " · ключ не задан (Настройки)"))

    def on_show(self):
        self.refresh_ai_label()

    def offline_task(self, what):
        from . import offline
        b = self.sel_box
        if b is None or b.kind not in ("text", "card", "table", "edit"):
            info(self, "Выберите текстовый элемент (или «Править текст» по строке документа).")
            return
        text = b.p["text"]
        if not text.strip():
            return
        if what != "spell" and not offline.translator_ready():
            info(self, "Офлайн-переводчик ещё не установлен: Настройки → Офлайн-библиотека → «Скачать переводчик».")
            return
        self.status.setText("Работаю без интернета…")
        if what == "spell":
            fn, args = (lambda t: offline.autocorrect(t)[0]), (text,)
        else:
            fn, args = offline.translate, (text, what)

        def done(res):
            if b.scene() is not None:
                b.p["text"] = res.strip()
                b.update()
                if self.sel_box is b:
                    self.update_panel()
                self.dirty = True
            self.set_status()

        def fail(err):
            self.set_status()
            warn(self, err)
        run_async(fn, done, fail, *args)

    def ai_task(self, task, extra=""):
        b = self.sel_box
        if b is None or b.kind not in ("text", "card", "table", "edit"):
            info(self, "Выберите текстовый элемент (или «Править текст» по строке документа).")
            return
        text = b.p["text"]
        if not text.strip():
            return
        self.status.setText("ИИ думает…")
        prompt = ai.task_prompt(task, text, extra, table=(b.kind == "table"))

        def done(res):
            if b.scene() is not None:
                b.p["text"] = res.strip()
                b.update()
                if self.sel_box is b:
                    self.update_panel()
                self.dirty = True
            self.set_status()

        def fail(err):
            self.set_status()
            warn(self, "ИИ: " + err)
        run_async(ai.ask_ai, done, fail, prompt)
