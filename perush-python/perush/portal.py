"""A title page drawn as a portal, in the manner of the gates of the newer printings of the
Shas: four round columns in pairs, an arch between each pair, an entablature on them and a
broken pediment over the middle, a drapery hung across with tassels, urns of flowers
between the columns, a low wall with a cartouche at the foot and steps and a paved floor
before it, all shaded in greys. The words in the opening between the columns, as on the
gate before it (design.gate_page): the great shaded name, the lines under it, the
dedication at the foot of the opening and the days of learning in the cartouche."""
import math
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainterPath, QRadialGradient

from .design import (GREY, PAPER, TEXT_FONT, TITLE_FONT, dentils, divider, fit, pen, rosette, scroll,
                     shaded, text_c, text_path)
from .textlayout import Style

LINE = "#2b2b2b"


def _grad_x(x1, x2, stops):
    g = QLinearGradient(QPointF(x1, 0), QPointF(x2, 0))
    for t, c in stops:
        g.setColorAt(t, QColor(c))
    return QBrush(g)


def _grad_y(y1, y2, stops):
    g = QLinearGradient(QPointF(0, y1), QPointF(0, y2))
    for t, c in stops:
        g.setColorAt(t, QColor(c))
    return QBrush(g)


# a round shaft lit from the left: light, a highlight, then dark at the right
SHAFT = ((0, "#8e8e8e"), (0.18, "#d9d9d9"), (0.32, "#f4f4f4"), (0.55, "#c8c8c8"), (0.85, "#7c7c7c"), (1, "#5e5e5e"))
STONE = ((0, "#e9e9e9"), (1, "#cfcfcf"))


def block(p, r, fill=STONE, lw=0.7, inset=None):
    """a block of stone: shaded down, outlined, with a sunk panel inset points in."""
    p.setPen(pen(LINE, lw))
    p.setBrush(_grad_y(r.top(), r.bottom(), fill))
    p.drawRect(r)
    if inset:
        q = r.adjusted(inset, inset, -inset, -inset)
        p.setBrush(_grad_y(q.top(), q.bottom(), ((0, "#c9c9c9"), (1, "#e6e6e6"))))
        p.setPen(pen(LINE, 0.45))
        p.drawRect(q)


def veins(p, r, seed):
    """a few cracks of marble across r."""
    rnd = random.Random(seed)
    p.setPen(pen("#9a9a9a", 0.35))
    p.setBrush(Qt.NoBrush)
    for _ in range(3):
        x, y = r.left() + rnd.random() * r.width(), r.top() + rnd.random() * r.height()
        path = QPainterPath(QPointF(x, y))
        for _ in range(5):
            x = min(r.right(), max(r.left(), x + rnd.uniform(-r.width() * 0.25, r.width() * 0.25)))
            y = min(r.bottom(), y + rnd.uniform(4, r.height() * 0.12))
            path.lineTo(x, y)
        p.drawPath(path)


def plaque(p, cx, cy, w, h):
    """a sunk panel with a scrolled cartouche in it (on the pedestals and the pillars)."""
    r = QRectF(cx - w / 2, cy - h / 2, w, h)
    block(p, r, inset=3)
    path = QPainterPath()
    a, b = w * 0.32, h * 0.36
    path.moveTo(cx, cy - b)
    path.cubicTo(QPointF(cx + a, cy - b), QPointF(cx + a * 0.6, cy - b * 0.3), QPointF(cx + a, cy))
    path.cubicTo(QPointF(cx + a * 0.6, cy + b * 0.3), QPointF(cx + a, cy + b), QPointF(cx, cy + b))
    path.cubicTo(QPointF(cx - a, cy + b), QPointF(cx - a * 0.6, cy + b * 0.3), QPointF(cx - a, cy))
    path.cubicTo(QPointF(cx - a * 0.6, cy - b * 0.3), QPointF(cx - a, cy - b), QPointF(cx, cy - b))
    p.setPen(pen(LINE, 0.6))
    p.setBrush(QBrush(QColor("#5a5a5a")))
    p.drawPath(path)
    p.setBrush(QBrush(QColor("#ececec")))
    p.drawPath(path.translated(0, 0).toReversed())
    inner = QPainterPath()
    inner.addEllipse(QPointF(cx, cy), a * 0.55, b * 0.62)
    p.setBrush(QBrush(QColor("#3c3c3c")))
    p.drawPath(inner)
    for f in (1, -1):
        scroll(p, cx + f * a * 0.95, cy - b * 0.75, min(w, h) * 0.08, "#ececec", 0.6, -f)
        scroll(p, cx + f * a * 0.95, cy + b * 0.75, min(w, h) * 0.08, "#ececec", 0.6, -f)


