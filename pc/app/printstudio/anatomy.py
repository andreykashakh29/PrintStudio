"""Листы по анатомии для художника: манекены в позах, пропорции в головах,
построение головы, схема черепа, кисти, стопы. Всё рисуется векторно в миллиметрах."""
import math
import random
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QPainterPath, QColor, QPen, QTransform

from .pages_study import Canvas, light

# ----------------------------------------------------------------- позы манекена
# углы в градусах: 0 — вниз, 90 — вправо, -90 — влево, 180 — вверх.
# руки/ноги: (угол плеча/бедра, сгиб локтя/колена); feet — направление стоп.
POSES = [
    ("Стоит", dict(lean=0, head=0, aL=(-10, 0), aR=(10, 0), lL=(-4, 0), lR=(4, 0))),
    ("Контрапост", dict(lean=-5, head=8, aL=(-6, -15), aR=(22, 40), lL=(0, 0), lR=(16, -18), feet=(-70, 60))),
    ("Шаг", dict(lean=4, head=0, aL=(-22, 12), aR=(20, -28), lL=(28, -12), lR=(-22, -30), feet=(85, 70))),
    ("Бег", dict(lean=16, head=-8, aL=(-55, 95), aR=(55, 85), lL=(70, -80), lR=(-35, -75), feet=(90, 60))),
    ("Руки вверх", dict(lean=0, head=-10, aL=(-168, 0), aR=(168, 0), lL=(-6, 0), lR=(6, 0))),
    ("Прыжок «звезда»", dict(lean=0, head=0, aL=(-128, -12), aR=(128, 12), lL=(-30, 6), lR=(30, -6))),
    ("Наклон", dict(lean=55, head=20, aL=(5, 0), aR=(-8, 0), lL=(-8, 0), lR=(10, 0), feet=(80, 85))),
    ("Сидит", dict(lean=-6, head=5, aL=(18, -55), aR=(28, -62), lL=(82, -82), lR=(88, -86), feet=(90, 90))),
    ("Присед", dict(lean=28, head=-15, aL=(55, 35), aR=(65, 30), lL=(80, -105), lR=(86, -110), feet=(90, 90))),
    ("Тянется", dict(lean=-12, head=-18, aL=(-172, 0), aR=(30, -25), lL=(-6, 0), lR=(14, 0))),
    ("Бросок", dict(lean=-12, head=10, aL=(-115, -70), aR=(70, 10), lL=(-28, 0), lR=(26, -20), feet=(-80, 80))),
    ("На колене", dict(lean=2, head=5, aL=(-14, 0), aR=(68, -60), lL=(-2, -88), lR=(84, -84), feet=(-95, 90))),
    ("Опора на руку", dict(lean=-35, head=10, aL=(-30, 0), aR=(40, -30), lL=(10, 0), lR=(30, -10), feet=(-60, 80))),
    ("Поворот", dict(lean=8, head=-25, aL=(-40, 60), aR=(-15, 40), lL=(-10, 0), lR=(18, 0), feet=(-60, 75))),
    ("Лежит на боку", dict(lean=-82, head=-10, aL=(-150, -40), aR=(40, -50), lL=(-80, 25), lR=(-70, 40), feet=(-60, -40))),
    ("Танец", dict(lean=-10, head=15, aL=(-140, 40), aR=(95, -40), lL=(-6, 0), lR=(55, -70), feet=(-60, 30))),
]

BODY = {
    "m": dict(head=1.0, sw=1.0, hw=0.45, chest=0.72, pelvis=0.68, waist=0.48),
    "f": dict(head=1.06, sw=0.86, hw=0.55, chest=0.62, pelvis=0.74, waist=0.4),
    "c": dict(head=1.33, sw=0.78, hw=0.4, chest=0.62, pelvis=0.56, waist=0.5),
}


def _dir(a):
    r = math.radians(a)
    return math.sin(r), math.cos(r)


def _add(p, d, k):
    return (p[0] + d[0] * k, p[1] + d[1] * k)


def mannequin(pose, body="m"):
    """Список примитивов в единицах «голова»: ('cap', p1, p2, r1, r2), ('ell', c, rx, ry, ang), ('joint', p, r),
    ('stick', p1, p2) и опорные точки для каркаса."""
    b = BODY[body]
    lean = pose.get("lean", 0)
    up = (math.sin(math.radians(lean)), -math.cos(math.radians(lean)))
    right = (math.cos(math.radians(lean)), math.sin(math.radians(lean)))
    down = (-up[0], -up[1])
    o = (0.0, 0.0)
    neck_b = _add(o, up, 2.35)
    prims, sticks = [], []
    fL, fR = pose.get("feet", (-70, 70))

    def limb(start, a, bend, lens, radii, extra_ang=None):
        d1 = _dir(a)
        j1 = _add(start, d1, lens[0])
        d2 = _dir(a + bend)
        j2 = _add(j1, d2, lens[1])
        d3 = _dir(extra_ang if extra_ang is not None else a + bend)
        j3 = _add(j2, d3, lens[2])
        return j1, j2, j3

    # ноги
    legs = []
    for side, (a, bend), fa in ((-1, pose.get("lL", (-4, 0)), fL), (1, pose.get("lR", (4, 0)), fR)):
        hip = _add(_add(o, down, 0.1), right, side * b["hw"])
        knee, ankle, toe = limb(hip, a, bend, (2.05, 2.0, 0.62), None, fa)
        legs.append((hip, knee, ankle, toe))
    for hip, knee, ankle, toe in legs:
        prims += [("cap", hip, knee, 0.38, 0.27), ("cap", knee, ankle, 0.27, 0.16),
                  ("cap", ankle, toe, 0.15, 0.11), ("joint", knee, 0.22), ("joint", ankle, 0.14)]
        sticks += [(hip, knee), (knee, ankle), (ankle, toe)]
    # таз, живот, грудь, шея, голова
    pel = _add(o, up, 0.05)
    prims.append(("ell", pel, b["pelvis"], 0.42, lean))
    prims.append(("cap", _add(o, up, 0.25), _add(neck_b, down, 1.25), b["waist"] * 1.05, b["waist"]))
    chest_c = _add(neck_b, down, 0.75)
    prims.append(("ell", chest_c, b["chest"], 0.76, lean))
    neck_t = _add(neck_b, up, 0.38)
    prims.append(("cap", neck_b, neck_t, 0.2, 0.18))
    hd = (math.sin(math.radians(lean + pose.get("head", 0))), -math.cos(math.radians(lean + pose.get("head", 0))))
    hs = b["head"]
    head_c = _add(neck_t, hd, 0.5 * hs)
    sticks += [(o, neck_b), (neck_b, neck_t)]
    # руки
    arms = []
    for side, (a, bend) in ((-1, pose.get("aL", (-10, 0))), (1, pose.get("aR", (10, 0)))):
        sh = _add(_add(neck_b, down, 0.22), right, side * b["sw"])
        elbow, wrist, hand = limb(sh, a, bend, (1.45, 1.25, 0.78), None)
        arms.append((sh, elbow, wrist, hand))
        sticks += [(neck_b, sh), (sh, elbow), (elbow, wrist), (wrist, hand)]
    for side in (-1, 1):
        sticks.append((o, _add(_add(o, down, 0.1), right, side * b["hw"])))
    for sh, elbow, wrist, hand in arms:
        prims += [("joint", sh, 0.27), ("cap", sh, elbow, 0.25, 0.18), ("cap", elbow, wrist, 0.18, 0.12),
                  ("cap", wrist, hand, 0.15, 0.1), ("joint", elbow, 0.17), ("joint", wrist, 0.11)]
    prims.append(("ell", head_c, 0.38 * hs, 0.5 * hs, lean + pose.get("head", 0)))
    # линия лица: крест на голове
    prims.append(("face", head_c, 0.38 * hs, 0.5 * hs, lean + pose.get("head", 0)))
    heads = [("head", head_c, 0.38 * hs, 0.5 * hs, lean + pose.get("head", 0))]
    return prims, sticks, heads


