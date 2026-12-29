"""Checking the bold of a masechet (the Rif's wording in the Rosh, Rashi's in the Ran)
before it is laid out: what is surely wrong is corrected, what may be wrong is reported.

Each finding: {'kind', 'where', 'text', 'fixed'}; kinds:
  far       a short quotation of the Rif (under LONG words) matched to a passage far from
            the siman's: a chance meeting of words, it loses its bold (a long one is the
            Rosh bringing what the Rif has elsewhere, and stays)
  lone      a word or two bold alone, with no quotation around them; they lose it
  missed    a stretch of six words or more that is in the siman's passages of the Rif, is
            not bold, and is not a stretch the Rosh brings again (bold elsewhere in the
            siman): it is made bold
  link      a comment of the Ran whose dibbur hamatchil is in a passage of the Rif further
            off than the one it was put with (the Ran's order), printed on a page that does
            not have that passage, nor follow it (found by shas.check_layout)
  no_rashi  a comment of the Ran on a passage that brings no Gemara of the masechet, so
            Rashi was not looked at for it
  ran_lone  one word of the Ran bold alone as Rashi's; it loses it
"""
import os
import re

from .shas import loose, lseq, norm, stem, said_whole, EXPLAINS

LONG = 8          # a far quotation this long or longer is reported, not corrected
MISSED = 6


def text(toks, a, b):
    return " ".join(t[0] for t in toks[max(0, a):b])


def rosh_flat(rosh):
    """The Rosh's tokens as mark_aligned saw them (without the marks of the Gemara's pages
    put in since), with their siman."""
    flat, siman = [], []
    for i, s in enumerate(rosh):
        for p in s["paras"]:
            for t in p:
                if t[1] != "gem":
                    flat.append(t)
                    siman.append(i)
    return flat, siman


def check_rosh(rosh, rif, al, found):
    out = []
    if not rosh or not rif:
        return out
    flat, siman = rosh_flat(rosh)
    rflat = [j for j, p in enumerate(rif) for _ in p["tokens"]]

    def window(i):
        nxt = [al[k] for k in range(i + 1, len(rosh)) if al[k] > al[i]]
        return al[i] - 2, (nxt[0] if nxt else al[i]) + 2

    for a, b, c, d in found:
        if a >= len(flat) or c >= len(rflat):
            continue
        i, j = siman[a], rflat[c]
        lo, hi = window(i)
        if lo <= j <= hi:
            continue
        n = b - a + 1
        where = f"סימן {rosh[i]['num']} ({rosh[i]['perek']})"
        # (the same words in the Rif of the place too, a little further than the window: the
        # same subject, as the user decided; they stay bold, the rule of a quotation brought
        # again decides on a repeat)
        from .shas import subject_passages, rif_words_only
        sp = subject_passages(rif, al, i, len(rosh), 6)
        nlo, nhi = lo - 6, hi + 6
        if nlo <= j <= nhi or any(p is rif[j] for p in sp):
            continue
        near = [w for p in sp for w in lseq(rif_words_only(p["tokens"]))[0]]
        if said_whole(lseq(flat[a:b + 1])[0], [near], share=0.85):
            continue
        if n < LONG:
            for k in range(a, b + 1):
                if flat[k][1] is True:
                    flat[k][1] = False
            out.append({"kind": "far", "where": where, "text": text(flat, a, b + 1), "fixed": True})

    # a word or two bold alone
    k = 0
    while k < len(flat):
        if flat[k][1] is True:
            e = k
            while e < len(flat) and flat[e][1] is True:
                e += 1
            if e - k <= 2 and (k == 0 or flat[k - 1][1] is not True) and \
                    (e >= len(flat) or flat[e][1] is not True) and \
                    sum(len(lseq([flat[q][0]])[0]) for q in range(k, e)) < 3:
                where = f"סימן {rosh[siman[k]]['num']} ({rosh[siman[k]]['perek']})"
                ctx = text(flat, k - 4, e + 4)
                for q in range(k, e):
                    flat[q][1] = False
                out.append({"kind": "lone", "where": where, "text": ctx, "fixed": True})
            k = e
        else:
            k += 1
    # long stretches of the Rif's passages left plain
    for i, s in enumerate(rosh):
        lo, hi = window(i)
        bag = set()
        for p in rif[max(0, lo):hi + 1]:
            r = [stem(x) for x in lseq(p["tokens"])[0]]
            bag |= {tuple(r[q:q + 3]) for q in range(len(r) - 2)}
        # what is already bold in the siman: a stretch the Rosh brings again is plain by
        # the rule (bold as often as the Rif has it), not a mistake
        bold = set()
        for p in s["paras"]:
            seq, src = lseq(p)
            seq = [stem(x) for x in seq]
            bold |= {tuple(seq[q:q + 3]) for q in range(len(seq) - 2)
                     if all(p[src[x]][1] is True for x in range(q, q + 3))}
        for p in s["paras"]:
            seq, src = lseq(p)
            seq = [stem(x) for x in seq]
            hit = [False] * len(seq)
            for q in range(len(seq) - 2):
                if tuple(seq[q:q + 3]) in bag:
                    hit[q] = hit[q + 1] = hit[q + 2] = True
            q = 0
            while q < len(seq):
                if hit[q] and p[src[q]][1] is False:
                    e = q
                    while e < len(seq) and hit[e] and p[src[e]][1] is False:
                        e += 1
                    toks = sorted(set(src[q:e]))
                    grams = [tuple(seq[x:x + 3]) for x in range(q, e - 2)]
                    again = grams and sum(g in bold for g in grams) * 2 >= len(grams)
                    # (not inside the Rosh's own explanation, "פי' ...", "כלומר ...": his
                    # words, though the Rif's words are in them, as the user decided)
                    explain = False
                    for x in range(toks[0] - 1, max(-1, toks[0] - 20), -1):
                        if p[x][1] is True or p[x][0].rstrip().endswith((".", ":")):
                            break
                        if norm(p[x][0]).lstrip("ו") in EXPLAINS:
                            explain = True
                            break
                    if len(toks) >= MISSED and not again and not explain:
                        for x in range(toks[0], toks[-1] + 1):
                            if p[x][1] is False:
                                p[x][1] = True
                        out.append({"kind": "missed", "where": f"סימן {s['num']} ({s['perek']})",
                                    "text": text(p, toks[0], toks[-1] + 1), "fixed": True})
                    q = e
                else:
                    q += 1
    return out


