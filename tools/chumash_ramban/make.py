"""The Onkelos-Rashi-Ramban chumashim in the settings agreed with the user on Dec 15, 2026: a page of
12x17 cm, the text in Taamey Frank 12 (its regular weight only), the commentaries in Noto Serif Hebrew
7, the same leading on every page and the same columns on the two pages of a spread.

    python tools/chumash_ramban/make.py BOOK OUTDIR [--old]

Writes OUTDIR/BOOK.pdf and the project file it was laid out from. --old: without the special
haftarot at the end of the book (Bereshit then comes out page for page as the PDF of Dec 15)."""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "perush-python")
sys.path.insert(0, ROOT); os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QGuiApplication, QFontDatabase
app = QGuiApplication([])
from perush.textlayout import load_bundled_fonts
load_bundled_fonts(os.path.join(ROOT, "fonts"))
for f in ("TaameyFrankCLM-Medium.ttf",):
    QFontDatabase.addApplicationFont(os.path.join(HERE, f))
from perush.model import load_project
from perush.engine import Engine
from perush.checks import check, summary
from perush.render import export_pdf
from perush.titlepage import with_end_pages

SETTINGS = {"pageSize": "custom", "pageW": 120, "pageH": 170, "margin": 10, "gutter": 6, "bookMode": True,
            "mainFont": "Taamey Frank CLM", "mainSize": 12, "lineHeight": 1.3, "noteLineHeight": 1.2,
            "fixedLeading": True, "spreadSame": True, "minPages": True, "colGap": 3, "sectionGap": 1}
book, out = sys.argv[1], sys.argv[2]
old = "--old" in sys.argv
src = f"{ROOT}/projects/{book}/{book} - כל הספר.json"
d = json.load(open(src, encoding="utf-8"))
if old:
    L = d["main"].split("\n")
    d["main"] = "\n".join(L[:next(k for k, l in enumerate(L) if l.startswith("## הפטרות"))])
# the full name of the haftara of Shabbat Erev Rosh Chodesh is too long for the running head of a page this narrow
d["main"] = d["main"].replace("הפטרת שבת ערב ראש חודש (מחר חודש)", "הפטרת שבת ערב ראש חודש")
d.update(SETTINGS)
for c in d["comms"]:
    c["font"], c["size"] = "Noto Serif Hebrew", 7
os.makedirs(out, exist_ok=True)
pj = f"{out}/{book} - כל הספר סופי.json"
json.dump(d, open(pj, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
eng = Engine(load_project(pj)); pages = eng.run()
err, exc, warn = summary(check(eng, pages))
print(f"== {book}: {len(pages)} pages, errors {len(err)}, exceptions {len(exc)}, warnings {len(warn)}", flush=True)
export_pdf(with_end_pages(pages, eng.P), f"{out}/{book}.pdf", book)