def _bbox(prims):
    xs, ys = [], []
    for pr in prims:
        if pr[0] == "cap":
            for p, r in ((pr[1], pr[3]), (pr[2], pr[4])):
                xs += [p[0] - r, p[0] + r]
                ys += [p[1] - r, p[1] + r]
        elif pr[0] in ("ell", "face", "head"):
            r = max(pr[2], pr[3])
            xs += [pr[1][0] - r, pr[1][0] + r]
            ys += [pr[1][1] - r, pr[1][1] + r]
        elif pr[0] == "joint":
            xs += [pr[1][0] - pr[2], pr[1][0] + pr[2]]
            ys += [pr[1][1] - pr[2], pr[1][1] + pr[2]]
    return min(xs), min(ys), max(xs), max(ys)


def _cap_path(p1, p2, r1, r2):
    path = QPainterPath()
    path.addEllipse(QPointF(*p1), r1, r1)
    path.addEllipse(QPointF(*p2), r2, r2)
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    L = math.hypot(dx, dy) or 1e-6
    nx, ny = -dy / L, dx / L
    q = QPainterPath()
    q.moveTo(p1[0] + nx * r1, p1[1] + ny * r1)
    q.lineTo(p2[0] + nx * r2, p2[1] + ny * r2)
    q.lineTo(p2[0] - nx * r2, p2[1] - ny * r2)
    q.lineTo(p1[0] - nx * r1, p1[1] - ny * r1)
    q.closeSubpath()
    return path.united(q).simplified()


def _ell_path(c, rx, ry, ang):
    path = QPainterPath()
    path.addEllipse(QPointF(0, 0), rx, ry)
    t = QTransform()
    t.translate(c[0], c[1])
    t.rotate(ang)
    return t.map(path)


def draw_mannequin(cv, rect, pose, color="#333", style="solid", body="m", pad=0.06, align_bottom=False,
                   unit=None):
    """Рисует манекен, вписанный в rect (QRectF в мм). style: solid | light | frame (каркас).
    Возвращает масштаб (мм на единицу)."""
    prims, sticks, heads = mannequin(pose, body)
    x0, y0, x1, y1 = _bbox(prims)
    w, h = x1 - x0, y1 - y0
    k = unit or min(rect.width() * (1 - 2 * pad) / w, rect.height() * (1 - 2 * pad) / h)
    ox = rect.center().x() - (x0 + w / 2) * k
    oy = (rect.bottom() - rect.height() * pad - y1 * k) if align_bottom else rect.center().y() - (y0 + h / 2) * k
    p = cv.p
    p.save()
    p.translate(ox, oy)
    p.scale(k, k)
    col = QColor(color if style == "solid" else light(color, 0.62))
    lw = 0.35 / k if style == "solid" else 0.3 / k
    if style == "frame":
        pen = QPen(col, 0.45 / k)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        for a, b in sticks:
            p.drawLine(QPointF(*a), QPointF(*b))
        p.setBrush(col)
        for a, b in sticks:
            for q in (a, b):
                p.drawEllipse(QPointF(*q), 0.06, 0.06)
        p.setBrush(Qt.NoBrush)
        for _, c, rx, ry, ang in heads:
            p.drawPath(_ell_path(c, rx, ry, ang))
        # объёмы груди и таза пунктиром
        dpen = QPen(col, 0.25 / k, Qt.DashLine)
        p.setPen(dpen)
        for pr in prims:
            if pr[0] == "ell" and pr[2] > 0.5:
                p.drawPath(_ell_path(pr[1], pr[2], pr[3], pr[4]))
        p.restore()
        return k
    pen = QPen(col, lw)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(QColor("#ffffff"))
    for pr in prims:
        if pr[0] == "cap":
            p.drawPath(_cap_path(pr[1], pr[2], pr[3], pr[4]))
        elif pr[0] == "ell":
            p.drawPath(_ell_path(pr[1], pr[2], pr[3], pr[4]))
        elif pr[0] == "joint":
            p.drawEllipse(QPointF(*pr[1]), pr[2], pr[2])
        elif pr[0] == "face":
            c, rx, ry, ang = pr[1], pr[2], pr[3], pr[4]
            p.save()
            p.translate(*c)
            p.rotate(ang)
            p.setBrush(Qt.NoBrush)
            fp = QPen(col, lw * 0.7)
            p.setPen(fp)
            path = QPainterPath()
            path.moveTo(0, -ry)
            path.quadTo(rx * 0.35, 0, 0, ry)
            p.drawPath(path)
            path = QPainterPath()
            path.moveTo(-rx, -ry * 0.05)
            path.quadTo(0, ry * 0.18, rx, -ry * 0.05)
            p.drawPath(path)
            p.restore()
            p.setPen(pen)
            p.setBrush(QColor("#ffffff"))
    p.restore()
    return k


