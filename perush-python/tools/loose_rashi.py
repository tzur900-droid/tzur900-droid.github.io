"""מוצא רצפים בכתב רש"י שרוב מילותיהם אינן בדיבור הקרוב ביותר ברש"י: ניסוח של המפרש שסומן כלשון רש"י.

המילים שאינן ברש"י מסומנות ב-*. הסריקה רק מציעה מקומות לקריאה.
שימוש: python3 tools/loose_rashi.py <prep.pkl> <קובץ רש"י> [סף]
"""
import pickle
import re
import sys
from collections import Counter
from math import log


def base(w):
    w = re.sub(r"[^א-ת'\"]", "", w).replace("''", '"')
    w = {"כו'": "", "וכו'": "", "וגו'": ""}.get(w, w)
    w = re.sub(r"[^א-ת]", "", w).translate(str.maketrans("ךםןףץ", "כמנפצ"))
    w = re.sub("[וי]", "", w)
    if len(w) > 3:
        w = re.sub(r"^[דהבלכמש]", "", w)
    return re.sub(r"[מנאה]$", "", w) if len(w) > 2 else w


def main(prep, rashi, limit=0.7):
    R = []
    for line in open(rashi, encoding="utf-8"):
        m = re.match(r"\(ע(\d+)\)\s*(.*)", line.strip())
        if m:
            R.append((int(m[1]), m[2], [x for x in map(base, m[2].split()) if x]))
    df = Counter(w for _p, _t, ws in R for w in set(ws))
    idf = lambda w: log(len(R) / (1 + df.get(w, 0)))
    where, n, total = {}, 0, 0
    for i, (_p, _t, ws) in enumerate(R):
        for w in set(ws):
            where.setdefault(w, []).append(i)
    comm = pickle.load(open(prep, "rb"))[2]
    items = []
    for k, e in enumerate(comm):
        t, run = e["tokens"], []
        dh = e.get("dh_len", 0)
        for i, x in enumerate(t + [["", False]]):
            if i >= dh and x[1] == "rashi":
                run.append(i)
            elif x[1] not in ("gem", "src") and run:
                items.append((k, t, run))
                run = []

    def best(ks, lo=0, hi=10 ** 9):
        sc = Counter()
        for w in set(ks):
            if df.get(w, 0) < len(R) / 8:
                for i in where.get(w, ()):
                    if lo <= R[i][0] <= hi:
                        sc[i] += idf(w)
        return sorted(sc, key=lambda i: -sc[i] / (1 + len(R[i][2]) / 60))[:3]

    def share(ks, tops):
        have = {w for i in tops for w in R[i][2]}
        return sum(w in have for w in ks) / len(ks), have

    anchors = []
    for k, t, r in items:
        ks = [w for w in (base(str(t[i][0])) for i in r) if w]
        if len(ks) >= 6:
            b = best(ks)[:1]
            if b and share(ks, b)[0] >= 0.85:
                anchors.append((k, R[b[0]][0]))
    for k, t, r in items:
        words = [(str(t[i][0]), base(str(t[i][0]))) for i in r]
        ks = [w for _x, w in words if w]
        total += 1
        if len(ks) < 3:
            continue
        near = sorted(anchors, key=lambda a: abs(a[0] - k))[:7]
        page = sorted(p for _k, p in near)[len(near) // 2]
        tops = best(ks, page - 3, page + 3)
        far = best(ks)[:1]
        s1, h1 = share(ks, tops) if tops else (0, set())
        s2, h2 = share(ks, far) if far else (0, set())
        if max(s1, s2) >= limit:
            continue
        n += 1
        b = " ".join(x if not w or w in h1 else "*" + x for x, w in words)
        pre = " ".join(str(x[0]) for x in t[max(0, r[0] - 5):r[0]])
        post = " ".join(str(x[0]) for x in t[r[-1] + 1:r[-1] + 4])
        print(f"{k}|{s1:.2f}|{pre} [[{b}]] {post}")
        for i in tops[:2]:
            print(f"    ע{R[i][0]} {R[i][1][:260]}")
    print("רצפים", total, "לקריאה", n)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 0.7)
