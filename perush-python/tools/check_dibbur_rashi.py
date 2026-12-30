"""The bold dibbur swallowed the beginning of Rashi's comment (or stops inside Rashi's dibbur):
python3 tools/check_dibbur_rashi.py rashi.txt prep_X.pkl"""
import pickle, re, sys, collections

def nw(s):
    s = re.sub(r"[^א-ת]", "", str(s))
    return s.replace("ו", "").replace("י", "")

lines = [re.sub(r"^\(ע\d+\)\s*", "", l.strip()) for l in open(sys.argv[1], encoding="utf-8")]
idx = collections.defaultdict(list)
for l in lines:
    if " - " not in l:
        continue
    a, b = l.split(" - ", 1)
    A = [w for w in map(nw, a.split()) if w]
    B = [w for w in map(nw, b.split()) if w]
    if A and B:
        idx[A[0]].append((A, B, l)); idx[A[0][1:]].append((A, B, l))
rosh, rif, comm, name, al = pickle.load(open(sys.argv[2], "rb"))
rif_s = " " + " ".join(w for p in rif for w in (nw(t[0]) for t in p["tokens"] if t[1] not in ("gem", "src", "label", "star")) if w) + " "
for i, c in enumerate(comm):
    skip = ("gem", "src", "label", "star")
    dh = [w for w in (nw(t[0]) for t in c["tokens"][:c.get("dh_len") or 0] if t[1] not in skip) if w and w not in ("מתנ", "גמ")]
    if len(dh) < 2:
        continue
    for A, B, l in idx.get(dh[0], []) + idx.get(dh[0][1:], []):
        n = len(A)
        from difflib import SequenceMatcher as SM
        near = lambda x, y: x == y or SM(None, x, y).ratio() >= .74
        tail = dh[n:]
        if n < len(dh) and all(map(near, dh[:n], A)) and sum(any(near(x, y) for y in B[:len(tail) + 2]) for x in tail) >= .7 * len(tail) \
                and f" {' '.join(dh)} " not in rif_s:
            toks = c["tokens"]
            print(i, "|", " ".join(str(t[0]) for t in toks[:c["dh_len"]]), "|", " ".join(str(t[0]) for t in toks[c["dh_len"]:c["dh_len"] + 7]), "|| רש\"י:", l[:90])
            break
