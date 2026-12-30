"""Reading sheets for "the emphasis alone": python3 tools/mkread.py rashi.txt prep_X.pkl outdir masechet parts
Every comment, none left out: the whole text (#dibbur *Rashi's letters), the emphasis read alone (… = plain words skipped),
and the Rashi lines around it that share its words, in Rashi's order."""
import collections, os, pickle, re, sys
L = lambda s: re.sub("[^א-ת]", "", str(s))
N = lambda w: re.sub("[וי]", "", L(w)) or L(w)
rashi, prep, out, m, parts = sys.argv[1:5] + [int(sys.argv[5])]
_, rif, comm, name, _ = pickle.load(open(prep, "rb"))
R = []
for l in open(rashi, encoding="utf-8"):
    g = re.match(r"\(ע(\d+)\)", l)
    if g: R.append((int(g[1]), l.strip(), {N(x) for x in l.split()[1:] if L(x)}))
df = collections.Counter(x for r in R for x in r[2])
sheets = []
for i, c in enumerate(comm):
    full, alone, words, gap = [], [], [], False
    for k, t in enumerate(c["tokens"]):
        w, e = str(t[0]), t[1]
        if e in ("gem", "src", "star"): full.append(w); continue
        words.append(N(w))
        dh = e == "dh" or (e and k < c.get("dh_len", 0))
        full.append(("#" if dh else "*" if e else "") + w)
        if e:
            if gap and alone: alone.append("…")
            alone.append(w); gap = False
        else: gap = True
    if gap and alone: alone.append("…")
    am = rif[c["para"]].get("amud_n") if c.get("para") is not None else None
    ws = set(words)
    sc = sorted(((sum(1 / df[x] ** .6 for x in ws & r[2]) / (1 + (abs(r[0] - am) > 2 if am is not None else 0) * 1.5), j) for j, r in enumerate(R)), reverse=True)[:6]
    top = sorted({z for q, j in sc[:6] if q >= .45 * sc[0][0] for z in ((j - 1, j, j + 1) if q == sc[0][0] else (j,)) if 0 <= z < len(R)})
    sheets.append((len(words) + 10, f"[{i}] (ע{am})\nטקסט: {' '.join(full)}\nלבדה: {' '.join(alone) or '(אין הדגשה)'}\n" + "".join(f"  ר: {R[j][1]}\n" for j in top)))
tot = sum(s[0] for s in sheets); acc = 0; files = collections.defaultdict(list)
for n, s in sheets:
    files[min(parts, int(acc * parts / tot) + 1)].append(s); acc += n
os.makedirs(out, exist_ok=True)
for p, v in files.items():
    open(f"{out}/{m}_קריאה_{p:02d}.txt", "w", encoding="utf-8").write(f"# {m} – {name} – חלק {p}\n\n" + "\n".join(v))
print(m, len(comm), "דיבורים", {p: (len(v), sum(len(x) for x in v)) for p, v in files.items()})
