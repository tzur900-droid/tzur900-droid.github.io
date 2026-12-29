"""A misprint "fixed" though its words stand in a source: Rashi, the Rif or the gemara.

ולחברך ולחברורך (Ketubot 65a) was made ולחברותך: the word is rare, but so it stands in the gemara
and in Rashi's dibbur there. So every fix is asked: do the words as they stood, with a word beside
them, stand in another text of the same masechet? If so the fix is shown, to be judged by eye.
A single rare word (up to 6 times in the sources) is asked of alone as well.
usage: python3 tools/typos_source.py <library dir (אוצריא)> [masechet ...]
"""
import os, re, sys
D = os.path.join(os.path.dirname(__file__), "..", "data")
FIN = str.maketrans("ךםןףץ", "כמנפצ")
KEEP = {c: c for c in "אבגדהוזחטיכלמנסעפצקרשתךםןףץ"}
class _T(dict):
    def __missing__(s, k): s[k] = " " if chr(k) in " \t\n-–־*#<>" else None; return s[k]
TR = _T({ord(c): c for c in KEEP})
words = lambda t: re.sub(r"<[^>]*>", " ", t).translate(TR).translate(FIN).split()
SRC = {"גמרא": "{m}.txt", "רש\"י": "רשי על {m}.txt", "תוספות": "תוספות על {m}.txt", "רי\"ף": "ריף על {m}.txt", "ריטב\"א": "ריטבא על {m}.txt"}
def texts(m):
    want, out = {v.format(m=m): k for k, v in SRC.items()}, {}
    for d, _, fs in os.walk(os.path.join(sys.argv[1], "תלמוד בבלי"), followlinks=True):
        for f in fs:
            if f in want and want[f] not in out:
                out[want[f]] = " " + " ".join(words(open(os.path.join(d, f), encoding="utf-8").read())) + " "
    print("#", m, "מקורות:", {k: len(v) for k, v in out.items()})
    return out
T, n = {}, 0
for l in open(f"{D}/typos_review.txt", encoding="utf-8"):
    p = [x.strip() for x in l.split("|")]
    if l.startswith("#") or len(p) < 6 or (sys.argv[2:] and p[0] not in sys.argv[2:]): continue
    m, part, _, was, now, ctx = p[:6]
    a, b, c = words(was), words(now), words(ctx)
    if not a or "".join(a) == "".join(b): continue
    if m not in T: T[m] = texts(m)
    i = next((i for i in range(len(c)) if c[i:i + len(a)] == a), None)
    q = [] if i is None else [" ".join(c[i - 1:i + len(a)])] * (i > 0) + [" ".join(c[i:i + len(a) + 1])] * (i + len(a) < len(c))
    hits = [f"{k}: {x}" for k, v in T[m].items() for x in dict.fromkeys(q) if f" {x} " in v]
    if not hits:
        one = " " + " ".join(a) + " "
        hits = [f"{k}: {one.strip()} ({v.count(one)})" for k, v in T[m].items() if 0 < v.count(one) <= 6]
    if hits:
        n += 1; print(f"{m} | {part} | {was} -> {now} | {ctx} || " + "; ".join(hits))
print(n, "תיקונים שלשונם הקודמת נמצאת במקור")
