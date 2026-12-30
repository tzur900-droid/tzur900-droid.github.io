"""חשודים במסכת מוכנה, מסוגי הטעויות שעלו בקריאה - לעבור עליהם בעין.

    python3 tools/check_prep.py prep_<מסכת>.pkl [prep_אחר.pkl ...]    (המילון נבנה מכל הקבצים)

אות לועזית; סוגריים שלא נסגרו; מראה מקום בלי סוגריים ("דף כז"); הציון גם בעגולים וגם במרובעים;
שני שמות דומים צמודים ("רבה רבא"); מילים דבוקות; משפט שנכפל; נקודה אחרי מילה אחת; ר"ת שנשברו.
"""
import collections
import pickle
import re
import sys

only = lambda w: re.sub(r"[^א-ת]", "", w)
FINAL = "םןץףך"


def seqs(path):
    rosh, rif, comm = pickle.load(open(path, "rb"))[:3]
    for i, p in enumerate(rif):
        yield 'רי"ף', i, p["tokens"]
    for i, e in enumerate(comm):
        yield "מפרש", i, e["tokens"]
    for i, x in enumerate(rosh):
        for p in x["paras"]:
            yield 'רא"ש', i, p


def main(paths):
    voc = collections.Counter()
    data = {f: list(seqs(f)) for f in paths}
    for f in data:
        for *_, t in data[f]:
            voc.update(only(str(x[0])) for x in t if x[1] not in ("src", "gem"))
    f = paths[0]
    out = collections.defaultdict(list)
    for part, i, t in data[f]:
        w = [str(x[0]) for x in t]
        near = lambda k, a=4, b=5: f"{part} {i}: " + " ".join(w[max(0, k - a):k + b])
        s = " ".join(w)
        for x in re.finditer(r"[\[({]\s|\s[\])}]|\s[.,:;]+(?=\s|$)", s):
            out["רווח בתוך סוגריים או לפני נקודה"].append(f"{part} {i}: " + s[max(0, x.start() - 30):x.end() + 15])
        for a, b in ("()", "[]", "{}"):
            if s.count(a) != s.count(b):
                k = next((k for k, x in enumerate(w) if a in x or b in x), 0)
                out["סוגריים שלא נסגרו"].append(f"{near(k)}  ({s.count(a)}/{s.count(b)})")
        for k, x in enumerate(w):
            o = only(x)
            if re.search(r"[A-Za-z0-9]", x):
                out["אות לועזית או ספרה"].append(near(k))
            if o in ("דף", "בדף") and t[k][1] != "src":
                out["מראה מקום בלי סוגריים"].append(near(k))
            if k and t[k][1] == "gem":
                lab = x.strip("[].,: ")
                for q in range(max(0, k - 4), min(len(w), k + 5)):
                    if q != k and t[q][1] == "src" and re.search(r"[( ]%s[.:]\)" % re.escape(lab), w[q]):
                        out["ציון כפול"].append(near(min(k, q)))
            if k and t[k][1] not in ("src", "gem") and o and o != only(w[k - 1]):
                p = only(w[k - 1])
                if {p.lstrip("דלו"), o.lstrip("דלו")} == {"רבה", "רבא"} and w[k - 1][-1] not in ".:,":
                    out["שתי גרסאות צמודות"].append(near(k))
            if len(o) > 5 and voc[o] == 1 and '"' not in x and "'" not in x[:-1]:
                for q in range(2, len(o) - 1):
                    a, b = o[:q], o[q:]
                    if (a[-1] in FINAL and voc[a] > 3) or (voc[a] > 150 and voc[b] > 150 and len(a) > 2 and len(b) > 2):
                        out["מילים דבוקות"].append(f"{near(k)}  «{a}+{b}»")
                        break
        ws = [only(x) for x in w]
        seen = {}
        k = 0
        while k + 7 <= len(ws):
            g = tuple(ws[k:k + 7])
            if g in seen and k - seen[g] < 13 and all(g):
                out["משפט שנכפל"].append(near(k, 2, 8))
                k += 7
                continue
            seen[g] = k
            k += 1
    for kind, l in out.items():
        print(f"\n== {kind}: {len(l)}")
        print("\n".join(l))


main(sys.argv[1:])
