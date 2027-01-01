"""כל דיבור של המפרש נדפס בעמוד שבו מילותיו ברי"ף? נבדק בקובץ המודפס עצמו ולא בעימוד מדומה.
שימוש: python3 check_pdf_pages.py <pdf> <prep.pkl> <עמוד PDF ראשון של הרי"ף> <אחרון>"""
import collections, difflib, pickle, re, sys
import fitz
h = lambda s: re.sub("[^א-ת]", "", str(s))
BIG_ = [10.5]
def words(page):
    """(מילות הרי"ף, מילות המפרש) לפי גודל האות, שורה שורה מימין לשמאל"""
    R = {0: [], 1: []}
    rows = collections.defaultdict(list)
    for b in page.get_text("rawdict")["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                for c in s["chars"]:
                    if c["c"].isspace(): continue   # (מקום הרווח בקובץ אינו מדויק: לפי המרחק)
                    rows[round(c["origin"][1] * 2) / 2].append((c["origin"][0], c["bbox"][2] - c["bbox"][0], c["c"], s["size"]))
    R[2] = []                                       # (הטור השמאלי של המפרש, אחרי כל הימני)
    half = (min(r[0] for v in rows.values() if len(v) > 60 for r in v) + max(r[0] for v in rows.values() if len(v) > 60 for r in v)) / 2
    def put(w, x0):
        big = w[0][1] > BIG_[0]
        R[1 if big else (0 if x0 > half else 2)].append("".join(c for c, _ in w))
    for y in sorted(rows):
        if y < 62: continue
        w = []; last = x0 = None
        for x, wd, c, sz in sorted(rows[y], reverse=True):
            if last is not None and last - (x + wd) > 1.2:
                put(w, x0); w = []
            if not w: x0 = x + wd
            w.append((c, sz)); last = x
        if w: put(w, x0)
    R[0] += R[2]
    return [x for x in map(h, R[1]) if x], [x for x in map(h, R[0]) if x]
if __name__ == "__main__":
    pdf, prep, a, z = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    doc = fitz.open(pdf); comm = pickle.load(open(prep, "rb"))[2]
    sizes = collections.Counter()
    for p in range(a - 1, z):
        for b in doc[p].get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    if s["bbox"][1] > 62: sizes[round(s["size"], 1)] += len(s["text"])
    BIG_[0] = BIG = max(x for x, _ in sizes.most_common(4)) - .5   # (הרי"ף; הדיבור המתחיל קטן ממנו בנקודה)
    print("גדלים", sizes.most_common(6), "גבול", BIG)
    P = [words(doc[p]) for p in range(a - 1, z)]
    R = ["".join(r) for r, _c in P]; K = ["".join(c) for _r, c in P]   # (בלי רווחים: רווח צר נבלע בקובץ)
    def near(D, Z):
        """הדמיון הטוב ביותר של D לקטע ב-Z, ומקומו"""
        i = Z.find(D)
        if i >= 0: return 1, i
        b = (0, 0); g = D[:3], D[-3:], D[len(D) // 2 - 1:len(D) // 2 + 2]
        for o, x in zip((0, len(D) - 3, len(D) // 2 - 1), g):
            i = Z.find(x)
            while i >= 0:
                j = max(0, i - o); r = difflib.SequenceMatcher(None, D, Z[j:j + len(D)], False).ratio()
                if r > b[0]: b = r, j
                i = Z.find(x, i + 1)
        return b
    q = n = bad = miss = no = 0
    for k, e in enumerate(comm):
        t = "".join(h(x[0]) for x in e["tokens"])[:40]
        if not t: continue
        f = [(near(t, K[j] + K[j + 1][:40] if j + 1 < len(K) else K[j]), j) for j in range(max(0, q - 1), min(len(K), q + 4))]
        (r, i), j = max(f, key=lambda x: (round(x[0][0], 2), -x[1]))
        if r < .6: miss += 1; print("לא אותר:", k, e["daf"], t); continue
        if i >= len(K[j]) - 9 and j + 1 < len(K): j += 1           # (נפתח בראש העמוד הבא)
        q = max(q, j)
        D = [h(x[0]) for x in e["tokens"][:e.get("dh_len") or 0] if x[1] not in ("src", "gem")]
        while D and D[0] in ("מתני", "גמ", "פיסקא", "גמרא"): D.pop(0)
        D = "".join(D[:next((i for i, x in enumerate(D) if x in ("וכו", "כו", "וגו")), len(D))][:6])
        if len(D) < 5: continue                                  # (קצר מכדי להכריע)
        n += 1
        own = near(D, R[j] + (R[j + 1][:18] if j + 1 < len(R) else ""))
        if own[0] >= .74: continue
        o = max((round(near(D, R[j + d])[0], 2), -abs(d), d) for d in (-3, -2, -1, 1, 2, 3) if 0 <= j + d < len(R))
        if o[0] < .8: no += 1; continue
        z = near(D, R[j + o[2]])[1]; bad += 1
        print("עמוד", j + 1, "PDF", j + a, "| לשון ברי\"ף בעמוד", "%+d" % o[2], "מקום %d%%" % (100 * z / len(R[j + o[2]])), "|", k, e["daf"], " ".join(str(x[0]) for x in e["tokens"][:8]), "||", R[j + o[2]][max(0, z - 20):z + len(D) + 15])
    print("נבדקו", n, "חשודים", bad, "בלי לשון הרי\"ף בסביבה", no, "לא אותרו", miss)
