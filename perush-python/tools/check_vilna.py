"""Passages that the printed Vilna page has and our text has not, by the scan's own (rough) text.

    python3 tools/check_vilna.py <words.pkl> <first leaf> <last leaf> <prep.pkl> rosh|rif|comm|both [min lines]

The digital texts (and Sefaria's, which comes from the same one) can lack a whole passage, so no
comparison between them finds it (Shabbat, perek 21: the Gemara of the last mishna, and its
"הדרן עלך נוטל"). words.pkl: [(leaf, x0, y0, x1, y1, word)]. Every line of the page is looked up in
our text by its letters, with the letters the scan confuses made one; printed are the runs of
lines, in the main text's own line spacing, that were found nowhere and follow a line that was.
"""
import os, pickle, random, re, statistics, sys
from collections import defaultdict

SAME = str.maketrans("םןץףךסקטנבדצ", "המלפכהתשככרל")


def key(s):
    return re.sub("[^א-ת]", "", s).replace("א", "").translate(str.maketrans("ץףך", "צפכ")) \
        .translate(SAME).replace("ן", "נ")


def ours(path, part):
    d = pickle.load(open(path, "rb"))
    ps = [p for x in d[0] for p in x["paras"]] if part == "rosh" else \
        [e["tokens"] for q in ((1,) if part == "rif" else (2,) if part == "comm" else (1, 2)) for e in d[q]]
    return [str(t[0]) for p in ps for t in p]


def lines_of(W, wide=False):
    """The leaf's lines, a column at a time (a wide gap on the line parts the columns)."""
    rows = []
    for w in W:
        r = rows[-1] if rows else None
        if r and w[1] < r[-1][1] and abs((w[2] + w[4]) - (r[-1][2] + r[-1][4])) < 70 and r[-1][1] - w[3] < (130 if wide else 75):
            r.append(w)
        else:
            rows.append([w])
    return [(r[0][3], r[-1][1], statistics.median((w[2] + w[4]) / 2 for w in r), " ".join(w[5] for w in r))
            for r in rows]


def beside(leaf, L, score, where, others, around):
    """A page of several texts about one another (the Rif and his commentaries): two lines that
    follow one another in our text, and on the page stand apart with lines between them that
    are neither of this commentary nor of the other texts we have."""
    s = [score(x[3]) for x in L]
    sure = [where[x[3]][0] for x, q in zip(L, s) if (q or 0) >= .35]
    if len(sure) < 5:
        return 0
    mid = statistics.median(sure)
    where.clear()
    s = [score(x[3], mid) for x in L]
    hit = sorted((where[x[3]][0], where[x[3]][1], k) for k, (x, q) in enumerate(zip(L, s)) if (q or 0) >= .3)
    over = lambda a, b: (min(a[0], b[0]) - max(a[1], b[1])) > .5 * min(a[0] - a[1], b[0] - b[1])
    n = 0
    for (pa, na, a), (pb, nb, b) in zip(hit, hit[1:]):
        A, B = L[a], L[b]
        if not 70 < B[2] - A[2] < 2600 or not over(A, B):
            continue
        mids = sorted((x for k, x in enumerate(L) if A[2] + 22 < x[2] < B[2] - 22 and (over(A, x) or over(B, x))
                       and len(key(x[3])) >= 9), key=lambda x: x[2])
        strange = [x for x in mids if (s[L.index(x)] or 0) < .3 and not (others and others(x[3]))]
        size = sum(len(key(x[3])) for x in strange)
        room = pb - pa - na
        if size - room > 24 and room < .6 * size and len(strange) >= .5 * len(mids):
            n += 1
            print(f"{leaf} שורה {round(A[2])} (חסר באמצע {round(size - room)} אותיות, {len(strange)} שורות) | "
                  + " / ".join(x[3][:75] for x in [A, *strange[:5], B]) + " || אצלנו: " + around(int(pa), na + 70))
    return n


