"""מילים מהדיבור של רש"י שנשארו רגילות סמוך לפני לשון רש"י שבמפרש, וחסרות לרצף ההדגשה.
הולדת הבדיקה: העורך, יבמות "צרתה חולצת" – "ולא מתיבמת" הוא המשך הדיבור של רש"י ונשאר רגיל.
שימוש: python3 check_bold_dibbur.py <רש"י> <prep.pkl> [מרחק=8]"""
import collections, pickle, re, sys
L = lambda s: re.sub("[^א-ת]", "", str(s))
N = lambda w: re.sub("[וי]", "", L(w)) or L(w)
G = int(sys.argv[3]) if len(sys.argv) > 3 else 8
R = [l.strip() for l in open(sys.argv[1], encoding="utf-8") if " - " in l]
sp = [re.sub(r"^\(ע\d+\)", "", l).split(" - ", 1) for l in R]
D = [[N(x) for x in a.split() if L(x)] for a, b in sp]
B = [{N(x) for x in b.split() if L(x)} for a, b in sp]
df = collections.Counter(x for w in B for x in w)
dd = collections.Counter(x for w in D for x in set(w))
idx = collections.defaultdict(set)
for j, w in enumerate(B):
    for x in w: idx[x].add(j)
n = 0; s = lambda z: " ".join(str(x[0]) for x in z)
for i, c in enumerate(pickle.load(open(sys.argv[2], "rb"))[2]):
    t = [x for x in c["tokens"] if x[1] not in ("gem", "src", "star") and L(x[0])]
    dh = {N(x[0]) for x in t if x[1] == "dh"}
    k = 0
    while k < len(t):
        if t[k][1] != "rashi" or not k or t[k - 1][1]: k += 1; continue
        e = k
        while e < len(t) and t[e][1] == "rashi": e += 1
        sc = collections.Counter()
        for x in {N(x[0]) for x in t[k:e]}:
            for j in idx.get(x, ()): sc[j] += df[x] ** -.5
        if sc:
            j = sc.most_common(1)[0][0]
            a = k
            while a and not t[a - 1][1] and k - a < G: a -= 1
            hit = [x for x in t[a:k] if N(x[0]) in D[j] and N(x[0]) not in dh and len(L(x[0])) > 2 and dd[N(x[0])] < 25]
            if hit:
                n += 1; print(i, "|", s(t[max(0, a - 3):a]), "«" + s(t[a:k]) + "»", s(t[k:min(e, k + 9)]), "\n   ר:", R[j][:170])
        k = e
print("סך", n)
