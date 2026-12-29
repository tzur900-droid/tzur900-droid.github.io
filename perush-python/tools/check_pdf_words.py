"""שלא נפלה מילה: הטקסט שב-PDF המוכן מול הטקסט שהוכן לעימוד (רא"ש, רי"ף, מפרש).

    python3 tools/check_pdf_words.py KEREK.pdf prep_א.pkl prep_ב.pkl ...

prep: (rosh, rif, comm, comm_name, al) כפי ש-shas.prepare_masechet מחזיר, לפי סדר הכרך.
כל אות במקור צריכה להימצא בקובץ בתוך רצף של עשר אותיות; מה שלא נמצא - נדפס עם הקשרו.
"""
import pickle
import re
import sys

import pymupdf

only = lambda w: re.sub(r"[^א-ת]", "", w)


def pdf_words(path):
    out = []
    for n, p in enumerate(pymupdf.open(path), 1):
        for b in p.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    out += [(only(w), n) for w in s["text"].split() if only(w)]
    return out


def source(paths):
    out = []
    for f in paths:
        with open(f, "rb") as h:
            rosh, rif, comm = pickle.load(h)[:3]
        for part, seqs in (("רי\"ף", [p["tokens"] for p in rif]), ("מפרש", [e["tokens"] for e in comm]),
                           ("רא\"ש", [p for x in rosh for p in x["paras"]])):
            for k, t in enumerate(seqs):
                ws = [only(w) for x in t if isinstance(x[0], str) for w in x[0].split() if only(w)]
                out.append((part, k, ws))
    return out


def main(pdf, preps, n=10):
    P, S = pdf_words(pdf), source(preps)
    flow, page = "".join(w for w, _ in P), []
    for w, k in P:
        page += [k] * len(w)
    grams = {flow[q:q + n] for q in range(len(flow) - n + 1)}
    print(f"בקובץ {len(flow)} אותיות, במקור {sum(len(w) for *_, ws in S for w in ws)}")
    bad = 0
    for part, k, ws in S:
        t = "".join(ws)
        # (where the page turns the run breaks, but each side of it is still found; the letters
        # of a word that fell out are in no run that is found)
        got = [False] * len(t)
        for q in range(max(1, len(t) - n + 1)):
            g = t[q:q + n]
            if g in grams or len(t) < n and g in flow:
                got[q:q + n] = [True] * len(g)
        at, miss = 0, []
        for i, w in enumerate(ws):
            if not all(got[at:at + len(w)]):
                miss.append(i)
            at += len(w)
        while miss:
            i = j = miss.pop(0)
            while miss and miss[0] == j + 1:
                j = miss.pop(0)
            bad += j - i + 1
            print(f"  {part} {k}: {' '.join(ws[max(0, i - 4):i])} «{' '.join(ws[i:j + 1])}» {' '.join(ws[j + 1:j + 5])}")
    print(f"מילים שלא נמצאו ברצף: {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
