# The printed marks "רי"ף עמ'" one by one, for reading: the siman's opening words, and where
# the longest pieces of them are in the Rif.  python3 tools/show_marks.py <marks dir> <masechet> <page>...
import bisect, os, pickle, re, sys, textwrap
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(here, ".."))
from perush.shas import siman_places
src = open(os.path.join(here, "../perush/shas.py"), encoding="utf-8").read()
code = textwrap.dedent(src[src.index('    last_head = [""]\n'):src.index('    if os.environ.get("DUMP_MARKS")')])
L = lambda ws: re.sub("[^א-ת]", "", "".join(ws))
d, m, want = sys.argv[1], sys.argv[2], set(map(int, sys.argv[3:]))
rosh, al, pp, text, pf, order = pickle.load(open(f"{d}/marks_{m}.pkl", "rb"))
g = dict(rosh=rosh, al=al, para_page=pp, rif_letters=text, page_from=pf, rif_pages=pf, bisect=bisect, re=re,
         last_target=None, letters_of=L, places=siman_places(m))
exec(code, g)
for i in order:
    t = g["words_page"](i, pp.get(al[i]))
    if t is None or t == g["last_target"]:
        continue
    g["last_target"] = t
    if want and t + 1 not in want:
        continue
    h = L(x[0] for p in rosh[i]["paras"] for x in p if x[1] not in ("gem", "src", "star", "label"))[:300]
    lo, hi, c = pf[max(0, t - 6)], pf[t + 7] if t + 7 < len(pf) else len(text), {}
    for k in range(len(h) - 10):
        q = text.find(h[k:k + 11], lo, hi)
        while q >= 0:
            p = bisect.bisect_right(pf, q); c.setdefault(p, []).append(k); q = text.find(h[k:k + 11], q + 1, hi)
    print(f"\nסימן {i} ציון {t+1} (הסוגיה {pp.get(al[i], -1)+1}) | " + " ".join(x[0] for p in rosh[i]["paras"] for x in p)[:330])
    print("   ", {p: (len(v), min(v)) for p, v in sorted(c.items())})
