"""The commentary against Rashi, comment by comment, for reading the bold on its own.
python3 tools/read_comm.py <rashi.txt> <prep.pkl> > out.txt
#dibbur «Rashi's letters» ^w a bold word Rashi has not there; _w a plain word of a row that Rashi has there.
Under each comment Rashi's lines that share its words (ר), each line once; * a line of a far page.
Long plain stretches with nothing of Rashi are cut (…)."""
import collections, pickle, re, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from perush.shas import near_word, lseq
L = lambda s: re.sub("[^א-ת]", "", str(s))
def N(w):
    w = re.sub("[וי]", "", L(w)) or L(w)
    return re.sub("^[בדהכלמש](?=...)", "", w)
R = []
for l in open(sys.argv[1], encoding="utf-8"):
    g = re.match(r"\(ע(\d+)\)", l)
    if g: R.append((int(g[1]), [x for x in l.split()[1:] if L(x)], re.sub(r"^\(ע\d+\) ", "", l.strip())))
RW = [[N(x) for x in r[1]] for r in R]
df = collections.Counter(x for r in RW for x in set(r)); at = collections.defaultdict(list)
for j, r in enumerate(RW):
    for q, x in enumerate(r): at[x].append((j, q))
_, rif, comm, name, _ = pickle.load(open(sys.argv[2], "rb"))
shown = {}
for i, c in enumerate(comm):
    T = c["tokens"]; am = rif[c["para"]].get("amud_n") if c.get("para") is not None else None
    idx = [k for k, t in enumerate(T) if t[1] not in ("gem", "src", "star") and L(t[0])]
    st = [N(T[k][0]) for k in idx]
    bold = [T[k][1] is True or T[k][1] == "rashi" for k in idx]
    dh = [T[k][1] in ("dh", "copen", "clab") or (bool(T[k][1]) and k < c.get("dh_len", 0)) for k in idx]
    best = [(0, None, None)] * len(st); hits = collections.Counter()
    for a in range(len(st)):
        if df[st[a]] > 1200: continue
        for j, q in at.get(st[a], []):
            far = am is not None and abs(R[j][0] - am) > 4
            if a and q and st[a - 1] == RW[j][q - 1]: continue
            x, y, got = a, q, []
            while x < len(st) and y < len(RW[j]):
                if st[x] == RW[j][y]: got.append((x, y)); x += 1; y += 1
                elif x + 1 < len(st) and y + 1 < len(RW[j]) and st[x + 1] == RW[j][y + 1]: x += 1; y += 1
                elif y + 1 < len(RW[j]) and st[x] == RW[j][y + 1]: y += 1
                elif x + 1 < len(st) and st[x + 1] == RW[j][y]: x += 1
                else: break
            w = sum(1 if df[st[x]] < 60 else .6 if df[st[x]] < 300 else .3 for x, _ in got) * (.55 if far else 1)
            for x, y in got:
                if w > best[x][0]: best[x] = (w, j, y)
    lines = set()
    for x in range(len(st)):
        w, j, y = best[x]
        if j is not None and not dh[x] and (w >= 1.2 if bold[x] else w >= 2.8): hits[j] += 1
    for j, n in hits.items():
        if n >= 3: lines.add(j)
    flag = [""] * len(st)
    for x in range(len(st)):
        if dh[x]: continue
        if bold[x]:
            js = {best[v][1] for v in range(max(0, x - 6), min(len(st), x + 7)) if best[v][0] >= 1.2}
            if best[x][0] < 1.2 and not any(near_word(a_, L(z)) or st[x] == N(z) for j in js if j is not None for z in R[j][1] for a_ in (lseq([T[idx[x]]])[0] or [""])): flag[x] = "^"
        elif best[x][0] >= 2.8: flag[x] = "_"
    keep = [False] * len(st)
    for x in range(len(st)):
        if dh[x] or bold[x] or flag[x]:
            p = 0 if dh[x] else 6
            for v in range(max(0, x - p), min(len(st), x + p + 1)): keep[v] = True
    for x in range(min(len(st), sum(dh) + 9)): keep[x] = True
    if len(st) < 30: keep = [True] * len(st)
    for x in range(max(0, len(st) - 4), len(st)): keep[x] = True
    out = []; cut = False; pb = False; pd = False
    pos = {k: x for x, k in enumerate(idx)}
    for k, t in enumerate(T):
        x = pos.get(k)
        if x is None:
            if t[1] in ("gem", "src") and out and not cut: out.append(str(t[0]))
            continue
        b = bold[x] and not dh[x]
        if b != pb: out.append("«" if b else "»"); pb = b
        if keep[x]: out.append(("#" if dh[x] and not pd else "") + flag[x] + str(t[0])); cut = False
        elif not cut: out.append("…"); cut = True
        if pd and not dh[x]: out.insert(len(out) - 1, "|")
        pd = dh[x]
    if pb: out.append("»")
    print(f"[{i}] ע{am} " + " ".join(out).replace("« ", "«").replace(" »", "»"))
    for j in sorted(lines):
        if j in shown and i - shown[j] < 25: continue
        shown[j] = i; w = R[j][2].split()
        ys = [best[x][2] for x in range(len(st)) if best[x][1] == j]
        lo, hi = max(0, min(ys) - 12), max(ys) + 16
        print("   ר" + ("*" if am is not None and abs(R[j][0] - am) > 4 else "") + f"{R[j][0]}: " + (" ".join(w[:lo and 5]) + " … " if lo else "") + " ".join(w[lo:hi]) + (" …" if hi < len(w) else ""))