# ----------------------------------------------------------------- оформление листа
def _sheet(paper, dpi, land, title, sub, color):
    cv = Canvas(paper, dpi, land)
    m = 10
    cv.text(m, 7, cv.W - 2 * m, 8, title, 15, True, "#1d1d1f", wrap=False)
    if sub:
        cv.text(m, 15, cv.W - 2 * m, 10, sub, 8.5, False, "#666")
    cv.text(m, cv.H - 7, cv.W - 2 * m, 5, "PrintStudio · Рисование", 6.5, False, "#aaa",
            Qt.AlignRight | Qt.AlignTop, wrap=False)
    return cv, m, 26 if sub else 18


def _frame(cv, r, color, label=""):
    cv.pen(light(color, 0.55), 0.25)
    cv.rect(r.x(), r.y(), r.width(), r.height(), r=1.5)
    if label:
        cv.text(r.x() + 2, r.y() + 1.5, r.width() - 4, 4, label, 7, False, light(color, 0.2), wrap=False)


def _cells(x, y, w, h, cols, rows, gap=4):
    cw, ch = (w - gap * (cols - 1)) / cols, (h - gap * (rows - 1)) / rows
    return [QRectF(x + c * (cw + gap), y + r * (ch + gap), cw, ch) for r in range(rows) for c in range(cols)]


def poses_order(seed):
    idx = list(range(len(POSES)))
    if seed:
        random.Random(seed).shuffle(idx)
    return idx


# ----------------------------------------------------------------- пропорции
LINES_M = ["макушка", "подбородок", "соски", "пупок", "пах — середина роста", "середина бедра", "под коленом",
           "середина голени", "стопа"]


def proportions_sheet(paper, dpi, color, mode):
    cv, m, top = _sheet(paper, dpi, True, "Пропорции фигуры в головах",
                        "Мужчина ≈ 8 голов, женщина ≈ 7,5, ребёнок 6 лет ≈ 6. Высота головы — от макушки до подбородка.",
                        color)
    style = "light" if mode == "trace" else "solid"
    figs = [("Мужчина · 8 голов", "m", 8), ("Женщина · 7,5 головы", "f", 7.5), ("Ребёнок · 6 голов", "c", 6)]
    area_y, area_h = top + 4, cv.H - top - 46
    colw = (cv.W - 2 * m - 60) / 3
    base = area_y + area_h
    stand = dict(POSES[0][1])
    stand["aL"], stand["aR"] = (-8, 0), (8, 0)
    for n, (name, body, heads) in enumerate(figs):
        x = m + 60 + n * colw
        prims, _, hs = mannequin(stand, body)
        x0, y0, x1, y1 = _bbox(prims)
        k = area_h / (y1 - y0)
        hmm = BODY[body]["head"] * k
        top_y = base - (y1 - y0) * k
        # линии голов
        for i in range(int(math.ceil(heads)) + 1):
            yy = top_y + i * hmm
            if yy > base + 0.5:
                break
            cv.pen("#c9c9c9" if i else "#999", 0.2, Qt.DashLine)
            cv.line(x + 4, yy, x + colw - 4, yy)
            cv.text(x + colw - 10, yy + 0.5, 8, 4, str(i + 1) if yy + hmm <= base + 1 else "", 6.5, False, "#999",
                    Qt.AlignRight | Qt.AlignTop, wrap=False)
        cv.pen("#999", 0.2)
        cv.line(x + 4, base, x + colw - 4, base)
        draw_mannequin(cv, QRectF(x, top_y, colw, base - top_y), stand, color, style, body, pad=0, unit=k)
        cv.text(x, base + 2, colw, 5, name, 9, True, "#333", Qt.AlignHCenter | Qt.AlignTop, wrap=False)
    # подписи уровней для мужской фигуры
    prims, _, _ = mannequin(stand, "m")
    x0, y0, x1, y1 = _bbox(prims)
    k = area_h / (y1 - y0)
    top_y = base - (y1 - y0) * k
    for i, t in enumerate(LINES_M):
        yy = top_y + i * k
        cv.text(m, yy - 2, 58, 4, t, 7, False, "#444", Qt.AlignRight | Qt.AlignVCenter, wrap=False)
    notes = ("Опущенная рука: локоть — на уровне талии, кончики пальцев — середина бедра.  "
             "Ширина плеч: мужчина ≈ 2 головы, женщина ≈ 1,75.  Бёдра женщины шире плеч или равны им.  "
             "Кисть ≈ лицо от подбородка до линии волос.  Стопа ≈ длина предплечья.  "
             "Середина роста взрослого — лобок, у ребёнка выше — около пупка.")
    cv.pen("#ddd", 0.25)
    cv.rect(m, cv.H - 30, cv.W - 2 * m, 18, fill="#f7f7f7", r=2)
    cv.text(m + 4, cv.H - 27.5, cv.W - 2 * m - 8, 14, notes, 8.5, False, "#333")
    return cv.done()


# ----------------------------------------------------------------- голова (метод Лумиса)
def _label_line(cv, x1, y, x2, text, color="#888"):
    cv.pen(color, 0.18, Qt.DashLine)
    cv.line(x1, y, x2, y)
    cv.text(x2 + 1.5, y - 2, 40, 4, text, 6.5, False, "#555", wrap=False)