def capital(p, cx, top, rw):
    """a bell capital of lotus leaves under an abacus; -> its bottom."""
    ab = QRectF(cx - rw * 1.35, top, rw * 2.7, rw * 0.5)
    block(p, ab)
    dentils(p, ab.left() + 2, ab.right() - 2, ab.bottom(), rw * 0.32, LINE, 0.45)
    y1 = ab.bottom() + rw * 0.32
    bell = QRectF(cx - rw * 1.15, y1, rw * 2.3, rw * 1.25)
    path = QPainterPath()
    path.moveTo(bell.left(), bell.top())
    path.lineTo(bell.right(), bell.top())
    path.quadTo(QPointF(bell.right() - rw * 0.05, bell.bottom() - rw * 0.3), QPointF(cx + rw, bell.bottom()))
    path.lineTo(cx - rw, bell.bottom())
    path.quadTo(QPointF(bell.left() + rw * 0.05, bell.bottom() - rw * 0.3), QPointF(bell.left(), bell.top()))
    p.setPen(pen(LINE, 0.6))
    p.setBrush(_grad_x(bell.left(), bell.right(), SHAFT))
    p.drawPath(path)
    # the leaves: tall and narrow, dark between them
    n = 7
    for k in range(n):
        x = bell.left() + rw * 0.2 + (bell.width() - rw * 0.4) * (k + 0.5) / n
        leaf = QPainterPath()
        lw = bell.width() / n * 0.32
        leaf.moveTo(x, bell.bottom() - 1)
        leaf.quadTo(QPointF(x - lw, bell.top() + bell.height() * 0.45), QPointF(x, bell.top() + 2))
        leaf.quadTo(QPointF(x + lw, bell.top() + bell.height() * 0.45), QPointF(x, bell.bottom() - 1))
        p.setPen(pen(LINE, 0.4))
        p.setBrush(QBrush(QColor("#f3f3f3" if k % 2 else "#d6d6d6")))
        p.drawPath(leaf)
    # a necking of rings
    for k in range(3):
        r = QRectF(cx - rw * (1.02 - k * 0.03), bell.bottom() + k * rw * 0.18, rw * 2 * (1.02 - k * 0.03), rw * 0.18)
        p.setPen(pen(LINE, 0.45))
        p.setBrush(_grad_x(r.left(), r.right(), SHAFT))
        p.drawRect(r)
    return bell.bottom() + rw * 0.54


def shaft(p, cx, top, bot, rw, seed):
    r = QRectF(cx - rw, top, 2 * rw, bot - top)
    p.setPen(pen(LINE, 0.7))
    p.setBrush(_grad_x(r.left(), r.right(), SHAFT))
    p.drawRect(r)
    p.save()
    p.setClipRect(r)
    veins(p, r, seed)
    p.restore()


def base(p, cx, y, rw):
    """the torus and plinth at a column's foot, its bottom at y; -> its top."""
    pl = QRectF(cx - rw * 1.45, y - rw * 0.55, rw * 2.9, rw * 0.55)
    block(p, pl)
    for k, (hh, ww) in enumerate(((0.32, 1.32), (0.22, 1.18))):
        top = pl.top() - sum(x for x, _ in ((0.32, 0), (0.22, 0))[:k + 1]) * rw
        r = QRectF(cx - rw * ww, top, rw * 2 * ww, hh * rw)
        p.setPen(pen(LINE, 0.55))
        p.setBrush(_grad_x(r.left(), r.right(), SHAFT))
        p.drawRoundedRect(r, hh * rw * 0.45, hh * rw * 0.45)
    return pl.top() - 0.54 * rw


def column(p, cx, top, bot, rw, seed, tie=None):
    """a whole column from top (its abacus) to bot (its plinth's foot)."""
    st = capital(p, cx, top, rw)
    sb = base(p, cx, bot, rw)
    shaft(p, cx, st, sb, rw, seed)
    if tie:
        bow(p, cx, tie, rw)


