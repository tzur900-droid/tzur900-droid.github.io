"""A lighter cut of a font: each glyph's outline drawn in by d units (of 1000), its strokes
thinner, its shape and its advance as they were. Used for the Rashi script of the commentary,
where the bold of Noto Rashi Hebrew is no heavier than its regular.
    python3 tools/thin_font.py IN.ttf OUT.ttf "Family Name" d"""
import sys

from fontTools.pens.basePen import BasePen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union


class Flatten(BasePen):
    """the contours of a glyph as lists of points, its curves in short straight lines."""
    def __init__(self, gs, steps=10):
        super().__init__(gs)
        self.contours, self.cur, self.steps = [], [], steps

    def _moveTo(self, p):
        self.cur = [p]

    def _lineTo(self, p):
        self.cur.append(p)

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur[-1]
        for k in range(1, self.steps + 1):
            t = k / self.steps
            u = 1 - t
            self.cur.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                             u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))

    def _qCurveToOne(self, p1, p2):
        p0 = self.cur[-1]
        for k in range(1, self.steps + 1):
            t = k / self.steps
            u = 1 - t
            self.cur.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                             u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))

    def _closePath(self):
        if len(self.cur) >= 3:
            self.contours.append(self.cur)
        self.cur = []

    _endPath = _closePath


def thin(src, dst, family, d):
    f = TTFont(src)
    gs = f.getGlyphSet()
    glyf = f["glyf"]
    for name in f.getGlyphOrder():
        g = glyf[name]
        if g.isComposite() or not g.numberOfContours:
            continue
        fp = Flatten(gs)
        gs[name].draw(fp)
        shape = None
        for c in fp.contours:
            poly = Polygon(c).buffer(0)
            shape = poly if shape is None else shape.symmetric_difference(poly)
        if shape is None or shape.is_empty:
            continue
        # (the thick strokes only: the hairlines of the script, thinner than 2d, would vanish;
        # they stay as they are, joined to the thinned strokes)
        eroded = shape.buffer(-d, join_style=1)
        thick = eroded.buffer(d + 1.0, join_style=1)
        thin_parts = shape.difference(thick)
        thinned = unary_union([eroded, thin_parts.buffer(0)]).buffer(0.3).buffer(-0.3).simplify(0.4)
        if thinned.is_empty:
            continue
        polys = [thinned] if thinned.geom_type == "Polygon" else list(thinned.geoms)
        pen = TTGlyphPen(gs)
        for poly in polys:
            poly = orient(poly, sign=-1.0)   # the outer contours clockwise, as TrueType has them
            for ring in [poly.exterior] + list(poly.interiors):
                pts = [(round(x), round(y)) for x, y in list(ring.coords)[:-1]]
                clean = [p for i, p in enumerate(pts) if p != pts[i - 1]]
                if len(clean) < 3:
                    continue
                pen.moveTo(clean[0])
                for p in clean[1:]:
                    pen.lineTo(p)
                pen.closePath()
        new = pen.glyph()
        new.recalcBounds(glyf)
        glyf[name] = new
        adv, _ = f["hmtx"][name]
        f["hmtx"][name] = (adv, getattr(new, "xMin", 0))
    for rec in f["name"].names:
        if rec.nameID in (1, 4, 16):
            rec.string = family
        elif rec.nameID == 6:
            rec.string = family.replace(" ", "")
        elif rec.nameID in (2, 17):
            rec.string = "Regular"
    for t in ("fpgm", "prep", "cvt ", "hdmx", "LTSH", "VDMX"):
        if t in f:
            del f[t]
    from fontTools.ttLib.tables import ttProgram
    for name in f.getGlyphOrder():
        g = glyf[name]
        if g.numberOfContours and not g.isComposite():
            g.program = ttProgram.Program()
            g.program.fromBytecode(b"")
    f.save(dst)


if __name__ == "__main__":
    thin(sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]))
