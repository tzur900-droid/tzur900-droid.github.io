"""The emphasis read as a reader reads it: every place where Rashi's letters begin or stop in
the middle of a sentence, that does not read well:
  תלוי  – the letters stop at a word that cannot end a phrase ("מתרומת בית | אביה")
  פתח   – they begin in the middle of a phrase (the plain word before cannot stand alone)
  אי    – one or two words alone between plain ones, or plain alone between Rashi's
python3 tools/check_bold_reading.py prep_X.pkl [comm|rosh]"""
import pickle, re, sys
n = lambda s: re.sub(r"[^א-ת\"']", "", str(s))
skip = ("gem", "src", "label", "star")
HANG = set("בית בת בן בני אשת של את על כל לא אם מן אין דלא ולא הוא היא דאין שלא שאין אלא עד או בין לפי מפני משום דמשום כגון לשון דין בלא שום ידי אחר לאחר קודם אי ואי ואם דאם דאי כי דכי וכי מה מאי הרי שהרי והרי זה זו אף ואף גם יש ויש דיש בכל לכל מכל וכל דכל עם אצל תחת כדי מחמת אע\"פ אע\"ג דאע\"ג ואע\"ג אבל דהא והא הא נמי רבי ר' רב דרב דרבי ב' ג' שתי שני שלש כמו כדין אשה שם".split())
rosh, rif, comm, *_ = pickle.load(open(sys.argv[1], "rb"))
part = sys.argv[2] if len(sys.argv) > 2 else "comm"
mark = "rashi" if part == "comm" else True
seqs = [(i, c["tokens"], c.get("dh_len") or 0) for i, c in enumerate(comm)] if part == "comm" else \
       [(f'{x["perek"]}/{k}', p, 0) for x in rosh for k, p in enumerate(x["paras"])]
tot = 0
for i, toks, dl in seqs:
    tk = [t for t in toks[dl:] if t[1] not in skip and n(t[0])]
    runs, k = [], 0
    while k < len(tk):
        e = k
        while e < len(tk) and (tk[e][1] == mark) == (tk[k][1] == mark):
            e += 1
        runs.append((k, e, tk[k][1] == mark)); k = e
    stop = lambda q: q < 0 or q >= len(tk) or re.search(r"[.:]$", str(tk[q][0]))
    for a, b, r in runs:
        tot += r
        w = " ".join(("*" if t[1] == mark else "") + str(t[0]) for t in tk[max(0, a - 6):b][-14:])
        nx = " ".join(("*" if t[1] == mark else "") + str(t[0]) for t in tk[b:b + 7])
        why = None
        if b < len(tk) and not stop(b - 1):
            last = n(tk[b - 1][0])
            if last in HANG:
                why = "תלוי" if r else "פתח"
        if not why and b - a <= 2 and not stop(a - 1) and not stop(b - 1):
            why = "אי" if r else "אי-רגיל"
        if why:
            print(why, i, "|", w, "‖", nx)
print("סך קטעים", tot, file=sys.stderr)
