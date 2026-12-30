"""A dibbur hamatchil hidden inside a comment (the digital text runs it on after the one before):
words of the Rif at hand that end with a stop, unmarked, after them the explanation.
python3 tools/check_hidden_dibbur.py rashi.txt prep_X.pkl"""
import pickle, re, sys

def nw(s):
    s = re.sub(r"[^א-ת]", "", str(s))
    return re.sub("[וי]", "", s)

dibs = set()
for l in open(sys.argv[1], encoding="utf-8"):
    l = re.sub(r"^\(ע\d+\)\s*", "", l.strip())
    if " - " in l:
        dibs.add(" ".join(w for w in map(nw, l.split(" - ")[0].split()) if w))
rosh, rif, comm, name, al = pickle.load(open(sys.argv[2], "rb"))
skip = ("gem", "src", "label", "star")
P = [[w for w in (nw(t[0]) for t in p["tokens"] if t[1] not in skip) if w] for p in rif]
# marks of the source: words given bold there are known already
for i, c in enumerate(comm):
    tk = [t for t in c["tokens"] if t[1] not in skip]
    j = c.get("para") or 0
    near = " " + " ".join(w for p in P[max(0, j - 1):j + 4] for w in p) + " "
    dl = len([t for t in c["tokens"][:c.get("dh_len") or 0] if t[1] not in skip])
    for k in range(dl + 2, len(tk) - 2):
        if not re.search(r"[א-ת]{1,}['\"]?[א-ת]?\.$", str(tk[k][0])) or tk[k][1] == "dh":
            continue
        a = k
        while a > dl and tk[a - 1][1] != "dh" and not (a < k and re.search(r"[.:]$", str(tk[a - 1][0]))) \
                and f" {' '.join(nw(t[0]) for t in tk[a - 1:k + 1])} " in near:
            a -= 1
        if f" {nw(tk[k][0])} " not in near:
            continue
        ws = [nw(t[0]) for t in tk[a:k + 1]]
        n = len(ws)
        stop = bool(re.search(r"[.:]$", str(tk[a - 1][0])))
        r = " ".join(ws) in dibs
        if (stop and (n >= 3 or (r and n >= 2))) or (not stop and (n >= 6 or (r and n >= 3))):
            print(i, "אחרי נקודה" if stop else "דבוק", "רש\"י" if r else "-", "|", " ".join(str(t[0]) for t in tk[max(0, a - 4):a]), "[[", " ".join(str(t[0]) for t in tk[a:k + 1]), "]]", " ".join(str(t[0]) for t in tk[k + 1:k + 6]))
