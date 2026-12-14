"""Раздел «Учёба»: флешкарты, тесты и рабочие листы, планеры и разлинованные листы."""
import os, re, json, random, datetime, calendar

from PySide6.QtCore import Qt, QRectF, QPointF, QDate
from PySide6.QtGui import QImage, QPainter, QPen, QColor, QFont, QFontMetricsF, QTextOption
from PySide6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QStackedWidget, QTableWidget, QTableWidgetItem,
                               QHeaderView, QPlainTextEdit, QLineEdit, QDateEdit, QInputDialog, QAbstractItemView)

from . import core, jobs
from .pages_photo import Page
from .widgets import (label, hbox, vbox, button, Seg, field, toggle, spin, combo, paper_combo, SheetPreview,
                      RightPanel, scroll, info, warn, save_file, open_files, PDF_FILTER, run_async, BusyBar)

MM = 25.4
ACCENTS = [("#2f6db5", "Синий"), ("#2e8b57", "Зелёный"), ("#c0392b", "Красный"), ("#8e44ad", "Фиолетовый"),
           ("#d35400", "Оранжевый"), ("#555555", "Серый")]
MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь",
          "Ноябрь", "Декабрь"]
MONTHS_GEN = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
              "ноября", "декабря"]
WD = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
WD_S = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


# =================================================================== рисование
class Canvas:
    """Лист в миллиметрах: QPainter на QImage нужного dpi."""

    def __init__(self, paper, dpi, landscape=False):
        w, h = core.paper_size_mm(paper)
        if landscape:
            w, h = h, w
        self.W, self.H, self.dpi = w, h, dpi
        self.k = dpi / MM
        self.img = QImage(int(w * self.k), int(h * self.k), QImage.Format_RGB32)
        self.img.fill(Qt.white)
        self.p = QPainter(self.img)
        self.p.setRenderHint(QPainter.Antialiasing)
        self.p.setRenderHint(QPainter.TextAntialiasing)
        self.p.scale(self.k, self.k)       # дальше всё в мм

    def pen(self, color="#000", width=0.3, style=Qt.SolidLine):
        pn = QPen(QColor(color), width)
        pn.setStyle(style)
        pn.setCapStyle(Qt.RoundCap)
        self.p.setPen(pn)
        self.p.setBrush(Qt.NoBrush)

    def text(self, x, y, w, h, s, pt=10, bold=False, color="#111", align=Qt.AlignLeft | Qt.AlignTop,
             italic=False, wrap=True):
        """Текст в прямоугольнике (мм). Шрифт задаётся в пунктах."""
        self.p.save()
        self.p.scale(0.01, 0.01)
        f = QFont("Segoe UI")
        f.setPixelSize(max(1, int(pt * 0.3528 * 100)))
        f.setBold(bold)
        f.setItalic(italic)
        self.p.setFont(f)
        self.p.setPen(QColor(color))
        flags = align | (Qt.TextWordWrap if wrap else 0)
        self.p.drawText(QRectF(x * 100, y * 100, w * 100, h * 100), flags, s)
        self.p.restore()

    def fit_pt(self, s, w, h, max_pt=22, min_pt=6, bold=False):
        """Подбирает размер шрифта, чтобы текст влез в w×h мм."""
        pt = max_pt
        while pt > min_pt:
            f = QFont("Segoe UI")
            f.setPixelSize(max(1, int(pt * 0.3528 * 100)))
            f.setBold(bold)
            fm = QFontMetricsF(f)
            r = fm.boundingRect(QRectF(0, 0, w * 100, 100000), Qt.TextWordWrap, s)
            if r.height() <= h * 100 and r.width() <= w * 100 + 1:
                return pt
            pt -= 0.5
        return min_pt

    def line(self, x1, y1, x2, y2):
        self.p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    def rect(self, x, y, w, h, fill=None, r=0):
        if fill:
            self.p.setBrush(QColor(fill))
        if r:
            self.p.drawRoundedRect(QRectF(x, y, w, h), r, r)
        else:
            self.p.drawRect(QRectF(x, y, w, h))
        self.p.setBrush(Qt.NoBrush)

    def circle(self, x, y, r, fill=None):
        if fill:
            self.p.setBrush(QColor(fill))
            self.p.setPen(Qt.NoPen)
        self.p.drawEllipse(QPointF(x, y), r, r)
        self.p.setBrush(Qt.NoBrush)

    def done(self):
        self.p.end()
        return self.img


def light(color, k=0.85):
    c = QColor(color)
    return QColor(int(c.red() + (255 - c.red()) * k), int(c.green() + (255 - c.green()) * k),
                  int(c.blue() + (255 - c.blue()) * k)).name()


# =================================================================== флешкарты
CARD_GRIDS = [((2, 4), "8 на листе (2×4) — крупные"), ((3, 3), "9 на листе (3×3)"), ((2, 5), "10 на листе (2×5)"),
              ((3, 4), "12 на листе (3×4) — мелкие"), ((2, 3), "6 на листе (2×3) — очень крупные")]


