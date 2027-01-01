"""Where a dibbur hamatchil ends: python3 tools/check_dibbur_ends.py prep_X.pkl …
ארוך: the bold runs on past the Rif's words (into the comment itself; Rashi's dibbur is shorter).
קצר: words of the Rif go on, right after the bold, unmarked.
מילה: even one such word, in the passage of the Rif the comment stands at ("חוץ | מקליפי").
בלי: a comment whose opening words are the Rif's there, with no dibbur marked at all."""
import pickle, re, sys

def nw(s):
    s = re.sub(r"[^א-ת]", "", str(s))
    return s.replace("ו", "").replace("י", "")

def run(path):
    rosh, rif, comm, name, al = pickle.load(open(path, "rb"))
    words = [nw(t[0]) for p in rif for t in p["tokens"] if t[1] not in ("gem", "src", "label", "star")]
    rif_s = " " + " ".join(w for w in words if w) + " "
    grams = lambda ws: f" {' '.join(ws)} " in rif_s
    long_, short, one, none_ = [], [], [], []
    for i, c in enumerate(comm):
        skip = ("gem", "src", "label", "star")
        tk = [t for t in c["tokens"] if t[1] not in skip]
        n = c.get("dh_len") or 0
        k = len([t for t in c["tokens"][:n] if t[1] not in skip])
        j = 1 if tk and re.fullmatch(r"(מתני|גמ|גרסי|מתניתין|גמרא)['.:]*", str(tk[0][0])) else 0
        dh = [nw(t[0]) for t in tk[j:k]]
        dh = [w for w in dh if w and w not in ("כ", "כל")] if dh and dh[-1] in ("כ", "כל") else [w for w in dh if w]
        show = lambda n=9: " ".join(str(t[0]) for t in tk[:k]) + " | " + " ".join(str(t[0]) for t in tk[k:k + n])
        if len(dh) >= 3:
            m = len(dh)
            while m and not grams(dh[:m]):
                m -= 1
            if len(dh) - m >= 2:
                rest = max((q - p for p in range(m, len(dh)) for q in range(p + 1, len(dh) + 1) if grams(dh[p:q])), default=0)
                if rest < 2:
                    long_.append((i, m, show()))
        nxt = [nw(t[0]) for t in tk[k:k + 12]]
        if k - j <= 1 or (k and not re.search(r"[.:]$", str(tk[k - 1][0]))):
            m = 0
            while m < len(nxt) and nxt[m] and tk[k + m][1] not in (True, "dh") and grams(dh + nxt[:m + 1]):
                m += 1
            if m >= (2 if len(dh) >= 1 else 3):
                short.append((i, m, show()))
            elif c.get("para") is not None and tk:
                q = c["para"]
                near = " " + " ".join(w for w in (nw(t[0]) for p in rif[max(0, q - 1):q + 2] for t in p["tokens"] if t[1] not in skip) if w) + " "
                if dh and nxt and nxt[0] and tk[k][1] not in (True, "dh") and f" {' '.join(dh + nxt[:1])} " in near:
                    one.append((i, 1, show()))
                elif not k and nxt and nxt[0] and f" {nxt[0]} " in near:
                    none_.append((i, 0, show()))
    print(f"== {path.split('_')[-1]} ארוך {len(long_)} קצר {len(short)} מילה {len(one)} בלי {len(none_)}")
    for a, l in (("ארוך", long_), ("קצר", short), ("מילה", one), ("בלי", none_)):
        for x in l:
            print(a, *x)

for p in sys.argv[1:]:
    run(p)
