"""Rif's wording in the Rosh cut in the middle: one to three plain words between two bold
stretches, or after a bold stretch, that the Rif has there too. python3 tools/check_rif_gaps.py prep_X.pkl"""
import collections, pickle, re, sys
nw = lambda s: re.sub("[וי]", "", re.sub(r"[^א-ת]", "", str(s)))
st = lambda w: w[1:] if len(w) > 3 and w[0] in "בדהכלמש" else w
skip = ("gem", "src", "label", "star")
rosh, rif, *_ = pickle.load(open(sys.argv[1], "rb"))
R = [str(t[0]) for p in rif for t in p["tokens"] if t[1] not in skip and nw(t[0])]
W = [st(nw(x)) for x in R]
two = collections.defaultdict(list)
for k in range(len(W) - 1):
    two[W[k], W[k + 1]].append(k)
for x in rosh:
    for p in x["paras"]:
        tk = [t for t in p if t[1] not in skip and nw(t[0])]
        b = [t[1] is True for t in tk]
        w = [st(nw(t[0])) for t in tk]
        k = 0
        while k < len(tk):
            if b[k]:
                k += 1
                continue
            e = k
            while e < len(tk) and not b[e]:
                e += 1
            if k >= 2 and b[k - 2]:
                for q in two.get((w[k - 2], w[k - 1]), []):
                    n = 0
                    while n < 12 and k + n < e and q + 2 + n < len(W) and W[q + 2 + n] == w[k + n]:
                        n += 1
                    closed = e < len(tk) and e - k <= 3 and any(W[q + 2 + d:q + 4 + d] == w[e:e + 2] for d in range(5))
                    if n >= 2 or n and closed:
                        print("פער" if closed else "המשך", x.get("perek"), x.get("siman"), "|", " ".join(str(t[0]) for t in tk[max(0, k - 6):k]), "‖",
                              " ".join(str(t[0]) for t in tk[k:min(e, k + 8)]), "‖", " ".join(str(t[0]) for t in tk[e:e + 3]) if e - k <= 8 else "",
                              "|| רי\"ף:", " ".join(R[q:q + 14]))
                        break
            k = e