def halves(W):
    """A page of two columns (the Rosh): parted at the white between them."""
    x0, x1 = min(w[1] for w in W), max(w[3] for w in W)
    top = [w for w in W if w[2] < 2200 and w[3] - w[1] < 400]
    at = range(int(x0 + .35 * (x1 - x0)), int(x0 + .65 * (x1 - x0)), 4)
    cost = {x: sum(w[1] < x < w[3] for w in top) for x in at}
    low = [x for x in at if cost[x] == min(cost.values())]
    g, out = low[len(low) // 2], []
    for side in (True, False):
        ws = sorted((w for w in W if ((w[1] + w[3]) / 2 > g) == side and w[4] - w[2] > 18), key=lambda w: w[2] + w[4])
        rows = []
        for w in ws:
            y = (w[2] + w[4]) / 2
            (rows[-1].append(w) if rows and y - statistics.median((q[2] + q[4]) / 2 for q in rows[-1]) < 24 else rows.append([w]))
        col = []
        for r in rows:
            r.sort(key=lambda w: -w[3])
            col.append((r[0][3], r[-1][1], statistics.median((w[2] + w[4]) / 2 for w in r), " ".join(w[5] for w in r)))
        out.append([c for c in col if c[0] - c[1] > 500])
    return out


def main():
    pkl, lo, hi, prep, part = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
    least = int(sys.argv[6]) if len(sys.argv) > 6 else 2
    words = ours(prep, part)
    # DROP=<seed>:<passages>:<words>: passages taken out on purpose, to see how many are found
    if os.environ.get("DROP"):
        seed, m, size = map(int, os.environ["DROP"].split(":"))
        rnd = random.Random(seed)
        for q in sorted(rnd.sample(range(0, len(words) - size, size * 3), m), reverse=True):
            print("DROP", " ".join(words[q:q + size])[:90])
            del words[q:q + size]
    text = "".join(map(key, words))
    starts, q = [], 0
    for w in words:
        starts.append(q)
        q += len(key(w))

    def around(x, n):
        return " ".join(w for w, q in zip(words, starts) if x - 5 <= q < x + n)

    at = defaultdict(list)
    for i in range(len(text) - 3):
        at[text[i:i + 4]].append(i)
    # the other text of the same page (the Rif beside his commentary): its lines are not missing
    other = set()
    if part in ("rif", "comm"):
        q = "".join(map(key, ours(prep, "comm" if part == "rif" else "rif")))
        other = {q[i:i + 5] for i in range(len(q) - 4)}

        # (and Rashi, the Gemara, the Tosafot, ...: every text given with OTHER=<file>:<file>)
        for f in filter(None, os.environ.get("OTHER", "").split(":")):
            q = key(re.sub(r"<[^>]+>", " ", open(f, encoding="utf-8").read()))
            other |= {q[i:i + 5] for i in range(len(q) - 4)}

    def others(s):
        k = key(s)
        return len(k) >= 12 and sum(k[i:i + 5] in other for i in range(len(k) - 4)) / (len(k) - 4) > .4

    by = defaultdict(list)
    for w in pickle.load(open(pkl, "rb")):
        if lo <= w[0] <= hi:
            by[w[0]].append(w)

    where = {}

    def score(s, near=None):
        k = key(s)
        if len(k) < 11:
            return None
        votes, diag = defaultdict(set), defaultdict(list)
        for i in range(len(k) - 3):
            for p in at.get(k[i:i + 4], ()):
                if near is not None and abs(p - near) > 3500:
                    continue
                d = (p - i) // 12
                votes[d].add(i)
                votes[d + 1].add(i)
                diag[d].append(p - i)
                diag[d + 1].append(p - i)
        d = max(votes, key=lambda q: len(votes[q]), default=None)
        if d is None:
            return 0
        where[s] = (statistics.median(diag[d]), len(k))
        return len(votes[d]) / (len(k) - 3)

    n = 0
    for leaf in sorted(by):
        if part != "rosh":
            n += beside(leaf, lines_of(by[leaf]), score, where, others if other else None, around)
            continue
        cols = halves(by[leaf])
        for c in cols:
            s = [score(L[3]) for L in c]
            # (the column's own place in our text: a likeness far from there is chance)
            if other:
                keep = [(L, x) for L, x in zip(c, s) if (x or 0) >= .4 or not others(L[3])]
                c, s = [L for L, _ in keep], [x for _, x in keep]
            sure = [where[L[3]][0] for L, x in zip(c, s) if (x or 0) >= .33]
            if len(sure) < 4:
                continue
            mid = statistics.median(sure)
            where.clear()
            s = [score(L[3], mid) for L in c]
            if "-v" in sys.argv:
                for L, x in zip(c, s):
                    print(leaf, round(L[2]), x and round(x, 2), L[3][:80])
            # the main text's own spacing: a commentary under it is set closer
            gaps = [c[k + 1][2] - c[k][2] for k in range(len(c) - 1)
                    if (s[k] or 0) >= .28 and (s[k + 1] or 0) >= .28 and c[k + 1][2] - c[k][2] < 90]
            if len(gaps) < 3:
                continue
            g = statistics.median(gaps)
            # two lines that were found, near one another: as much between their beginnings in our
            # text as on the page (the scan's text loses letters, never gains them)
            sure = [k for k in range(len(c)) if (s[k] or 0) >= .28]
            for a, b in zip(sure, sure[1:]):
                if b - a > 6:
                    continue
                page = sum(len(key(L[3])) for L in c[a:b])
                text_ = where[c[b][3]][0] - where[c[a][3]][0]
                # (a gloss set into the column, "הגה"ה ... מהרי"ח", is not the Rosh's)
                gloss = part == "rosh" and any(re.search(r"(?:^|\s)ה[גנז]?[הח]?[^\sא-ת]{0,8}ה(?:\s|$)|הגה|הנה'|(?:^|\W)[מפ]ה?סרי|ספוספ|תוספות", L[3])
                            for L in c[max(0, a - 9):b + 9])
                if -60 < text_ and page - text_ > 14 and (not gloss or "-g" in sys.argv):
                    at_ = int(where[c[a][3]][0])
                    print(f"{leaf} חסר? שורה {round(c[a][2])} ({round(page - text_)} אותיות) | "
                          + " / ".join(L[3][:75] for L in c[a:b + 1][:6]) + " || אצלנו: " + around(at_, page + 60))
            i = 1
            while i < len(c):
                # (one chance likeness in a run does not end it)
                low = lambda k: s[k] is None or s[k] < .18
                if low(i) and (s[i - 1] or 0) >= .18 and max(x or 0 for x in s[max(0, i - 2):i]) >= .3:
                    j = i
                    while j < len(c) and low(j) and abs(c[j][2] - c[j - 1][2] - g) <= max(6, .13 * g):
                        j += 1
                    # between two lines that were found: is there room for these in our text, or
                    # does it go straight from the one to the other
                    q = next((q for q in range(j, min(j + 3, len(c))) if (s[q] or 0) >= .28), None)
                    if q is not None and i >= 1:
                        a, b = where[c[i - 1][3]], where[c[q][3]]
                        room = b[0] - a[0] - a[1]
                        want = sum(len(key(L[3])) for L in c[i:q])
                        gone = -400 < room < .55 * want - 8
                    else:
                        room, gone = None, j - i >= max(3, least) and round(c[i][2] - c[i - 1][2]) < 1.3 * g
                    if j - i >= least and gone:
                        n += 1
                        print(f"{leaf} שורה {round(c[i][2])} ({j - i} שורות{' באמצע' if room is not None else ''}) | "
                              + " / ".join(L[3][:70] for L in c[i:j][:4]))
                    i = max(j, i + 1)
                else:
                    i += 1
    print(part, "עמודים", len(by), "חשודים", n)


main()