def check_ran(rif, comm):
    out = []
    every = [[loose(t[0]) for t in p["tokens"]] for p in rif]
    for e in comm:
        where = f"דף {e['daf']} ברי\"ף"
        dh = [loose(t[0]) for t in e["tokens"][:e.get("dh_len", 0)] if norm(t[0]) not in ("גמ", "מתני", "וכו", "כו")]
        dh = [w for w in dh if w][:3]
        if rif and len(dh) >= 3:
            def has(j):
                s = every[j]
                return any(s[q:q + 3] == dh for q in range(len(s) - 2))
            near = [j for j in range(e["para"] - 2, e["para"] + 3) if 0 <= j < len(rif)]
            # a comment on Gemara the Rif does not bring is no mistake, nor one a passage or
            # two from its own (the Ran's order), nor words found on another page of the Rif
            # by chance; one whose words are on its own page of the Rif, further off, is
            if not any(has(j) for j in near):
                elsewhere = [j for j in range(len(rif)) if has(j) and
                             any(d == e["daf"] for _, d in rif[j]["dafs"])]
                if elsewhere:
                    # the Ran's own order: whether it is printed by its passage is seen after the
                    # layout (check_layout)
                    e["dh_at"] = min(elsewhere, key=lambda j: abs(j - e["para"]))
        if e.get("why") is None:
            out.append({"kind": "no_rashi", "where": where, "text": text(e["tokens"], 0, 8), "fixed": False})
        toks = e["tokens"]
        for k, t in enumerate(toks):
            if t[1] == "rashi" and k >= e.get("dh_len", 0) and \
                    (k == 0 or toks[k - 1][1] != "rashi") and (k + 1 >= len(toks) or toks[k + 1][1] != "rashi") \
                    and len(lseq([t[0]])[0]) < 2:
                t[1] = False
                out.append({"kind": "ran_lone", "where": where, "text": text(toks, k - 4, k + 5), "fixed": True})
    return out


def fix(rosh, rif, comm, al, found):
    """The check that build_masechet runs before the layout."""
    return check_rosh(rosh, rif, al, found) + check_ran(rif, comm)


