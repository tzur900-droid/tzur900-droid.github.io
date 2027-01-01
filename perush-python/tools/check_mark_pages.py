# Every siman of the Rosh by the page of the Rif its mark gives (or the mark before it, where
# none is printed): lists the simanim whose first words are in the Rif on another page.
#   DUMP_MARKS=<dir> python3 main.py ...   and then   python3 tools/check_mark_pages.py <dir> <masechet>...
# (by the Rif's own words only: the commentaries on the page say them again elsewhere)
import bisect, os, pickle, re, sys, textwrap
here = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(here, "../perush/shas.py"), encoding="utf-8").read()
code = textwrap.dedent(src[src.index('    last_head = [""]\n'):src.index('    if os.environ.get("DUMP_MARKS")')])
sys.path.insert(0, os.path.join(here, ".."))
from perush.shas import siman_places
letters_of = lambda ws: re.sub("[^א-ת]", "", "".join(ws))
for m in sys.argv[2:]:
    rosh, al, para_page, text, page_from, order = pickle.load(open(f"{sys.argv[1]}/marks_{m}.pkl", "rb"))
    g = dict(rosh=rosh, al=al, para_page=para_page, rif_letters=text, page_from=page_from, rif_pages=page_from,
             bisect=bisect, re=re, last_target=None, letters_of=letters_of,
             places=siman_places(m))
    exec(code, g)
    n = 0
    for i in order:
        t = g["words_page"](i, para_page.get(al[i]))
        if t is not None:
            g["last_target"] = t
        last = g["last_target"]
        if last is None:
            continue
        h = letters_of(x[0] for p in rosh[i]["paras"] for x in p if x[1] not in ("gem", "src", "star", "label"))[:20]
        lo, hi = page_from[max(0, last - 4)], page_from[last + 6] if last + 6 < len(page_from) else len(text)
        at, q = set(), text.find(h, lo, hi)
        while len(h) == 20 and q >= 0:
            at.add(bisect.bisect_right(page_from, q)); q = text.find(h, q + 1, hi)
        if at and last + 1 not in at:
            n += 1
            print(m, "סימן", i, "עמ'", last + 1, "המילים בעמ'", sorted(at), "|", " ".join(x[0] for p in rosh[i]["paras"] for x in p)[:90])
    print(m, len(order), "סימנים,", n, "לבדיקה")