def head_front(cv, cx, cy, R, col, lab=True):
    p = cv.p
    cv.pen(col, 0.35)
    p.drawEllipse(QPointF(cx, cy), R, R)
    chin = cy + 2 * R
    nose = cy + R
    jaw = QPainterPath()
    jaw.moveTo(cx - R * 0.86, cy + R * 0.5)
    jaw.cubicTo(cx - R * 0.8, cy + R * 1.5, cx - R * 0.45, chin, cx, chin)
    jaw.cubicTo(cx + R * 0.45, chin, cx + R * 0.8, cy + R * 1.5, cx + R * 0.86, cy + R * 0.5)
    p.drawPath(jaw)
    cv.pen(light(col, 0.4), 0.2, Qt.DashLine)
    cv.line(cx, cy - R, cx, chin)
    ew = R * 1.7 / 5
    ey = cy + R * 0.45
    cv.pen(col, 0.3)
    for s in (-1, 1):
        ex = cx + s * ew
        path = QPainterPath()
        path.moveTo(ex - ew / 2, ey)
        path.quadTo(ex, ey - ew * 0.4, ex + ew / 2, ey)
        path.quadTo(ex, ey + ew * 0.35, ex - ew / 2, ey)
        p.drawPath(path)
        p.drawEllipse(QPointF(ex, ey), ew * 0.15, ew * 0.15)
        # уши
        ear = QPainterPath()
        ear.moveTo(cx + s * R * 0.88, cy + R * 0.1)
        ear.cubicTo(cx + s * R * 1.12, cy + R * 0.0, cx + s * R * 1.12, cy + R * 0.9, cx + s * R * 0.86, cy + R * 0.95)
        p.drawPath(ear)
    nz = QPainterPath()
    nz.moveTo(cx - ew * 0.15, ey)
    nz.lineTo(cx - ew * 0.45, nose)
    nz.lineTo(cx + ew * 0.45, nose)
    nz.lineTo(cx + ew * 0.15, ey)
    p.drawPath(nz)
    my = nose + (chin - nose) / 3
    cv.line(cx - ew * 0.8, my, cx + ew * 0.8, my)
    if lab:
        for y, t in ((cy - R, "макушка"), (cy - R * 0.62, "линия волос"), (cy, "брови"), (ey, "глаза — середина"),
                     (nose, "основание носа"), (my, "рот — ⅓"), (chin, "подбородок")):
            _label_line(cv, cx - R * 1.15, y, cx + R * 1.25, t)


def head_profile(cv, cx, cy, R, col, lab=True):
    p = cv.p
    cv.pen(col, 0.35)
    p.drawEllipse(QPointF(cx, cy), R, R)
    cv.pen(light(col, 0.4), 0.2, Qt.DashLine)
    p.drawEllipse(QPointF(cx + R * 0.1, cy + R * 0.05), R * 0.62, R * 0.9)       # боковая плоскость
    cv.pen(col, 0.35)
    chin, nose = cy + 2 * R, cy + R
    face = QPainterPath()
    face.moveTo(cx + R * 0.92, cy - R * 0.4)
    face.quadTo(cx + R * 1.02, cy - R * 0.1, cx + R * 0.98, cy)                    # лоб
    face.lineTo(cx + R * 1.0, cy + R * 0.12)
    face.lineTo(cx + R * 1.32, nose - R * 0.05)                                     # нос
    face.lineTo(cx + R * 1.08, nose)
    face.quadTo(cx + R * 1.12, nose + R * 0.3, cx + R * 1.05, nose + R * 0.36)     # губы
    face.quadTo(cx + R * 1.1, nose + R * 0.5, cx + R * 0.98, nose + R * 0.62)
    face.quadTo(cx + R * 1.05, chin - R * 0.1, cx + R * 0.82, chin)                # подбородок
    face.quadTo(cx + R * 0.2, chin, cx - R * 0.25, cy + R * 0.95)                  # челюсть
    face.lineTo(cx - R * 0.28, cy + R * 0.55)
    p.drawPath(face)
    ear = QPainterPath()
    ear.moveTo(cx - R * 0.1, cy + R * 0.05)
    ear.cubicTo(cx - R * 0.5, cy - R * 0.1, cx - R * 0.5, cy + R * 0.95, cx - R * 0.1, nose)
    p.drawPath(ear)
    ey = cy + R * 0.45
    cv.line(cx + R * 0.78, ey, cx + R * 0.88, ey - R * 0.04)
    if lab:
        for y, t in ((cy - R, "макушка"), (cy, "брови"), (nose, "нос / уши снизу"), (chin, "подбородок")):
            _label_line(cv, cx - R * 1.15, y, cx + R * 1.45, t)
        cv.text(cx - R * 0.6, cy - R * 0.25, R * 1.4, 4, "боковая плоскость", 6, False, "#777",
                Qt.AlignHCenter | Qt.AlignTop, wrap=False)


def head_34(cv, cx, cy, R, col, lab=True):
    p = cv.p
    cv.pen(col, 0.35)
    p.drawEllipse(QPointF(cx, cy), R, R)
    cv.pen(light(col, 0.4), 0.2, Qt.DashLine)
    p.drawEllipse(QPointF(cx - R * 0.42, cy + R * 0.05), R * 0.42, R * 0.86)
    chin, nose = cy + 2 * R, cy + R
    cl = QPainterPath()                                                             # центральная линия по сфере
    cl.moveTo(cx + R * 0.15, cy - R)
    cl.cubicTo(cx + R * 0.62, cy - R * 0.4, cx + R * 0.62, cy + R * 0.6, cx + R * 0.5, nose)
    cl.quadTo(cx + R * 0.42, chin - R * 0.4, cx + R * 0.38, chin)
    p.drawPath(cl)
    for yy, bend in ((cy, 0.12), (cy + R * 0.45, 0.1), (nose, 0.08)):
        path = QPainterPath()
        path.moveTo(cx - R * 0.95, yy - R * 0.08)
        path.quadTo(cx + R * 0.1, yy + R * bend, cx + R * 0.98, yy - R * 0.12)
        p.drawPath(path)
    cv.pen(col, 0.35)
    jaw = QPainterPath()
    jaw.moveTo(cx - R * 0.55, cy + R * 0.85)
    jaw.quadTo(cx - R * 0.35, chin - R * 0.2, cx + R * 0.25, chin)
    jaw.quadTo(cx + R * 0.62, chin - R * 0.05, cx + R * 0.82, cy + R * 0.95)
    p.drawPath(jaw)
    ew = R * 0.3
    ey = cy + R * 0.45
    for ex, sc in ((cx + R * 0.05, 1.0), (cx + R * 0.78, 0.7)):
        path = QPainterPath()
        path.moveTo(ex - ew * sc / 2, ey)
        path.quadTo(ex, ey - ew * 0.35, ex + ew * sc / 2, ey)
        path.quadTo(ex, ey + ew * 0.3, ex - ew * sc / 2, ey)
        p.drawPath(path)
    ear = QPainterPath()
    ear.moveTo(cx - R * 0.45, cy + R * 0.05)
    ear.cubicTo(cx - R * 0.8, cy, cx - R * 0.8, cy + R * 0.95, cx - R * 0.45, nose)
    p.drawPath(ear)
    nz = QPainterPath()
    nz.moveTo(cx + R * 0.45, ey)
    nz.lineTo(cx + R * 0.72, nose - R * 0.05)
    nz.lineTo(cx + R * 0.38, nose)
    p.drawPath(nz)
    if lab:
        cv.text(cx - R, chin + 2, 2 * R, 4, "центральная линия огибает сферу", 6, False, "#777",
                Qt.AlignHCenter | Qt.AlignTop, wrap=False)