def bow(p, cx, y, rw):
    """a cloth tied round a column, its ends hanging."""
    band = QPainterPath()
    band.moveTo(cx - rw * 1.05, y)
    band.quadTo(QPointF(cx, y + rw * 0.45), QPointF(cx + rw * 1.05, y))
    band.lineTo(cx + rw * 1.05, y + rw * 0.35)
    band.quadTo(QPointF(cx, y + rw * 0.8), QPointF(cx - rw * 1.05, y + rw * 0.35))
    band.closeSubpath()
    p.setPen(pen(LINE, 0.5))
    p.setBrush(_grad_x(cx - rw, cx + rw, ((0, "#6d6d6d"), (0.4, "#bdbdbd"), (1, "#4f4f4f"))))
    p.drawPath(band)
    knot = QPointF(cx, y + rw * 0.5)
    p.setBrush(QBrush(QColor("#8a8a8a")))
    p.drawEllipse(knot, rw * 0.22, rw * 0.18)
    for f in (-1, 1):
        tail = QPainterPath()
        tail.moveTo(cx + f * rw * 0.1, y + rw * 0.55)
        tail.cubicTo(QPointF(cx + f * rw * 0.5, y + rw * 1.2), QPointF(cx + f * rw * 0.2, y + rw * 1.8),
                     QPointF(cx + f * rw * 0.45, y + rw * 2.4))
        tail.lineTo(cx + f * rw * 0.05, y + rw * 2.3)
        tail.cubicTo(QPointF(cx - f * rw * 0.05, y + rw * 1.7), QPointF(cx + f * rw * 0.15, y + rw * 1.1),
                     QPointF(cx - f * rw * 0.05, y + rw * 0.6))
        tail.closeSubpath()
        p.setBrush(QBrush(QColor("#9d9d9d" if f < 0 else "#6f6f6f")))
        p.drawPath(tail)


def tassel(p, x, y, s):
    """a tassel hanging from y: a knob, a cap and a fringe."""
    p.setPen(pen(LINE, 0.4))
    p.setBrush(QBrush(QColor("#8c8c8c")))
    p.drawEllipse(QPointF(x, y + s * 0.18), s * 0.16, s * 0.18)
    cap = QPainterPath()
    cap.moveTo(x - s * 0.12, y + s * 0.32)
    cap.lineTo(x + s * 0.12, y + s * 0.32)
    cap.lineTo(x + s * 0.3, y + s * 0.62)
    cap.lineTo(x - s * 0.3, y + s * 0.62)
    cap.closeSubpath()
    p.setBrush(_grad_x(x - s * 0.3, x + s * 0.3, ((0, "#5a5a5a"), (0.45, "#c4c4c4"), (1, "#4a4a4a"))))
    p.drawPath(cap)
    fr = QPainterPath()
    fr.moveTo(x - s * 0.3, y + s * 0.62)
    fr.lineTo(x + s * 0.3, y + s * 0.62)
    fr.lineTo(x + s * 0.36, y + s * 1.15)
    fr.lineTo(x - s * 0.36, y + s * 1.15)
    fr.closeSubpath()
    p.setBrush(_grad_x(x - s * 0.36, x + s * 0.36, ((0, "#6a6a6a"), (0.45, "#b8b8b8"), (1, "#555555"))))
    p.drawPath(fr)
    p.setPen(pen("#3d3d3d", 0.3))
    for k in range(7):
        xx = x - s * 0.3 + s * 0.6 * k / 6
        p.drawLine(QPointF(xx, y + s * 0.66), QPointF(xx + (xx - x) * 0.18, y + s * 1.13))