KINDS = {
    "far": "ציטוט מקטע רחוק ברי\"ף",
    "lone": "מילה או שתיים מודגשות לבד",
    "missed": "לשון הרי\"ף שלא הודגשה",
    "link": "דיבור בר\"ן שנמצא בקטע אחר ברי\"ף",
    "no_rashi": "דיבור בר\"ן בלי בדיקת רש\"י",
    "ran_lone": "מילה אחת בר\"ן מודגשת לבד",
    "regress": "קטע שסומן בדפים המודפסים ולא הודגש",
    "overflow": "טקסט יוצא מהעמוד",
    "hole": "חלל בתחתית עמוד",
    "empty": "טור ריק",
    "comm_only": "עמוד של מפרש בלבד",
    "lone_end": "הרי\"ף בעמוד מסתיים במילה בודדת בשורה",
    "star_note": "כוכבית בלי הערה בשוליים",
    "overlap": "שורות שעולות זו על זו",
    "words": "מילים חסרות או כפולות",
    "days": "ימי לימוד שלא מסומנים פעם אחת",
    "susp_lone": "חשוד: מעט הדגשה בתוך הרבה טקסט רגיל (לא דיבור שלם)",
    "susp_torn": "חשוד: הדגשה שנקטעת בכמה מילים באמצע משפט",
    "susp_scatter": "חשוד: הדגשה מפוזרת בחתיכות קצרות",
    "susp_island": "חשוד: קטע מודגש באמצע הרבה טקסט רגיל",
    "susp_edge": "חשוד: מילה ליד ההדגשה שנמצאת במקור באותו מקום",
    "susp_nosource": "חשוד: הדגשה שרובה לא נמצאת במקור",
}


MARKED = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "rosh_bold.txt")


def marked(rosh, m, path=MARKED):
    """The stretches marked on the printed pages as the Rif's wording (tests/rosh_bold.txt):
    each must be bold in the Rosh; one that is not is reported ("regress")."""
    out = []
    if not os.path.exists(path):
        return out
    flat = [t for x in rosh for p in x["paras"] for t in p if t[1] not in ("gem", "src")]
    seq = [norm(t[0]) for t in flat]
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or "|" not in line:
            continue
        mm, ph = [x.strip() for x in line.split("|", 1)]
        if mm != m:
            continue
        w = [norm(x) for x in ph.split()]
        hits = [k for k in range(len(seq) - len(w) + 1) if seq[k:k + len(w)] == w]
        if not hits or not all(flat[hits[0] + q][1] is True for q in range(len(w))):
            out.append({"kind": "regress", "where": m, "text": ph, "fixed": False})
    return out


MARKED_COMM = os.path.join(os.path.dirname(MARKED), "comm_bold.txt")
TEXT_CHECKS = os.path.join(os.path.dirname(MARKED), "text_checks.txt")
DECISIONS = os.path.join(os.path.dirname(MARKED), "bold_decisions.txt")


def apply_decisions(rosh, comm, m, path=DECISIONS):
    """The user's own decisions on the bold (tests/bold_decisions.txt), from the review
    page: each stretch made bold or plain as decided ([[...]] the part, the words around it
    finding the place), last of all; one whose words are not found is reported."""
    out = []
    if not os.path.exists(path):
        return out
    parts = {"rosh": [p for x in rosh for p in x["paras"]], "comm": [e["tokens"] for e in comm]}
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") < 3:
            continue
        mm, part, kind, text = [x.strip() for x in line.split("|", 3)]
        if mm != m or part not in parts:
            continue
        a = text.index("[[") if "[[" in text else None
        whole = text.replace("[[", " ").replace("]]", " ").split()
        lead = len(text[:a].split()) if a is not None else 0
        inner = len(text[a:text.index("]]")].replace("[[", " ").split()) if a is not None else len(whole)
        want = [norm(w) for w in whole]
        done = False
        hits = []
        for toks in parts[part]:
            idx = [k for k, t in enumerate(toks) if t[1] not in ("src", "gem")]
            seq = [norm(toks[k][0]) for k in idx]
            for q in range(len(seq) - len(want) + 1):
                if seq[q:q + len(want)] == want:
                    hits.append((toks, idx, q))
        # (a stretch to be plain, with no words around it to find the place: the line brought
        # again, not the quotation itself that goes on bold on both sides of it, "מכניסין את
        # [המת לחדר ... ופורש] ונוהג" in the Rosh's quotation of the baraita)
        if kind == "plain" and a is None and len(hits) > 1:
            def inside(h):
                toks, idx, q = h
                b0 = idx[q - 1] if q > 0 else None
                b1 = idx[q + len(want)] if q + len(want) < len(idx) else None
                return b0 is not None and b1 is not None and toks[b0][1] in (True, "rashi") and toks[b1][1] in (True, "rashi")
            hits = [h for h in hits if not inside(h)] or hits
        for toks, idx, q in hits[:1]:
            if True:
                if True:
                    for k in idx[q + lead:q + lead + inner]:
                        if kind == "plain":
                            if toks[k][1] in (True, "rashi"):
                                toks[k] = [toks[k][0], False] + list(toks[k][2:])
                        else:
                            v = True if part == "rosh" else "rashi"
                            if toks[k][1] in (False, True, "rashi"):
                                toks[k] = [toks[k][0], v] + list(toks[k][2:])
                    done = True
        if not done:
            out.append({"kind": "regress", "where": f"{m} {part}", "text": "הכרעה שלא נמצאה: " + text, "fixed": False})
    return out