def head_sheet(paper, dpi, color, mode):
    cv, m, top = _sheet(paper, dpi, True, "Голова: построение (метод Лумиса)",
                        "Шар черепа + срез боковой плоскости. Лицо делится на три равные части: "
                        "линия волос — брови — основание носа — подбородок. Глаза — на середине высоты головы.",
                        color)
    col = light(color, 0.62) if mode == "trace" else color
    rows = 1 if mode == "trace" else 2
    cells = _cells(m, top + 2, cv.W - 2 * m, cv.H - top - 14, 3, rows, 6)
    funcs = [("Анфас", head_front), ("Профиль", head_profile), ("Три четверти", head_34)]
    for n, (name, f) in enumerate(funcs):
        r = cells[n]
        R = min(r.width() / 3.4, (r.height() - 8) / 3.15) if rows == 2 else min(r.width() / 3.6, r.height() / 3.7)
        cx = r.center().x() - R * 0.2
        cy = r.y() + 8 + R * 1.05
        cv.text(r.x(), r.y(), r.width(), 5, name, 9.5, True, "#333", Qt.AlignHCenter | Qt.AlignTop, wrap=False)
        f(cv, cx, cy, R, col, lab=mode != "trace")
        if mode == "copy":
            _frame(cv, cells[n + 3], color, "повторите: " + name.lower())
        elif rows == 2:
            r2 = cells[n + 3]
            f(cv, cx, r2.y() + 4 + R * 1.05, R, light(color, 0.62), lab=False)
    if rows == 2 and mode != "copy":
        cv.text(m, cells[3].y() - 4, 120, 4, "Светлые — для обводки и тренировки", 7, False, "#999", wrap=False)
    return cv.done()


# ----------------------------------------------------------------- череп
def skull_front(cv, cx, cy, R, col):
    p = cv.p
    cv.pen(col, 0.35)
    cr = QPainterPath()
    cr.moveTo(cx - R * 0.78, cy + R * 0.45)
    cr.cubicTo(cx - R * 1.0, cy - R * 0.6, cx - R * 0.55, cy - R * 1.12, cx, cy - R * 1.12)
    cr.cubicTo(cx + R * 0.55, cy - R * 1.12, cx + R * 1.0, cy - R * 0.6, cx + R * 0.78, cy + R * 0.45)
    p.drawPath(cr)
    for s in (-1, 1):
        orb = QRectF(cx + s * R * 0.36 - R * 0.27, cy - R * 0.02, R * 0.54, R * 0.46)
        p.drawRoundedRect(orb, R * 0.16, R * 0.16)
        zy = QPainterPath()                                                         # скуловая кость
        zy.moveTo(cx + s * R * 0.62, cy + R * 0.42)
        zy.quadTo(cx + s * R * 0.86, cy + R * 0.5, cx + s * R * 0.8, cy + R * 0.72)
        zy.quadTo(cx + s * R * 0.6, cy + R * 0.75, cx + s * R * 0.45, cy + R * 0.66)
        p.drawPath(zy)
    nz = QPainterPath()
    nz.moveTo(cx, cy + R * 0.42)
    nz.lineTo(cx - R * 0.13, cy + R * 0.7)
    nz.quadTo(cx, cy + R * 0.78, cx + R * 0.13, cy + R * 0.7)
    nz.closeSubpath()
    p.drawPath(nz)
    mx = QPainterPath()                                                             # верхняя челюсть и зубы
    mx.moveTo(cx - R * 0.45, cy + R * 0.7)
    mx.quadTo(cx - R * 0.42, cy + R * 0.95, cx - R * 0.34, cy + R * 1.0)
    mx.lineTo(cx + R * 0.34, cy + R * 1.0)
    mx.quadTo(cx + R * 0.42, cy + R * 0.95, cx + R * 0.45, cy + R * 0.7)
    p.drawPath(mx)
    for i in range(-4, 5):
        x = cx + i * R * 0.075
        cv.line(x, cy + R * 0.92, x, cy + R * 1.08)
    cv.line(cx - R * 0.34, cy + R * 1.08, cx + R * 0.34, cy + R * 1.08)
    md = QPainterPath()                                                             # нижняя челюсть
    md.moveTo(cx - R * 0.72, cy + R * 0.62)
    md.lineTo(cx - R * 0.66, cy + R * 1.2)
    md.quadTo(cx - R * 0.45, cy + R * 1.55, cx, cy + R * 1.62)
    md.quadTo(cx + R * 0.45, cy + R * 1.55, cx + R * 0.66, cy + R * 1.2)
    md.lineTo(cx + R * 0.72, cy + R * 0.62)
    p.drawPath(md)
    return [(cx, cy - R * 0.8, "лобная кость"), (cx - R * 0.36, cy + R * 0.2, "глазница"),
            (cx + R * 0.8, cy + R * 0.6, "скуловая кость"), (cx - R * 0.05, cy + R * 0.62, "носовое отверстие"),
            (cx + R * 0.3, cy + R * 0.98, "верхняя челюсть"), (cx - R * 0.5, cy + R * 1.4, "нижняя челюсть")]


