"""Daf marks of the Rosh that run ahead of the next one: often a reference taken for a mark.
python3 tools/check_daf_order.py prep_X.pkl …"""
import pickle, re, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from perush import shas
for f in sys.argv[1:]:
    r = pickle.load(open(f, "rb"))
    m = os.path.basename(f)[5:-4]
    seq = []
    for a, x in enumerate(r[0]):
        for p in x["paras"]:
            for i, t in enumerate(p):
                if t[1] == "gem":
                    n = shas.gem_daf(re.sub(r"[\[\]]", "", str(t[0])).rstrip(",;"))
                    if n is not None:
                        seq.append((n, a, " ".join(str(y[0]) for y in p[max(0, i - 5):i + 4])))
    bad = [(seq[q - 1][0], seq[q], seq[q + 1][0]) for q in range(1, len(seq) - 1)
           if seq[q][0] > seq[q + 1][0] >= seq[q - 1][0]]
    print("==", m, "ציונים", len(seq), "חשודים", len(bad))
    for b in bad:
        print("  ", *b)
