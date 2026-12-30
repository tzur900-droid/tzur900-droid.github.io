"""דיבורים שהעימוד לא מצא את לשונם ברי"ף (ולכן נדפסים רק לפי הסדר): python3 no_place.py <ספרייה> <prep.pkl> <מסכת>"""
import os, pickle, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if __name__ == "__main__":
    from perush import shas, shas_book
    root, prep, m = sys.argv[1:4]
    shas_book._init(os.path.join(os.path.dirname(shas_book.__file__), "..", "fonts"))
    rosh, rif, comm, cn, al = pickle.load(open(prep, "rb"))
    src = {id(e): k for k, e in enumerate(comm)}
    shas.prepare_masechet = lambda *x, **k: (rosh, rif, comm, cn, [], [], al)
    shas.Book.layout_rosh = lambda self, units: []
    class Stop(Exception): pass
    was = shas.Book.layout_rif
    def stop(self, units, *a, **k):
        # רק ההכנה (מקום הדיבורים), בלי העימוד עצמו
        b = shas.Book.rif_page
        def halt(*x, **y): raise Stop
        shas.Book.rif_page = halt
        stop.book = self
        try: return was(self, units, *a, **k)
        finally: shas.Book.rif_page = b
    shas.Book.layout_rif = stop
    days, first = shas.day_plan(root)
    try: shas.build_masechet(root, m, first[m], days[m], shas_book.B5, shas_book.SIZES)
    except Stop: pass
    book = stop.book
    n = 0
    for e, at in zip(book.comm, book.c_at):
        k = src[id(e)]
        if at is None:
            n += 1
            print(k, "|", e.get("para"), "|", e.get("dh_len"), "|", " ".join(str(t[0]) for t in e["tokens"][:max(4, min(12, e.get("dh_len") or 6))]))
    RW = [w.text for u in book.units for w in u.words]
    for i, q in getattr(book, "c_near", []):
        e = book.comm[i]
        print("נמצא:", src[id(e)], "|", " ".join(str(t[0]) for t in e["tokens"][:max(3, min(9, e.get("dh_len") or 0))]), "=>", " ".join(RW[max(0, q - 5):q + 1]) + " ‖ " + " ".join(RW[q + 1:q + 3]))
    print("סך", n, "מתוך", len(book.comm))
