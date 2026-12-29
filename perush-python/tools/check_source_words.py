"""שלא נפלה ולא הוחלפה מילה בהכנה: קובצי המקור (הספרייה) מול הטקסט שהוכן לעימוד.

    python3 tools/check_source_words.py LIB מסכת prep.pkl

מילה של המקור, מחוץ לסוגריים, שאינה נמצאת בטקסט המוכן ברצף עם שכנותיה - נדפסת עם הקשרה,
ולצידה מה שבא במקומה. תיקוני הדפוס שנרשמו (data/typos*.txt) אינם נדפסים.
"""
import os
import pickle
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from perush import shas

only = lambda w: re.sub(r"[^א-ת]", "", w)
N = 9


def main(lib, m, prep):
    rosh, rif, comm = pickle.load(open(prep, "rb"))[:3]
    s = shas.sources(lib, m)
    D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
    known = set()
    for f in ("typos.txt", "typos_review.txt", "vilna.txt"):
        for l in open(os.path.join(D, f), encoding="utf-8"):
            for c in l.split("|")[1:5]:
                known |= {only(w) for w in c.split()}
    for part, src, seqs in (("רי\"ף", s["rif"], [p["tokens"] for p in rif]), ("מפרש", s["comm"], [e["tokens"] for e in comm]),
                            ("רא\"ש", s["rosh"], [p for x in rosh for p in x["paras"]])):
        if not src:
            continue
        flow = "".join(only(str(x[0])) for t in seqs for x in t if x[1] not in ("src", "gem"))
        body = [l for l in shas.read(src) if not re.match(r"\s*<h[1-6]", l)] if isinstance(shas.read(src), list) else \
            [l for l in shas.read(src).split("\n") if not re.match(r"\s*<h[1-6]", l)]
        raw = " ".join(re.sub(r"<[^>]*>", "", re.sub(r"</(?:p|h\d|div)>|<br[^>]*>", " ", l)) for l in body)
        raw = re.sub(r"[֑-ׇ]", "", raw)
        raw = re.sub(r"\([^()]{1,40}\)|\[(?:דף )?[^\[\] ]{1,5}\]", " ", raw)
        ws = [w for w in raw.split() if only(w)]
        t = "".join(only(w) for w in ws)
        grams = {flow[q:q + N] for q in range(len(flow) - N + 1)}
        got = bytearray(len(t))
        for q in range(len(t) - N + 1):
            if t[q:q + N] in grams:
                got[q:q + N] = b"\1" * N
        at, n = 0, 0
        for i, w in enumerate(ws):
            k = len(only(w))
            if not all(got[at:at + k]) and only(w) not in known:
                n += 1
                pre = "".join(only(x) for x in ws[max(0, i - 5):i])[-9:]
                q = flow.find(pre)
                print(f"{part}: {' '.join(ws[max(0, i - 4):i])} «{w}» {' '.join(ws[i + 1:i + 4])}  | {flow[q + len(pre):q + len(pre) + 14] if q >= 0 else '?'}")
            at += k
        print(f"== {m} {part}: {len(ws)} מילים במקור, {n} שלא נמצאו")


main(*sys.argv[1:4])
