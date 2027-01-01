"""The layout of a prepared masechet alone, without a build: the holes at the foot of the pages
(by part of the page's height) and the comments not on the page of their words.
    python3 tools/check_layout.py <library> <prep.pkl> <masechet>"""
import os, pickle, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if __name__ == "__main__":
    root, prep, m = sys.argv[1:4]
    from perush import shas, shas_book
    shas_book._init(os.path.join(os.path.dirname(shas_book.__file__), "..", "fonts"))
    rosh, rif, comm, cn, al = pickle.load(open(prep, "rb"))
    shas.prepare_masechet = lambda *x, **k: (rosh, rif, comm, cn, [], [], al)
    shas.Book.layout_rosh = lambda self, units: []
    last, was = {}, shas.Book.layout_rif
    def keep(self, units):
        pages = was(self, units); last.update(book=self, pages=pages); return pages
    shas.Book.layout_rif = keep
    days, first = shas.day_plan(root)
    t = time.time()
    shas.build_masechet(root, m, first[m], days[m], shas_book.B5, shas_book.SIZES)
    book, pages = last["book"], last["pages"]
    for n, pg in enumerate(pages[:-1]):
        bottom = max((l.y + l.h for l in list(pg["text"]) + [l for c in pg["cols"] for l in c]), default=0)
        if (book.H - bottom) / book.H > .1:
            print("חלל", n + 1, f"{(book.H - bottom) / book.H:.0%}", flush=True)
    for x in shas.check_layout(book, [], pages):
        if x["kind"] != "hole":
            print(x["kind"], x["page"], x["detail"])
    print(m, len(pages), "עמודים", round(time.time() - t), "שניות")