def urn(p, cx, bot, s):
    """an urn on a little foot, flowers rising out of it; bot is its foot, s its height."""
    # the flowers first, behind the lip
    rnd = random.Random(int(cx))
    for _ in range(26):
        a = rnd.uniform(-2.5, -0.65)
        d = rnd.uniform(0.15, 0.55) * s
        x, y = cx + math.cos(a) * d * 1.1, bot - s * 0.92 + math.sin(a) * d
        p.setPen(pen("#555555", 0.35))
        p.drawLine(QPointF(cx, bot - s * 0.9), QPointF(x, y))
        r = rnd.uniform(0.035, 0.07) * s
        g = QRadialGradient(QPointF(x - r * 0.3, y - r * 0.3), r * 1.3)
        g.setColorAt(0, QColor("#f2f2f2"))
        g.setColorAt(1, QColor(rnd.choice(("#7a7a7a", "#9a9a9a", "#5e5e5e"))))
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(x, y), r, r)
    for _ in range(12):
        a = rnd.uniform(-2.9, -0.25)
        d = rnd.uniform(0.3, 0.62) * s
        tip = QPointF(cx + math.cos(a) * d * 1.15, bot - s * 0.9 + math.sin(a) * d)
        leaf = QPainterPath(QPointF(cx, bot - s * 0.9))
        mid = QPointF((cx + tip.x()) / 2, (bot - s * 0.9 + tip.y()) / 2)
        nx, ny = -(tip.y() - (bot - s * 0.9)) * 0.12, (tip.x() - cx) * 0.12
        leaf.quadTo(QPointF(mid.x() + nx, mid.y() + ny), tip)
        leaf.quadTo(QPointF(mid.x() - nx, mid.y() - ny), QPointF(cx, bot - s * 0.9))
        p.setPen(pen("#4a4a4a", 0.3))
        p.setBrush(QBrush(QColor("#8f8f8f")))
        p.drawPath(leaf)
    # the urn: foot, stem, belly, neck and lip, with two handles
    w = s * 0.42
    body = QPainterPath()
    body.moveTo(cx - w * 0.45, bot)
    body.lineTo(cx + w * 0.45, bot)
    body.lineTo(cx + w * 0.3, bot - s * 0.08)
    body.lineTo(cx + w * 0.12, bot - s * 0.13)
    body.lineTo(cx + w * 0.14, bot - s * 0.24)
    body.cubicTo(QPointF(cx + w * 0.75, bot - s * 0.3), QPointF(cx + w * 0.7, bot - s * 0.62),
                 QPointF(cx + w * 0.32, bot - s * 0.7))
    body.lineTo(cx + w * 0.28, bot - s * 0.8)
    body.lineTo(cx + w * 0.55, bot - s * 0.9)
    body.lineTo(cx - w * 0.55, bot - s * 0.9)
    body.lineTo(cx - w * 0.28, bot - s * 0.8)
    body.lineTo(cx - w * 0.32, bot - s * 0.7)
    body.cubicTo(QPointF(cx - w * 0.7, bot - s * 0.62), QPointF(cx - w * 0.75, bot - s * 0.3),
                 QPointF(cx - w * 0.14, bot - s * 0.24))
    body.lineTo(cx - w * 0.12, bot - s * 0.13)
    body.lineTo(cx - w * 0.3, bot - s * 0.08)
    body.closeSubpath()
    p.setPen(pen(LINE, 0.6))
    p.setBrush(_grad_x(cx - w * 0.7, cx + w * 0.7, SHAFT))
    p.drawPath(body)
    p.setPen(pen(LINE, 0.4))
    p.drawLine(QPointF(cx - w * 0.6, bot - s * 0.47), QPointF(cx + w * 0.6, bot - s * 0.47))
    for f in (-1, 1):
        h = QPainterPath()
        h.moveTo(cx + f * w * 0.36, bot - s * 0.76)
        h.cubicTo(QPointF(cx + f * w * 1.05, bot - s * 0.82), QPointF(cx + f * w * 1.05, bot - s * 0.5),
                  QPointF(cx + f * w * 0.6, bot - s * 0.45))
        p.setPen(pen(LINE, 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawPath(h)
        p.setPen(pen("#d8d8d8", 0.6))
        p.drawPath(h)


def drapery(p, x1, x2, y, sag, tas):
    """a drapery hung from y between x1 and x2 in three swags, a fringe of tassels along
    its foot and a long cord and tassel at each end and between the swags."""
    n = 3
    step = (x2 - x1) / n
    p.save()
    for k in range(n):
        a, b = x1 + step * k, x1 + step * (k + 1)
        m = (a + b) / 2
        deep = sag * (1.15 if k == 1 else 1.0)
        top = QPainterPath(QPointF(a, y))
        top.lineTo(b, y)
        top.cubicTo(QPointF(b - step * 0.1, y + deep * 0.9), QPointF(m + step * 0.2, y + deep * 1.05), QPointF(m, y + deep))
        top.cubicTo(QPointF(m - step * 0.2, y + deep * 1.05), QPointF(a + step * 0.1, y + deep * 0.9), QPointF(a, y))
        top.closeSubpath()
        g = QLinearGradient(QPointF(0, y), QPointF(0, y + deep))
        g.setColorAt(0, QColor("#2e2e2e"))
        g.setColorAt(0.6, QColor("#5d5d5d"))
        g.setColorAt(1, QColor("#3a3a3a"))
        p.setPen(pen(LINE, 0.7))
        p.setBrush(QBrush(g))
        p.drawPath(top)
        # the folds
        p.setPen(pen("#8a8a8a", 0.45))
        for f in range(1, 6):
            t = f / 6
            fold = QPainterPath(QPointF(a + (b - a) * (0.05 + 0.9 * t), y + 1))
            fold.quadTo(QPointF(m + (t - 0.5) * step * 0.5, y + deep * (0.55 + 0.35 * math.sin(t * math.pi))),
                        QPointF(m + (t - 0.5) * step * 0.35, y + deep * (0.92 + 0.06 * math.sin(t * math.pi))))
            p.drawPath(fold)
        # the fringe along the foot of the swag
        for f in range(1, 12):
            t = f / 12
            # a point on the lower curve
            pt = top.pointAtPercent(0.25 + 0.5 * t)
            p.setPen(pen("#3d3d3d", 0.35))
            p.setBrush(QBrush(QColor("#9a9a9a")))
            fr = QPainterPath(QPointF(pt.x() - 1.1, pt.y()))
            fr.lineTo(pt.x() + 1.1, pt.y())
            fr.lineTo(pt.x() + 0.5, pt.y() + tas * 0.35)
            fr.lineTo(pt.x() - 0.5, pt.y() + tas * 0.35)
            fr.closeSubpath()
            p.drawPath(fr)
    # cords and long tassels where the swags meet and at the ends
    for k in range(n + 1):
        x = x1 + step * k
        length = sag * (1.8 if k in (0, n) else 1.3)
        p.setPen(pen("#4a4a4a", 1.1))
        cord = QPainterPath(QPointF(x, y + 2))
        cord.cubicTo(QPointF(x + 3, y + length * 0.35), QPointF(x - 3, y + length * 0.7), QPointF(x, y + length))
        p.drawPath(cord)
        p.setPen(pen("#c9c9c9", 0.4))
        p.drawPath(cord)
        tassel(p, x, y + length, tas)
    p.restore()


def pediment(p, x1, x2, y, rise, w):
    """a broken pediment over the middle: two raking cornices from x1 and x2 up toward the
    middle, with dentils, and a crest between them."""
    mid = (x1 + x2) / 2
    gap = (x2 - x1) * 0.13
    for f in (-1, 1):
        xo = mid + f * (x2 - x1) / 2
        xi = mid + f * gap
        poly = QPainterPath(QPointF(xo, y))
        poly.lineTo(xi, y - rise)
        poly.lineTo(xi, y - rise - w)
        poly.lineTo(xo - f * 0.0, y - w)
        poly.closeSubpath()
        p.setPen(pen(LINE, 0.7))
        p.setBrush(_grad_y(y - rise - w, y, ((0, "#f2f2f2"), (1, "#c9c9c9"))))
        p.drawPath(poly)
        # the dentils under the raking cornice
        n = 16
        for k in range(n):
            t1, t2 = (k + 0.2) / n, (k + 0.7) / n
            ax, ay = xo + (xi - xo) * t1, y + (-rise) * t1
            bx, by = xo + (xi - xo) * t2, y + (-rise) * t2
            d = QPainterPath(QPointF(ax, ay - w * 0.25))
            d.lineTo(bx, by - w * 0.25)
            d.lineTo(bx, by - w * 0.6)
            d.lineTo(ax, ay - w * 0.6)
            d.closeSubpath()
            p.setPen(pen(LINE, 0.35))
            p.setBrush(QBrush(QColor("#3e3e3e")))
            p.drawPath(d)
        p.setPen(pen(LINE, 0.6))
        p.drawLine(QPointF(xo, y - w * 0.8), QPointF(xi, y - rise - w * 0.8))
    # the crest: a fan of leaves on a little pedestal
    cy = y - rise * 0.55
    ped = QRectF(mid - gap * 0.7, cy, gap * 1.4, rise * 0.45)
    block(p, ped, inset=2)
    for k in range(9):
        a = math.pi * (0.1 + 0.8 * k / 8)
        tip = QPointF(mid - math.cos(a) * gap * 0.9, cy - math.sin(a) * gap * 1.05)
        leaf = QPainterPath(QPointF(mid, cy))
        nx, ny = math.sin(a) * gap * 0.13, -math.cos(a) * gap * 0.13
        leaf.quadTo(QPointF((mid + tip.x()) / 2 + nx, (cy + tip.y()) / 2 + ny), tip)
        leaf.quadTo(QPointF((mid + tip.x()) / 2 - nx, (cy + tip.y()) / 2 - ny), QPointF(mid, cy))
        p.setPen(pen(LINE, 0.4))
        p.setBrush(QBrush(QColor("#5a5a5a" if k % 2 else "#a8a8a8")))
        p.drawPath(leaf)


def portal_page(w, h, items, foot_title, foot_lines, dedication=(), margin=22.0):
    """the portal, w by h points; items, foot_title, foot_lines and dedication as in
    design.gate_page."""
    def paint(p):
        p.save()
        p.setRenderHint(p.RenderHint.Antialiasing, True)
        m = margin
        L, R, T, B = m, w - m, m, h - m
        W = R - L
        mid = w / 2
        # the measures of the building
        rw_o, rw_i = W * 0.048, W * 0.04          # the half-widths of the outer and inner columns
        xo = (L + rw_o * 1.5, R - rw_o * 1.5)       # the outer columns' centres
        xi = (L + W * 0.265, R - W * 0.265)          # the inner ones
        ent_top, ent_bot = T + (B - T) * 0.12, T + (B - T) * 0.245
        col_top_o, col_top_i = ent_bot, ent_bot + (B - T) * 0.035
        wall_top = T + (B - T) * 0.70
        floor_top = T + (B - T) * 0.845
        col_bot_o, col_bot_i = T + (B - T) * 0.79, T + (B - T) * 0.735

        # the floor: paving in perspective, and two steps
        fl = QRectF(L + W * 0.06, floor_top, W * 0.88, B - floor_top)
        p.setPen(pen(LINE, 0.6))
        p.setBrush(_grad_y(fl.top(), fl.bottom(), ((0, "#bdbdbd"), (1, "#e9e9e9"))))
        p.drawRect(fl)
        p.save()
        p.setClipRect(fl)
        p.setPen(pen("#8a8a8a", 0.4))
        vy = fl.top() - fl.height() * 2.2
        for k in range(-10, 11):
            p.drawLine(QPointF(mid, vy), QPointF(mid + k * fl.width() / 9, fl.bottom() + 2))
        yy, step = fl.top(), fl.height() * 0.14
        while yy < fl.bottom():
            p.drawLine(QPointF(fl.left(), yy), QPointF(fl.right(), yy))
            step *= 1.22
            yy += step
        p.restore()
        for k, f in enumerate((0.0, 0.5)):
            st = QRectF(L + W * (0.03 + 0.02 * k), B - (B - floor_top) * (0.28 - 0.12 * k) - 6, W * (0.94 - 0.04 * k), 6)
            block(p, st, ((0, "#f0f0f0"), (1, "#bcbcbc")), 0.5)

        # the low wall between the inner columns, a cartouche in it for the days
        wall = QRectF(xi[0] - rw_i * 1.6, wall_top, xi[1] - xi[0] + rw_i * 3.2, floor_top - wall_top)
        block(p, wall, inset=None)
        cornice = QRectF(wall.left() - 4, wall_top - 7, wall.width() + 8, 7)
        block(p, cornice, ((0, "#f5f5f5"), (1, "#c2c2c2")), 0.6)
        car = QRectF(mid - W * 0.19, wall_top + (floor_top - wall_top) * 0.17, W * 0.38, (floor_top - wall_top) * 0.66)
        cp = QPainterPath()
        cp.moveTo(car.left() + car.height() * 0.3, car.top())
        cp.lineTo(car.right() - car.height() * 0.3, car.top())
        cp.quadTo(QPointF(car.right() + car.height() * 0.05, car.top()), QPointF(car.right(), car.center().y()))
        cp.quadTo(QPointF(car.right() + car.height() * 0.05, car.bottom()), QPointF(car.right() - car.height() * 0.3, car.bottom()))
        cp.lineTo(car.left() + car.height() * 0.3, car.bottom())
        cp.quadTo(QPointF(car.left() - car.height() * 0.05, car.bottom()), QPointF(car.left(), car.center().y()))
        cp.quadTo(QPointF(car.left() - car.height() * 0.05, car.top()), QPointF(car.left() + car.height() * 0.3, car.top()))
        p.setPen(pen(LINE, 1.0))
        p.setBrush(_grad_y(car.top(), car.bottom(), ((0, "#dcdcdc"), (1, "#f4f4f4"))))
        p.drawPath(cp)
        p.setPen(pen(LINE, 0.45))
        p.setBrush(Qt.NoBrush)
        inner_c = QPainterPath(cp)
        p.save()
        p.translate(car.center())
        p.scale(0.9, 0.82)
        p.translate(-car.center())
        p.drawPath(inner_c)
        p.restore()
        for f in (-1, 1):
            scroll(p, mid + f * car.width() * 0.47, car.top() + 2, car.height() * 0.12, LINE, 0.6, f)
            scroll(p, mid + f * car.width() * 0.47, car.bottom() - 2, car.height() * 0.12, LINE, 0.6, f)
        rosette(p, mid, car.top() - 1, 3.2, LINE, 0.5, 8)
        # the words in the cartouche
        lines = ([(foot_title, 9.5, False)] if foot_title else []) + [(t, s, True) for t, s in foot_lines]
        sts = [fit(Style(TITLE_FONT if b else TEXT_FONT, s, b), t, car.width() * 0.7) for t, s, b in lines]
        tot = sum(st.size * 1.2 for st in sts)
        yy = car.center().y() - tot / 2
        for (t, _, _), st in zip(lines, sts):
            yy += st.size * 1.2
            text_c(p, mid, yy - st.size * 0.22, t, st, "#1a1a1a")

        # the pedestals of the outer columns, and the plinths of the inner
        for x in xo:
            ped = QRectF(x - rw_o * 1.75, col_bot_o, rw_o * 3.5, floor_top + (B - floor_top) * 0.45 - col_bot_o)
            block(p, ped)
            block(p, QRectF(ped.left() - 3, ped.top() - 6, ped.width() + 6, 6), ((0, "#f5f5f5"), (1, "#c2c2c2")), 0.6)
            plaque(p, x, ped.center().y() + 2, ped.width() * 0.62, ped.height() * 0.62)
            p.save()
            p.setClipRect(ped)
            veins(p, ped, int(x))
            p.restore()
        for x in xi:
            pl = QRectF(x - rw_i * 1.6, col_bot_i, rw_i * 3.2, wall_top - col_bot_i)
            block(p, pl)

        # the arches between each pair, dark within
        for a, b in ((xo[0], xi[0]), (xi[1], xo[1])):
            x1, x2 = min(a, b) + 2, max(a, b) - 2
            r = (x2 - x1) / 2
            spring = col_top_o + (B - T) * 0.07
            arch = QPainterPath(QPointF(x1, col_bot_i))
            arch.lineTo(x1, spring)
            arch.arcTo(QRectF(x1, spring - r, 2 * r, 2 * r), 180, -180)
            arch.lineTo(x2, col_bot_i)
            arch.closeSubpath()
            p.setPen(pen(LINE, 0.7))
            p.setBrush(_grad_x(x1, x2, ((0, "#4d4d4d"), (0.5, "#8b8b8b"), (1, "#6a6a6a"))))
            p.drawPath(arch)
            p.setBrush(Qt.NoBrush)
            p.setPen(pen("#d0d0d0", 0.6))
            p.drawArc(QRectF(x1 + 3, spring - r + 3, 2 * r - 6, 2 * r - 6), 0, 180 * 16)

        # the entablatures over each pair, a plaque in each, and the broken pediment
        for a, b in ((xo[0], xi[0]), (xi[1], xo[1])):
            x1, x2 = min(a, b) - rw_o * 1.5, max(a, b) + rw_i * 1.5
            ent = QRectF(x1, ent_top, x2 - x1, ent_bot - ent_top)
            block(p, ent)
            block(p, QRectF(x1 - 4, ent_top - 9, ent.width() + 8, 9), ((0, "#f7f7f7"), (1, "#bdbdbd")), 0.7)
            dentils(p, x1 - 2, x2 + 2, ent_top - 2, 5, LINE, 0.45)
            for x in (a, b):
                plaque(p, x, ent.center().y() + 2, rw_o * 2.2, ent.height() * 0.62)
        ped_l, ped_r = xi[0] + rw_i * 1.5, xi[1] - rw_i * 1.5
        beam = QRectF(ped_l, ent_top + (ent_bot - ent_top) * 0.15, ped_r - ped_l, (ent_bot - ent_top) * 0.4)
        block(p, beam, inset=2.5)
        pediment(p, xo[0] - rw_o * 1.5, xo[1] + rw_o * 1.5, ent_top - 9, (ent_top - T) * 0.78, 9)

        # the columns: the inner first, behind, then the urns between, then the outer
        for x in xi:
            column(p, x, col_top_i, col_bot_i, rw_i, int(x), tie=col_top_i + (col_bot_i - col_top_i) * 0.17)
        for a, b in ((xo[0], xi[0]), (xi[1], xo[1])):
            ux = (a + b) / 2
            stand = QRectF(ux - W * 0.04, col_bot_i - (B - T) * 0.045, W * 0.08, (B - T) * 0.045)
            block(p, stand, inset=2)
            urn(p, ux, stand.top(), (B - T) * 0.17)
        for x in xo:
            column(p, x, col_top_o, col_bot_o, rw_o, int(x) + 1, tie=col_top_o + (col_bot_o - col_top_o) * 0.16)

        # the drapery across the opening, from beam to beam
        drapery(p, xi[0] + rw_i * 0.5, xi[1] - rw_i * 0.5, beam.bottom() - 2, (B - T) * 0.075, W * 0.035)

        # the words in the opening
        open_l, open_r = xi[0] + rw_i * 1.7, xi[1] - rw_i * 1.7
        w_in = open_r - open_l - 6
        top = beam.bottom() + (B - T) * 0.14
        bot = wall_top - 14
        ded_h = 0.0
        if dedication:
            dst = [fit(Style(TEXT_FONT, 9.0), t, w_in - 12) for t in dedication]
            ded_h = sum(st.size * 1.45 for st in dst) + 14
            yy = bot - ded_h + 4
            divider(p, mid, yy, 24, LINE)
            yy += 6
            for t, st in zip(dedication, dst):
                yy += st.size * 1.45
                text_c(p, mid, yy, t, st, "#1a1a1a")
        ops, y, last = [], 0.0, 0.0
        for it in items:
            if it[0] == "shaded":
                size = last * it[3] if len(it) > 3 else it[2]
                st = Style(TITLE_FONT, size, True)
                r = text_path(0, 0, it[1], st).boundingRect()
                last = size * min(1.0, (w_in - 6) / r.width())
                st = Style(TITLE_FONT, last, True)
                y += st.size * (0.8 if not ops else 1.0)
                ops.append(("shaded", y, it[1], st))
                y += st.size * 0.25
            elif it[0] == "text":
                st = fit(Style(TITLE_FONT, it[2], True), it[1], w_in)
                y += st.size * 1.45
                ops.append(("text", y, it[1], st))
            else:
                y += 18
                ops.append(("div", y - 4, None, None))
                y += 4
        avail = bot - ded_h - top
        y0 = top + max(0.0, (avail - y) / 2)
        for kind, yy, text, st in ops:
            if kind == "shaded":
                shaded(p, mid, y0 + yy, text, st, LINE, maxw=w_in - 6, shade=GREY["shade"], shadow=GREY["shadow"])
            elif kind == "text":
                text_c(p, mid, y0 + yy, text, st, "#1a1a1a")
            else:
                divider(p, mid, y0 + yy, 40, LINE)
        p.restore()
        PAPER[0] = "white"
    return paint


# the cleaned gate of the Vilna Shas (data/gates/vilna_gate.png): its size, the opening between
# the inner columns and the cartouche in the railing at its foot, in its pixels
VILNA = dict(file="vilna_gate.png", size=(1816, 2688), opening=(575, 940, 1252, 1895),
             cartouche=(924, 2212, 262, 104))


def vilna_page(w, h, items, foot_title, foot_lines, dedication=(), margin=18.0):
    """the title page on the gate of the Vilna Shas: the engraving, as large as the page
    holds; in its opening the words as on the gate before (design.gate_page): the great shaded
    name, the lines under it and the dedication at the foot; the days of learning in the
    cartouche."""
    import os
    from PySide6.QtGui import QImage
    path = os.path.join(os.path.dirname(__file__), "..", "data", "gates", VILNA["file"])
    img = QImage(path)
    iw, ih = VILNA["size"]
    s = min((w - 2 * margin) / iw, (h - 2 * margin) / ih)
    ox, oy = (w - iw * s) / 2, (h - ih * s) / 2

    def X(x):
        return ox + x * s

    def Y(y):
        return oy + y * s

    def paint(p):
        p.save()
        p.setRenderHint(p.RenderHint.Antialiasing, True)
        p.setRenderHint(p.RenderHint.SmoothPixmapTransform, True)
        p.drawImage(QRectF(ox, oy, iw * s, ih * s), img)
        x1, y1, x2, y2 = VILNA["opening"]
        mid = (X(x1) + X(x2)) / 2
        w_in = X(x2) - X(x1) - 8
        top, bot = Y(y1), Y(y2)
        ded_h = 0.0
        if dedication:
            dst = [fit(Style(TEXT_FONT, 9.0), t, w_in - 12) for t in dedication]
            ded_h = sum(st.size * 1.45 for st in dst) + 14
            yy = bot - ded_h + 4
            divider(p, mid, yy, 24, LINE)
            yy += 6
            for t, st in zip(dedication, dst):
                yy += st.size * 1.45
                text_c(p, mid, yy, t, st, "#111111")
        ops, y, last = [], 0.0, 0.0
        for it in items:
            if it[0] == "shaded":
                size = last * it[3] if len(it) > 3 else it[2]
                st = Style(TITLE_FONT, size, True)
                r = text_path(0, 0, it[1], st).boundingRect()
                last = size * min(1.0, (w_in - 6) / r.width())
                st = Style(TITLE_FONT, last, True)
                y += st.size * (0.8 if not ops else 1.0)
                ops.append(("shaded", y, it[1], st))
                y += st.size * 0.25
            elif it[0] == "text":
                st = fit(Style(TITLE_FONT, it[2], True), it[1], w_in)
                y += st.size * 1.45
                ops.append(("text", y, it[1], st))
            elif it[0] == "gap":
                y += it[1]
            else:
                y += 18
                ops.append(("div", y - 4, None, None))
                y += 4
        avail = bot - ded_h - top
        y0 = top + max(0.0, (avail - y) / 2)
        for kind, yy, text, st in ops:
            if kind == "shaded":
                shaded(p, mid, y0 + yy, text, st, LINE, maxw=w_in - 6, shade=GREY["shade"], shadow=GREY["shadow"])
            elif kind == "text":
                text_c(p, mid, y0 + yy, text, st, "#111111")
            else:
                divider(p, mid, y0 + yy, 40, LINE)
        # the days in the cartouche
        cx, cy, rx, ry = VILNA["cartouche"]
        lines = ([(foot_title, 9.5, False)] if foot_title else []) + [(t, sz, True) for t, sz in foot_lines]
        sts = [fit(Style(TITLE_FONT if b else TEXT_FONT, sz, b), t, rx * s * 1.4) for t, sz, b in lines]
        tot = sum(st.size * 1.2 for st in sts)
        yy = Y(cy) - tot / 2
        for (t, _, _), st in zip(lines, sts):
            yy += st.size * 1.2
            text_c(p, X(cx), yy - st.size * 0.22, t, st, "#111111")
        p.restore()
    return paint
