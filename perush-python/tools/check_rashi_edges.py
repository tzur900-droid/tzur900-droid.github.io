"""Rashi's letters that stop (or begin) a word too early, in the middle of his phrase, and very
short pieces of his wording that open a sentence of the commentator's own.
python3 tools/check_rashi_edges.py rashi.txt prep_X.pkl"""
import pickle, re, sys, collections

def nw(s):
    s = re.sub(r"[^א-ת]", "", str(s))
    return re.sub("[וי]", "", s)
def st(w):
    return w[1:] if len(w) > 3 and w[0] in "בדהכלמש" else w

ents, inv = [], collections.defaultdict(set)
for l in open(sys.argv[1], encoding="utf-8"):
    l = re.sub(r"^\(ע\d+\)\s*", "", l.strip())
    w = [st(x) for x in map(nw, l.replace(" - ", " ").split()) if x]
    for x in set(w):
        inv[x].add(len(ents))
    ents.append((w, l))
rosh, rif, comm, name, al = pickle.load(open(sys.argv[2], "rb"))
skip = ("gem", "src", "label", "star")
for i, c in enumerate(comm):
    tk = [t for t in c["tokens"] if t[1] not in skip]
    dl = len([t for t in c["tokens"][:c.get("dh_len") or 0] if t[1] not in skip])
    k = dl
    while k < len(tk):
        if tk[k][1] != "rashi":
            k += 1
            continue
        e = k
        while e < len(tk) and tk[e][1] == "rashi":
            e += 1
        run = [st(nw(t[0])) for t in tk[k:e]]
        txt = lambda a, b: " ".join(str(t[0]) for t in tk[max(0, a):b])
        cand = collections.Counter(q for x in set(run) if len(x) > 1 for q in inv[x])
        best = [q for q, n in cand.most_common(6) if n >= min(3, len(set(run)))]
        def near(anchor, x, sign):
            for q in best:
                w = ents[q][0]
                for p, y in enumerate(w):
                    if y in anchor and len(y) > 1:
                        for d in (1, 2):
                            if 0 <= p + sign * d < len(w) and w[p + sign * d] == x:
                                return ents[q][1]
            return None
        if e < len(tk) and tk[e][1] is False and len(run) >= 3 and not re.search(r"[.:]$", str(tk[e - 1][0])):
            x = st(nw(tk[e][0]))
            r = near(run[-2:], x, 1) if len(x) >= 3 else None
            if r:
                print("סוף", i, "|", txt(e - 5, e), "‖", txt(e, e + 4), "|| רש\"י:", r[:230])
        if k > dl and tk[k - 1][1] is False and len(run) >= 3 and not re.search(r"[.:]$", str(tk[k - 1][0])):
            x = st(nw(tk[k - 1][0]))
            r = near(run[:2], x, -1) if len(x) >= 3 else None
            if r:
                print("התחלה", i, "|", txt(k - 4, k), "‖", txt(k, k + 5), "|| רש\"י:", r[:230])
        if len(run) <= 3 and e < len(tk) and tk[e][1] is False and not re.search(r"[.:]$", str(tk[e - 1][0])) and (k == dl or re.search(r"[.:]$", str(tk[k - 1][0]))):
            print("קטן", i, "|", txt(k - 3, k), "‖", txt(k, e), "‖", txt(e, e + 7))
        k = e
