"""Очередь печати, архив распечаток/сканов и пошаговая двусторонняя печать."""
import os, json, time, uuid, shutil

from PySide6.QtCore import Qt, QRectF, QPointF, QObject, Signal
from PySide6.QtGui import QPainter, QColor, QPen, QFont, QPolygonF
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QWidget, QCheckBox,
                               QMessageBox)

from . import core


class Bus(QObject):
    queueChanged = Signal()
    archiveChanged = Signal()


bus = Bus()


# =================================================================== общие функции
def _dir(name):
    d = os.path.join(core.data_dir(), name)
    os.makedirs(d, exist_ok=True)
    return d


def _load(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def opts_to_dict(o):
    return {k: getattr(o, k) for k in ("paper", "landscape", "copies", "gray", "dpi", "borderless", "media",
                                       "title", "kind", "text", "source", "eco", "duplex", "flip_short")}


def dict_to_opts(d):
    o = core.PrintOptions()
    for k, v in d.items():
        setattr(o, k, v)
    return o


def pdf_renderer(path):
    """render(i, dpi) для PDF, где каждая страница — готовый лист целиком."""
    import fitz
    doc = fitz.open(path)

    def render(i, dpi):
        return core.render_pdf_page(doc, i, dpi)
    return doc.page_count, render, doc


def sheets_to_pdf(path, count, render, dpi, paper, quality=88, progress=None, landscape=False):
    import fitz
    doc = fitz.open()
    for i in range(count):
        img = render(i, dpi)
        w = img.width() / dpi * 72
        h = img.height() / dpi * 72
        pg = doc.new_page(width=w, height=h)
        pg.insert_image(pg.rect, stream=core.qimage_jpg_bytes(img, quality))
        if progress:
            progress(i + 1, count)
    doc.save(path, garbage=3, deflate=True)
    return doc.page_count


# =================================================================== очередь
_capture = 0


class capture_mode:
    """with capture_mode(): page.do_print() — вместо печати задание попадает в очередь."""

    def __enter__(self):
        global _capture
        _capture += 1
        self.added = 0
        return self

    def __exit__(self, *a):
        global _capture
        _capture -= 1


def capturing():
    return _capture > 0


def queue_path():
    return os.path.join(_dir("queue"), "queue.json")


def queue():
    return [j for j in _load(queue_path(), []) if os.path.exists(j.get("pdf", ""))]


def capture(count, render, opts, parent=None, progress=None):
    dpi = min(int(opts.dpi), 600)
    jid = uuid.uuid4().hex[:10]
    path = os.path.join(_dir("queue"), jid + ".pdf")
    from .widgets import progress_dialog
    dlg = progress_dialog(parent, "Добавляю в очередь…", count)
    n = sheets_to_pdf(path, count, render, dpi, opts.paper, 92, lambda a, b: dlg.setValue(a))
    dlg.close()
    q = queue()
    d = opts_to_dict(opts)
    d["dpi"] = dpi
    q.append({"id": jid, "pdf": path, "pages": n, "opts": d, "added": time.time(), "title": opts.title})
    _save(queue_path(), q)
    bus.queueChanged.emit()
    return True


def queue_remove(jid):
    q = queue()
    for j in q:
        if j["id"] == jid:
            try:
                os.remove(j["pdf"])
            except Exception:
                pass
    _save(queue_path(), [j for j in q if j["id"] != jid])
    bus.queueChanged.emit()


def queue_move(jid, delta):
    q = queue()
    i = next((k for k, j in enumerate(q) if j["id"] == jid), None)
    if i is None:
        return
    k = max(0, min(len(q) - 1, i + delta))
    q.insert(k, q.pop(i))
    _save(queue_path(), q)
    bus.queueChanged.emit()


def queue_set_copies(jid, n):
    q = queue()
    for j in q:
        if j["id"] == jid:
            j["opts"]["copies"] = int(n)
    _save(queue_path(), q)


def print_queue(parent=None, ids=None):
    q = [j for j in queue() if ids is None or j["id"] in ids]
    done = 0
    for j in q:
        n, render, doc = pdf_renderer(j["pdf"])
        o = dict_to_opts(j["opts"])
        o.dialog = False if done else o.dialog       # окно драйвера — только перед первым заданием
        if o.duplex:
            ok = duplex_print(n, render, o, parent)
        else:
            from .widgets import progress_dialog
            dlg = progress_dialog(parent, f"Печать: {j['title']}", n)
            ok = core.print_pages(n, render, o, parent, lambda a, b: dlg.setValue(a))
            dlg.close()
        doc.close()
        if not ok:
            break
        queue_remove(j["id"])
        done += 1
    return done


# =================================================================== архив
def archive_dir():
    return _dir("archive")


def archive_index_path():
    return os.path.join(archive_dir(), "index.json")


def archive_items():
    return _load(archive_index_path(), [])


def _archive_save(items):
    _save(archive_index_path(), items)
    bus.archiveChanged.emit()


def archive_add(title, kind, pdf=None, text="", source=None, pages=0, opts=None, copies=1):
    """kind: print | scan | save. pdf — копия в архиве (или None), source — исходный файл."""
    if not core.settings().get("archive_on", True):
        return
    items = archive_items()
    items.insert(0, {"id": uuid.uuid4().hex[:10], "time": time.time(), "title": title, "kind": kind,
                     "pdf": pdf, "source": source, "pages": pages, "copies": copies,
                     "text": (text or "")[:20000], "opts": opts})
    _archive_save(items)
    archive_trim()


def archive_trim():
    limit = int(core.settings().get("archive_limit_mb", 2000)) * 1024 * 1024
    items = archive_items()
    total = 0
    changed = False
    for it in items:
        p = it.get("pdf")
        if p and os.path.exists(p) and p.startswith(archive_dir()):
            total += os.path.getsize(p)
            if total > limit:
                try:
                    os.remove(p)
                except Exception:
                    pass
                it["pdf"] = None
                changed = True
    if len(items) > 5000:
        items = items[:5000]
        changed = True
    if changed:
        _archive_save(items)


def archive_delete(ids):
    items = archive_items()
    keep = []
    for it in items:
        if it["id"] in ids:
            p = it.get("pdf")
            if p and p.startswith(archive_dir()) and os.path.exists(p):
                try:
                    os.remove(p)
                except Exception:
                    pass
        else:
            keep.append(it)
    _archive_save(keep)


def archive_search(q="", kind=None):
    words = [w for w in q.lower().split() if w]
    out = []
    for it in archive_items():
        if kind and it["kind"] != kind:
            continue
        hay = " ".join([it.get("title") or "", os.path.basename(it.get("source") or ""), it.get("text") or "",
                        time.strftime("%d.%m.%Y", time.localtime(it["time"]))]).lower()
        if all(w in hay for w in words):
            out.append(it)
    return out


def archive_reindex(limit=15):
    """Достаёт текст из PDF архива, у которых его ещё нет (поиск по содержимому). Возвращает число обновлённых."""
    items = archive_items()
    n = 0
    for it in items:
        if n >= limit:
            break
        if it.get("text") or it.get("indexed"):
            continue
        p = it.get("pdf") or (it.get("source") if str(it.get("source", "")).lower().endswith(".pdf") else None)
        it["indexed"] = True
        if not p or not os.path.exists(p):
            continue
        try:
            import fitz
            with fitz.open(p) as d:
                it["text"] = " ".join(pg.get_text() for pg in d)[:20000]
            n += 1
        except Exception:
            pass
    if n or any(it.get("indexed") for it in items):
        _archive_save(items)
    return n


def archive_snippet(it, q, width=70):
    """Кусочек текста вокруг найденного слова — показать, почему файл нашёлся."""
    t = " ".join((it.get("text") or "").split())
    for w in q.lower().split():
        i = t.lower().find(w)
        if i >= 0:
            a = max(0, i - width // 2)
            return ("…" if a else "") + t[a:a + width] + "…"
    return ""


def archive_file(it):
    """Лучший файл для повторной печати: исходный PDF/картинка, иначе копия в архиве."""
    s = it.get("source")
    if s and os.path.exists(s):
        return s
    p = it.get("pdf")
    if p and os.path.exists(p):
        return p
    return None


class Recorder:
    """Пишет копию отправленных на печать листов в архив (150 dpi, JPEG)."""

    def __init__(self, opts):
        import fitz
        self.opts = opts
        self.on = core.settings().get("archive_on", True) and not getattr(opts, "no_archive", False)
        self.doc = fitz.open() if self.on else None
        self.n = 0

    def add(self, img):
        if not self.on:
            return
        try:
            w_mm, h_mm = core.paper_size_mm(self.opts.paper)
            long_px = int(max(w_mm, h_mm) / 25.4 * 150)
            im = img
            if max(img.width(), img.height()) > long_px:
                im = img.scaled(long_px, long_px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            src_dpi = max(img.width(), img.height()) / (max(w_mm, h_mm) / 25.4)
            w = img.width() / src_dpi * 72
            h = img.height() / src_dpi * 72
            pg = self.doc.new_page(width=w, height=h)
            pg.insert_image(pg.rect, stream=core.qimage_jpg_bytes(im, 75))
            self.n += 1
        except Exception:
            core.log_error("archive add")

    def finish(self, ok):
        if not self.on or not ok or not self.n:
            return
        try:
            src = getattr(self.opts, "source", None)
            pdf = None
            if not (src and os.path.exists(src)):
                d = os.path.join(archive_dir(), time.strftime("%Y-%m"))
                os.makedirs(d, exist_ok=True)
                pdf = os.path.join(d, time.strftime("%d_%H%M%S_") + uuid.uuid4().hex[:4] + ".pdf")
                self.doc.save(pdf, garbage=3, deflate=True)
            o = self.opts
            archive_add(o.title.replace("PrintStudio — ", "").strip() or "Печать", "print", pdf,
                        getattr(o, "text", "") or "", src, self.n, opts_to_dict(o), o.copies)
        except Exception:
            core.log_error("archive finish")


# =================================================================== двусторонняя печать
class FlipPicture(QWidget):
    """Иллюстрация: как перевернуть стопку для печати оборотов."""

    def __init__(self, short_edge=False):
        super().__init__()
        self.short = short_edge
        self.setMinimumSize(420, 170)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        pal = core.palette()
        acc = QColor(pal["accent"])
        txt = QColor(pal["text"])
        f = QFont()
        f.setPointSize(9)
        p.setFont(f)

        def sheet(x, y, printed, label, arrow_up=True):
            r = QRectF(x, y, 70, 96)
            for k in (6, 3):
                p.setPen(QPen(QColor(pal["border2"]), 1))
                p.setBrush(QColor("white"))
                p.drawRect(r.translated(k, -k))
            p.setPen(QPen(QColor(pal["border2"]), 1.5))
            p.setBrush(QColor("white") if not printed else QColor("#EEF3FF"))
            p.drawRect(r)
            if printed:
                p.setPen(QPen(acc, 3))
                for i in range(5):
                    p.drawLine(QPointF(x + 10, y + 26 + i * 12), QPointF(x + 58 - (i % 2) * 14, y + 26 + i * 12))
            p.setPen(QPen(QColor("#444"), 2))
            ay = y + 14 if arrow_up else y + 84
            p.drawText(QRectF(x, y + 2, 70, 16), Qt.AlignCenter, "ВЕРХ ↑" if arrow_up else "")
            if not arrow_up:
                p.drawText(QRectF(x, y + 78, 70, 16), Qt.AlignCenter, "ВЕРХ ↓")
            p.setPen(txt)
            p.drawText(QRectF(x - 30, y + 104, 130, 34), Qt.AlignHCenter | Qt.TextWordWrap, label)

        sheet(30, 20, True, "1. Заберите стопку\nиз лотка как есть")
        # стрелка-переворот
        p.setPen(QPen(acc, 3))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(140, 30, 120, 70), 20 * 16, 140 * 16)
        p.setBrush(acc)
        p.drawPolygon(QPolygonF([QPointF(252, 50), QPointF(262, 66), QPointF(244, 64)]))
        p.setPen(txt)
        p.drawText(QRectF(130, 100, 140, 40), Qt.AlignCenter | Qt.TextWordWrap,
                   "переверните\n" + ("по короткому краю" if self.short else "по длинному краю"))
        sheet(300, 20, False, "2. Чистой стороной к себе,\nв задний лоток", arrow_up=not self.short)


class DuplexDialog(QDialog):
    def __init__(self, parent, n_backs, short_edge):
        super().__init__(parent)
        self.setWindowTitle("Двусторонняя печать — шаг 2 из 2")
        lay = QVBoxLayout(self)
        t = QLabel("<b style='font-size:12pt'>Лицевые стороны напечатаны. Теперь обороты.</b>")
        lay.addWidget(t)
        lay.addWidget(FlipPicture(short_edge))
        msg = QLabel("Дождитесь, пока принтер закончит. Возьмите всю стопку, не меняя порядок листов, переверните, "
                     "как на картинке, и положите в задний лоток. Затем нажмите «Печатать обороты».")
        msg.setWordWrap(True)
        lay.addWidget(msg)
        self.rev = QCheckBox("Обороты в обратном порядке (если на пробе листы не совпали)")
        self.rev.setChecked(core.settings().get("duplex_reverse", False))
        lay.addWidget(self.rev)
        row = QHBoxLayout()
        row.addStretch(1)
        c = QPushButton("Отмена")
        c.clicked.connect(self.reject)
        ok = QPushButton(f"Печатать обороты ({n_backs} л.)")
        ok.setObjectName("Primary")
        ok.clicked.connect(self.accept)
        row.addWidget(c)
        row.addWidget(ok)
        lay.addLayout(row)


def duplex_print(count, render, opts, parent=None, blank=None):
    """Ручная двусторонняя печать: сначала нечётные стороны, затем мастер переворота и чётные.
    render(i, dpi) — стороны по порядку; blank(dpi) — пустой лист для нечётного количества."""
    if capturing():
        opts.duplex = True
        return capture(count, render, opts, parent)
    copies = max(1, int(opts.copies))
    idx = list(range(count)) * copies
    opts.copies = 1
    opts.keep_blank = True      # пропуск пустых страниц сбил бы пары лицо/оборот
    opts.no_check = True
    fronts = idx[0::2]
    backs = idx[1::2]
    if len(backs) < len(fronts):
        backs.append(None)
    if QMessageBox.question(parent, core.APP_NAME,
                            f"Двусторонняя печать, шаг 1 из 2: лицевые стороны ({len(fronts)} л.).\n\n"
                            "Положите в задний лоток достаточно бумаги. Продолжить?") != QMessageBox.Yes:
        return False
    from .widgets import progress_dialog
    dlg = progress_dialog(parent, "Лицевые стороны…", len(fronts))
    ok = core.print_pages(len(fronts), lambda i, d: render(fronts[i], d), opts, parent, lambda a, b: dlg.setValue(a))
    dlg.close()
    if not ok:
        return False
    w = DuplexDialog(parent, len(backs), bool(getattr(opts, "flip_short", False)))
    if w.exec() != QDialog.Accepted:
        return False
    rev = w.rev.isChecked()
    core.settings()["duplex_reverse"] = rev
    if rev:
        backs = backs[::-1]

    def rb(i, d):
        s = backs[i]
        if s is None:
            if blank:
                return blank(d)
            ref = render(0, d)
            img = ref.copy()
            img.fill(Qt.white)
            return img
        return render(s, d)
    opts.dialog = False
    opts.no_archive = True
    dlg = progress_dialog(parent, "Обороты…", len(backs))
    ok = core.print_pages(len(backs), rb, opts, parent, lambda a, b: dlg.setValue(a))
    dlg.close()
    return ok


def duplex_test(parent=None, short_edge=False):
    """Пробный лист: «ЛИЦО ↑» и «ОБОРОТ ↑» — один раз, чтобы понять, как класть бумагу."""
    def render(i, dpi):
        img = core.new_sheet("A4", short_edge, dpi)
        p = QPainter(img)
        f = QFont("Arial")
        f.setPixelSize(int(dpi * 0.6))
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor("#1F4FB8" if i == 0 else "#B42318"))
        p.drawText(QRectF(0, 0, img.width(), img.height() / 2), Qt.AlignCenter,
                   ("ЛИЦО" if i == 0 else "ОБОРОТ") + "\n↑ ВЕРХ ↑")
        f.setPixelSize(int(dpi * 0.15))
        p.setFont(f)
        p.drawText(QRectF(0, img.height() / 2, img.width(), img.height() / 4), Qt.AlignCenter | Qt.TextWordWrap,
                   "Если надпись «ОБОРОТ» оказалась вверх ногами — переворачивайте по другому краю.\n"
                   "Если обороты попали не на те листы — включите «обратный порядок».")
        p.end()
        return img
    o = core.PrintOptions(paper="A4", landscape=short_edge, gray=True, dpi=150, title="Пробный лист двусторонней печати")
    o.flip_short = short_edge
    o.no_archive = True
    return duplex_print(2, render, o, parent)