def text_checks(rosh, rif, comm, m, path=TEXT_CHECKS):
    """The text's own checks (tests/text_checks.txt), each a mistake once found: a
    reference that must be one or must not be, an amud mark, the first mark of a part, a
    stretch that must stay plain. One that fails is reported ("regress")."""
    out = []
    if not os.path.exists(path):
        return out
    parts = {"rosh": [t for x in rosh for p in x["paras"] for t in p],
             "rif": [t for p in rif for t in p["tokens"]],
             "comm": [t for e in comm for t in ([[f"[{e['gem']}]", "gem"]] if e.get("gem") else []) + e["tokens"]]}
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") < 3:
            continue
        mm, part, kind, text = [x.strip() for x in line.split("|", 3)]
        if mm != m or part not in parts:
            continue
        toks = parts[part]
        ok = True
        if kind == "src":
            ok = any(t[1] == "src" and t[0].rstrip(".,:;") == text.rstrip(".,:;") for t in toks)
        elif kind == "nosrc":
            ok = not any(t[1] == "src" and t[0].rstrip(".,:;") == text.rstrip(".,:;") for t in toks)
        elif kind == "gem":
            ok = any(t[1] == "gem" and t[0].rstrip(".,:;").rstrip("]") + "]" == text for t in toks)
        elif kind == "first":
            g = next((t for t in toks if t[1] == "gem"), None)
            ok = g is not None and g[0].startswith(text)
        elif kind == "dh" and part == "comm":
            # the words a comment opens with, all of them its dibbur hamatchil
            w = [norm(x) for x in text.split()]
            ok = any([norm(t[0]) for t in e["tokens"][:len(w)]] == w and e.get("dh_len", 0) >= len(w) for e in comm)
        elif kind in ("plain", "word"):
            w = [norm(x) for x in text.split()]
            seq = [norm(t[0]) for t in toks]
            hits = [k for k in range(len(seq) - len(w) + 1) if seq[k:k + len(w)] == w]
            ok = bool(hits) and (kind == "word" or all(toks[hits[0] + q][1] not in (True, "dh", "rashi") for q in range(len(w))))
        if not ok:
            out.append({"kind": "regress", "where": f"{m} {part}", "text": f"{kind}: {text}", "fixed": False})
    return out


def marked_comm(comm, m, path=MARKED_COMM):
    """The same for the commentary (tests/comm_bold.txt): bold as Rashi's or as a dibbur."""
    out = []
    if not os.path.exists(path):
        return out
    flat = [t for e in comm for t in e["tokens"] if t[1] not in ("gem", "src")]
    seq = [norm(t[0]) for t in flat]
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or "|" not in line:
            continue
        mm, ph = [x.strip() for x in line.split("|", 1)]
        if mm != m:
            continue
        w = [norm(x) for x in ph.split()]
        hits = [k for k in range(len(seq) - len(w) + 1) if seq[k:k + len(w)] == w]
        if not hits or not all(flat[hits[0] + q][1] in ("rashi", "dh", True) for q in range(len(w))):
            out.append({"kind": "regress", "where": m, "text": ph, "fixed": False})
    return out


