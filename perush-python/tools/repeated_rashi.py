"""מוצא לשון רש"י מודגשת שחוזרת על לשון רש"י שכבר הודגשה קודם באותו דיבור.

הכלל של העורך: חזרה של המפרש על לשון רש"י שכבר הביא – רגילה.
הסריקה רק מציעה מקומות לקריאה; היא אינה משנה הדגשות.
שימוש: python3 tools/repeated_rashi.py <prep.pkl>
"""
import pickle
import re
import sys


def norm(w):
    w = re.sub(r"[^א-ת]", "", w)
    return re.sub(r"^[דוהבלכמש](?=..)", "", w)


def runs(tokens):
    """רצפי רש"י; סוגריים של מראה מקום (gem/src) אינם מפסיקים רצף."""
    cur = []
    for i, t in enumerate(tokens):
        if t[1] == "rashi":
            cur.append(i)
        elif t[1] not in ("gem", "src") and cur:
            yield cur
            cur = []
    if cur:
        yield cur


def main(path):
    n = 0
    for k, e in enumerate(pickle.load(open(path, "rb"))[2]):
        t = e["tokens"]
        seen = set()
        for r in runs(t):
            words = [x for x in (norm(str(t[i][0])) for i in r) if x]
            if seen and len(words) >= 2:
                share = sum(x in seen for x in words) / len(words)
                if share >= 0.7:
                    n += 1
                    a = " ".join(str(x[0]) for x in t[max(0, r[0] - 7):r[0]])
                    b = " ".join(str(t[i][0]) for i in r)
                    c = " ".join(str(x[0]) for x in t[r[-1] + 1:r[-1] + 6])
                    print(f"{k} | {a} [[{b}]] {c}")
            seen.update(words)
    print("סה\"כ", n)


if __name__ == "__main__":
    main(sys.argv[1])