def skull_side(cv, cx, cy, R, col):
    p = cv.p
    cv.pen(col, 0.35)
    cr = QPainterPath()
    cr.moveTo(cx + R * 0.82, cy + R * 0.05)
    cr.cubicTo(cx + R * 0.9, cy - R * 0.9, cx - R * 0.3, cy - R * 1.25, cx - R * 0.9, cy - R * 0.4)
    cr.cubicTo(cx - R * 1.15, cy + R * 0.1, cx - R * 0.95, cy + R * 0.7, cx - R * 0.6, cy + R * 0.75)
    p.drawPath(cr)
    orb = QRectF(cx + R * 0.45, cy, R * 0.4, R * 0.45)
    p.drawRoundedRect(orb, R * 0.14, R * 0.14)
    nz = QPainterPath()
    nz.moveTo(cx + R * 0.82, cy + R * 0.05)
    nz.lineTo(cx + R * 0.98, cy + R * 0.45)
    nz.lineTo(cx + R * 0.92, cy + R * 0.7)
    nz.lineTo(cx + R * 0.95, cy + R * 0.95)
    nz.lineTo(cx + R * 0.82, cy + R * 1.1)
    p.drawPath(nz)
    zy = QPainterPath()
    zy.moveTo(cx + R * 0.5, cy + R * 0.5)
    zy.lineTo(cx - R * 0.25, cy + R * 0.5)
    zy.lineTo(cx - R * 0.25, cy + R * 0.62)
    zy.lineTo(cx + R * 0.45, cy + R * 0.66)
    p.drawPath(zy)
    p.drawEllipse(QPointF(cx - R * 0.42, cy + R * 0.55), R * 0.07, R * 0.08)        # слуховой проход
    md = QPainterPath()
    md.moveTo(cx - R * 0.32, cy + R * 0.62)
    md.lineTo(cx - R * 0.38, cy + R * 1.25)
    md.quadTo(cx - R * 0.3, cy + R * 1.42, cx + R * 0.1, cy + R * 1.5)
    md.lineTo(cx + R * 0.78, cy + R * 1.55)
    md.quadTo(cx + R * 0.88, cy + R * 1.45, cx + R * 0.82, cy + R * 1.2)
    p.drawPath(md)
    for i in range(6):
        x = cx + R * (0.82 - i * 0.1)
        cv.line(x, cy + R * 1.05, x, cy + R * 1.22)
    return [(cx - R * 0.2, cy - R * 0.85, "теменная кость"), (cx - R * 0.95, cy - R * 0.1, "затылочная кость"),
            (cx - R * 0.42, cy + R * 0.55, "слуховой проход"), (cx, cy + R * 0.56, "скуловая дуга"),
            (cx - R * 0.37, cy + R * 1.25, "угол челюсти"), (cx + R * 0.65, cy + R * 0.22, "глазница")]


def skull_sheet(paper, dpi, color, mode):
    cv, m, top = _sheet(paper, dpi, True, "Череп: упрощённая схема",
                        "Череп = яйцо мозговой части + клин лицевой. Глазницы — на середине высоты черепа, "
                        "скуловая дуга идёт к слуховому проходу, угол челюсти — под ухом.", color)
    col = light(color, 0.62) if mode == "trace" else color
    rows = 2 if mode == "copy" else 1
    cells = _cells(m, top + 2, cv.W - 2 * m, cv.H - top - 14, 2, rows, 8)
    for n, (name, f) in enumerate((("Анфас", skull_front), ("Профиль", skull_side))):
        r = cells[n]
        R = min(r.width() / 3.0, (r.height() - 10) / 2.9)
        cx, cy = r.center().x(), r.y() + 9 + R * 1.15
        cv.text(r.x(), r.y(), r.width(), 5, name, 9.5, True, "#333", Qt.AlignHCenter | Qt.AlignTop, wrap=False)
        labs = f(cv, cx, cy, R, col)
        if mode != "trace":
            for (x, y, t) in labs:
                tx = r.x() + 2 if x < cx else r.right() - 30
                cv.pen("#bbb", 0.15)
                cv.line(x, y, tx + (30 if tx < cx else 0), y)
                cv.p.setBrush(QColor("#888"))
                cv.p.drawEllipse(QPointF(x, y), 0.5, 0.5)
                cv.p.setBrush(Qt.NoBrush)
                cv.text(tx, y - 2, 30, 4, t, 6.5, False, "#555",
                        (Qt.AlignRight if tx < cx else Qt.AlignLeft) | Qt.AlignTop, wrap=False)
        if mode == "copy":
            _frame(cv, cells[n + 2], color, "повторите: " + name.lower())
    return cv.done()


# ----------------------------------------------------------------- кисти
def _chain(p, base, ang, lens, bends, widths):
    """Палец как цепочка фаланг с суставами. Углы как у манекена."""
    pts = [base]
    a = ang
    for L, b in zip(lens, bends):
        a += b
        d = _dir(a)
        pts.append(_add(pts[-1], d, L))
    for i in range(len(lens)):
        p.drawPath(_cap_path(pts[i], pts[i + 1], widths[i], widths[i + 1] if i + 1 < len(widths) else widths[i] * 0.85))
    for q in pts[1:-1]:
        p.drawEllipse(QPointF(*q), widths[0] * 0.25, widths[0] * 0.25)
    return pts


FINGERS = [  # x основания (доля ширины ладони), длина пальца (доля высоты ладони), ширина
    (0.14, 0.92, 0.095), (0.38, 1.02, 0.1), (0.62, 0.96, 0.095), (0.85, 0.74, 0.085)]


def hand_palm(cv, x, y, s, col, curl=0.0):
    """Ладонь анфас: x,y — центр запястья, s — высота ладони в мм."""
    p = cv.p
    cv.pen(col, 0.35)
    p.setBrush(QColor("#fff"))
    w = s * 0.92
    palm = QPainterPath()
    palm.moveTo(x - w * 0.42, y)
    palm.lineTo(x - w * 0.55, y - s * 0.55)
    palm.quadTo(x - w * 0.56, y - s, x - w * 0.42, y - s)
    palm.lineTo(x + w * 0.46, y - s * 0.94)
    palm.quadTo(x + w * 0.52, y - s * 0.5, x + w * 0.4, y)
    palm.closeSubpath()
    p.drawPath(palm)
    knuckles = []
    for i, (fx, fl, fw) in enumerate(FINGERS):
        bx = x - w * 0.45 + fx * w * 0.9
        by = y - s * (1.0 - 0.06 * abs(i - 1.4))
        L = fl * s
        knuckles.append((bx, by))
        ang = 180 + (i - 1.5) * -5
        _chain(p, (bx, by), ang, (L * 0.45, L * 0.3, L * 0.25),
               (0, -curl * 35 * (1 if i < 2 else 1.1), -curl * 30), (fw * s, fw * s * 0.9, fw * s * 0.8, fw * s * 0.7))
    # большой палец
    _chain(p, (x - w * 0.42, y - s * 0.38), -132, (s * 0.3, s * 0.25, s * 0.2), (0, -8 - curl * 25, -6 - curl * 25),
           (s * 0.12, s * 0.11, s * 0.1, s * 0.09))
    p.setBrush(Qt.NoBrush)
    cv.pen(light(col, 0.4), 0.2, Qt.DashLine)
    path = QPainterPath()
    path.moveTo(*knuckles[0])
    path.quadTo(knuckles[1][0] + w * 0.12, knuckles[1][1] - s * 0.04, *knuckles[3])
    p.drawPath(path)