def suspects(rosh, comm, m, rif=None, al=None, lone=4, alone=10, torn=3, scatter=3, window=25):
    """The places a reader would stop at, in the bold of the commentary (Rashi's wording) and
    of the Rosh (the Rif's wording), as the user marked them on the printed pages, to be
    looked at and made rules of:
      * susp_lone: a little bold in much plain text (fewer than lone words, no other bold
        within alone words, not a whole sentence, not the opening of what is said);
      * susp_island: a longer bold stretch (to twelve words) with much plain text on both
        sides, not a whole sentence nor the opening;
      * susp_torn: one to torn plain words in a sentence between two bold stretches;
      * susp_scatter: scatter short stretches or more within window words;
      * susp_edge: a plain word just before or after a bold stretch that its source (Rashi,
        or the Rif on the subject) has right there: "[שאם מת] בעלה", "[דכל] מילי";
      * susp_nosource: a bold stretch of three words or more most of which its source has
        not: "בשאר [המלאכות השנויות במשנתינו]".
    -> issues, each with the text around it, * before a bold word."""
    from .shas import lseq, stem2, same_word, subject_passages, rif_words_only, norm, CITES, REF_WORDS, DAF_WORDS, GEM_GRAMS
    out = []

    def scan(toks, where, val, srcs, start=0, gem=False):
        idx = [k for k in range(start, len(toks)) if toks[k][1] not in ("gem", "src", "label")]
        if not idx:
            return
        b = [toks[k][1] == val for k in idx]
        runs, q = [], 0
        while q < len(idx):
            if b[q]:
                e = q
                while e < len(idx) and b[e]:
                    e += 1
                runs.append((q, e))
                q = e
            else:
                q += 1
        # the source's words: stems, and three-word lines
        S_ = [[stem2(w) for w in seq if w] for seq in srcs]
        g3 = {tuple(S[i:i + 3]) for S in S_ for i in range(len(S) - 2)}
        bags = [set(S) for S in S_]

        def stems(a, e):
            return [stem2(w) for w in lseq([toks[idx[x]] for x in range(a, e)])[0]]

        def ctx(a, e):
            ks = idx[max(0, a - 6):min(len(idx), e + 6)]
            return " ".join(("*" if toks[k][1] == val else "") + str(toks[k][0]) for k in ks)

        def ends(k):
            return str(toks[idx[k]][0]).rstrip().endswith((".", ":"))

        def quiet(k):
            # (a word that leads into a quotation or names a place is the commentator's own,
            # though the source has it there too: "דתנן", "בפרק")
            w = norm(str(toks[idx[k]][0]))
            return w in CITES or w in {norm(x) for x in REF_WORDS} or w in {norm(x) for x in DAF_WORDS}

        def add(kind, a, e):
            out.append({"kind": kind, "where": where, "text": ctx(a, e), "fixed": False})
        for r, (a, e) in enumerate(runs):
            left = runs[r - 1][1] if r else -10 ** 6
            right = runs[r + 1][0] if r + 1 < len(runs) else 10 ** 6
            n = e - a
            whole = (a == 0 or ends(a - 1)) and ends(e - 1)
            opening = start and a == 0
            if n < lone and a - left > alone and right - e > alone and not whole and not opening:
                add("susp_lone", a, e)
            elif lone <= n <= 12 and a - left > 15 and right - e > 15 and not whole and not opening \
                    and len(idx) > 40:
                add("susp_island", a, e)
            if r + 1 < len(runs):
                gap = right - e
                if 1 <= gap <= torn and not any(ends(x) for x in range(e - 1, right)):
                    add("susp_torn", a, runs[r + 1][1])
            if not S_:
                continue
            st = stems(a, e)
            gs = [tuple(st[i:i + 3]) for i in range(len(st) - 2)]
            # (most of its words in no one saying of the source, in any order: the commentator
            # says Rashi's words in his own order, "מוכר לנשים בשמים" for "מוכר בשמים לנשים";
            # nor three in a row in the Gemara)
            if len(st) >= 3 and gs and sum(g in g3 for g in gs) < 0.4 * len(gs):
                bag = set(st)
                best = max((len(bag & B) for B in bags), default=0)
                lw = lseq([toks[idx[x]] for x in range(a, e)], gentile=False)[0]
                lg = [tuple(lw[i:i + 3]) for i in range(len(lw) - 2)]
                if best < 0.6 * len(bag) and not (gem and lg and sum(g in GEM_GRAMS for g in lg) >= 0.4 * len(lg)):
                    add("susp_nosource", a, e)
                    continue
            # the edges: the word after (or before) the stretch, where its source has it
            if len(st) >= 2:
                if e < len(idx) and not b[e] and not ends(e - 1):
                    nxt = stems(e, e + 1) if not quiet(e) else []
                    if nxt and any(S[i:i + 2] == st[-2:] and i + 2 < len(S) and (S[i + 2] == nxt[0] or same_word(S[i + 2], nxt[0]))
                                   for S in S_ for i in range(len(S) - 2)):
                        add("susp_edge", a, e + 1)
                if a > 0 and not b[a - 1] and not ends(a - 1):
                    prv = stems(a - 1, a) if not quiet(a - 1) else []
                    if prv and any(S[i:i + 2] == st[:2] and i > 0 and (S[i - 1] == prv[-1] or same_word(S[i - 1], prv[-1]))
                                   for S in S_ for i in range(1, len(S) - 1)):
                        add("susp_edge", a - 1, e)
        k = 0
        while k < len(runs):
            grp = [runs[k]]
            j = k + 1
            while j < len(runs) and runs[j][1] - grp[0][0] <= window:
                grp.append(runs[j])
                j += 1
            if len(grp) >= scatter and all(e - a < 5 for a, e in grp):
                add("susp_scatter", grp[0][0], grp[-1][1])
                k = j
            else:
                k += 1
    for e in comm:
        srcs = [[w for w in seq if w] for seq in e.get("rashi_loose", [])]
        scan(e["tokens"], f"{m} מפרש קטע {e.get('para')}", "rashi", srcs, e.get("dh_len", 0), gem=True)
    for i, s in enumerate(rosh):
        srcs = []
        if rif and al:
            srcs = [lseq(rif_words_only(p["tokens"]))[0] for p in subject_passages(rif, al, i, len(rosh), 6)]
        for p in s["paras"]:
            scan(p, f"{m} רא\"ש {s['perek']} סי' {s['num']}", True, srcs)
    return out


