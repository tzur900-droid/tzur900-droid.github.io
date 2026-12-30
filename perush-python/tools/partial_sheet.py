"""דיבורים שמודגשים חלקית, לקריאה בעין מול רש"י: [מה שרגיל] בסוגריים זוויתיים, והקרובים ברש"י.
python3 partial_sheet.py <רש"י> <prep.pkl> [מ] [עד]"""
import collections, pickle, re, sys
L = lambda s: re.sub("[^א-ת]", "", str(s))
N = lambda w: re.sub("[וי]", "", L(w)) or L(w)
R = [l.strip() for l in open(sys.argv[1], encoding="utf-8")]
B = [re.sub(r"^\(ע\d+\)", "", l) for l in R]
G = [set(zip(w, w[1:])) | {(x,) for x in w} for w in ([N(x) for x in l.split() if L(x)] for l in B)]
df = collections.Counter(x for g in G for x in g); idx = collections.defaultdict(list)
for j, g in enumerate(G):
    for x in g: idx[x].append(j)
c = pickle.load(open(sys.argv[2], "rb"))[2]
a, b = (int(x) for x in sys.argv[3:5]) if len(sys.argv) > 4 else (0, len(c))
last = 0
for i in range(a, min(b, len(c))):
    e = c[i]; t = [x for x in e["tokens"] if x[1] not in ("gem", "star")]; n = e.get("dh_len") or 0
    k0 = next((k for k, x in enumerate(t) if not x[1] or x[1] == "rashi" and k >= n), 0)
    body = t[k0:]
    if not any(x[1] == "rashi" for x in body) or not any(not x[1] and L(x[0]) for x in body): continue
    out, k = "", 0; used = []
    while k < len(t):
        ty = t[k][1]; q = k
        while q < len(t) and (t[q][1] == ty or t[q][1] == "src"): q += 1
        w = [str(x[0]) for x in t[k:q] if x[1] != "src"]
        if ty == "rashi" or ty in ("dh", True):
            out += (" #" if ty != "rashi" else " ") + " ".join(w)
            if ty == "rashi": used.append([N(x) for x in w if L(x)])
        elif w: out += " ⟨" + (" ".join(w) if len(w) <= 26 else " ".join(w[:12]) + " …%d… " % (len(w) - 24) + " ".join(w[-12:])) + "⟩"
        k = max(q, k + 1)
    sc = collections.Counter(); head = [N(x[0]) for x in t[:max(n, 1)] if L(x[0])]
    for w in used + [head]:
        for x in set(zip(w, w[1:])) | {(y,) for y in w}:
            for j in idx.get(x, ()):
                sc[j] += (3 if len(x) == 2 else 1) / df[x] * (1.6 if last and abs(j - last) < 40 else 1)
    best = [j for j, s in sc.most_common(3)]
    if best: last = best[0]
    best = [j for j in best if sc[j] >= sc[best[0]] * .35]
    print(f"{i}{out}\n  " + "\n  ".join("ר " + re.sub(r"^\(ע\d+\) ?", "", R[j])[:330] for j in best))
