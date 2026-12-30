"""Plain stretches between two stretches of Rashi's letters in one comment which are Rashi's too, reworded or from
the dibbur beside: read alone, the emphasis then skips a step and says something else ("בת כהן פוסלה ... גזרה שמא").
python3 tools/check_bold_gap.py rashi.txt prep_X.pkl [share=0.5]"""
import collections, pickle, re, sys
L = lambda s: re.sub("[^א-ת]", "", str(s))
F = str.maketrans("םןץףך", "מנצפכ")
def N(w):
    w = L(w).translate(F); w = re.sub("^[ודשהבלכמ](?=...)", "", w); return re.sub("[ויא]", "", w) or w
share = float(sys.argv[3]) if len(sys.argv) > 3 else .5
R = [l.strip() for l in open(sys.argv[1], encoding="utf-8")]
A = [int((re.match(r"\(ע(\d+)\)", l) or [0, 0])[1]) for l in R]
W = [{N(x) for x in re.sub(r"^\(ע\d+\)", "", l).split() if L(x)} for l in R]
df = collections.Counter(x for w in W for x in w)
v = lambda x: 1 / (1 + df[x]) ** .4
n = 0
for i, c in enumerate(pickle.load(open(sys.argv[2], "rb"))[2]):
    t = [x for x in c["tokens"] if x[1] not in ("gem", "src", "star") and L(x[0])]
    runs, k = [], 0
    while k < len(t):
        e = k
        while e < len(t) and t[e][1] == t[k][1]: e += 1
        runs.append((k, e, t[k][1])); k = e
    ra = {N(x[0]) for x in t if x[1] in ("rashi", "dh")}
    if not any(r[2] == "rashi" for r in runs): continue
    j0 = max(range(len(R)), key=lambda j: sum(v(x) for x in ra & W[j]))
    near = [j for j in range(len(R)) if A[j] and abs(A[j] - A[j0]) <= 1]
    for q, (a, b, ty) in enumerate(runs):
        if ty or not 3 <= b - a <= 45 or q == 0: continue
        if not (runs[q - 1][2] in ("rashi", "dh") and q + 1 < len(runs) and runs[q + 1][2] == "rashi"): continue
        w = [N(x[0]) for x in t[a:b]]; tot = sum(v(x) for x in w)
        best = sorted(near, key=lambda j: -sum(v(x) for x in w if x in W[j]))[:2]
        cov = sum(v(x) for x in w if any(x in W[j] for j in best)) / tot
        if cov < share: continue
        n += 1
        s = lambda z: " ".join(str(x[0]) for x in z)
        print(f"{i} {cov:.2f} | {s(t[max(0, a - 9):a])} «{s(t[a:b])}» {s(t[b:b + 9])}")
        for j in best: print("     ר:", R[j][:330])
print("סך", n)