def hand_side(cv, x, y, s, col):
    p = cv.p
    cv.pen(col, 0.35)
    p.setBrush(QColor("#fff"))
    palm = QPainterPath()
    palm.moveTo(x - s * 0.14, y)
    palm.lineTo(x - s * 0.18, y - s)
    palm.lineTo(x + s * 0.06, y - s * 1.02)
    palm.lineTo(x + s * 0.14, y)
    palm.closeSubpath()
    p.drawPath(palm)
    _chain(p, (x - s * 0.05, y - s), 180, (s * 0.45, s * 0.31, s * 0.26), (0, -18, -14),
           (s * 0.1, s * 0.09, s * 0.08, s * 0.07))
    _chain(p, (x + s * 0.1, y - s * 0.25), 150, (s * 0.36, s * 0.3, s * 0.24), (0, -12, -10),
           (s * 0.12, s * 0.11, s * 0.1, s * 0.09))
    p.setBrush(Qt.NoBrush)


def hand_fist(cv, x, y, s, col):
    p = cv.p
    cv.pen(col, 0.35)
    p.setBrush(QColor("#fff"))
    w = s * 0.95
    p.drawRoundedRect(QRectF(x - w / 2, y - s * 0.72, w, s * 0.72), s * 0.08, s * 0.08)
    fw = w / 4
    for row, (hh, dy) in enumerate(((s * 0.3, -s * 1.0), (s * 0.25, -s * 0.72))):
        for i in range(4):
            off = abs(i - 1.5) * s * 0.025
            p.drawRoundedRect(QRectF(x - w / 2 + i * fw, y + dy + off, fw, hh), s * 0.06, s * 0.06)
    th = QPainterPath()
    th.moveTo(x - w / 2 - s * 0.05, y - s * 0.2)
    th.quadTo(x - w * 0.3, y - s * 0.62, x + w * 0.05, y - s * 0.55)
    th.lineTo(x + w * 0.05, y - s * 0.42)
    th.quadTo(x - w * 0.3, y - s * 0.4, x - w / 2 + s * 0.05, y - s * 0.02)
    th.closeSubpath()
    p.drawPath(th)
    p.setBrush(Qt.NoBrush)


def hands_sheet(paper, dpi, color, mode):
    cv, m, top = _sheet(paper, dpi, True, "Кисти: построение",
                        "Ладонь — плоский блок, пальцы — цепочки из трёх фаланг (≈ 45 : 30 : 25). "
                        "Средний палец ≈ длине ладони. Костяшки лежат по дуге, большой палец — от основания ладони.",
                        color)
    col = light(color, 0.62) if mode == "trace" else color
    items = [("Ладонь", lambda c, x, y, s: hand_palm(cv, x, y, s, c, 0.0)),
             ("Полусогнутая", lambda c, x, y, s: hand_palm(cv, x, y, s, c, 0.7)),
             ("Ребро ладони", lambda c, x, y, s: hand_side(cv, x, y, s, c)),
             ("Кулак", lambda c, x, y, s: hand_fist(cv, x, y, s, c))]
    rows = 2
    cells = _cells(m, top + 2, cv.W - 2 * m, cv.H - top - 14, 4, rows, 6)
    for n, (name, f) in enumerate(items):
        r = cells[n]
        s = min(r.width() / 1.5, (r.height() - 8) / 2.15)
        cv.text(r.x(), r.y(), r.width(), 5, name, 9, True, "#333", Qt.AlignHCenter | Qt.AlignTop, wrap=False)
        f(col, r.center().x(), r.bottom() - 4, s)
        low = cells[n + 4]
        if mode == "copy":
            _frame(cv, low, color, "повторите")
        else:
            f(light(color, 0.62) if mode != "trace" else col, low.center().x(), low.bottom() - 4,
              min(low.width() / 1.5, (low.height() - 8) / 2.15))
            if n == 0:
                cv.text(low.x(), low.y(), low.width() * 4, 5, "Светлые — для обводки и штриховки поверх",
                        7, False, "#999", wrap=False)
    return cv.done()


# ----------------------------------------------------------------- стопы
def foot_side(cv, x, y, s, col):
    """Внутренняя сторона: x,y — пятка на полу, s — длина стопы."""
    p = cv.p
    cv.pen(col, 0.35)
    path = QPainterPath()
    path.moveTo(x, y - s * 0.02)
    path.quadTo(x - s * 0.05, y - s * 0.22, x + s * 0.06, y - s * 0.3)                # пятка
    path.lineTo(x + s * 0.1, y - s * 0.62)                                              # ахилл
    path.lineTo(x + s * 0.27, y - s * 0.64)
    path.quadTo(x + s * 0.32, y - s * 0.42, x + s * 0.55, y - s * 0.28)                # подъём
    path.lineTo(x + s * 0.88, y - s * 0.12)
    path.quadTo(x + s * 1.02, y - s * 0.1, x + s * 1.0, y - s * 0.02)                  # большой палец
    path.lineTo(x + s * 0.7, y)
    path.quadTo(x + s * 0.45, y - s * 0.12, x + s * 0.22, y)                            # свод
    path.closeSubpath()
    p.drawPath(path)
    cv.pen(light(col, 0.4), 0.2, Qt.DashLine)
    p.drawEllipse(QPointF(x + s * 0.18, y - s * 0.38), s * 0.07, s * 0.07)              # лодыжка
    p.drawEllipse(QPointF(x + s * 0.1, y - s * 0.12), s * 0.1, s * 0.1)                 # пятка
    p.drawEllipse(QPointF(x + s * 0.72, y - s * 0.06), s * 0.07, s * 0.06)              # подушечка
    return [(x + s * 0.18, y - s * 0.38, "внутренняя лодыжка (выше наружной)"), (x + s * 0.45, y - s * 0.05, "свод"),
            (x + s * 0.1, y - s * 0.12, "пятка"), (x + s * 0.72, y - s * 0.06, "подушечка")]


def foot_top(cv, x, y, s, col):
    """Вид сверху: x,y — центр пятки."""
    p = cv.p
    cv.pen(col, 0.35)
    path = QPainterPath()
    path.moveTo(x - s * 0.13, y)
    path.quadTo(x, y + s * 0.12, x + s * 0.13, y)
    path.lineTo(x + s * 0.2, y - s * 0.55)
    path.lineTo(x + s * 0.18, y - s * 0.7)
    path.lineTo(x - s * 0.22, y - s * 0.78)
    path.lineTo(x - s * 0.18, y - s * 0.5)
    path.closeSubpath()
    p.drawPath(path)
    toes = [(-0.16, 0.86, 0.075), (-0.05, 0.84, 0.05), (0.03, 0.81, 0.045), (0.1, 0.77, 0.042), (0.16, 0.72, 0.04)]
    for tx, ty, tr in toes:
        p.drawEllipse(QPointF(x + s * tx, y - s * ty), s * tr, s * tr * 1.25)
    cv.pen(light(col, 0.4), 0.2, Qt.DashLine)
    cv.line(x - s * 0.22, y - s * 0.78, x + s * 0.18, y - s * 0.7)


