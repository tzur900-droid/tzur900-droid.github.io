"""דיבורים שנדפסו בעמוד אחר מהעמוד שבו מילותיהם ברי"ף, אחרי העימוד עצמו (העורך, יבמות "יוצאין בשן ועין", "ולא מאכיל").
שימוש: python3 check_pages.py <ספרייה> <prep.pkl> <מסכת>"""
import bisect, os, pickle, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
if __name__ == "__main__":
    root, prep, m = sys.argv[1:4]
    from perush import shas, shas_book
    shas_book._init(os.path.join(os.path.dirname(shas_book.__file__), "..", "fonts"))
    rosh, rif, comm, cn, al = pickle.load(open(prep, "rb"))
    src = {id(e): k for k, e in enumerate(comm)}
    shas.prepare_masechet = lambda *x, **k: (rosh, rif, comm, cn, [], [], al)
    shas.Book.layout_rosh = lambda self, units: []
    last, was = {}, shas.Book.layout_rif
    def keep(self, units):
        pages = was(self, units); last.update(book=self, pages=pages); return pages
    shas.Book.layout_rif = keep
    days, first = shas.day_plan(root)
    _p, rep, _i = shas.build_masechet(root, m, first[m], days[m], shas_book.B5, shas_book.SIZES)
    book, pages = last["book"], last["pages"]
    cs = [pg.get("cptr", 0) for pg in pages]
    W = [[w for w in (str(getattr(x, "text", "")) for l in pg["text"] for x in l.words) if w] for pg in pages]
    assert sum(map(len, W)) > 1000
    # העמודים שבהם הקטע של כל דיבור נדפס
    on = {}
    for q, pg in enumerate(pages):
        for l in pg["text"]:
            for ref in getattr(l, "refs", [l.unit.ref]): on.setdefault(ref, set()).add(q)
    n = far = no = 0; prev = -1
    ALL = [w.text for u in book.units for w in u.words]
    for e in book.comm:
        k, c0 = src[id(e)], e.get("c_start")
        s = " ".join(str(t[0]) for t in e["tokens"][:9])
        if k < prev: print("קדם לו דיבור מאוחר במקור:", k, "|", s)
        prev = max(prev, k)
        if c0 is None or not e.get("dh_len"): continue
        p = bisect.bisect_right(cs, c0) - 1; n += 1
        has = lambda q: 0 <= q < len(W) and (shas.dibbur_in(e, W[q] + (W[q + 1][:4] if q + 1 < len(W) else [])) or shas.dibbur_inflected(e, W[q]))
        if has(p): continue
        at = [d for d in (-1, 1, -2, 2, -3, 3) if has(p + d)]
        if not at:
            no += 1
            if on.get(e["para"]) and p not in on[e["para"]]: print("רחוק מהקטע:", p + 1, sorted(x - p for x in on[e["para"]]), "|", k, e["daf"], "|", s)
            continue
        far += 1
        # לשון הרי"ף במקומה: כמה מילים לפניה ואחריה בעמוד. מעט אחריה = היא חוצה את העמוד ואין טעות
        import difflib, re
        d = at[0]; Z = W[p + d]; h = lambda x: re.sub("[^א-ת]", "", str(x))
        D = [h(t[0]) for t in e["tokens"][:e["dh_len"]] if t[1] not in ("src", "gem") and h(t[0]) not in ("", "וכו", "כו", "גמ", "מתני")]
        best = max(range(len(Z)), key=lambda i: sum(difflib.SequenceMatcher(None, x, h(y)).ratio() for x, y in zip(D, Z[i:i + len(D)])) * (1 + i / 1e6))
        print(">> " if 0 > d and best + len(D) < len(Z) - 3 or d > 0 else "   ", " ".join(Z[best:best + len(D) + 2]), "||", end=" ")
        ca = e.get("_at") if e.get("_at") is not None else (book.c_at[book.comm.index(e)] if getattr(book, "c_at", None) else None)
        print("מקומו:", " ".join(ALL[max(0, ca - 2):ca + 5]) if ca is not None else "אין", "||", end=" ")
        print("[%d/%d]" % (best, len(Z)), end=" "); print("עמוד רי\"ף", p + 1, "הלשון ב", at, "הקטע שלו ב", sorted(x - p for x in on.get(e["para"], ())), "|", k, e["daf"], "|", s)
    # מה שהעימוד עצמו יודע: דיבור שמקומו נמצא, ונדפס בעמוד אחר; ודיבור שמקומו לא נמצא כלל
    for x in shas.check_layout(book, last["pages"] and [], pages):
        if x["kind"] == "dh_page": print("עימוד:", x["detail"])
    at_ = getattr(book, "c_at", None) or []
    print("בלי מקום ברי\"ף:", sum(a is None or a < 0 for a in at_), "מתוך", len(at_))
    # דיבור בלי מקום, ולשונו יכולה להיות משני צדי מעבר עמוד (לפי הדיבורים שלפניו ואחריו שנמצאו)
    RW = [w.text for u in book.units for w in u.words]
    bs = [pg.get("b", 0) for pg in pages]
    open_ = 0
    for i, (e, a) in enumerate(zip(book.comm, at_)):
        if a is not None: continue
        lo = next((x for x in reversed(at_[:i]) if x is not None), 0)
        hi = next((x for x in at_[i + 1:] if x is not None), len(RW) - 1)
        p0, p1 = bisect.bisect_right(bs, lo), bisect.bisect_right(bs, hi)
        if p1 <= p0: continue
        open_ += 1
        q = bisect.bisect_right(cs, e["c_start"]) - 1
        cut = bs[q] if q < p1 else bs[q - 1]
        print("פתוח:", src[id(e)], "עמוד", q + 1, "אפשר", p0 + 1, "-", p1 + 1, "|", " ".join(str(t[0]) for t in e["tokens"][:max(8, min(18, e.get("dh_len") or 0))]),
              "\n     רי\"ף:", " ".join(("‖ " if j in bs else "") + RW[j] for j in range(lo, min(hi + 1, len(RW)))) if hi - lo < 420 else " ".join(("‖ " if j in bs else "") + RW[j] for j in range(max(lo, cut - 200), min(hi, cut + 200))))
    print("פתוחים", open_)
    for r in rep:
        if "הועבר" in str(r): print("·", r)
    print(m, "דיבורים", n, "| הלשון בעמוד אחר", far, "| בלי לשון הרי\"ף בסביבה", no)
