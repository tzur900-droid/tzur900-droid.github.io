"""After the dibbur a few plain words and then Rashi's letters from the middle of a sentence: read alone, "והחרש. בתקנתא
דרבנן" does not join. Lists them, with the Rashi line the stretch is taken from.  python3 tools/check_bold_start.py rashi.txt prep_X.pkl [gap=14]"""
import collections, pickle, re, sys
L = lambda s: re.sub("[^א-ת]", "", str(s))
N = lambda w: re.sub("[וי]", "", L(w)) or L(w)
G = int(sys.argv[3]) if len(sys.argv) > 3 else 14
R = [l.strip() for l in open(sys.argv[1], encoding="utf-8")]
W = [[N(x) for x in re.sub(r"^\(ע\d+\)", "", l).split() if L(x)] for l in R]
df = collections.Counter(x for w in W for x in set(w))
n = 0
for i, c in enumerate(pickle.load(open(sys.argv[2], "rb"))[2]):
    t = [x for x in c["tokens"] if x[1] not in ("gem", "src", "star") and L(x[0])]
    k = 0
    while k < len(t) and (t[k][1] == "dh" or t[k][1] == "rashi"): k += 1
    a = k
    while k < len(t) and not t[k][1]: k += 1
    if not a or k >= len(t) or t[k][1] != "rashi" or k - a > G or re.search("[.:]$", str(t[k - 1][0])): continue
    if any(re.search('^(פרש|פירש|ופרש|ופירש|כתב|וכתב|ז"ל|כלומר|פירוש|פי)', str(x[0])) for x in t[max(a, k - 5):k]): continue
    e = k
    while e < len(t) and t[e][1] == "rashi": e += 1
    run = {N(x[0]) for x in t[k:e]}
    j = max(range(len(W)), key=lambda j: sum(1 / df[x] ** .5 for x in run & set(W[j])))
    n += 1; s = lambda z: " ".join(str(x[0]) for x in z)
    print(i, "|", s(t[max(0, a - 5):a]), "«" + s(t[a:k]) + "»", s(t[k:min(e, k + 14)]), "\n     ר:", R[j][:210])
print("סך", n)
