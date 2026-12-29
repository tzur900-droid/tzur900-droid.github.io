#!/usr/bin/env python3
"""חילופי אותיות דומות שיצרו מילה קיימת ("המחוכרין" במקום "המחוברין"), ומילים שנדבקו.
כל מילה נבדקת לפי שכנותיה: אם היא לא באה לידן בשום מקום בש"ס, ומילה הנבדלת ממנה באות אחת
באה לידן שוב ושוב - היא נרשמת לבדיקה מול הצילום. אינו משנה דבר.
שימוש: check_letters.py <lib> <prep.pkl> ..."""
import os, pickle, re, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from perush.shas import shas_counts, FINAL

PAIRS = ["בכ", "דר", "הח", "חת", "הת", "וז", "ןו", "םס", "מט", "גנ", "עצ", "פכ", "כנ", "בנ", "ךד", "ךר", "זן", "סמ", "יו", "דך"]
SWAP = {}
for a, b in PAIRS:
    SWAP.setdefault(a, set()).add(b)
    SWAP.setdefault(b, set()).add(a)


def core(t):
    return "".join(re.findall(r"[א-ת]", str(t)))


def parts(p):
    for x in p[0]:
        for q in x["paras"]:
            yield "rosh", q
    for x in p[1]:
        yield "rif", x["tokens"]
    for x in p[2]:
        yield "comm", x["tokens"]


def check(p, counts):
    one, two = counts
    for part, toks in parts(p):
        ws = [t for t in toks if t[1] not in ("gem", "src", "star") and core(t[0])]
        c = [core(t[0]) for t in ws]
        for k in range(len(c)):
            w = c[k]
            if len(w) < 3 or re.search(r"['\"׳״]", str(ws[k][0])):
                continue
            l, r = c[k - 1] if k else "", c[k + 1] if k + 1 < len(c) else ""
            if two[(l, w)] or two[(w, r)]:
                continue
            best = None
            for i, ch in enumerate(w):
                for s in SWAP.get(ch, ()):
                    if ch in "יו" and s in "יו":
                        continue
                    v = w[:i] + s + w[i + 1:]
                    a, b = two[(l, v)], two[(v, r)]
                    if (a >= 2 and b >= 2 or max(a, b) >= 6) and one[v] > 3 * one[w]:
                        if best is None or a + b > best[0]:
                            best = (a + b, v, "אות")
            # (two words glued, however common the glued form)
            for i in range(2, len(w) - 1):
                a, b = w[:i], w[i:]
                a = a[:-1] + FINAL.get(a[-1], a[-1])
                if one[w] <= 4 and two[(a, b)] >= 2 and (two[(l, a)] >= 2 or two[(b, r)] >= 2) and one[a] >= 30 and one[b] >= 30:
                    if best is None or two[(a, b)] > best[0]:
                        best = (two[(a, b)], a + " " + b, "דבוק")
            if best:
                yield part, best[2], w, best[1], best[0], one[w], " ".join(str(t[0]) for t in ws[max(0, k - 5):k + 6])


if __name__ == "__main__":
    counts = shas_counts(sys.argv[1])
    for f in sys.argv[2:]:
        for x in check(pickle.load(open(f, "rb")), counts):
            print(os.path.basename(f)[5:-4], *x, sep=" | ")
