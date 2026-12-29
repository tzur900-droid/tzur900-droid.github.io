"""הפניות לגמרא שחסר בהן העמוד, "(ביצה טז)" -> "(ביצה טז:)", לפי לשון הגמרא בשני עמודי הדף.

    python3 tools/complete_amud.py LIB prep_<מסכת>.pkl מסכת  > שורות להחלטה (מה שלא הוכרע: "!!")
"""
import os
import pickle
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from perush import shas

only = lambda w: re.sub(r"[^א-ת]", "", w)
ALIAS = {'ע"ז': "עבודה זרה", 'ב"ק': "בבא קמא", 'ב"מ': "בבא מציעא", 'ב"ב': "בבא בתרא", 'ר"ה': "ראש השנה", "קדושין": "קידושין",
         'יו"ט': "ביצה", "ערובין": "עירובין", "נידה": "נדה", 'מו"ק': "מועד קטן", "מגלה": "מגילה"}
_cache = {}


def gemara(lib, m):
    if m not in _cache:
        d = {}
        for r, _, fs in os.walk(lib):
            if m + ".txt" in fs and "תלמוד בבלי" in r and "ראשונים" not in r:
                cur = None
                for l in open(os.path.join(r, m + ".txt"), encoding="utf-8"):
                    h = re.search(r"<h\d>\s*(?:דף )?([א-ת]+[.:])\s*</h\d>", l)
                    if h:
                        cur = h[1]
                    elif cur:
                        d.setdefault(cur, []).extend(only(w) for w in re.sub(r"<[^>]*>|\([^)]*\)", " ", l).split() if only(w))
        _cache[m] = d
    return _cache[m]


def main(lib, prep, m):
    rosh, rif, comm = pickle.load(open(prep, "rb"))[:3]
    for part, t in [("rif", p["tokens"]) for p in rif] + [("comm", e["tokens"]) for e in comm] + [("rosh", p) for x in rosh for p in x["paras"]]:
        for k, x in enumerate(t):
            g = re.fullmatch(r"\((?:([א-ת\"' ]+) )?([א-ת]{1,4})\)[.,:;]*", str(x[0])) if x[1] == "src" else None
            if not g:
                continue
            name = g[1]
            if name in (None, "לקמן", "לעיל"):
                prev = [str(y[0]) for y in t[max(0, k - 4):k]]
                name = next((n for w in prev[::-1] for n in list(shas.LAST_DAF) + list(ALIAS)
                             if re.fullmatch(r"[ובדמלשכ]{0,2}" + re.escape(n), w.strip(".,:"))), m)
            name = ALIAS.get(name, name)
            if name not in shas.LAST_DAF or not shas.daf_of(name, g[2]):
                continue
            G = gemara(lib, name)
            near = [only(str(y[0])) for y in t[max(0, k - 12):k + 18] if y[1] not in ("src", "gem")]
            two = {(a, b) for a, b in zip(near, near[1:]) if len(a + b) > 4}
            sc = {s: len(two & set(zip(G.get(g[2] + s, []), G.get(g[2] + s, [])[1:]))) for s in ".:"}
            ctx = " ".join(str(y[0]) for y in t[max(0, k - 4):k + 4])
            best = max(sc, key=sc.get)
            ok = sc[best] >= 2 and sc[best] >= 2 * min(sc.values()) + 1
            old = re.match(r"\([^)]*\)", str(x[0]))[0]
            print(f"{'' if ok else '!! '}{m} | {part} | typo | {old} | {old[:-1]}{best}) | {ctx}\n# {name} {g[2]}: התאמות {sc}")


main(*sys.argv[1:4])
