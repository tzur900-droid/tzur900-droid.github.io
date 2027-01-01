"""Every bold run of the commentary beside the Rashi lines nearest to it in the same pages.
python3 tools/read_bold.py <rashi.txt> <prep.pkl> [lowest share to hide, 1.01 = show all] > out.txt
[comment] share of the run's words that Rashi's line has | words before «run» words after / two best lines."""
import collections, math, pickle, re, sys
L = lambda s: re.sub("[^א-ת]", "", str(s))
def N(w):
    w = re.sub("[וי]", "", L(w)) or L(w)
    return re.sub("^[בדהכלמש](?=...)", "", w)
R = []
for l in open(sys.argv[1], encoding="utf-8"):
    g = re.match(r"\(ע(\d+)\)", l)
    if g: R.append((int(g[1]), {N(x) for x in l.split()[1:] if L(x)}, re.sub(r"^\(ע\d+\) ", "", l.strip())))
df = collections.Counter(x for r in R for x in r[1]); W = lambda x: 1 / (1 + math.log(1 + df[x]))
_, rif, comm, _, _ = pickle.load(open(sys.argv[2], "rb")); hide = float(sys.argv[3]) if len(sys.argv) > 3 else 1.01
for i, c in enumerate(comm):
    T = c["tokens"]; am = rif[c["para"]].get("amud_n") if c.get("para") is not None else None
    runs, cur = [], []
    for k, t in enumerate(T):
        if t[1] in ("gem", "src", "star") or not L(t[0]): continue
        b = (t[1] is True or t[1] == "rashi") and k >= c.get("dh_len", 0)
        if b: cur.append(k)
        elif cur: runs.append(cur); cur = []
    if cur: runs.append(cur)
    for r in runs:
        ws = {N(T[k][0]) for k in r}; tot = sum(map(W, ws)) or 1; sc = []
        for a, s, l in R:
            d = abs(a - am) if am is not None else 0
            v = sum(W(x) for x in ws & s) / tot
            if v: sc.append((v - (.02 * d if d < 7 else .25), v, a, l))
        sc.sort(reverse=True)
        if sc and sc[0][1] >= hide: continue
        tx = lambda a, b: " ".join(str(t[0]) for t in T[max(0, a):b])
        print(f"[{i}] {sc[0][1] if sc else 0:.2f} | {tx(r[0]-7, r[0])} «{tx(r[0], r[-1]+1)}» {tx(r[-1]+1, r[-1]+6)}")
        for _, v, a, l in sc[:2]:
            w = l.split(); f = [q for q, x in enumerate(w) if N(x) in ws]
            print(f"   ר{a}: " + ("" if f[0] < 9 else " ".join(w[:4]) + " … ") + " ".join(w[max(0, f[0]-8) if f[0] >= 9 else 0:f[-1]+8][:70]))
