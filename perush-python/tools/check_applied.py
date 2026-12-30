"""בודק שכל הכרעת הדגשה (bold/plain) על המפרשים אכן נקלטה בהכנה, בכל מקום שבו עומד ההקשר שלה.

הכרעה שנרשמה ולא השפיעה (למשל כשאותו משפט עומד פעמיים) היא טעות שקטה; כאן היא מודפסת.
לא נמנים: מילות הדיבור המתחיל, ומילים שהכרעה אחרת קבעה בהן את ההפך.
שימוש: python3 tools/check_applied.py <מסכת> <prep.pkl>
"""
import os
import pickle
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from perush.shas import BOLD_REVIEW, decision_ctx, norm  # noqa: E402


def find(seq, want, start=0):
    for q in range(start, len(seq) - len(want) + 1):
        if seq[q:q + len(want)] == want:
            yield q


def main(masechet, path):
    comm = []
    for e in pickle.load(open(path, "rb"))[2]:
        t = [(norm(str(x[0])), x[1], k) for k, x in enumerate(e["tokens"]) if x[1] not in ("gem", "src")]
        comm.append(([x[0] for x in t], [x[1] for x in t], sum(x[2] < e.get("dh_len", 0) for x in t)))
    placed, lost = [], 0
    for line in open(BOLD_REVIEW, encoding="utf-8"):
        p = [x.strip() for x in line.split("|", 4)]
        if len(p) < 5 or p[0] != masechet or p[1] != "comm" or p[2] not in ("bold", "plain"):
            continue
        ww, cw = decision_ctx(p[3]), decision_ctx(p[4])
        off = next(find(cw, ww), None) if ww else None
        hits = [] if off is None else [(i, q + off) for i, (w, _t, _d) in enumerate(comm) if cw[0] in w for q in find(w, cw)]
        if not hits:   # שלוש הכרעות אבדו כך בשקט: "ל:: פרנסה. נדוניא:"
            lost += 1
            print("לא אותר |", line.strip()[:200])
        placed += [(i, a, a + len(ww), p) for i, a in hits]
    said = {}
    for i, a, b, p in placed:
        for k in range(a, b):
            said.setdefault((i, k), set()).add(p[2])
    bad = 0
    for i, a, b, p in placed:
        _w, types, dh = comm[i]
        wrong = [k for k in range(a, b) if k >= dh and len(said[i, k]) == 1 and
                 (types[k] in ("rashi", True) if p[2] == "plain" else types[k] is False)]
        if wrong:
            bad += 1
            print(f"{i} | {p[2]} | {p[3]} | {p[4][:130]}")
    print(f"מקומות שנבדקו {len(placed)}, לא נקלטו {bad}, הכרעות שהקשרן לא אותר במדויק {lost}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
