"""סוף ההדגשה: נשארו עד כמה מילים רגילות עד סוף הדיבור או המשפט, ולשון רש"י נקטעת לפני שנגמרה
(העורך, יבמות "אשכחן כהנת. דפסלי לה | עובד כוכבים ועבד").   python3 check_bold_end.py <רש"י> <prep.pkl> [עד=6]"""
import collections, pickle, re, sys
L = lambda s: re.sub("[^א-ת]", "", str(s))
N = lambda w: re.sub("[וי]", "", L(w)) or L(w)
G = int(sys.argv[3]) if len(sys.argv) > 3 else 6
R = [l.strip() for l in open(sys.argv[1], encoding="utf-8")]
W = [[N(x) for x in re.sub(r"^\(ע\d+\)", "", l).split() if L(x)] for l in R]
df = collections.Counter(x for w in W for x in set(w)); idx = collections.defaultdict(set)
for j, w in enumerate(W):
    for x in w: idx[x].add(j)
n = 0; s = lambda z: " ".join(str(x[0]) for x in z)
for i, c in enumerate(pickle.load(open(sys.argv[2], "rb"))[2]):
    t = [x for x in c["tokens"] if x[1] not in ("gem", "src", "star") and L(x[0])]
    k = 0
    while k < len(t):
        if t[k][1] != "rashi": k += 1; continue
        a = k
        while k < len(t) and t[k][1] == "rashi": k += 1
        if k >= len(t) or t[k][1] or re.search(r"[.:]$", str(t[k - 1][0])): continue
        e = k
        while e < len(t) and not t[e][1] and e - k < G and not re.search(r"[.:]$", str(t[e - 1][0]) if e > k else ""): e += 1
        if not (e == len(t) or re.search(r"[.:]$", str(t[e - 1][0]))): continue
        sc = collections.Counter()
        for x in {N(x[0]) for x in t[a:k]} | {N(x[0]) for x in t if x[1] == "dh"}:
            for j in idx.get(x, ()): sc[j] += df[x] ** -.5
        j = sc.most_common(1)[0][0] if sc else 0
        n += 1; r = R[j]; q = max(0, len(r) - 230)
        print(i, "|", s(t[max(a, k - 9):k]), "«" + s(t[k:e]) + "»", "\n   ר:", r if len(r) < 330 else r[:90] + " … " + r[q:])
print("סך", n)
