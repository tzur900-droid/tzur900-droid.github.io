"""דיבורים שאינם במקומם. שתי שאלות: (1) האם הסדר אצלנו שונה מהסדר במקור; (2) איפה דיבור נסמך לפסקה, אבל מילותיו
נמצאות לפני הדיבור הקודם באותה פסקה, או רק בפסקה אחרת. העורך, יבמות "ולא מאכיל".
שימוש: python3 check_order.py <prep.pkl> <קובץ המקור של המפרש>"""
import difflib, pickle, re, sys
L = lambda s: re.sub("[^א-ת]", "", str(s))
N = lambda w: re.sub("[וי]", "", L(w)) or L(w)
SK = {N(x) for x in "וכו כו גמ מתני גרסי גרסינן פירוש כלומר תנו רבנן תנן".split()} | {""}
R, F, C = pickle.load(open(sys.argv[1], "rb"))[:3]
src = re.sub(r"<[^>]*>", "", open(sys.argv[2], encoding="utf-8").read())
sw = [L(x) for x in src.split() if L(x)]
pos = {}
for i in range(len(sw) - 4): pos.setdefault(tuple(sw[i:i + 5]), []).append(i)
last = -1; bad = lost = 0
for i, c in enumerate(C):
    t = [L(x[0]) for x in c["tokens"] if x[1] not in ("gem", "src", "star") and L(x[0])]
    p = next((min(pos[tuple(t[k:k + 5])], key=lambda q: abs(q - last)) - k for k in range(0, min(12, max(1, len(t) - 4))) if tuple(t[k:k + 5]) in pos), None)
    if p is None: lost += 1; continue
    if p < last: bad += 1; print("סדר שונה מהמקור:", i, " ".join(t[:8]))
    last = p
print("סך דיבורים", len(C), "| שונים מסדר המקור", bad, "| קצרים שלא נבדקו", lost)
same = lambda a, b: a == b or (len(a) > 3 and len(b) > 3 and (a[:-1] == b[:-1] or difflib.SequenceMatcher(None, a, b).ratio() > .8))
P = [[N(x[0]) for x in f["tokens"] if N(x[0])] for f in F]
def find(w, para):
    return [k for k in range(len(para)) if all(k + j < len(para) and same(w[j], para[k + j]) for j in range(len(w)))]
prev = (-1, -1); n = 0
for i, c in enumerate(C):
    dh = [N(x[0]) for x in c["tokens"] if x[1] == "dh"]
    if not dh: continue
    w = [x for x in dh if x not in SK][:3]
    if not w or c["para"] is None: continue
    h = find(w, P[c["para"]])
    if not h and len(w) > 2: h = find(w[:2], P[c["para"]])
    if not h:
        o = [q for q in range(max(0, c["para"] - 6), min(len(P), c["para"] + 7)) if find(w, P[q])]
        if o: n += 1; print("בפסקה אחרת:", i, c["daf"], c["para"], "→", o, " ".join(str(x[0]) for x in c["tokens"][:9]))
        continue
    if prev[0] == c["para"]:
        g = [k for k in h if k >= prev[1]]
        if not g: n += 1; print("לפני הקודם:", i, c["daf"], c["para"], " ".join(str(x[0]) for x in c["tokens"][:9])); continue
        prev = (c["para"], g[0])
    else: prev = (c["para"], h[0])
print("סך חשודים במקום", n)