def foot_front(cv, x, y, s, col):
    p = cv.p
    cv.pen(col, 0.35)
    path = QPainterPath()
    path.moveTo(x - s * 0.08, y - s * 0.7)
    path.lineTo(x - s * 0.1, y - s * 0.38)
    path.quadTo(x - s * 0.24, y - s * 0.2, x - s * 0.22, y)
    path.lineTo(x + s * 0.22, y)
    path.quadTo(x + s * 0.2, y - s * 0.2, x + s * 0.09, y - s * 0.36)
    path.lineTo(x + s * 0.08, y - s * 0.7)
    p.drawPath(path)
    p.drawEllipse(QPointF(x - s * 0.12, y - s * 0.42), s * 0.05, s * 0.05)
    p.drawEllipse(QPointF(x + s * 0.12, y - s * 0.36), s * 0.05, s * 0.05)
    for i in range(5):
        p.drawRoundedRect(QRectF(x - s * 0.22 + i * s * 0.088, y - s * 0.07 + i * s * 0.005, s * 0.08, s * 0.07),
                          s * 0.02, s * 0.02)


def feet_sheet(paper, dpi, color, mode):
    cv, m, top = _sheet(paper, dpi, True, "Стопы: построение",
                        "Сбоку стопа — клин: пятка, свод, подушечка, пальцы. Сверху — трапеция, пальцы по дуге. "
                        "Внутренняя лодыжка выше и впереди наружной. Длина стопы ≈ предплечью.", color)
    col = light(color, 0.62) if mode == "trace" else color
    cells = _cells(m, top + 2, cv.W - 2 * m, cv.H - top - 14, 3, 2, 6)
    items = [("Сбоку (изнутри)", "side"), ("Сверху", "top"), ("Спереди", "front")]
    for n, (name, kind) in enumerate(items):
        for row in range(2):
            r = cells[n + row * 3]
            if row == 1 and mode == "copy":
                _frame(cv, r, color, "повторите")
                continue
            c = col if row == 0 else (light(color, 0.62) if mode != "trace" else col)
            if row == 0:
                cv.text(r.x(), r.y(), r.width(), 5, name, 9, True, "#333", Qt.AlignHCenter | Qt.AlignTop, wrap=False)
            if kind == "side":
                s = min(r.width() * 0.8, (r.height() - 10) * 1.3)
                labs = foot_side(cv, r.center().x() - s / 2, r.bottom() - 6, s, c)
                if row == 0 and mode != "trace":
                    for (x, y, t) in labs[:1]:
                        cv.text(r.x() + 2, r.y() + 7, r.width() - 4, 4, "● " + t, 6.5, False, "#666", wrap=False)
            elif kind == "top":
                s = min((r.height() - 10) / 1.05, r.width() * 1.6)
                foot_top(cv, r.center().x(), r.bottom() - 6, s, c)
            else:
                s = min((r.height() - 10) / 0.8, r.width() * 1.5)
                foot_front(cv, r.center().x(), r.bottom() - 4, s, c)
    return cv.done()


# ----------------------------------------------------------------- манекены
def mannequin_sheet(page, paper, dpi, color, mode, seed, body="m"):
    order = poses_order(seed)
    titles = {"ref": "Манекены в позах", "trace": "Манекены в позах — для обводки",
              "copy": "Манекены: эталон и место для копии", "frame": "Каркасы поз — постройте объёмы"}
    subs = {"ref": "Голова — овал, грудь — яйцо, таз — коробка, конечности — цилиндры. Ищите линию действия позы.",
            "trace": "Обведите манекен, затем «оденьте» его: мышцы, одежда, свет.",
            "copy": "Срисуйте позу справа за 2–3 минуты, начиная с линии действия.",
            "frame": "По каркасу нарисуйте объёмы: грудную клетку, таз, цилиндры рук и ног."}
    cv, m, top = _sheet(paper, dpi, False, titles[mode], subs[mode], color)
    per = 3 if mode == "copy" else 6
    if mode == "copy":
        cells = _cells(m, top + 2, cv.W - 2 * m, cv.H - top - 14, 2, 3, 5)
    else:
        cells = _cells(m, top + 2, cv.W - 2 * m, cv.H - top - 14, 3, 2, 5)
    for n in range(per):
        pi = order[(page * per + n) % len(POSES)]
        name, pose = POSES[pi]
        r = cells[n * 2] if mode == "copy" else cells[n]
        _frame(cv, r, color, name)
        style = {"ref": "solid", "copy": "solid", "trace": "light", "frame": "frame"}[mode]
        draw_mannequin(cv, QRectF(r.x(), r.y() + 5, r.width(), r.height() - 5), pose, color, style, body)
        if mode == "copy":
            _frame(cv, cells[n * 2 + 1], color, "ваша копия")
    return cv.done()


KINDS = [
    ("mannequin", "Манекены в позах"),
    ("proportions", "Пропорции в головах (мужчина, женщина, ребёнок)"),
    ("head", "Голова: построение (анфас, профиль, 3/4)"),
    ("skull", "Череп: упрощённая схема"),
    ("hands", "Кисти: ладонь, ребро, кулак"),
    ("feet", "Стопы: сбоку, сверху, спереди"),
]

MODES = [("ref", "Эталон"), ("trace", "Для обводки"), ("copy", "Эталон + место для копии"), ("frame", "Каркас позы")]


def page_count(kind, mode, pages):
    return max(1, pages) if kind == "mannequin" else 1


def is_landscape(kind):
    return kind != "mannequin"


def render(kind, i, paper, dpi, color="#333333", mode="ref", seed=0, body="m"):
    if mode == "frame" and kind != "mannequin":
        mode = "trace"
    if kind == "mannequin":
        return mannequin_sheet(i, paper, dpi, color, mode, seed, body)
    f = {"proportions": proportions_sheet, "head": head_sheet, "skull": skull_sheet,
         "hands": hands_sheet, "feet": feet_sheet}[kind]
    return f(paper, dpi, color, mode)