def general_checks(rosh, rif, comm, m):
    """Checks over the whole text for kinds of mistakes once found in one place (each a
    rule: the mistake nowhere in the book). -> issues:
    paren   -- a bracket left open or closed with none opened (לא החרים)רבינו);
    stop    -- a full stop inside the Rif's own words, quoted by the commentary ("אין כאן.
               מקח טעות" for the Rif's "אין כאן מקח טעות");
    dh_cut  -- a dibbur hamatchil cut before the Rif's next word, which comes in Rashi's
               letters ("שלום" | "אהלך");
    edge    -- Rashi's bold stopped a word before the end of his words, the word there with
               another letter before it ("דלא" for his "לא")."""
    out = []
    parts = {"rosh": [p for x in rosh for p in x["paras"]], "rif": [p["tokens"] for p in rif],
             "comm": [e["tokens"] for e in comm]}
    for part, lists in parts.items():
        left = 0
        for n_, toks in enumerate(lists):
            # (in the Rif a bracket can go on over a few passages, as a gloss of Vilna's does)
            depth = left
            left = 0
            for k, t in enumerate(toks):
                w = t[0] if isinstance(t[0], str) else ""
                for ch in w:
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                if depth < 0:
                    out.append({"kind": "paren", "fixed": False, "where": f"{m} {part}",
                                "text": " ".join(str(x[0]) for x in toks[max(0, k - 4):k + 4])})
                    depth = 0
            if depth > 0 and part == "rif" and any(")" in str(t[0]) for p in lists[n_ + 1:n_ + 5] for t in p):
                bal = 0
                for t in (t for p in lists[n_ + 1:n_ + 5] for t in p):
                    bal += str(t[0]).count(")") - str(t[0]).count("(")
                    if bal > 0:
                        break
                if bal > 0:
                    left, depth = depth, 0
            if depth > 0:
                out.append({"kind": "paren", "fixed": False, "where": f"{m} {part}",
                            "text": " ".join(str(x[0]) for x in toks[-8:])})
    # (after מסכת the masechet's name in the text, only the amud in brackets: "במסכת
    # ערכין (טז:)", never "במסכת (ערכין טז:)")
    for part, lists in parts.items():
        for toks in lists:
            for k in range(1, len(toks)):
                if toks[k][1] == "src" and norm(str(toks[k - 1][0])) in ("מסכת", "במסכת", "דמסכת", "ממסכת", "למסכת", "ובמסכת") \
                        and not re.match(r"\((לעיל|לקמן|שם) ", str(toks[k][0])) \
                        and re.match(r"\([א-ת]+( [א-ת]+)? [א-ת]{1,4}[.:]\)", str(toks[k][0])):
                    out.append({"kind": "masechet_ref", "fixed": False, "where": f"{m} {part}",
                                "text": " ".join(str(x[0]) for x in toks[max(0, k - 3):k + 2])})
    # (faults of the build once seen by eye, each looked for everywhere: a stop with no word,
    # a label with nothing after it, a perek running on after its הדרן, a הדרן in mid-sentence)
    from .shas import hadran_at
    for part, lists in parts.items():
        for toks in lists:
            for k, t in enumerate(toks):
                if re.fullmatch(r"[.,:]+", str(t[0])) and k and toks[k - 1][1] != "star":
                    out.append({"kind": "lone_stop", "fixed": False, "where": f"{m} {part}",
                                "text": " ".join(str(x[0]) for x in toks[max(0, k - 3):k + 2])})
            body = [t for t in toks if t[1] not in ("gem", "src")]
            if part != "comm" and len(body) == 1 and body[0][1] == "label":
                out.append({"kind": "lone_label", "fixed": False, "where": f"{m} {part}", "text": str(body[0][0])})
            q = hadran_at(toks)
            # (in the Rosh: a הדרן left inside a siman, not on its own line)
            if part == "rosh" and q is not None and toks[q][1] != "hadran":
                out.append({"kind": "hadran", "fixed": False, "where": f"{m} {part}",
                            "text": " ".join(str(x[0]) for x in toks[max(0, q - 3):q + 8])})
            if part == "rif" and q is not None and (sum(1 for t in toks[:q] if t[1] != "gem") or len(toks) - q > 12):
                out.append({"kind": "hadran", "fixed": False, "where": f"{m} {part}",
                            "text": " ".join(str(x[0]) for x in toks[max(0, q - 3):q + 8])})
    # (a reference to a daf its masechet does not have)
    from .shas import LAST_DAF, gem_daf
    for part, lists in parts.items():
        for toks in lists:
            for k, t in enumerate(toks):
                q = re.match(r"\((.+?) ([א-ת]{1,4}[.:])\)", str(t[0])) if t[1] == "src" else None
                name = m if q and q.group(1) in ("לעיל", "לקמן") else q.group(1).replace("קדושין", "קידושין") if q else None
                if name in LAST_DAF and q.group(2)[:-1] != "שם" and gem_daf(q.group(2)) > gem_daf(LAST_DAF[name] + ":"):
                    out.append({"kind": "daf_range", "fixed": False, "where": f"{m} {part}",
                                "text": " ".join(str(x[0]) for x in toks[max(0, k - 4):k + 3])})
    rifw = {}
    for j, p in enumerate(rif):
        rifw[j] = [loose(str(t[0])) for t in p["tokens"]]
    for e in comm:
        toks, j = e["tokens"], e.get("para")
        ref = [w for jj in (j - 1, j, j + 1) if jj in rifw for w in rifw[jj]] if j is not None else []
        pairs = {(ref[q], ref[q + 1], ref[q + 2]) for q in range(len(ref) - 2)}
        dl = e.get("dh_len", 0)
        for k in range(dl, len(toks) - 2):
            w = toks[k][0]
            if not isinstance(w, str) or not w.endswith(".") or w.endswith("'.") or toks[k][1] in ("src", "gem"):
                continue
            # (the words before and after it, three in a row in the Rif: one quotation)
            a_, b_, c_ = loose(toks[k - 1][0]) if k else "", loose(w), loose(str(toks[k + 1][0]))
            if k and a_ and (a_, b_, c_) in pairs and k + 1 != dl:
                out.append({"kind": "stop", "fixed": False, "where": f"{m} comm",
                            "text": " ".join(str(x[0]) for x in toks[max(0, k - 3):k + 4])})
        if dl and dl < len(toks) and toks[dl][1] == "rashi" and isinstance(toks[dl - 1][0], str) \
                and not toks[dl - 1][0].endswith((".", ":")):
            a_, b_ = loose(toks[dl - 1][0]), loose(str(toks[dl][0]))
            if any(ref[q] == a_ and ref[q + 1] == b_ for q in range(len(ref) - 1)):
                out.append({"kind": "dh_cut", "fixed": False, "where": f"{m} comm",
                            "text": " ".join(str(x[0]) for x in toks[:dl + 3])})
    return out
