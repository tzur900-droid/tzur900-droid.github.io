"""A condensed cut of a font: every glyph and its advance narrowed to f of its width, its
height as it was (for a text font that takes too much room).
    python3 tools/condense_font.py IN.ttf OUT.ttf "Family Name" f"""
import sys

from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont


def condense(src, dst, family, f):
    font = TTFont(src)
    gs = font.getGlyphSet()
    glyf = font["glyf"]
    order = font.getGlyphOrder()
    new = {}
    for name in order:
        g = glyf[name]
        if g.isComposite():
            continue
        pen = TTGlyphPen(gs)
        gs[name].draw(TransformPen(pen, (f, 0, 0, 1, 0, 0)))
        new[name] = pen.glyph()
    for name, g in new.items():
        glyf[name] = g
    for name in order:
        g = glyf[name]
        if g.isComposite():
            for c in g.components:
                c.x = round(c.x * f)
        g.recalcBounds(glyf)
        adv, lsb = font["hmtx"][name]
        font["hmtx"][name] = (round(adv * f), getattr(g, "xMin", round(lsb * f)))
    for t in ("fpgm", "prep", "cvt ", "hdmx", "LTSH", "VDMX", "kern", "GPOS"):
        if t in font:
            del font[t]
    from fontTools.ttLib.tables import ttProgram
    for name in order:
        g = glyf[name]
        if g.numberOfContours and not g.isComposite():
            g.program = ttProgram.Program()
            g.program.fromBytecode(b"")
    style = "Bold" if "Bold" in src else "Regular"
    for rec in font["name"].names:
        if rec.nameID in (1, 16):
            rec.string = family
        elif rec.nameID == 4:
            rec.string = f"{family} {style}"
        elif rec.nameID == 6:
            rec.string = f"{family.replace(' ', '')}-{style}"
    font.save(dst)


if __name__ == "__main__":
    condense(sys.argv[1], sys.argv[2], sys.argv[3], float(sys.argv[4]))