def parse_cards(text):
    """«вопрос — ответ», «вопрос;ответ», «вопрос<TAB>ответ», или пары строк через пустую строку."""
    cards = []
    lines = [l.strip() for l in text.replace("\r", "").split("\n")]
    for l in lines:
        if not l:
            continue
        for sep in ("\t", " — ", " - ", " – ", ";", " = ", ": "):
            if sep in l:
                a, b = l.split(sep, 1)
                if a.strip() and b.strip():
                    cards.append((a.strip(), b.strip()))
                break
    if not cards:
        blocks = [b for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
        for b in blocks:
            ls = [x for x in b.split("\n") if x.strip()]
            if len(ls) >= 2:
                cards.append((ls[0].strip(), " ".join(ls[1:]).strip()))
    return cards


def card_sheets(cards, grid, paper, mode, accent, cut_lines=True, number=True):
    """mode: 0 — двусторонние (лицо/оборот на разных сторонах листа), 1 — со сгибом (вопрос|ответ рядом)."""
    cols, rows = grid
    per = cols * rows if mode == 0 else rows * max(1, cols // 2 if cols > 2 else 1)
    if mode == 1:
        per = rows * (2 if cols >= 3 else 1)          # на сгиб: каждая карточка = 2 ячейки
    n_sheets = max(1, -(-len(cards) // per))
    margin = 8

    def cell_rects(W, H, c_cols, c_rows):
        cw = (W - 2 * margin) / c_cols
        ch = (H - 2 * margin) / c_rows
        return cw, ch

    def draw_card(cv, x, y, w, h, s, side, idx):
        pad = 4
        if side == "front":
            cv.p.setPen(Qt.NoPen)
            cv.p.setBrush(QColor(light(accent, 0.88)))
            cv.p.drawRoundedRect(QRectF(x + 1.5, y + 1.5, w - 3, 5), 1.2, 1.2)
            cv.p.setBrush(Qt.NoBrush)
            if number:
                cv.text(x + 2.5, y + 1.6, w - 5, 5, f"№ {idx + 1}", 7, True, accent)
            top = 8
        else:
            if number:
                cv.text(x + 2.5, y + h - 6.5, w - 5, 5, f"№ {idx + 1}", 6.5, False, "#999", Qt.AlignRight | Qt.AlignTop)
            top = 3
        bw, bh = w - 2 * pad, h - top - pad - 4
        pt = cv.fit_pt(s, bw, bh, 20 if side == "front" else 16, 6, side == "front")
        cv.text(x + pad, y + top, bw, bh, s, pt, side == "front", "#111" if side == "front" else "#333",
                Qt.AlignCenter)

    def cut(cv, W, H, c_cols, c_rows):
        if not cut_lines:
            return
        cw, ch = cell_rects(W, H, c_cols, c_rows)
        cv.pen("#9a9a9a", 0.2, Qt.DashLine)
        for i in range(c_cols + 1):
            cv.line(margin + i * cw, margin - 4, margin + i * cw, H - margin + 4)
        for j in range(c_rows + 1):
            cv.line(margin - 4, margin + j * ch, W - margin + 4, margin + j * ch)

    if mode == 0:
        count = n_sheets * 2

        def render(i, dpi):
            sheet, back = divmod(i, 2)
            cv = Canvas(paper, dpi)
            W, H = cv.W, cv.H
            cw, ch = cell_rects(W, H, cols, rows)
            for k in range(per):
                ci = sheet * per + k
                if ci >= len(cards):
                    break
                r, c = divmod(k, cols)
                if back:
                    c = cols - 1 - c          # зеркально: при перевороте по длинному краю ответ окажется за вопросом
                x, y = margin + c * cw, margin + r * ch
                q, a = cards[ci]
                draw_card(cv, x, y, cw, ch, a if back else q, "back" if back else "front", ci)
            cut(cv, W, H, cols, rows)
            return cv.done()
        return count, render, True
    # со сгибом: левая половина — вопрос, правая — ответ (перевернуть по вертикальной линии)
    pairs_per_row = 2 if cols >= 3 else 1
    c_cols = pairs_per_row * 2
    per = rows * pairs_per_row
    n_sheets = max(1, -(-len(cards) // per))

    def render(i, dpi):
        cv = Canvas(paper, dpi)
        W, H = cv.W, cv.H
        cw, ch = cell_rects(W, H, c_cols, rows)
        for k in range(per):
            ci = i * per + k
            if ci >= len(cards):
                break
            r, pc = divmod(k, pairs_per_row)
            q, a = cards[ci]
            x = margin + pc * 2 * cw
            y = margin + r * ch
            draw_card(cv, x, y, cw, ch, q, "front", ci)
            draw_card(cv, x + cw, y, cw, ch, a, "back", ci)
            cv.pen(accent, 0.25, Qt.DotLine)
            cv.line(x + cw, y + 2, x + cw, y + ch - 2)
        cut(cv, W, H, pairs_per_row, rows)
        cv.text(margin, H - margin + 1.5, W - 2 * margin, 5, "Разрежьте по пунктиру, согните по точкам", 6.5,
                False, "#999", Qt.AlignCenter)
        return cv.done()
    return n_sheets, render, False


# =================================================================== тесты
TEST_HELP = """Формат (можно править руками):
? Текст вопроса
+ правильный вариант
- неправильный вариант
= ответ (для вопроса без вариантов)
_ (пустые строки для ответа: «_3» — три строки)
Вопросы разделяйте пустой строкой."""


def parse_test(text):
    qs = []
    cur = None
    for raw in text.replace("\r", "").split("\n"):
        l = raw.strip()
        if not l:
            continue
        if l.startswith("?"):
            cur = {"q": l[1:].strip(), "opts": [], "answer": "", "lines": 0}
            qs.append(cur)
        elif cur is None:
            continue
        elif l[0] in "+-*" and len(l) > 1:
            cur["opts"].append((l[1:].strip(), l[0] in "+*"))
        elif l.startswith("="):
            cur["answer"] = l[1:].strip()
        elif l.startswith("_"):
            try:
                cur["lines"] = int(l[1:] or 2)
            except ValueError:
                cur["lines"] = 2
        else:
            cur["q"] += " " + l
    return qs


def test_to_text(qs):
    out = []
    for q in qs:
        s = ["? " + q["q"]]
        for o, ok in q.get("opts", []):
            s.append(("+ " if ok else "- ") + o)
        if q.get("answer") and not q.get("opts"):
            s.append("= " + q["answer"])
        if q.get("lines"):
            s.append(f"_{q['lines']}")
        out.append("\n".join(s))
    return "\n\n".join(out)


def ai_test(source, topic, n, kinds, level):
    from . import ai
    kinds_txt = ", ".join(kinds)
    prompt = (f"Составь учебный тест на русском языке. Тема: {topic or 'по тексту ниже'}. "
              f"Количество вопросов: {n}. Типы вопросов: {kinds_txt}. Сложность: {level}.\n"
              "Верни ТОЛЬКО JSON без пояснений: массив объектов вида "
              '{"q": "вопрос", "options": ["вариант", ...], "correct": [индексы правильных], '
              '"answer": "краткий правильный ответ"}. Для открытых вопросов и вопросов «вставьте слово» '
              'options — пустой массив, в q используй «_____» на месте пропуска. '
              'Для «верно/неверно» options = ["Верно", "Неверно"]. Перемешай позиции правильных ответов.'
              + (f"\n\nТекст-источник:\n{source[:14000]}" if source.strip() else ""))
    r = ai.ask_ai(prompt)
    m = re.search(r"\[[\s\S]*\]", r)
    if not m:
        raise RuntimeError("нейросеть ответила не в том формате, попробуйте ещё раз")
    data = json.loads(m.group(0))
    qs = []
    for it in data:
        opts = it.get("options") or []
        corr = set(it.get("correct") or [])
        q = {"q": str(it.get("q", "")).strip(), "opts": [(str(o), i in corr) for i, o in enumerate(opts)],
             "answer": str(it.get("answer", "")).strip(), "lines": 0 if opts else 2}
        if q["q"]:
            qs.append(q)
    return qs


STOP = set("и в во на с со к ко по о об от до из за для не ни но а же ли бы что как это так то его её их он она оно они "
           "мы вы я ты у при над под без про через или также только уже ещё был была были быть есть".split())


def offline_cloze(text, n):
    """Без интернета: вопросы «вставьте пропущенное слово» из предложений текста."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.replace("\n", " ")) if 40 <= len(s.strip()) <= 260]
    random.shuffle(sents)
    qs = []
    for s in sents:
        words = [w for w in re.findall(r"[А-Яа-яЁёA-Za-z\-]{5,}", s) if w.lower() not in STOP]
        if not words:
            continue
        w = max(words, key=len) if random.random() < 0.6 else random.choice(words)
        q = s.replace(w, "_" * max(6, len(w)), 1)
        qs.append({"q": q, "opts": [], "answer": w, "lines": 0})
        if len(qs) >= n:
            break
    return qs


def test_sheets(qs, title, paper, accent, header=True, key=True, variant=""):
    """Раскладывает вопросы по листам, возвращает (count, render)."""
    margin = 16
    probe = Canvas(paper, 20)
    W, H = probe.W, probe.H
    probe.done()
    lw = W - 2 * margin
    from PySide6.QtGui import QFontMetricsF as FM

    def text_h(s, pt, w, bold=False):
        f = QFont("Segoe UI")
        f.setPixelSize(max(1, int(pt * 0.3528 * 100)))
        f.setBold(bold)
        return FM(f).boundingRect(QRectF(0, 0, w * 100, 1e6), Qt.TextWordWrap, s).height() / 100

    # раскладка блоков
    items = []
    for i, q in enumerate(qs):
        h = text_h(f"{i + 1}. {q['q']}", 11, lw - 2, True) + 2
        for o, _ in q["opts"]:
            h += text_h(o, 10.5, lw - 14) + 1.6
        lines = q.get("lines") or 0
        h += lines * 8
        items.append((i, q, h + 4))
    pages = [[]]
    head_h = 34 if header else 18
    y = margin + head_h
    for it in items:
        if y + it[2] > H - margin - 6 and pages[-1]:
            pages.append([])
            y = margin + 8
        pages[-1].append(it)
        y += it[2]
    count = len(pages) + (1 if key else 0)
    letters = "абвгдежзик"

    def render(pi, dpi):
        cv = Canvas(paper, dpi)
        if pi >= len(pages):        # ключ ответов
            cv.text(margin, margin, lw, 10, f"Ответы — {title}" + (f" (вариант {variant})" if variant else ""),
                    14, True, accent)
            y = margin + 12
            col_w = lw / 2
            col = 0
            for i, q in enumerate(qs):
                right = [letters[k] + ") " + o for k, (o, ok) in enumerate(q["opts"]) if ok]
                a = "; ".join(right) if right else (q.get("answer") or "—")
                s = f"{i + 1}. {a}"
                h = text_h(s, 10, col_w - 4) + 1.5
                if y + h > H - margin:
                    col += 1
                    y = margin + 12
                cv.text(margin + col * col_w, y, col_w - 4, h + 1, s, 10)
                y += h
            return cv.done()
        y = margin
        if pi == 0:
            cv.text(margin, y, lw, 10, title or "Тест", 16, True, accent)
            y += 9
            if header:
                cv.pen("#777", 0.25)
                cv.text(margin, y + 4, 20, 6, "Имя:", 10, False, "#444")
                cv.line(margin + 12, y + 9, margin + lw * 0.55, y + 9)
                cv.text(margin + lw * 0.6, y + 4, 20, 6, "Дата:", 10, False, "#444")
                cv.line(margin + lw * 0.6 + 12, y + 9, margin + lw, y + 9)
                if variant:
                    cv.text(margin, y + 12, lw, 6, f"Вариант {variant}", 10, True, "#444")
                y += head_h - 9
            else:
                y += 9
            cv.pen(accent, 0.6)
            cv.line(margin, y - 3, margin + lw, y - 3)
        else:
            cv.text(margin, margin - 9, lw, 5, f"{title} — стр. {pi + 1}", 7.5, False, "#999", Qt.AlignRight)
            y = margin
        for (i, q, h) in pages[pi]:
            s = f"{i + 1}. {q['q']}"
            th = text_h(s, 11, lw - 2, True)
            cv.text(margin, y, lw, th + 2, s, 11, True)
            y += th + 2
            for k, (o, _) in enumerate(q["opts"]):
                oh = text_h(o, 10.5, lw - 14)
                cv.pen("#444", 0.3)
                cv.rect(margin + 4, y + 0.9, 3.2, 3.2, r=0.6)
                cv.text(margin + 9, y, lw - 14, oh + 1, f"{letters[k % len(letters)]}) {o}", 10.5)
                y += oh + 1.6
            for _ in range(q.get("lines") or 0):
                y += 8
                cv.pen("#aaa", 0.25)
                cv.line(margin + 4, y, margin + lw, y)
            y += 4
        cv.text(margin, H - margin + 4, lw, 5, f"{pi + 1} / {len(pages)}", 7.5, False, "#999", Qt.AlignCenter)
        return cv.done()
    return count, render


# =================================================================== шаблоны
TEMPLATES = [
    ("week", "Планер на неделю"), ("day", "Планер на день"), ("month", "Календарь на месяц"),
    ("habits", "Трекер привычек"), ("todo", "Список дел"), ("cornell", "Конспект по Корнеллу"),
    ("lines", "Лист в линейку"), ("grid", "Лист в клетку"), ("dots", "Лист в точку"),
    ("sketch", "Скетч-лист с полями для заметок"), ("study", "Дневник практики рисования"),
]


def template_sheets(kind, paper, pages, accent, title, start, spacing=8, landscape=False):
    """start — datetime.date. Возвращает (count, render)."""
    m = 12

    def head(cv, s, sub=""):
        cv.text(m, m - 2, cv.W - 2 * m, 10, s, 17, True, accent)
        if sub:
            cv.text(m, m - 1, cv.W - 2 * m, 10, sub, 10, False, "#666", Qt.AlignRight | Qt.AlignBottom)
        cv.pen(accent, 0.6)
        cv.line(m, m + 9, cv.W - m, m + 9)
        return m + 13

    def ruled(cv, x, y, w, h, step, color="#b9c4d0", kind="lines"):
        cv.pen(color, 0.2)
        if kind == "lines":
            yy = y + step
            while yy <= y + h + 0.01:
                cv.line(x, yy, x + w, yy)
                yy += step
        elif kind == "grid":
            xx = x
            while xx <= x + w + 0.01:
                cv.line(xx, y, xx, y + h)
                xx += step
            yy = y
            while yy <= y + h + 0.01:
                cv.line(x, yy, x + w, yy)
                yy += step
        elif kind == "dots":
            cnt_x = int(w // step)
            cnt_y = int(h // step)
            ox = x + (w - cnt_x * step) / 2
            oy = y + (h - cnt_y * step) / 2
            for i in range(cnt_x + 1):
                for j in range(cnt_y + 1):
                    cv.circle(ox + i * step, oy + j * step, 0.28, "#8a96a3")

    def render(i, dpi):
        land = landscape or kind in ("habits",)
        cv = Canvas(paper, dpi, land)
        W, H = cv.W, cv.H
        if kind == "week":
            d0 = start - datetime.timedelta(days=start.weekday()) + datetime.timedelta(weeks=i)
            d1 = d0 + datetime.timedelta(days=6)
            y = head(cv, title or "Неделя", f"{d0.day} {MONTHS_GEN[d0.month - 1]} — {d1.day} {MONTHS_GEN[d1.month - 1]} {d1.year}")
            bw = (W - 2 * m - 4) / 2
            bh = (H - y - m - 4) / 4
            for k in range(8):
                c, r = k % 2, k // 2
                x, yy = m + c * (bw + 4), y + r * (bh + 1.3)
                cv.pen(light(accent, 0.55), 0.35)
                cv.rect(x, yy, bw, bh - 1, r=2)
                if k < 7:
                    d = d0 + datetime.timedelta(days=k)
                    cv.p.setBrush(QColor(light(accent, 0.9)))
                    cv.p.setPen(Qt.NoPen)
                    cv.p.drawRoundedRect(QRectF(x, yy, bw, 7), 2, 2)
                    cv.text(x + 3, yy + 0.8, bw - 6, 6, WD[k], 10, True, accent)
                    cv.text(x + 3, yy + 0.8, bw - 6, 6, f"{d.day}.{d.month:02d}", 10, False, "#555", Qt.AlignRight)
                    ruled(cv, x + 3, yy + 8, bw - 6, bh - 11, 6.5)
                else:
                    cv.text(x + 3, yy + 1, bw - 6, 6, "Заметки и цели недели", 10, True, accent)
                    ruled(cv, x + 3, yy + 8, bw - 6, bh - 11, 5, kind="dots")
        elif kind == "day":
            d = start + datetime.timedelta(days=i)
            y = head(cv, title or WD[d.weekday()], f"{d.day} {MONTHS_GEN[d.month - 1]} {d.year}")
            lw = (W - 2 * m) * 0.58
            rx = m + lw + 5
            rw = W - m - rx
            hours = list(range(7, 23))
            hh = (H - y - m) / len(hours)
            for k, hr in enumerate(hours):
                yy = y + k * hh
                cv.text(m, yy + 0.8, 12, 5, f"{hr:02d}:00", 9, False, accent)
                cv.pen("#c8d0d8", 0.2)
                cv.line(m + 12, yy + hh, m + lw, yy + hh)
                cv.pen("#e3e7eb", 0.15, Qt.DotLine)
                cv.line(m + 12, yy + hh / 2, m + lw, yy + hh / 2)
            sections = [("Главное сегодня", 3), ("Дела", 9), ("Заметки", 0)]
            yy = y
            for name, n in sections:
                cv.text(rx, yy, rw, 6, name, 10.5, True, accent)
                yy += 7
                if n:
                    for _ in range(n):
                        cv.pen("#777", 0.3)
                        cv.rect(rx, yy + 1, 3.2, 3.2, r=0.6)
                        cv.pen("#c8d0d8", 0.2)
                        cv.line(rx + 5, yy + 4.5, rx + rw, yy + 4.5)
                        yy += 7
                    yy += 3
                else:
                    ruled(cv, rx, yy, rw, H - m - yy, 5, kind="dots")
        elif kind == "month":
            y0, mo = start.year, start.month + i
            y0 += (mo - 1) // 12
            mo = (mo - 1) % 12 + 1
            y = head(cv, title or MONTHS[mo - 1], str(y0))
            weeks = calendar.Calendar().monthdayscalendar(y0, mo)
            cw = (W - 2 * m) / 7
            ch = (H - y - m - 7) / len(weeks)
            for k in range(7):
                cv.text(m + k * cw, y, cw, 6, WD_S[k], 10, True, accent if k < 5 else "#c0392b", Qt.AlignCenter)
            y += 7
            for r, wk in enumerate(weeks):
                for k, dnum in enumerate(wk):
                    x, yy = m + k * cw, y + r * ch
                    cv.pen("#c8d0d8", 0.25)
                    cv.rect(x, yy, cw, ch, fill=light(accent, 0.96) if k >= 5 else None)
                    if dnum:
                        cv.text(x + 1.5, yy + 1, cw - 3, 6, str(dnum), 11, True, "#333" if k < 5 else "#c0392b")
        elif kind == "habits":
            y0, mo = start.year, start.month + i
            y0 += (mo - 1) // 12
            mo = (mo - 1) % 12 + 1
            days = calendar.monthrange(y0, mo)[1]
            y = head(cv, title or "Трекер привычек", f"{MONTHS[mo - 1]} {y0}")
            nw = 52
            cw = (W - 2 * m - nw) / days
            rows = 14
            rh = (H - y - m - 8) / rows
            for dd in range(days):
                wd = datetime.date(y0, mo, dd + 1).weekday()
                cv.text(m + nw + dd * cw, y, cw, 5, str(dd + 1), 7.5, wd >= 5, "#c0392b" if wd >= 5 else "#555",
                        Qt.AlignCenter)
            y += 7
            for r in range(rows):
                yy = y + r * rh
                cv.pen("#c8d0d8", 0.25)
                cv.line(m, yy + rh, m + nw - 2, yy + rh)
                for dd in range(days):
                    cv.pen(light(accent, 0.5), 0.25)
                    s = min(cw, rh) * 0.62
                    cv.rect(m + nw + dd * cw + (cw - s) / 2, yy + (rh - s) / 2, s, s, r=0.8)
        elif kind == "todo":
            y = head(cv, title or "Список дел")
            step = 8.5
            n = int((H - y - m) // step)
            for k in range(n):
                yy = y + k * step
                cv.pen("#777", 0.3)
                cv.rect(m + 1, yy + 2.5, 3.6, 3.6, r=0.7)
                cv.pen("#c8d0d8", 0.2)
                cv.line(m + 7, yy + step - 1, W - m - 22, yy + step - 1)
                cv.line(W - m - 18, yy + step - 1, W - m, yy + step - 1)
            cv.text(W - m - 18, y - 4, 18, 4, "срок", 7, False, "#999", Qt.AlignCenter)
        elif kind == "cornell":
            y = head(cv, title or "Конспект", "Тема: ____________________   Дата: ________")
            cue = (W - 2 * m) * 0.3
            summ = 48
            cv.pen(accent, 0.5)
            cv.line(m + cue, y, m + cue, H - m - summ)
            cv.line(m, H - m - summ, W - m, H - m - summ)
            cv.text(m, y, cue - 2, 5, "Вопросы, ключевые слова", 8, True, accent)
            cv.text(m + cue + 3, y, 60, 5, "Записи", 8, True, accent)
            cv.text(m, H - m - summ + 1.5, 80, 5, "Итог своими словами", 8, True, accent)
            ruled(cv, m + cue + 2, y + 5, W - 2 * m - cue - 2, H - m - summ - y - 6, spacing)
            ruled(cv, m, H - m - summ + 6, W - 2 * m, summ - 8, spacing)
        elif kind in ("lines", "grid", "dots"):
            y = m
            if title:
                y = head(cv, title)
            sp = spacing if kind == "lines" else max(4, spacing if spacing <= 10 else 5)
            ruled(cv, m, y, W - 2 * m, H - m - y, sp, "#b9c4d0" if kind != "grid" else "#cdd6df", kind)
            if kind == "lines":
                cv.pen("#e5a3a3", 0.3)
                cv.line(m + 20, y, m + 20, H - m)
        elif kind == "sketch":
            y = head(cv, title or "Скетч", "Дата: ________   Тема: ______________")
            sw = (W - 2 * m) * 0.72
            cv.pen("#bbb", 0.3)
            cv.rect(m, y, sw, H - m - y, r=1.5)
            x2 = m + sw + 4
            cv.text(x2, y, W - m - x2, 5, "Заметки", 9, True, accent)
            ruled(cv, x2, y + 5, W - m - x2, H - m - y - 5, 6.5)
        elif kind == "study":
            y = head(cv, title or "Практика рисования", "Дата: ________   Время: ______")
            fields = [("Модель / референс", 1), ("Задача упражнения", 1)]
            for name, n in fields:
                cv.text(m, y, 60, 5, name + ":", 9, True, accent)
                cv.pen("#c8d0d8", 0.2)
                cv.line(m + 40, y + 4.5, W - m, y + 4.5)
                y += 7
            bw = (W - 2 * m - 4) / 2
            bh = (H - y - m - 34) / 2
            for k in range(4):
                c, r = k % 2, k // 2
                cv.pen("#bbb", 0.3)
                cv.rect(m + c * (bw + 4), y + r * (bh + 4), bw, bh, r=1.5)
                cv.text(m + c * (bw + 4) + 2, y + r * (bh + 4) + 1, 20, 5, f"{k + 1}", 8, True, "#aaa")
            yy = y + 2 * (bh + 4)
            cv.text(m, yy, W - 2 * m, 5, "Что получилось / что исправить в следующий раз", 9, True, accent)
            ruled(cv, m, yy + 4, W - 2 * m, 26, 6.5)
        return cv.done()
    return max(1, pages), render


# =================================================================== страница
class StudyPage(Page):
    title = "Учёба"

    def __init__(self):
        super().__init__()
        self.count = 0
        self.renderer = None
        self.duplex = False
        self.sheet = 0
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        left = QVBoxLayout()
        left.setContentsMargins(16, 14, 8, 10)
        self.tab = Seg(["Флешкарты", "Тесты и листы", "Планеры и листы"], 0)
        self.tab.changed.connect(self.switch)
        left.addWidget(self.tab)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.build_cards())
        self.stack.addWidget(self.build_test())
        self.stack.addWidget(self.build_tpl())
        left.addWidget(self.stack, 1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMinimumWidth(380)
        root.addWidget(lw, 5)

        mid = QVBoxLayout()
        mid.setContentsMargins(8, 14, 16, 10)
        self.preview = SheetPreview()
        mid.addWidget(self.preview, 1)
        self.prev_b = button("", icon_name="left")
        self.next_b = button("", icon_name="right")
        self.prev_b.clicked.connect(lambda: self.goto(self.sheet - 1))
        self.next_b.clicked.connect(lambda: self.goto(self.sheet + 1))
        self.sheet_lbl = label("", "Muted")
        mid.addWidget(hbox(None, self.prev_b, self.sheet_lbl, self.next_b, None))
        pr = button("Печать", primary=True, icon_name="print")
        pr.clicked.connect(self.do_print)
        sv = button("Сохранить PDF", icon_name="save")
        sv.clicked.connect(self.save_pdf)
        mid.addWidget(hbox(None, sv, pr))
        mw = QWidget()
        mw.setLayout(mid)
        root.addWidget(mw, 6)
        self.refresh()

    # ------------------------------------------------- флешкарты
    def build_cards(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 10, 0, 0)
        v.addWidget(label("Вопрос на лицевой стороне, ответ на обороте. Для анатомии, слов, дат, формул.",
                          "Muted", wrap=True))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Вопрос / слово", "Ответ / перевод"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.itemChanged.connect(lambda *_: self.refresh())
        v.addWidget(self.table, 1)
        add = button("+ Строка")
        add.clicked.connect(lambda: self.add_cards([("", "")]))
        dl = button("", icon_name="trash", tip="Удалить выбранные строки")
        dl.clicked.connect(self.del_cards)
        imp = button("Вставить списком…")
        imp.clicked.connect(self.import_cards)
        aib = button("Создать ИИ…", icon_name="star")
        aib.clicked.connect(self.ai_cards)
        v.addWidget(hbox(add, dl, None, imp, aib))
        self.c_grid = combo([(f"{a}x{b}", t) for (a, b), t in CARD_GRIDS], "2x4")
        self.c_mode = Seg(["Двусторонние", "Со сгибом"], 0)
        self.c_paper = paper_combo("A4")
        self.c_accent = combo(ACCENTS, ACCENTS[0][0])
        self.c_cut = toggle("Линии разреза", True)
        self.c_num = toggle("Номера карточек", True)
        for wdg in (self.c_grid, self.c_paper, self.c_accent):
            wdg.currentIndexChanged.connect(lambda *_: self.refresh())
        for wdg in (self.c_cut, self.c_num):
            wdg.toggled.connect(lambda *_: self.refresh())
        self.c_mode.changed.connect(lambda *_: self.refresh())
        v.addWidget(hbox(field("Карточек на листе", self.c_grid), field("Цвет", self.c_accent)))
        v.addWidget(hbox(field("Как печатать", self.c_mode), field("Бумага", self.c_paper)))
        v.addWidget(hbox(self.c_cut, None))
        v.addWidget(hbox(self.c_num, None))
        v.addWidget(label("Двусторонние: принтер печатает лица, затем программа подскажет, как перевернуть стопку. "
                          "Ответы стоят зеркально — точно за своим вопросом. Для карточек лучше плотная бумага "
                          "160–220 г/м².", "Hint", wrap=True))
        self.add_cards([("Ключица", "Clavicle — S-образная кость, соединяет грудину и лопатку"),
                        ("Грудино-ключично-сосцевидная мышца", "Поворачивает голову; видна на шее «галочкой»"),
                        ("Пропорция фигуры", "Взрослый ≈ 7,5–8 голов"),
                        ("Ultramarine", "Ультрамарин — тёплый синий")])
        return w

    def cards(self):
        out = []
        for r in range(self.table.rowCount()):
            a = (self.table.item(r, 0).text() if self.table.item(r, 0) else "").strip()
            b = (self.table.item(r, 1).text() if self.table.item(r, 1) else "").strip()
            if a or b:
                out.append((a, b))
        return out

    def add_cards(self, pairs, replace=False):
        self.table.blockSignals(True)
        if replace:
            self.table.setRowCount(0)
        for a, b in pairs:
            r = self.table.rowCount()
            self.table.insertRow(r)
            self.table.setItem(r, 0, QTableWidgetItem(a))
            self.table.setItem(r, 1, QTableWidgetItem(b))
        self.table.blockSignals(False)
        self.refresh()

    def del_cards(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
        self.refresh()

    def import_cards(self):
        t, ok = QInputDialog.getMultiLineText(
            self, "Вставить карточки",
            "Одна карточка — одна строка: «вопрос — ответ» (или через ; или Tab, можно скопировать из Excel):",
            "")
        if ok and t.strip():
            pairs = parse_cards(t)
            if not pairs:
                warn(self, "Не нашёл пар «вопрос — ответ».")
                return
            replace = not any(a or b for a, b in self.cards()[4:]) and len(self.cards()) <= 4
            self.add_cards(pairs, replace=replace)

    def ai_cards(self):
        t, ok = QInputDialog.getMultiLineText(
            self, "Флешкарты от ИИ",
            "Тема или текст (например: «кости черепа», «20 английских слов про искусство», "
            "или вставьте конспект):", "")
        if not ok or not t.strip():
            return
        n, ok = QInputDialog.getInt(self, "Флешкарты от ИИ", "Сколько карточек?", 16, 4, 60)
        if not ok:
            return
        from . import ai

        def job():
            r = ai.ask_ai(f"Сделай {n} учебных флешкарт по теме или тексту ниже. Вопрос — коротко (до 8 слов), "
                          "ответ — до 20 слов. Верни ТОЛЬКО JSON: [[\"вопрос\", \"ответ\"], ...]\n\n" + t[:12000])
            m = re.search(r"\[[\s\S]*\]", r)
            data = json.loads(m.group(0)) if m else []
            return [(str(a[0]), str(a[1])) if isinstance(a, list) else (str(a.get("q", "")), str(a.get("a", "")))
                    for a in data]
        self.busy_start("Нейросеть составляет карточки…")
        run_async(job, lambda pairs: (self.busy_stop(), self.add_cards(pairs, replace=True)),
                  lambda e: (self.busy_stop(), warn(self, f"Не получилось: {e}")))

    # ------------------------------------------------- тесты
    def build_test(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 10, 0, 0)
        self.t_title = QLineEdit("Тест")
        self.t_topic = QLineEdit()
        self.t_topic.setPlaceholderText("Тема, например: «Мышцы плеча» или «Светотень»")
        v.addWidget(hbox(field("Заголовок", self.t_title), field("Тема", self.t_topic)))
        self.t_src = QPlainTextEdit()
        self.t_src.setPlaceholderText("Вставьте текст урока/конспекта (или откройте файл) — вопросы будут по нему.")
        self.t_src.setMaximumHeight(110)
        v.addWidget(self.t_src)
        op = button("Открыть файл…", icon_name="open")
        op.clicked.connect(self.load_source)
        self.t_n = spin(10, 3, 40, " вопросов")
        self.t_n.setMinimumWidth(120)
        self.t_level = combo(["лёгкая", "средняя", "сложная"], "средняя")
        v.addWidget(hbox(op, None, self.t_n, self.t_level))
        self.t_k1 = toggle("С вариантами", True)
        self.t_k2 = toggle("Верно/неверно", True)
        self.t_k3 = toggle("Вставить пропущенное слово", True)
        self.t_k4 = toggle("Открытые вопросы", False)
        v.addWidget(hbox(self.t_k1, self.t_k2, None))
        v.addWidget(hbox(self.t_k3, self.t_k4, None))
        g = button("Составить с ИИ", primary=True, icon_name="star")
        g.clicked.connect(self.gen_test)
        g2 = button("Без интернета: пропуски", tip="Простые вопросы «вставьте слово» из вашего текста")
        g2.clicked.connect(self.gen_offline)
        v.addWidget(hbox(g, g2, None))
        self.busy = BusyBar()
        self.busy.hide()
        v.addWidget(self.busy)
        self.t_edit = QPlainTextEdit()
        self.t_edit.setPlaceholderText(TEST_HELP)
        self.t_edit.setToolTip(TEST_HELP)
        self.t_edit.textChanged.connect(self.refresh)
        v.addWidget(self.t_edit, 1)
        self.t_head = toggle("Поля «Имя» и «Дата»", True)
        self.t_key = toggle("Лист с ответами", True)
        self.t_shuffle = toggle("Перемешать варианты", False)
        for c in (self.t_head, self.t_key, self.t_shuffle):
            c.toggled.connect(lambda *_: self.refresh())
        self.t_title.textChanged.connect(lambda *_: self.refresh())
        v.addWidget(hbox(self.t_head, self.t_key, None))
        v.addWidget(self.t_shuffle)
        self.t_edit.setPlainText("? Сколько голов в росте взрослого человека (канон)?\n- 5\n+ 7,5–8\n- 10\n\n"
                                 "? Ключица — это кость плечевого пояса.\n+ Верно\n- Неверно\n\n"
                                 "? Тень, которую предмет отбрасывает на поверхность, называется _____ тенью.\n"
                                 "= падающей\n_1")
        return w

    def busy_start(self, text=""):
        self.busy.show()
        self.busy.start()
        self.window().statusBar().showMessage(text) if hasattr(self.window(), "statusBar") else None

    def busy_stop(self):
        self.busy.stop()
        self.busy.hide()
        if hasattr(self.window(), "statusBar"):
            self.window().statusBar().clearMessage()

    def load_source(self):
        ps = open_files(self, "Текст для теста",
                        "Документы (*.pdf *.txt *.md *.docx *.html *.htm);;Все файлы (*.*)")
        if not ps:
            return
        p = ps[0]
        try:
            import fitz
            from . import convert
            if p.lower().endswith((".txt", ".md")):
                t = open(p, encoding="utf-8", errors="replace").read()
            else:
                pdf = p if p.lower().endswith(".pdf") else convert.to_pdf(p)[0]
                t = "\n".join(pg.get_text() for pg in fitz.open(pdf))
                if len(t.strip()) < 50:
                    from . import offline
                    t = offline.ocr_pdf_text(pdf) if hasattr(offline, "ocr_pdf_text") else t
            self.t_src.setPlainText(t.strip())
            if self.t_title.text() in ("", "Тест"):
                self.t_title.setText("Тест: " + os.path.splitext(os.path.basename(p))[0][:50])
        except Exception as ex:
            warn(self, f"Не удалось прочитать файл: {ex}")

    def gen_test(self):
        kinds = [n for c, n in ((self.t_k1, "с выбором одного ответа"), (self.t_k2, "верно/неверно"),
                                (self.t_k3, "вставьте пропущенное слово"), (self.t_k4, "открытый вопрос"))
                 if c.isChecked()] or ["с выбором одного ответа"]
        src, topic = self.t_src.toPlainText(), self.t_topic.text().strip()
        if not src.strip() and not topic:
            warn(self, "Укажите тему или вставьте текст.")
            return
        self.busy_start("Нейросеть составляет тест…")
        run_async(ai_test, self.test_ready, lambda e: (self.busy_stop(), warn(self, f"Не получилось: {e}")),
                  src, topic, self.t_n.value(), kinds, self.t_level.currentData())

    def test_ready(self, qs):
        self.busy_stop()
        if not qs:
            warn(self, "Нейросеть не вернула вопросов.")
            return
        self.t_edit.setPlainText(test_to_text(qs))
        if self.t_topic.text().strip() and self.t_title.text() in ("", "Тест"):
            self.t_title.setText("Тест: " + self.t_topic.text().strip())

    def gen_offline(self):
        src = self.t_src.toPlainText()
        if len(src) < 200:
            warn(self, "Вставьте текст подлиннее (хотя бы абзац) — из него будут сделаны пропуски.")
            return
        qs = offline_cloze(src, self.t_n.value())
        if not qs:
            warn(self, "Не удалось составить вопросы из этого текста.")
            return
        self.t_edit.setPlainText(test_to_text(qs))

    # ------------------------------------------------- шаблоны
    def build_tpl(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 10, 0, 0)
        self.p_kind = combo(TEMPLATES, "week")
        v.addWidget(field("Шаблон", self.p_kind))
        self.p_title = QLineEdit()
        self.p_title.setPlaceholderText("Заголовок (необязательно)")
        v.addWidget(field("Заголовок", self.p_title))
        self.p_date = QDateEdit(QDate.currentDate())
        self.p_date.setCalendarPopup(True)
        self.p_date.setDisplayFormat("dd.MM.yyyy")
        self.p_pages = spin(1, 1, 60, " стр.")
        v.addWidget(hbox(field("Начиная с даты", self.p_date), field("Сколько листов", self.p_pages)))
        self.p_space = combo([(5, "5 мм"), (6, "6 мм"), (7, "7 мм"), (8, "8 мм (обычная)"), (10, "10 мм (крупная)")], 8)
        self.p_paper = paper_combo("A4")
        self.p_accent = combo(ACCENTS, ACCENTS[0][0])
        v.addWidget(hbox(field("Шаг линий/клетки", self.p_space), field("Бумага", self.p_paper)))
        v.addWidget(field("Цвет", self.p_accent))
        self.p_land = toggle("Альбомная ориентация")
        v.addWidget(self.p_land)
        for wdg in (self.p_kind, self.p_space, self.p_paper, self.p_accent):
            wdg.currentIndexChanged.connect(lambda *_: self.refresh())
        self.p_title.textChanged.connect(lambda *_: self.refresh())
        self.p_date.dateChanged.connect(lambda *_: self.refresh())
        self.p_pages.valueChanged.connect(lambda *_: self.refresh())
        self.p_land.toggled.connect(lambda *_: self.refresh())
        v.addWidget(label("Планеры на неделю/день/месяц сами подставляют даты: поставьте 4 листа — получится "
                          "месяц вперёд. Печатаются векторно — линии тонкие и чёткие. В режиме «Эко» "
                          "тратится минимум чернил.", "Hint", wrap=True))
        v.addStretch(1)
        return w

    # ------------------------------------------------- общее
    def switch(self, i):
        self.stack.setCurrentIndex(i)
        self.refresh()

    def build(self):
        t = self.tab.index()
        if t == 0:
            cards = self.cards()
            a, b = self.c_grid.currentData().split("x")
            n, r, dup = card_sheets(cards, (int(a), int(b)), self.c_paper.currentData(), self.c_mode.index(),
                                    self.c_accent.currentData(), self.c_cut.isChecked(), self.c_num.isChecked())
            title = f"Флешкарты ({len(cards)})"
            text = " ".join(f"{q} {a}" for q, a in cards)
            return n, r, dup, self.c_paper.currentData(), title, text
        if t == 1:
            qs = parse_test(self.t_edit.toPlainText())
            if self.t_shuffle.isChecked():
                rnd = random.Random(len(qs))
                for q in qs:
                    rnd.shuffle(q["opts"]) if not {o for o, _ in q["opts"]} <= {"Верно", "Неверно"} else None
            title = self.t_title.text().strip() or "Тест"
            n, r = test_sheets(qs, title, "A4", ACCENTS[0][0], self.t_head.isChecked(), self.t_key.isChecked())
            return n, r, False, "A4", title, self.t_edit.toPlainText()
        d = self.p_date.date()
        kind = self.p_kind.currentData()
        n, r = template_sheets(kind, self.p_paper.currentData(), self.p_pages.value(), self.p_accent.currentData(),
                               self.p_title.text().strip(), datetime.date(d.year(), d.month(), d.day()),
                               self.p_space.currentData(), self.p_land.isChecked())
        return n, r, False, self.p_paper.currentData(), self.p_kind.currentText(), self.p_title.text()

    def refresh(self, *a):
        if not hasattr(self, "preview") or not hasattr(self, "p_kind"):
            return
        try:
            self.count, self.renderer, self.duplex, self.paper, self.job_title, self.job_text = self.build()
        except Exception:
            core.log_error("study build")
            self.count, self.renderer = 0, None
        self.sheet = min(self.sheet, max(0, self.count - 1))
        self.goto(self.sheet)

    def goto(self, i):
        if not self.renderer or self.count <= 0:
            self.preview.set_image(None)
            self.sheet_lbl.setText("")
            return
        self.sheet = max(0, min(self.count - 1, i))
        try:
            img = self.renderer(self.sheet, 60)
        except Exception:
            core.log_error("study render")
            return
        side = ""
        if self.duplex:
            side = " · оборот" if self.sheet % 2 else " · лицо"
        self.preview.set_image(img)
        self.sheet_lbl.setText(f"{self.sheet + 1} / {self.count}{side}")
        self.prev_b.setEnabled(self.sheet > 0)
        self.next_b.setEnabled(self.sheet < self.count - 1)

    def opts(self):
        im = self.renderer(0, 10)
        return core.PrintOptions(paper=self.paper, landscape=im.width() > im.height(), title=self.job_title[:80],
                                 kind="doc", text=self.job_text[:4000], eco=False)

    def do_print(self):
        if not self.renderer or self.count <= 0:
            warn(self, "Нечего печатать.")
            return
        if self.duplex:
            jobs.duplex_print(self.count, self.renderer, self.opts(), self)
        else:
            core.print_pages(self.count, self.renderer, self.opts(), self)

    def save_pdf(self):
        if not self.renderer or self.count <= 0:
            return
        p = save_file(self, "Сохранить PDF", f"{self.job_title}.pdf", PDF_FILTER)
        if p:
            jobs.sheets_to_pdf(p, self.count, self.renderer, 200, self.paper)
            info(self, f"Сохранено:\n{p}")
