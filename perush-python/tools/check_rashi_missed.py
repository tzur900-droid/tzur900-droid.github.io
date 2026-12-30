"""Stretches of a commentator printed plain that are Rashi's comment slightly reworded.
python3 tools/check_rashi_missed.py rashi.txt prep_X.pkl [min words]"""
import collections, difflib, math, pickle, re, sys

nw = lambda s: re.sub("[וי]", "", re.sub(r"[^א-ת]", "", str(s)))
st = lambda w: re.sub("^[בדהכלמש]{1,2}(?=..)", "", w)
rosh, rif, comm, name, al = pickle.load(open(sys.argv[2], "rb"))
least = int(sys.argv[3]) if len(sys.argv) > 3 else 6
R = []
for l in open(sys.argv[1], encoding="utf-8"):
    l = re.sub(r"^\(ע\d+\)\s*", "", l.strip())
    body = l.split(" - ", 1)[-1]
    R.append(([st(nw(x)) for x in body.split() if nw(x)], l))
df = collections.Counter(x for w, _ in R for x in set(w))
idf = lambda x: math.log(len(R) / (1 + df[x])) if len(x) > 1 else 0
inv = collections.defaultdict(set)
for j, (w, _) in enumerate(R):
    for x in set(w):
        if df[x] < 120:
            inv[x].add(j)
rw = [st(nw(x[0])) for k in rif for x in k["tokens"]] if rif and isinstance(rif[0], dict) else []
rifs = set(zip(rw, rw[1:]))
out = []
for i, c in enumerate(comm):
    tk = [t for t in c["tokens"][c.get("dh_len") or 0:] if t[1] not in ("gem", "src", "label", "star")]
    k = 0
    while k < len(tk):
        if tk[k][1] is not False:
            k += 1
            continue
        e = k
        while e < len(tk) and tk[e][1] is False:
            e += 1
        run = [st(nw(t[0])) for t in tk[k:e]]
        votes = collections.Counter()
        for x in set(run):
            for j in inv.get(x, ()):
                votes[j] += idf(x)
        for j, v in votes.most_common(4):
            w = R[j][0]
            sm = difflib.SequenceMatcher(None, w, run, autojunk=False)
            bl = [b for b in sm.get_matching_blocks() if b.size]
            n = sum(b.size for b in bl)
            if n < least - 1:
                continue
            a, z = bl[0].b, bl[-1].b + bl[-1].size
            ra, rz = bl[0].a, bl[-1].a + bl[-1].size
            if n / max(z - a, rz - ra) < .55:
                continue
            seg = run[a:z]
            inrif = sum((p, q) in rifs for p, q in zip(seg, seg[1:])) / max(1, len(seg) - 1)
            out.append((inrif > .5, -sum(idf(x) for b in bl for x in run[b.b:b.b + b.size]), i,
                        " ".join(str(t[0]) for t in tk[k + a:k + z]), R[j][1]))
            break
        k = e
for g, s, i, t, r in sorted(out):
    print("לשון הרי\"ף" if g else "רש\"י", i, round(-s), "|", t[:260], "|| רש\"י:", r[:260])
