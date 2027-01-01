"""Pesakei HaRosh and the Rif with the Ran (or the commentary that is printed around
the Rif in its place), one book per masechet: first the Rosh, then the Rif with the
commentary on both sides of it, and a daily division of the whole Shas into 354 days.

  * The Rosh is set in two columns; each day begins at the start of a siman.
  * The Rif is set in the middle of the page and the commentary in two columns on its
    sides. Where the commentary is longer than the Rif on the page it runs on under it
    (each column widens to half the page); where it is shorter, the Rif widens under it.
    The commentary of a passage of the Rif is on the page where the passage ends; only
    the passage that continues on the next page takes its commentary with it, and when
    the commentary owed fills more than a page, a page of commentary only follows.
    Each day begins at the start of a passage (after the Rif's colon).
  * In the Rosh, what he quotes from the Rif is bold; in the commentary, what it quotes
    from Rashi is bold (beside the dibbur hamatchil, which is always bold).
  * Every page says in its head where the same place is in the other half of the book.
"""
import bisect
import functools
import html
import os
import difflib
import re
from dataclasses import dataclass

from .engine import Frame, Page
from .abbrev import expand
from .model import heb
from .textlayout import PT_PER_MM, Line, Style, Word, break_lines, even_lines, full_width, space, width

EPS = 0.01
NIKUD = re.compile("[֑-ׇ]")
FINALS = str.maketrans("ךםןףץ", "כמנפצ")


# ---------------------------------------------------------------- reading the texts

@functools.lru_cache(maxsize=400000)
def norm(w):
    return re.sub(r"[^א-ת]", "", NIKUD.sub("", w)).translate(FINALS)


def clean_refs(s):
    """No empty parentheses; a reference to the Gemara gives the amud as . or :"""
    s = re.sub(r"\(\s*\)", " ", s)
    s = re.sub(r"\(\(+", "(", s)
    s = re.sub(r"\)\)+", ")", s)
    s = re.sub(r"\b([א-ת]{1,3})\s+ע(?:\"|''|״|')([אב])(?=[\s)\],.;:]|$)",
               lambda m: m.group(1) + ("." if m.group(2) == "א" else ":"), s)
    return s


def tokens(line, bold_tags=True):
    """An Otzaria line -> [[word, bold]]: <b>/<strong> are bold, other tags go."""
    # an editor's note (<sup>*</sup><i class="footnote">...</i>): small, in round brackets
    line = re.sub(r'<sup class="footnote-marker">\*</sup>\s*<i class="footnote">(.*?)</i>',
                  lambda m: " \x05 " + re.sub(r"<[^>]+>", " ", m.group(1)) + " \x06 ", line)
    s = clean_refs(re.sub(r"<i [^>]*>\s*</i>", "", line))
    s = s.replace("&nbsp;", " ").replace("&thinsp;", " ")
    if bold_tags:
        s = re.sub(r"<(b|strong)>", " \x01 ", s)
        s = re.sub(r"</(b|strong)>", " \x02 ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    out, bold, note = [], False, None
    for w in s.split():
        if w == "\x05":
            note = []
        elif w == "\x06":
            if note:
                # a star in the text, the note itself small in the margin
                out.append(["*", "star", "הגה:" + " ".join(note)])
            note = None
        elif note is not None:
            note.append(w)
        elif w == "\x01":
            bold = True
        elif w == "\x02":
            bold = False
        elif out and re.fullmatch(r"[.,:]+", w) and out[-1][1] != "star" and re.search(r"[א-ת]", out[-1][0]):
            # (a stop with a space before it in the source, "שאינה שלה :", "וכו'. :": it
            # belongs to the word, never on the next line alone; the last stop is the one)
            out[-1][0] = re.sub(r"[.,:]+$", "", out[-1][0]) + w[-1]
        else:
            out.append([w, bold])
    return out


def _bare(w):
    """A word as compared for a dibbur: its letters without ו and י inside, the plural's ן as
    ם, no ו or ד before it."""
    cut = w.rstrip(".:,)]").endswith(("'", "׳"))
    w = re.sub(r"[^א-ת]", "", w)
    if len(w) > 3 and w[0] in "וד":
        w = w[1:]
    w = w[:1] + re.sub("[וי]", "", w[1:])
    return re.sub("ן$", "ם", w) + ("'" if cut else "")


def _bare_words(ws):
    """-> [(bare word, place)], ש"מ and the like written out."""
    out = []
    for k, w in enumerate(ws):
        x = re.sub(r"[^א-ת\"]", "", w)
        full = {'ש"מ': "שמע מינה", 'וש"מ': "שמע מינה", 'א"צ': "אין צריכין", 'א"ל': "אמר ליה", 'א"ר': "אמר רבי",
                'ת"ר': "תנו רבנן", 'ה"ה': "הוא הדין", 'או"א': "אחד ואחד", 'א"א': "אי אפשר"}.get(x)
        out += [(_bare(v), k) for v in full.split()] if full else [(_bare(w), k)]
    return [x for x in out if x[0].strip("'")]


def near_dibbur(e, rif, start=0):
    """Where in a passage of the Rif (its words) the dibbur of e is, written a little otherwise
    there: most of its words, in their order and close together. -> (first, last) or None."""
    def same(a, b):
        if a == b:
            return len(a) > 1
        for x, y in ((a, b), (b, a)):
            if x.endswith("'") and len(x) >= 3 and y.startswith(x[:-1]):
                return True
        return False
    toks = [t for t in e["tokens"][:e.get("dh_len", 0) + 6] if t[1] not in ("gem", "src")]
    dl = sum(1 for t in e["tokens"][:e.get("dh_len", 0)] if t[1] not in ("gem", "src"))
    words = [str(t[0]) for t in toks]
    stopped = dl and words[min(dl, len(words)) - 1].endswith((".", ":"))
    skip = {norm(x) for x in ("גמ'", "גמרא", "מתני'", "מתניתין", "גרסי'", "גרסינן", "וגרסי'", "וגרסינן", "בגמ'", "בגמרא",
                              "ירושלמי", "פירוש", "פי'", "וכו'", "כו'", "וגו'")}
    if not stopped:
        # (a dibbur with no stop after it: its first words, all of them as they are)
        if not dl or norm(words[0]) in skip:
            return None
        words = words[:4]
    else:
        words = words[:dl]
    c = next((k for k, w in enumerate(words) if k and norm(w) in ("וכו", "כו", "וגו")), len(words))
    dh = [x for x, k in _bare_words(words[:c]) if norm(words[k]) not in skip][:6]
    if len(dh) < 2:
        return None
    need = len(dh) if len(dh) <= 2 or not stopped else max(2, -(-len(dh) * 2 // 3))
    ref = _bare_words(rif)
    best = None
    for q in range(len(ref)):
        i0 = next((i for i in range(min(2, len(dh))) if same(dh[i], ref[q][0])), None)
        if i0 is None:
            continue
        p, n = q, 1
        for x in dh[i0 + 1:]:
            y = next((y for y in range(p + 1, min(len(ref), p + 4)) if same(x, ref[y][0])), None)
            if y is not None:
                p, n = y, n + 1
        # (without its first word only on three words more: "ובעשירות שלשים יום" is not any
        # "שלשים יום")
        if n >= (need if i0 == 0 else max(need, 3)):
            v = (ref[q][1] >= start, n, -(p - q), -q)
            if best is None or v > best[0]:
                best = (v, ref[q][1], ref[min(p, q + 3)][1])
    return best and best[1:]


def place_between(e, words, lo, hi):
    """Where the dibbur of e is in the Rif's words lo..hi (between the comments before and
    after it that were found), written there with other letters about it: "נפצעו" for the
    Rif's "שנפצעו", "ואפי' נקבו" for "ואפילו ניקבו", or after an opening of the commentator's
    own ("גרסי' בגמ' ..."). -> the word it ends on, or None."""
    def core(w):
        return re.sub("[^א-ת]", "", str(w))
    def same(a, b):
        x, y = core(a), core(b)
        if not x or not y:
            return 0.0
        if x == y:
            return 1.0
        for u, v, r in ((x, y, a), (y, x, b)):
            if str(r).rstrip(".:,").endswith("'") and len(u) >= 2 and v.startswith(u):
                return 0.95
        x1, y1 = re.sub("[וי]", "", x), re.sub("[וי]", "", y)
        if len(x1) >= 2 and x1 == y1:
            return 0.95
        if min(len(x1), len(y1)) >= 3:
            for u, v in ((x1, y1), (y1, x1)):
                # (letters before it, a plural or a pronoun after it)
                if v.endswith(u) and len(v) - len(u) <= 2:
                    return 0.9
                if v.startswith(u) and len(v) - len(u) <= 2:
                    return 0.8
            r = difflib.SequenceMatcher(None, x1, y1).ratio()
            return r if r >= 0.75 else 0.0
        return 0.0
    n = e.get("dh_len", 0)
    toks = [(str(t[0]), k) for k, t in enumerate(e["tokens"][:n + 9]) if t[1] not in ("gem", "src") and core(t[0])
            and not str(t[0]).startswith("(")]
    intro = {norm(x) for x in ("גמ'", "גמרא", "מתני'", "מתניתין", "גרסי'", "גרסינן", "וגרסי'", "וגרסינן", "בגמ'", "בגמרא", "ובגמ'",
                               "ובגמרא", "תו", "התם", "עלה", "פיסקא", "פסקא", "ואמרי'", "ואמרינן", "דאמרינן", "אמרינן", "שם", "איתמר")}
    skip = 0
    while skip < len(toks) and norm(toks[skip][0]) in intro:
        skip += 1
    stop = next((i for i, (w, k) in enumerate(toks) if k >= n - 1 and k < n and re.search(r"[.:]$", w)), None)
    etc = ("וכו", "כו", "וגו", "ע")
    while skip < len(toks) and skip and norm(toks[skip][0]) in etc:
        skip += 1
    # (no stop and no opening: the commentator's own talk, unless it is the Rif's words
    # nearly all: "והני מילי באשת כהן דליכא אלא חד")
    prose = stop is None and not skip
    dh = [w for w, _k in (toks[skip:stop + 1] if stop is not None else toks[skip:skip + 6])]
    cut = next((i for i, w in enumerate(dh) if norm(w) in etc), None)
    dh = (dh[:cut] if cut is not None else dh)[:6]
    if not dh or (stop is None and len(dh) < (6 if prose else 4)):
        return None
    if len(dh) == 1 and hi - lo > 900:
        return None
    tail = lambda x: re.sub("[אה]$", "", x)
    pairs = []
    best = None
    for q in range(lo, hi + 1):
        if len(dh) == 1:
            r = same(dh[0], words[q])
            # (one word: of its own letters, a letter or two about it; not only like it --
            # "אדרכתא" is not "אריכא")
            a_, b_ = (tail(re.sub("[וי]", "", core(x))) for x in (dh[0], words[q]))
            n_ = len(core(dh[0]))
            near = r >= 0.95 or (len(b_) - len(a_) <= 2 and a_ in b_) or (len(a_) - len(b_) <= 2 and b_ in a_)
            like = n_ >= 4 and min(len(a_), len(b_)) >= 3 and abs(len(a_) - len(b_)) <= 1 and a_[0] == b_[0]
            if (core(dh[0]) == core(words[q]) and n_ >= 3 or r >= 0.75 and n_ >= 3 and min(len(a_), len(b_)) >= 2
                    and (near and (n_ >= 4 or len(a_) >= 3) or like)) and (best is None or r > best[0]):
                best = (r, q)
            continue
        if same(dh[0], words[q]) < 0.75 and (len(dh) < 3 or same(dh[1], words[q]) < 0.75):
            continue
        p, got = q - 1, 0.0
        for x in dh:
            m = max(((same(x, words[j]), -j) for j in range(p + 1, min(hi + 1, p + 4))), default=(0.0, 0))
            if m[0] >= 0.75:
                got += m[0]
                p = -m[1]
        r = got / len(dh)
        if q < hi and same(dh[0], words[q]) >= 0.95 and same(dh[1], words[q + 1]) >= 0.95:
            pairs.append(q + 1)
        if r >= (0.8 if len(dh) <= 2 or prose else 0.62 if stop is not None else 0.75) and (best is None or r > best[0] + 0.05):
            best = (r, p)
    # (its first two words as they are, once only: "כה תאמרו אביך צוה" for the Rif's "כה
    # תאמרו ליוסף וגו'")
    if best is None and stop is not None and len(pairs) == 1 and min(len(core(x)) for x in dh[:2]) >= 2 \
            and sum(len(core(x)) for x in dh[:2]) >= 6:
        return pairs[0]
    return best and best[1]


def is_hadran(toks, k):
    """Whether the end of a perek ("הדרן עלך ...", "סליקו להו ...") begins at word k; not the
    word in the run of the text ("פירושי דלא סליקו ומשום הכי")."""
    w = norm(str(toks[k][0]))
    nxt = norm(str(toks[k + 1][0])) if k + 1 < len(toks) else ""
    return w == "הדרנ" and nxt in ("עלכ", "פרק") or w == "סליקו" and nxt in ("להו", "להונ")


def hadran_at(toks):
    return next((k for k in range(len(toks)) if is_hadran(toks, k)), None)


def split_hadran(rif, masechet):
    """The Rif's own הדרן with the next perek running on after it in one passage ("הדרן עלך
    מציאת האשה המדיר את אשתו ..."): two passages, so that the perek opens as every perek
    does. The הדרן ends where the next perek's name (data/perakim.txt) begins."""
    bare = lambda w: w[1:] if w[:1] == "ו" and len(w) > 3 else w      # (ואלו נערות: אלו נערות)
    names = [[bare(norm(w)) for w in x.split()] for x in perakim_of(masechet)]
    out, n, carry = [], 0, []
    for p in rif:
        t = p["tokens"] = carry + p["tokens"]
        if carry:
            p["dafs"] = [(k + len(carry) if k else 0, d) for k, d in p["dafs"]]
            carry = []
        q = hadran_at(t)
        # (the amud's mark after the הדרן opens the next perek)
        cut = next((k for k in range(q + 2, min(len(t), q + 12)) if t[k][0] == "(דף"), None) if q is not None else None
        if q is not None and cut is None:
            ws = [bare(norm(str(x[0]))) for x in t]
            for i, nm in enumerate(names[:-1]):
                if any(ws[a:a + len(nm)] == nm for a in range(q + 2, q + 5)):
                    nx = names[i + 1]
                    cut = next((k for k in range(q + 2 + len(nm), min(len(t), q + 12)) if ws[k:k + 1] == nx[:1]), None)
                    break
        if cut is None:
            out.append(p)
            continue
        n += 1
        daf = [d for k, d in p["dafs"] if k <= cut][-1]
        out.append({**p, "tokens": t[:cut], "dafs": [(k, d) for k, d in p["dafs"] if k < cut]})
        if len(t) - cut <= 2 and p is not rif[-1]:
            carry = t[cut:]
        else:
            out.append({**p, "tokens": t[cut:], "daf": daf, "dafs": [(0, daf)] + [(k - cut, d) for k, d in p["dafs"] if k > cut]})
    rif[:] = out
    return n


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read().replace("\r", "").split("\n")


VILNA_ADD = os.path.join(os.path.dirname(__file__), "..", "data", "vilna_add.txt")


def vilna_add(m, part, lines, path=VILNA_ADD):
    """Passages the digital text lost (and its sister texts with it), given from the printed
    page: data/vilna_add.txt, masechet | part | the words before | the passage. A place that is
    not found is an error: the book would go out without the passage."""
    if not os.path.exists(path):
        return lines
    for row in read(path):
        f = [x.strip() for x in row.split("|")]
        if row.startswith("#") or len(f) < 4 or f[0] != m or f[1] != part:
            continue
        ws = f[2].split()
        rx = re.compile(r"(?:<[^>]*>|\s)*\s".join(re.escape(w) for w in ws) + r"(?:<[^>]*>)*")
        at = [(k, g) for k, l in enumerate(lines) for g in rx.finditer(l)]
        if len(at) != 1:
            raise ValueError(f"data/vilna_add.txt: {m} {part}: {len(at)} places for: {f[2]}")
        k, g = at[0]
        l = lines[k]
        new = (l[:g.end()] + " " + f[3] + " " + l[g.end():]).split("//")
        lines = lines[:k] + [x.strip() for x in new if x.strip()] + lines[k + 1:]
    return lines


def gem_daf(label):
    """'(דף ב ע"א)' or 'ב.' -> a sortable number (amud)."""
    m = re.search(r"([א-ת]+)\s*(?:ע\"([אב])|([.:]))", label)
    if not m:
        return None
    n = sum({"א": 1, "ב": 2, "ג": 3, "ד": 4, "ה": 5, "ו": 6, "ז": 7, "ח": 8, "ט": 9, "י": 10, "כ": 20, "ל": 30,
             "מ": 40, "נ": 50, "ס": 60, "ע": 70, "פ": 80, "צ": 90, "ק": 100, "ר": 200, "ש": 300, "ת": 400}.get(c, 0)
            for c in m.group(1))
    side = 1 if (m.group(2) == "ב" or m.group(3) == ":") else 0
    return n * 2 + side


SIMAN_HEAD = re.compile(r"^(?:הלכה|סימן|סעיף)?\s*([א-ת]{1,4})['\"׳״]?$")


def parse_rosh(lines):
    """-> [{'perek': name, 'num': siman letter, 'paras': [tokens]}]. The headings differ
    from masechet to masechet (פרק / הלכה, a section of halachot and bare numbers, הלכה
    with no perek, ...): a heading that is a number (with הלכה, סימן or סעיף before it or
    not) begins a siman, any other heading is the name of the perek (or section) that
    follows; text before the first number of a section is a siman of its own."""
    simanim, perek, fresh = [], "", True
    for l in lines[1:]:
        m = re.match(r"\s*<h(\d)>(.*?)</h\1>", l)
        if m:
            head = re.sub(r"<[^>]+>", "", m.group(2)).strip()
            if not head:
                continue
            n = SIMAN_HEAD.match(head)
            if n and m.group(1) != "1":
                simanim.append({"perek": perek, "num": n.group(1), "paras": []})
                fresh = False
            elif m.group(1) != "1":
                perek, fresh = head, True
            continue
        if l.startswith("<h") or not l.strip():
            continue
        t = tokens(l)
        if not t:
            continue
        if fresh or not simanim:
            if not simanim and not perek:
                continue      # the name of the book, before any heading
            simanim.append({"perek": perek, "num": heb(sum(1 for x in simanim if x["perek"] == perek) + 1),
                            "paras": []})
            fresh = False
        if t and re.match(r"^\(\S{1,3}\)$", t[0][0]):
            t = t[1:]
        if t and not simanim[-1]["paras"] and t[0][0] == simanim[-1]["num"]:
            t = t[1:]
        # "הדרן עלך ..." at the end of a perek: a line of its own (the source has it
        # run on, sometimes after a stray 0)
        # (or a stray 9, or stuck to the word before: "הם:הדרן"; or misspelled: "0רדרן עלך")
        for k in range(len(t) - 1, -1, -1):
            g = re.match(r"^(.*?[.:])?\d*[הרד]דרן$", t[k][0])
            if g and k + 1 < len(t) and norm(t[k + 1][0]) == "עלכ":
                t[k][0] = "הדרן"
                if g.group(1):
                    t.insert(k, [g.group(1), *t[k][1:]])
        h = next((k for k, x in enumerate(t) if x[0].lstrip("0") == "הדרן"), None)
        # (and "סליק מסכת יבמות" at the end of the masechet, run on at its last words)
        if h is None:
            h = next((k for k, x in enumerate(t) if len(t) - k <= 5 and x[0].strip(".:") in ("סליק", "סליקא")
                      and any(y[0].strip(".:") in ("מסכת", "מסכתא") for y in t[k + 1:k + 4])), None)
        if h is not None:
            t[h][0] = t[h][0].lstrip("0")
            hadran = [[w, "hadran"] for w, *_ in t[h:]]
            hadran[-1][0] = hadran[-1][0].rstrip(".:")
            t = t[:h]
        if t:
            simanim[-1]["paras"].append(t)
        if h is not None:
            simanim[-1]["paras"].append(hadran)
    # (גמ' or מתני' on a line alone in the source, the siman's number after it: it opens the
    # words that follow, never a line of its own)
    for i, x in enumerate(simanim):
        for q, p in enumerate(x["paras"]):
            if len(p) == 1 and norm(p[0][0]) in ("גמ", "גמרא", "מתני", "מתניתינ"):
                nxt = x["paras"][q + 1] if q + 1 < len(x["paras"]) else \
                    simanim[i + 1]["paras"][0] if i + 1 < len(simanim) and simanim[i + 1]["paras"] else None
                if nxt is not None and nxt[0][1] != "hadran":
                    nxt.insert(0, p[0])
                    x["paras"][q] = []
        x["paras"] = [p for p in x["paras"] if p]
    return [x for x in simanim if x["paras"]]


def parse_rif(lines):
    """-> [{'tokens', 'daf' (Rif page label at the start), 'dafs': [(word index, label)]}]"""
    paras, daf, pending = [], None, None
    for l in lines[1:]:
        m = re.match(r"\s*<h2>\s*דף\s*(.*?)\s*</h2>", l)
        if m:
            daf = m.group(1)
            pending = daf
            continue
        if l.startswith("<h") or not l.strip() or daf is None:
            continue
        t = tokens(l)
        if not t:
            continue
        prev = paras[-1] if paras else None
        if pending and prev and not re.search(r"[:.]\)?$", prev["tokens"][-1][0]):
            prev["dafs"].append((len(prev["tokens"]), daf))
            prev["tokens"].extend(t)
        else:
            paras.append({"tokens": t, "daf": daf, "dafs": [(0, daf)]})
        pending = None
    return paras


def parse_comm(lines):
    """A commentary on the Rif, by the Rif's pages -> [{'daf', 'tokens'}]"""
    out, daf = [], None
    for l in lines[1:]:
        m = re.match(r"\s*<h2>\s*דף\s*(.*?)\s*</h2>", l)
        if m:
            daf = m.group(1)
            continue
        if l.startswith("<h") or not l.strip() or daf is None:
            continue
        t = tokens(l)
        if t:
            out.append({"daf": daf, "tokens": t})
    return out


def mark_labels(paras):
    """'גמ'' after the Mishna and 'מתני'' after the Gemara, where a new part begins (at the
    start of a passage or after a full stop), are set in their own font."""
    for toks in paras:
        for i, t in enumerate(toks):
            # only where a part begins: at the start, or after a colon (not a full stop)
            prev = next((toks[j][0] for j in range(i - 1, -1, -1) if not re.match(r"^[\[(]", toks[j][0])), None)
            if norm(t[0]) in ("גמ", "גמרא", "מתני", "מתניתין") and (prev is None or re.search(r":$", prev)):
                t[1] = "label"


# ---------------------------------------------------------------- quotations

def grams(words, n):
    seq = [w for w in (norm(x) for x in words) if w]
    return {tuple(seq[i:i + n]) for i in range(len(seq) - n + 1)}


def mark_quotes(toks, ref, excl, n=4, min_run=6):
    """Make bold the runs of words (min_run or more) of toks that come from ref and not
    from excl (sets of n-grams)."""
    idx = [i for i, t in enumerate(toks) if norm(t[0])]
    seq = [norm(toks[i][0]) for i in idx]
    hit = [False] * len(seq)
    for k in range(len(seq) - n + 1):
        g = tuple(seq[k:k + n])
        if g in ref and g not in excl:
            for j in range(k, k + n):
                hit[j] = True
    k = 0
    count = 0
    while k < len(seq):
        if hit[k]:
            e = k
            while e < len(seq) and hit[e]:
                e += 1
            if e - k >= min_run:
                for j in range(k, e):
                    toks[idx[j]][1] = True
                    count += 1
            k = e
        else:
            k += 1
    return count


def loose(w):
    """A word for finding quotations: without vav and yod, so that full and defective
    spellings match."""
    return re.sub("[וי]", "", norm(w)).replace("מ", "נ") if norm(w) else ""


def lwords(w):
    """A word for finding quotations, abbreviations written out: [loose words]."""
    ex = expand(w)
    if ex:
        return [x for x in (loose(e) for e in ex) if x]
    x = loose(w)
    return [x] if x else []


# (an abbreviation read by the word before it: בב"ח after רבה is בר בר חנה, else בבעל חוב)
NAMED = {"רבה", "ורבה", "דרבה", "לרבה", "כרבה", "מרבה", "רב", "ורב", "דרב", "לרב"}


GENTILE = [True]       # (off while the commentary is set against Rashi and the Gemara)


def lseq(toks, gentile=None):
    """-> (loose words, index of the token each comes from). gentile: the censors' words for
    a gentile read as one (for the Rosh against the Rif; not for the commentary against the
    Gemara, where the user's marks keep them apart)."""
    if gentile is None:
        gentile = GENTILE[0]
    seq, src = [], []
    for i, t in enumerate(toks):
        w = t[0] if isinstance(t, list) else t
        if norm(w) == norm('בב"ח'):
            prev = toks[i - 1] if i else ""
            prev = prev[0] if isinstance(prev, list) else prev
            words = ["בר", "בר", "חנה"] if norm(prev) in {norm(x) for x in NAMED} else ["בבעל", "חוב"]
            for x in (loose(e) for e in words):
                seq.append(x)
                src.append(i)
            continue
        # (a gentile as the censors wrote him: עובד כוכבים, עכו"ם, גוי, נכרי for כותי: all
        # read as עובד כוכבים, as the Rif and the Rosh have them each in another way)
        nw = norm(w)
        k2 = None if not gentile else next((k for k in range(0, 3) if all(c in "ולדשבמהכ" for c in nw[:k]) and
                   nw[k:] in ("כותי", "כותימ", "גוי", "גוימ", "נכרי", "נכרימ", "עכומ")), None)
        if k2 is not None:
            for x in (loose(nw[:k2] + "עובד"), loose("כוכבים")):
                seq.append(x)
                src.append(i)
            continue
        for x in lwords(w):
            seq.append(x)
            src.append(i)
    return seq, src


def nwords(src, a, b):
    """How many words of the text the loose words a..b-1 come from (an abbreviation
    written out is one word)."""
    return len(set(src[a:b]))


def loose_counts(words, n):
    seq = lseq(words)[0]
    out = {}
    for i in range(len(seq) - n + 1):
        g = tuple(seq[i:i + n])
        out[g] = out.get(g, 0) + 1
    return out


# words that change what is said: a quotation with one of them that the source has not
# is not the source's wording (the Rif says צריך, the Rosh לא צריך)
MEANING = {norm(w) for w in """לא ולא דלא שלא אין ואין דאין שאין אינו ואינו אינה אינן ליכא וליכא לית ולית לאו ולאו
    אי ואי אסור ואסור מותר ומותר שרי ושרי חייב וחייב פטור ופטור כשר וכשר פסול ופסול טמא וטמא טהור וטהור
    אבל ואבל אלא בלא ובלא חוץ""".split()}


def stem(x):
    """A loose word without a one-letter prefix and a final ה or א, so that באיסקופה and
    אסקופה, ארבע and ארבעה match."""
    if len(x) > 3 and x[0] in "בהדלשכ":
        x = x[1:]
    if len(x) > 3 and x[-1] in "הא":
        x = x[:-1]
    return x


OPENERS = {norm(w) for w in """קשיא וקשיא אמר כתב והא הא או תנו יש וכל ואם ה"ג אלא שמא פי' פירוש עלה עוד ועוד
    ומיהו מיהו ואי אי ולענין וכן וכתב ומ"מ מ"מ ואיכא איכא והיכא היכא ואע"ג אע"ג ונראה נראה""".split()}


def extend_dibburim(comm, rif, most=6):
    """A dibbur the source marks short (only אע"פ of "אע"פ שבסקילה"): on to the words that
    go on with it in the Rif's passage, to the end of what the Rif says there at most
    `most` words more, not over a full stop. -> words added."""
    count = 0
    for e in comm:
        toks = e["tokens"]
        j = e.get("para")
        if j is None:
            continue
        ref = [loose(t[0]) for jj in range(max(0, j - 1), min(len(rif), j + 2)) for t in rif[jj]["tokens"]]
        k = 0
        while k < len(toks):
            if toks[k][1] != "dh":
                k += 1
                continue
            e2 = k
            while e2 < len(toks) and toks[e2][1] == "dh":
                e2 += 1
            run = [loose(t[0]) for t in toks[k:e2] if loose(t[0])]
            # (a word that opens the commentator's own words, bold in the source as the head
            # of a paragraph, not a dibbur: "קשיא הלכתא אהלכתא ..." is his question)
            if e2 - k == 1 and norm(toks[k][0]) in OPENERS:
                k = e2
                continue
            # (not the commentary's own words: גרסינן, סליקו, אמר המחבר)
            if run and norm(toks[k][0]) not in ("גרסינ", "וגרסינ", "גרסי", "וגרסי", "סליקו", "אמר") \
                    and not re.search(r"[.:]$", toks[e2 - 1][0]):
                at = [q for q in range(len(ref) - len(run) + 1) if ref[q:q + len(run)] == run]
                if at:
                    q, add = at[0] + len(run), 0
                    while e2 < len(toks) and q < len(ref) and add < most and toks[e2][1] is False \
                            and loose(toks[e2][0]) == ref[q]:
                        toks[e2][1] = "dh"
                        add += 1
                        count += 1
                        e2, q = e2 + 1, q + 1
                        if re.search(r"[.:]$", toks[e2 - 1][0]):
                            break
                    # (the comment's own dibbur grown: its length too, or the words added
                    # come out in Rashi's letters where they are his, "שלום" | "אהלך")
                    if k < e.get("dh_len", 0) < e2:
                        e["dh_len"] = e2
            k = e2
    return count


def stem2(x):
    """A loose word without up to two letters of prefix and a final ו, ה, א or י, for a
    quotation said a little differently (להכות and להכותו, את אביו and לאביו).
    (רב, רבי and רבן are one: the Rosh's ר' for the Rif's רבן)"""
    if x in ("רבי", "רבנ"):
        return "רב"
    for _ in range(2):
        if len(x) > 3 and x[0] in "ודהבלמשכ":
            x = x[1:]
    if len(x) > 3 and x[-1] in "והאי":
        x = x[:-1]
    return x


def bridge_quotes(toks, ref_toks, found, para_of, most=12, edge=8):
    """Holes in the bold of a quotation (the Rosh quoting the Rif): between two stretches
    found, the words of toks between them are bold too where they are the Rif's words
    between the same two places (a word or two changed, added or left out: the Oz Vehadar
    Rosh has them bold), not across a word that changes the meaning and not where the
    quoting text speaks for itself (פי', כלומר); and a stretch goes on to the edges of
    the quotation while its words go on to be the Rif's. -> words made bold."""
    def forms(t):
        out = set()
        for x in lwords(t[0]):
            out.add(stem2(x))
            if len(x) >= 3 and x[0] in "ודהבלמשכ":
                out.add(stem2(x[1:]))
            if len(x) == 3 and x[-1] in "הא":
                out.add(x[:2])
        return out
    S = [forms(t) for t in toks]
    R = [forms(t) for t in ref_toks]
    count = 0

    def like(a, b):
        """the same word, or one said a little differently (a letter changed, added or left out)"""
        if a == b:
            return True
        if min(len(a), len(b)) < 4 or abs(len(a) - len(b)) > 1:
            return False
        # one edit at most
        if len(a) == len(b):
            return sum(x != y for x, y in zip(a, b)) <= 1
        if len(a) > len(b):
            a, b = b, a
        return any(b[:k] + b[k + 1:] == a for k in range(len(b)))

    def meets(fs, gs):
        return any(like(a, b) for a in fs for b in gs)

    def plain(k):
        return toks[k][1] is False

    def bold(ks):
        nonlocal count
        for k in ks:
            if toks[k][1] is False:
                toks[k][1] = True
                count += 1

    def own(k):
        n = norm(toks[k][0])
        return n in OWN or n in ("קיל", "וקיל", "דקיל", "והלכתא") or toks[k][0].startswith("(") or toks[k][1] not in (False, True)
    order = sorted(found)
    for (a1, b1, c1, d1), (a2, b2, c2, d2) in zip(order, order[1:]):
        gs = list(range(b1 + 1, a2))
        if not gs or len(gs) > most or para_of[b1] != para_of[a2] or not all(plain(k) for k in gs):
            continue
        if not (d1 < c2 <= d1 + most + 1):
            continue
        gr = list(range(d1 + 1, c2))
        if any(own(k) for k in gs):
            continue
        # (the words of the Rif a little around its gap: a word the two put in another place)
        around = range(max(0, d1 - 3), min(len(ref_toks), c2 + 3))
        theirs = {norm(ref_toks[k][0]) for k in around}
        if any(norm(toks[k][0]) in MEANING and norm(toks[k][0]) not in theirs for k in gs):
            continue
        rbag = set().union(*(R[k] for k in around)) if around else set()
        hit = sum(1 for k in gs if meets(S[k], rbag))
        if (gr and hit * 2 >= len(gs) and len(gs) - hit <= 3) or (not gr and len(gs) <= 2):
            bold(gs)
    # the edges: on from the end of a stretch (and back from its start) while the words are
    # the Rif's next (or before) words, to the end of the sentence at most
    for a, b, c, d in order:
        for step in (1, -1):
            i, j = (b + 1, d + 1) if step == 1 else (a - 1, c - 1)
            took, n = [], 0
            while 0 <= i < len(toks) and 0 <= j < len(ref_toks) and n < edge and para_of[i] == para_of[a]:
                if not plain(i) or own(i):
                    break
                si, rj = S[i], R[j]
                nxt = j + step
                if meets(si, rj):
                    took.append(i)
                    i, j, n = i + step, j + step, n + 1
                elif 0 <= nxt < len(ref_toks) and meets(si, R[nxt]):
                    took.append(i)
                    i, j, n = i + step, nxt + step, n + 1
                elif 0 <= i + step < len(toks) and norm(toks[i][0]) not in MEANING and meets(S[i + step], rj) \
                        and plain(i + step):
                    took += [i, i + step]
                    i, j, n = i + 2 * step, j + step, n + 2
                else:
                    break
                end = toks[took[-1]][0] if step == 1 else toks[i - step][0]
                if step == 1 and re.search(r"[.:]$", end):
                    break
                if step == -1 and 0 <= i and re.search(r"[.:]$", toks[i][0]):
                    break
            bold(took)
    return count


def mark_aligned(toks, ref_toks, n=4, min_run=4, big=12, mid=7, near=40, far=200, max_occ=60, found=None,
                 loose_words=False, fill=None):
    """Make bold in toks every stretch (min_run words or more) of the text of ref_toks,
    each word of ref_toks used once. Long shared stretches are taken first; a line that
    appears in toks more than once but in ref_toks once goes with the occurrence that
    stands next to a stretch already taken (near it in both texts), not with a
    stray repetition. A stretch shorter than mid words is taken only within far words (in
    both texts) of one already taken. found (a list), if given, gets each stretch taken as (first and last
    token in toks, first and last token in ref_toks).
    With loose_words, words match without a one-letter prefix and a final ה or א (stem).
    With fill = (a, b), the words between two stretches taken are bold too where at most a
    words of toks and b of ref_toks (words of the text: an abbreviation is one) are between them (a word or two the quoting text adds or
    changes inside a quotation)."""
    S, src = lseq(toks)
    R, rsrc = lseq(ref_toks)
    if loose_words:
        S, R = [stem(x) for x in S], [stem(x) for x in R]
    index = {}
    for p in range(len(R) - n + 1):
        index.setdefault(tuple(R[p:p + n]), []).append(p)
    runs = []
    for i in range(len(S) - n + 1):
        ps = index.get(tuple(S[i:i + n]))
        if not ps or len(ps) > max_occ:
            continue
        for p in ps:
            if i and p and S[i - 1] == R[p - 1]:
                continue    # inside a stretch found from its start
            L = n
            while i + L < len(S) and p + L < len(R) and S[i + L] == R[p + L]:
                L += 1
            runs.append((L, i, p))
    used_r, bold_s, taken = bytearray(len(R)), bytearray(len(S)), []

    def take(L, i, p):
        k = 0
        while k < L:
            if used_r[p + k] or bold_s[i + k]:
                k += 1
                continue
            e = k
            while e < L and not used_r[p + e] and not bold_s[i + e]:
                e += 1
            if nwords(src, i + k, i + e) >= min_run and nwords(rsrc, p + k, p + e) >= min_run:
                for j in range(k, e):
                    used_r[p + j] = bold_s[i + j] = 1
                taken.append((i + k, p + k, e - k))
            k = e

    runs.sort(reverse=True)
    for L, i, p in runs:
        if L >= big:
            take(L, i, p)

    def beside(L, i, p):
        for ti, tp, tl in taken:
            if (abs(p - (tp + tl)) < near or abs(tp - (p + L)) < near) and \
                    (abs(i - (ti + tl)) < 2 * near or abs(ti - (i + L)) < 2 * near):
                return 1
        return 0

    def close(L, i, p):
        a = bisect.bisect_left(taken_p, (p - far,))
        for tp, ti in taken_p[a:]:
            if tp > p + L + far:
                break
            if abs(ti - i) < 2 * far:
                return True
        return False

    # a shorter stretch (a name, a few words) is taken only near a place in both texts
    # where the two already go together; otherwise it is a chance meeting of words
    rest = [x for x in runs if x[0] < big]
    rest.sort(key=lambda x: (beside(*x), x[0]), reverse=True)
    while rest:
        left, before = [], len(taken)
        taken_p = sorted((tp, ti) for ti, tp, _ in taken)
        for L, i, p in rest:
            if nwords(src, i, i + L) >= mid or close(L, i, p):
                take(L, i, p)
            else:
                left.append((L, i, p))
        if len(taken) == before:
            break
        rest = left
    if fill:
        order = sorted(taken)
        for (i1, p1, l1), (i2, p2, l2) in zip(order, order[1:]):
            gs, gr = i2 - (i1 + l1), p2 - (p1 + l1)
            if 0 < gs and 0 <= gr and nwords(src, i1 + l1, i2) <= fill[0] and nwords(rsrc, p1 + l1, p2) <= fill[1]:
                # not across a word that changes the meaning, which the source has not there
                theirs = {norm(ref_toks[k][0]) for k in set(rsrc[p1 + l1:p2])}
                if any(norm(toks[k][0]) in MEANING and norm(toks[k][0]) not in theirs for k in set(src[i1 + l1:i2])):
                    continue
                for k in range(i1 + l1, i2):
                    bold_s[k] = 1
    count = 0
    for k, b in enumerate(bold_s):
        if b and toks[src[k]][1] is False:
            toks[src[k]][1] = True
            count += 1
    if found is not None:
        found.extend((src[i], src[i + L - 1], rsrc[p], rsrc[p + L - 1]) for i, p, L in taken)
    return count


def parse_rashi(lines):
    """Rashi on the Gemara -> [{'amud', 'dh': loose words of the dibbur hamatchil,
    'words': loose words of the dibbur and the comment}]"""
    out, amud = [], None
    for l in lines[1:]:
        m = re.match(r"\s*<h2>\s*דף\s*(.*?)\s*</h2>", l)
        if m:
            amud = gem_daf(m.group(1))
            continue
        l = re.sub(r"\s[–—]\s", " - ", l)        # some files have another dash
        if l.startswith("<h") or amud is None or " - " not in l:
            continue
        dh, _, rest = re.sub(r"<[^>]+>", " ", l).partition(" - ")
        # (a reference in brackets inside Rashi's words, "(דף לח:)": not his words, left
        # out when comparing, as the user said)
        rest = re.sub(r"\((?:דף|לקמן|לעיל|שם)[^()]{0,30}\)", " ", rest)
        # (and a short one with a daf or a verse in it, "(ד.)", "(ויקרא י״ח:י״ז)": not a word
        # of his either; a word of another reading, "(ואזיל)", stays)
        rest = re.sub(r"\((?=[^()]{0,30}\))[^()]*?(?:[א-ת]{1,3}[.:]|\d|[׳״\"'][א-ת]?[:,])[^()]*?\)", " ", rest)
        rest = re.sub(r"\((?:בראשית|שמות|ויקרא|במדבר|דברים|יהושע|שופטים|שמואל|מלכים|ישעיה|ישעיהו|ירמיה|ירמיהו|יחזקאל"
                      r"|הושע|יואל|עמוס|עובדיה|יונה|מיכה|נחום|חבקוק|צפניה|חגי|זכריה|מלאכי|תהלים|משלי|איוב|שיר"
                      r"|רות|איכה|קהלת|אסתר|דניאל|עזרא|נחמיה|דברי)[^()]{0,25}\)", " ", rest)
        dh, rest = dh.replace("''", '"').split(), rest.replace("''", '"').split()
        words, src = lseq(rest)
        dw, dsrc = lseq(dh)
        out.append({"id": len(out), "amud": amud, "dh": dw, "dsrc": dsrc, "words": words, "src": src,
                    "dh_text": dh, "text": rest})
    return out


def passage_amudim(rif, gem_lines):
    """The amud of the Gemara each passage of the Rif is on (by the Gemara it brings; a
    passage that brings none takes the one before it)."""
    gtoks, amud = parse_gemara(gem_lines)
    flat = [j for j, p in enumerate(rif) for _ in p["tokens"]]
    found = []
    mark_aligned([[t[0], False] for p in rif for t in p["tokens"]], gtoks, found=found)
    got = {}
    for a, b, c, d in found:
        got.setdefault(flat[a], []).extend([amud[c][0]] * (b - a + 1))
    out, last = [], None
    for j in range(len(rif)):
        # a passage that brings the Gemara of another masechet meets ours only by chance
        if len(got.get(j, ())) >= 10:
            last = sorted(got[j])[len(got[j]) // 2]
        out.append(last)
    # the middle of the passage and the two on each side of it, so that a passage that
    # brings the Gemara of another place does not move it
    smooth = []
    for j in range(len(out)):
        near = sorted(x for x in out[max(0, j - 2):j + 3] if x is not None)
        smooth.append(near[len(near) // 2] if near else None)
    return smooth


def rashi_whole(e, entries):
    """Three words that are a whole saying of Rashi (his dibbur, or all of what he says on
    it): bold too, though shorter than four (e['rashi_whole']: their tokens). In place."""
    toks = e["tokens"]
    start = e.get("dh_len", 0)
    W, src = lseq(toks)
    S = [stem2(x) for x in W]
    keep = set(e.get("rashi_whole", ()))
    for r in entries:
        # (his own words, not his dibbur: that is the Gemara's, which the commentator quotes)
        for whole in (r["words"],):
            if len(whole) != 3:
                continue
            key = [stem2(x) for x in whole]
            for q in range(len(S) - 2):
                # (where it opens what is said on a dibbur, as Rashi says it: right after the
                # dibbur or a sentence's end; not his three words again inside the
                # commentator's own discussion, "וכנסה סתם ונמצאו עליה נדרים" ...)
                # (or after a word or two of Rashi's dibbur the commentator brings after his own,
                # "חולץ [לה] יבם ושריא לבעלה" for Rashi's on "חולץ לה")
                opens = src[q] == start or (src[q] > 0 and str(toks[src[q] - 1][0]).rstrip().endswith((".", ":"))) or \
                    (src[q] - start <= 2 and all(toks[k][1] in ("rashi", "dh", True) for k in range(start, src[q])))
                if S[q:q + 3] == key and src[q] >= start and opens and \
                        all(toks[src[x]][1] in (False, "rashi") for x in range(q, q + 3)):
                    for x in range(q, q + 3):
                        k = src[x]
                        toks[k] = [toks[k][0], "rashi"] + list(toks[k][2:])
                        keep.add(k)
                    # (by its words too: the indices move when references become one word)
                    e.setdefault("rashi_whole_text", set()).add(
                        tuple(toks[k][0] for k in sorted({src[x] for x in range(q, q + 3)})))
    e["rashi_whole"] = keep


def rashi_edges(e, entries, most=3):
    """The ends of each stretch of Rashi's wording on his own words: a word or two at its
    edge that Rashi has not there ("לא [יוציא כדקתני הכא אין מוציאין]": כדקתני הכא is the
    commentator's) out, and the words just outside it that go on with Rashi's ("שהרי אין
    [כאן אלא ספק...]") in, word by word. In place."""
    toks = e["tokens"]
    start = e.get("dh_len", 0)
    k = start
    while k < len(toks) and toks[k][1] in ("rashi", True, "dh"):
        k += 1
    runs = []
    while k < len(toks):
        if toks[k][1] == "rashi":
            a = k
            while k < len(toks) and toks[k][1] == "rashi":
                k += 1
            runs.append((a, k))
        else:
            k += 1
    for a, b in runs:
        W = [loose(t[0]) for t in toks[a:b]]
        best = None
        for r in entries:
            R = r["words"]
            RS = [stem2(x) for x in R]
            for q in range(len(W) - 2):
                key = [stem2(x) for x in W[q:q + 3]]
                for p in range(len(R) - 2):
                    if RS[p:p + 3] == key:
                        best = (r, q, p)
                        break
                if best:
                    break
            if best:
                break
        if not best:
            continue
        r, q, p = best
        R = r["words"]

        def rw(k, y):
            # (by the loose words, or as written: שתי and ב', שהיה and היה)
            return same_word(loose(toks[k][0]), R[y]) or \
                (y < len(r["src"]) and same_word(toks[k][0], r["text"][r["src"][y]]))
        # where the run begins in Rashi, word by word back from the match
        x, y = a + q - 1, p - 1
        while x >= a and y >= 0 and rw(x, y):
            x, y = x - 1, y - 1
        lo = x + 1
        # on, from the match
        x, y = a + q + 3, p + 3
        while x < b and y < len(R) and rw(x, y):
            x, y = x + 1, y + 1
        hi = x
        # words outside it that go on with Rashi's: word by word, over a word of its own in
        # brackets ("והקרן (ופגמה) שלה"), and over one word of Rashi's or of its own that the
        # other has not where the words after it go on together (as the user decided: bold
        # from where Rashi's sentence begins to where it ends)
        def outward(x, ry, step):
            got, skipped = [], False

            def ok(k):
                # (a word of the text in square brackets, "[אבי אביו ואם אם]", is the text's:
                # it does not stop the bold, as the user decided; a reference in round ones is
                # not here at all)
                return 0 <= k < len(toks) and toks[k][1] in (False, "rashi") and \
                    not any(c in toks[k][0] for c in "()")

            def same(k, r):
                return 0 <= r < len(R) and ok(k) and rw(k, r)
            while (x >= start if step < 0 else x < len(toks)) and 0 <= ry < len(R) and len(got) < most + 1:
                t = toks[x][0]
                if t.startswith("(") and t.rstrip(".,:;").endswith(")"):
                    x += step
                    continue
                if same(x, ry):
                    got.append(x)
                    x, ry = x + step, ry + step
                    continue
                if skipped:
                    break
                if same(x, ry + step) and same(x + step, ry + 2 * step):
                    ry, skipped = ry + step, True
                    continue
                if ok(x) and same(x + step, ry) and same(x + 2 * step, ry + step):
                    got.append(x)
                    x, skipped = x + step, True
                    continue
                break
            return got
        for x in outward(lo - 1, p - (a + q - lo) - 1, -1):
            if toks[x][1] is False:
                toks[x] = [toks[x][0], "rashi"] + list(toks[x][2:])
        for x in outward(hi, p + 3 + (hi - (a + q + 3)), 1):
            if toks[x][1] is False:
                toks[x] = [toks[x][0], "rashi"] + list(toks[x][2:])
        # words inside the run that Rashi has not, two or more together ("שאינו קשור
        # [כלובן ביצה] אלא צלול כמים"): plain, the commentator's own
        rset = set(R)
        z = lo
        while z < hi:
            if not any(same_word(loose(toks[z][0]), y) for y in rset):
                z2 = z
                while z2 < hi and not any(same_word(loose(toks[z2][0]), y) for y in rset):
                    z2 += 1
                if z2 - z >= 2:
                    for q in range(z, z2):
                        toks[q] = [toks[q][0], False] + list(toks[q][2:])
                z = z2
            else:
                z += 1
        # the edges inside the run that are not Rashi's, when what is left is four words or more
        if hi - lo >= 4 and (lo > a or hi < b) and (b - a) - (hi - lo) <= 3:
            for z in list(range(a, lo)) + list(range(hi, b)):
                if not re.search(r"[.:]$", toks[z][0]) or z < lo:
                    toks[z] = [toks[z][0], False] + list(toks[z][2:])


def mark_rashi(toks, entries, gem, value="rashi", gap=3, trace=None, weak=frozenset()):
    """Make bold in a commentary entry what it takes from Rashi (entries: Rashi's comments
    on the place; gem: loose 3-grams of the Gemara), as the Oz Vehadar Rif does:
      * its dibbur hamatchil (marked "dh" in toks), where Rashi has a dibbur with the
        same words;
      * in what it says, Rashi's own words (not the Gemara's): three or more in the order
        Rashi has them, a few words between them at most; or two, opening what it says
        on a dibbur that is Rashi's, where Rashi's comment opens with them;
      * where it says that Rashi explained ("ופירש"י ז"ל ..."), the sentence it brings.
    trace (a list), if given, gets why each stretch is bold: (kind, first and last token,
    the Rashi comment's id, the indices of its words that are the same; for "dh" of its
    dibbur, for "words" of the comment)."""
    seq, src = lseq(toks)
    dh_end = 0
    while dh_end < len(seq) and toks[src[dh_end]][1] == "dh":
        dh_end += 1
    bold = bytearray(len(seq))
    dh = seq[:dh_end]
    mine = []      # Rashi's comments on this dibbur
    for e in entries:
        # the longest run of words the two dibburim share
        r, best = e["dh"], (0, 0, 0)
        for a in range(dh_end):
            for b in range(len(r)):
                L = 0
                while a + L < dh_end and b + L < len(r) and dh[a + L] == r[b + L]:
                    L += 1
                if L > best[2]:
                    best = (a, b, L)
        a, b, L = best
        rt = len(set(e["dsrc"][b:b + L])) if L else 0
        if (L >= 2 and len(set(src[a:a + L])) >= 2 and rt >= 2) or (L == 1 and len(r) == 1 and len(r[0]) >= 4):
            mine.append(e)
            for k in range(a, a + L):
                bold[k] = 1
            if trace is not None:
                trace.append(("dh", src[a], src[a + L - 1], e["id"], sorted(set(e["dsrc"][b:b + L]))))
    # a short dibbur Rashi has half of: all of it
    if dh_end and len(set(src[:dh_end])) <= 5 and sum(bold[:dh_end]) * 2 >= dh_end:
        for k in range(dh_end):
            bold[k] = 1

    def gemara_word(k):
        return any(tuple(seq[j:j + 3]) in gem for j in range(max(0, k - 2), k + 1))

    sseq = [stem(x) for x in seq]
    s2seq = [stem2(x) for x in seq]
    for e in entries:
        r, rsrc = e["words"], e["src"]
        # as in the Rosh: words match without a one-letter prefix and a final ה or א, and
        # not across a word that changes the meaning which Rashi has not there
        at = {}
        for p, w in enumerate(r):
            at.setdefault(stem(w), []).append(p)
        # (and without two letters before it: "הכהנת", Rashi's "כהנת")
        at2 = {}
        for p, w in enumerate(r):
            at2.setdefault(stem2(w), []).append(p)

        def places(x):
            return sorted(set(at.get(sseq[x], ())) | set(at2.get(s2seq[x], ())))
        rtext = e["text"]

        def same_sense(ci, i2, cp, p2):
            mine = {norm(toks[k][0]) for k in set(src[ci + 1:i2])} & MEANING
            if not mine:
                return True
            theirs = {norm(rtext[k]) for k in set(rsrc[cp + 1:p2])}
            return mine <= theirs

        i = dh_end
        while i < len(seq):
            best = []
            for p0 in places(i):
                chain, ci, cp = [(i, p0)], i, p0
                while True:
                    nxt = None
                    for i2 in range(ci + 1, min(len(seq), ci + gap + 1)):
                        ps = [p for p in places(i2) if cp < p <= cp + gap + 1 and same_sense(ci, i2, cp, p)]
                        if ps:
                            nxt = (i2, ps[0])
                            break
                    if not nxt:
                        break
                    chain.append(nxt)
                    ci, cp = nxt
                if len(chain) > len(best):
                    best = chain
            if not best:
                i += 1
                continue
            i0, i1 = best[0][0], best[-1][0]
            dense = len(best) / (i1 - i0 + 1) >= 0.6
            # words of the two texts (an abbreviation is one), leaving out the Gemara's
            # (the Gemara's words count too where Rashi brings them, as the user decided)
            own = [(i, p) for i, p in best if GEMARA_IN_RASHI or not gemara_word(i)]
            n = min(len({src[i] for i, _ in own}), len({rsrc[p] for _, p in own}))
            # two of them at least not among the commentary's commonest words (לא, אבל, כל ...)
            if len({src[i] for i, _ in own if sseq[i] not in weak}) < 2:
                n = 0
            # and words that follow one another in both: three, or two in a chain of four
            run = top = 1
            for (ia, pa), (ib, pb) in zip(best, best[1:]):
                run = run + 1 if (ib == ia + 1 and pb == pa + 1) else 1
                top = max(top, run)
            close = top >= 3 or (top >= 2 and len(best) >= 4)
            # four words of Rashi at least (a little changed is still his), never a word or
            # two torn from what he says
            # (or six words of his one after the other, in both, though some are the Gemara's
            # too: "אנוסת אביו שנשאה אחיו מאביו אחרי כן ומת בלא בנים", his comment copied)
            if (dense and n >= 4 and close and i1 - i0 + 1 >= 4) or top >= 6:
                for k in range(i0, i1 + 1):
                    bold[k] = 1
                if trace is not None:
                    trace.append(("words", src[i0], src[i1], e["id"], sorted({rsrc[p] for _, p in best})))
            i = i1 + 1 if dense and len(best) >= 2 else i + 1
    # "ופירש"י ז"ל ...": not the whole sentence any more (the user: the commentator often
    # gives Rashi's view in his own words, which stay plain; only Rashi's words are bold,
    # found above like any other)
    for k in (range(len(seq)) if SAID_RULE else ()):
        if not rashi_marker(toks[src[k]][0]) or (k and src[k - 1] == src[k]):
            continue
        # (not "ולא פירש"י ז"ל כן", nor "וכן פירש"י ז"ל": that says he did not, or that he
        # said what was said before; nothing of his follows)
        if any(norm(toks[x][0]) in ("לא", "ולא", "ולאו", "לאו") for x in range(max(0, src[k] - 2), src[k])):
            continue
        q = src[k] + 1
        while q < len(toks) and norm(toks[q][0]) in ("זל", "זצל"):
            q += 1
        if q < len(toks) and norm(toks[q][0]).rstrip(".:") in ("כנ", "כך", "הכי", "כדפרישית"):
            continue
        e = q
        while e < len(toks) and e - q < 30 and not re.search(r"[.:]$", toks[e][0]):
            e += 1
        if e < len(toks) and e - q < 30:
            for k2, sk in enumerate(src):
                if q <= sk <= e:
                    bold[k2] = 1
            if trace is not None:
                trace.append(("said", q, e, None, []))
    count = 0
    for k, b in enumerate(bold):
        t = toks[src[k]]
        if b and t[1] != value:
            t[1] = value
            count += 1
    return count


REF_IN = re.compile(r"(?:^|\s)(?:[א-ת]{1,3}[.:]|דף|ס'|סי'|סימן|\d+)(?=\s|$|[,;)])")


def ref_groups(toks, start=0):
    """The indices of the tokens of each reference in round brackets in toks from start:
    "(נ:)", "(קדושין נג. ודף צד:)", "(ס' ב)" (a word of another reading, "(צרתה)", is not
    one)."""
    out, k = [], start
    while k < len(toks):
        w = toks[k][0]
        if isinstance(w, str) and w[:1] in "([":
            # (in square brackets too, "[דף לא:]", as the source writes some of them)
            close = ")" if w[0] == "(" else "]"
            e = next((q for q in range(k, min(len(toks), k + 7))
                      if str(toks[q][0]).rstrip(".,:;").endswith(close)), None)
            if e is not None:
                inner = re.sub(r"[\])][.,:;]*$", "", " ".join(str(toks[q][0]) for q in range(k, e + 1)))[1:]
                if REF_IN.search(" " + inner + " "):
                    out.append(list(range(k, e + 1)))
                    k = e + 1
                    continue
        k += 1
    return out


def rashi_extend(e, entries, most=4):
    """Each stretch of Rashi's wording on to where Rashi's sentence goes (and back to where it
    begins), word by word while the words go on together with his: "*חולץ *לשתיהן. [דלא
    ידע] *אי *זו *היא *יבמתו" for Rashi's "דלא ידע אי זו היא יבמתו". Up to most words each
    way, not into the dibbur, a word in brackets or a stretch of another kind. In place."""
    toks = e["tokens"]
    start = e.get("dh_len", 0)
    seqs = []
    for r in entries:
        # (his dibbur with what he says on it, one run of his words: "אמו אנוסת אביו
        # שנשאה...", as the user decided, what Rashi brings is bold, his dibbur too)
        W = list(r["dh"]) + list(r["words"])
        T = [r["dh_text"][k] for k in r["dsrc"]] + [r["text"][k] for k in r["src"]]
        seqs.append(([stem2(x) for x in W], W, T))

    def split(k, k2, T, y):
        # (two words of the commentator's for one of Rashi's: "שאם מת", Rashi's "שמת")
        if not (0 <= k < len(toks) and 0 <= k2 < len(toks)) or not (0 <= y < len(T)):
            return False
        a_, b_ = str(toks[k][0]), str(toks[k2][0])
        if toks[k][1] is not False or toks[k2][1] is not False:
            return False
        w = norm(T[y]).rstrip(".,:;")
        na, nb = norm(a_).rstrip(".,:;"), norm(b_).rstrip(".,:;")
        return len(na) >= 2 and len(nb) >= 2 and w == na[0] + nb and na[0] in "שדוכ"

    def same(k, S, W, T, y):
        w = toks[k][0]
        if not isinstance(w, str) or any(c in w for c in "()[]") or toks[k][1] is not False:
            return False
        lw = lseq([[w, False]])[0]
        if len(lw) != 1:
            return False
        # (or a letter before it said otherwise, "דכל" for Rashi's "לכל", a small change
        # that does not change the meaning, as the user decided)
        na, nb = norm(w).rstrip(".,:;"), norm(T[y]).rstrip(".,:;")
        pre = len(na) >= 3 and len(nb) >= 3 and na[1:] == nb[1:] and na[0] in "ודהלבש" and nb[0] in "ודהלבש"
        return stem2(lw[0]) == S[y] or same_word(lw[0], W[y]) or same_word(w, T[y]) or pre
    changed = True
    rounds = 0
    while changed and rounds < 3:
        changed, rounds = False, rounds + 1
        k = start
        runs = []
        while k < len(toks):
            if toks[k][1] == "rashi":
                a = k
                while k < len(toks) and toks[k][1] == "rashi":
                    k += 1
                runs.append((a, k))
            else:
                k += 1
        for a, b in runs:
            if b - a < 3:
                continue
            Wr, srcr = lseq(toks[a:b])
            # (an abbreviation in it is no matter: its ends are what is compared)
            if len(Wr) < 3:
                continue
            Sr = [stem2(x) for x in Wr]
            for S, W, T in seqs:
                # (the end of the stretch in this comment of Rashi's)
                for y in range(len(S) - 2):
                    if S[y:y + 3] == Sr[-3:]:
                        x, z, got = b, y + 3, []
                        while x < len(toks) and z < len(S) and len(got) < most:
                            if same(x, S, W, T, z):
                                got.append(x)
                                x, z = x + 1, z + 1
                            elif split(x, x + 1, T, z):
                                got += [x, x + 1]
                                x, z = x + 2, z + 1
                            else:
                                break
                        for g in got:
                            toks[g] = [toks[g][0], "rashi"] + list(toks[g][2:])
                            changed = True
                        if got:
                            break
                # (and its start)
                for y in range(len(S) - 2):
                    if S[y:y + 3] == Sr[:3]:
                        x, z, got = a - 1, y - 1, []
                        while x >= start and z >= 0 and len(got) < most:
                            if same(x, S, W, T, z):
                                got.append(x)
                                x, z = x - 1, z - 1
                            elif x - 1 >= start and split(x - 1, x, T, z):
                                got += [x, x - 1]
                                x, z = x - 2, z - 1
                            else:
                                break
                        for g in got:
                            toks[g] = [toks[g][0], "rashi"] + list(toks[g][2:])
                            changed = True
                        if got:
                            break


def rashi_gaps(e, entries, gap=3):
    """A few words of the commentator's between two stretches of Rashi's wording that go on
    one after the other in Rashi ("...לא תתן לבנו [קאי וה"ק] כי יסיר בעל בתך..." for
    Rashi's "...לא תתן לבנו כי יסיר בעל בתך"): bold, so that what is bold reads as one
    text, as the user asked. Within a sentence; not over a reference. In place."""
    toks = e["tokens"]
    start = e.get("dh_len", 0)
    # (Rashi's dibbur with his words: the commentator brings it in the middle, "מחמת בעלה
    # [ניזונית משל בעלה] שכתב לה" for Rashi's "נזונת משל בעלה. שכן כתב לה")
    seqs = [[stem2(x) for x in list(r["dh"]) + list(r["words"])] for r in entries]
    lseqs = [list(r["dh"]) + list(r["words"]) for r in entries]
    k, runs = start, []
    while k < len(toks):
        if toks[k][1] == "rashi":
            a = k
            while k < len(toks) and toks[k][1] == "rashi":
                k += 1
            runs.append((a, k))
        else:
            k += 1
    for (a1, b1), (a2, b2) in zip(runs, runs[1:]):
        between = range(b1, a2)
        if not 1 <= len(between) <= gap or b1 - a1 < 2 or b2 - a2 < 2:
            continue
        # (a word in brackets is as any other: where Rashi has it, or others in its place,
        # bold, "אבל בעלמא [דלא] רמי" for Rashi's "לא רמי", "כיצד [רביעי שבחמיו
        # (ושבאשתו)] שניה" for his "רביעי שבחמיו ושבחמותו שניה"; where Rashi goes on
        # without it, the editor's addition, plain, "[ומתרץ]")
        if any(toks[x][1] is not False for x in between):
            continue
        if any(str(toks[x][0]).rstrip().endswith((".", ":")) for x in list(between) + [b1 - 1]):
            continue
        # (as the user decided: where the bold reads on by itself without the words between,
        # Rashi's own words going on one after the other, they are the commentator's
        # addition and stay plain, "על אם אמו [שיתרחק מאמו] וגזור נמי", "לבנו [קאי וה"ק]
        # כי יסיר"; where Rashi has other words in their place, the commentator said his
        # words otherwise: bold, "[...] לבעלה")
        left = [stem2(w) for w in lseq(toks[max(a1, b1 - 2):b1])[0]]
        right = [stem2(w) for w in lseq(toks[a2:min(b2, a2 + 2)])[0]]
        if not left or not right:
            continue
        adjacent, replaced = False, False

        def eq(xs, ys):
            # (words said a little differently are the same: "יהא" for Rashi's "יהיה")
            return len(xs) == len(ys) and all(p == q or close_form(p, q) for p, q in zip(xs, ys))
        # (the word before the gap alone, where the two do not go on in Rashi, four letters
        # at least: "[לכתובתה] וכשהוזכרו [כ"ה שנים] לענין" for Rashi's "כתובה וכשהוזכרו
        # עשרים וחמש לענין")
        # (and so the word after it alone: "זמן [ולא הוי] מוקדם" for "זמן דלאו מוקדם ליהוי";
        # and the words as written as well as their stems: "יהא" for Rashi's "יהיה")
        lleft = lseq(toks[max(a1, b1 - 2):b1])[0]
        lright = lseq(toks[a2:min(b2, a2 + 2)])[0]
        nb = len(lseq([toks[x] for x in between])[0])
        tries = [(left, right, seqs), (lleft, lright, lseqs)]
        tries += [(l_[-1:], r_, sq) for l_, r_, sq in tries[:2] if len(l_) == 2 and len(l_[-1]) >= 4]
        tries += [(l_, r_[:1], sq) for l_, r_, sq in tries[:2] if len(r_) == 2 and len(r_[0]) >= 4]
        for lf, rt, sq in tries:
            for S in sq:
                for y in range(len(S) - len(lf) + 1):
                    if eq(S[y:y + len(lf)], lf):
                        z = y + len(lf)
                        if eq(S[z:z + len(rt)], rt):
                            adjacent = True
                        # (Rashi's words in their place about as many: "[כ\"ה שנים]" for "עשרים
                        # וחמש"; not his clause said in a word or two, "על אם אמו [שיתרחק
                        # מאמו] וגזור נמי" for his "כדי שלא יפגע באמו", plain as the user decided)
                        for d in range(1, nb + 2):
                            if eq(S[z + d:z + d + len(rt)], rt):
                                replaced = True
            if adjacent:
                break
        if adjacent:
            replaced = False
        # (the words between are the dibbur of the saying the next stretch is from: "בעלה
        # [ניזונית משל בעלה] שכתב לה" for Rashi's "נזונת משל בעלה. שכן כתב לה")
        gw = [stem2(w) for w in lseq([toks[x] for x in between])[0]]
        for r in entries:
            D = [stem2(w) for w in r["dh"]]
            W = [stem2(w) for w in r["words"]]
            if len(gw) >= 2 and len(D) == len(gw) and all(p == q or same_word(p, q) for p, q in zip(D, gw)) \
                    and any(W[o:o + len(right)] == right for o in range(3)):
                replaced, adjacent = True, False
                break
            # (or the words between and the next stretch begin a saying of Rashi's, his dibbur:
            # "פריעת בע\"ח [מצוה מצוה עליו]" for "פריעת בע\"ח מצוה. מצוה עליו", "אבל לית ליה
            # [חזקה דאבהתיה]")
            G = gw + right
            if len(gw) >= 2 and eq((D + W)[:len(G)], G):
                replaced, adjacent = True, False
                break
        if replaced and not adjacent:
            for x in between:
                toks[x] = [toks[x][0], "rashi"] + list(toks[x][2:])
        elif len(between) == 1 and not adjacent and not replaced:
            # (one word between stretches of two of his comments: the bold does not read on
            # without it, "עם פלוני [אסורה] לבעלה")
            toks[b1] = [toks[b1][0], "rashi"] + list(toks[b1][2:])



def close_form(a, b):
    """A word and its source's said a little differently, for carrying the bold on at its
    edge (where the words before it already go on with the source's): same_word, or with
    ו and י written or not and an ending ה, א, ן or נן more or less, three letters at least
    left: "אמרינן קם ליה" for the Rif's "אמרי קים ליה", "לשויה" for "לשוויי", "מקרין"
    for "מקרו"."""
    if same_word(a, b):
        return True

    def c(w):
        w = norm(w).rstrip(".,:;'\"")
        w = w[:1] + w[1:].replace("ו", "").replace("י", "")
        for end in ("ננ", "נ", "ה", "א"):
            if w.endswith(end) and len(w) - len(end) >= 2:
                return w[:-len(end)]
        return w
    x, y = c(a), c(b)
    return len(x) >= 2 and x == y and min(len(norm(a)), len(norm(b))) >= 3


EDGE_QUIET = None


RABBI_FORMS = {p + r for p in ("", "ו", "ד", "כ", "ל", "וד", "וכ", "ול", "מ", "ומ")
               for r in ("ר'", "רבי", "רב", "רבן", "רבה")}
NOT_NAME = {"אמר", "אומר", "סבר", "סבירא", "ליה", "לה", "היא", "הוא", "לא", "ולא", "דאמר", "אלא", "הלכה",
            "הלכתא", "הכי", "משום", "דתנן", "תנן", "קאמר", "פליג", "מודה", "מתיר", "אוסר", "פוטר", "מחייב",
            "דקאמר", "כוותיה", "על", "את", "של", "אף", "אי", "אם", "כי", "וכו", "כו", "היינו", "דהא", "והא"}


def name_only_plain(comm):
    """A stretch bold as Rashi's that is a sage's name and nothing more ("כר' יוחנן בן
    ברוקה" in "והכי הלכתא ולא כר' יוחנן בן ברוקה", Rashi's being "הלכה כר' יוחנן בן ברוקה"):
    the name is not Rashi's saying; plain. -> words made plain."""
    forms, stop = {loose(x) for x in RABBI_FORMS}, {loose(x) for x in NOT_NAME}
    n = 0
    for e in comm:
        toks, dl = e["tokens"], e.get("dh_len", 0)
        k = dl
        while k < len(toks):
            if toks[k][1] != "rashi":
                k += 1
                continue
            a = k
            while k < len(toks) and toks[k][1] == "rashi":
                k += 1
            ws = [loose(str(t[0])) for t in toks[a:k]]
            # (not right after a dibbur: there it is Rashi's whole saying on it, "אמרו לו.
            # לרבי עקיבא")
            if 2 <= len(ws) <= 5 and ws[0] in forms and not any(w in stop for w in ws[1:]) and a > dl \
                    and not str(toks[a - 1][0]).endswith((".", ":")) \
                    and not any(str(t[0]).rstrip(".:").endswith(("'", '"')) and len(loose(str(t[0]))) <= 1 for t in toks[a + 1:k]):
                if os.environ.get("SHOW_DH_ONLY"):
                    print("NAME_ONLY", " ".join(str(t[0]) for t in toks[max(0, a - 4):k + 3]))
                for t in toks[a:k]:
                    t[1] = False
                n += k - a
    return n


BOLD_DECISIONS = os.path.join(os.path.dirname(__file__), "..", "data", "bold_decisions.txt")
# the decisions of reading every commentary and Rosh line against Rashi / the Rif (merged from
# data/review/ by tools/merge_review.py, without the ones a permanent check contradicts)
BIG_HOLE = 0.10     # of the page's height: a hole up to here is let be, a bigger one costs (the user: up to 17% is fine)
COMMIT = int(os.environ.get("COMMIT", 6))
WIDE_BEAM = int(os.environ.get("WIDE_BEAM", 8))
FINE_BEAM = int(os.environ.get("FINE_BEAM", 10))
PULL_HOLE = float(os.environ.get("PULL_HOLE", 14))   # lines of commentary a page may leave empty to keep its comments with their words
BOLD_REVIEW = os.path.join(os.path.dirname(__file__), "..", "data", "bold_review.txt")


def decision_ctx(ctx):
    """The words of a decision's context that are words of the text: references in brackets
    "(נדה מו.)", "(דברים ה, כז)", daf marks "[נז:]" and the line head a reader may copy with it
    ("(ע175) דף הרי"ף כז::") are not."""
    ctx = re.sub(r'\((?:[^()]*\s)?[א-ת"\']{1,5}[.:\']\)|\([^()]{0,30},[^()]{0,20}\)', " ", ctx)
    ctx = re.sub(r'\[[א-ת"\']{1,5}[.:]\]', " ", ctx)
    # (a short dibbur is no daf mark: of "כשרה. לכהונה:" only "לכהונה" was left, and the first
    # "לכהונה" of the masechet was made bold in its place)
    head = re.sub(r'^(?:\(ע\d+\)\s*)?(?:דף הרי"ף\s+)?[א-ת"]{1,4}[.:]{1,2}:?\s+', "", ctx)
    # ("ל:: פרנסה. נדוניא:", "נא.: עסיקין. עוררין:": two marks together are a daf's, however short the rest)
    if len(head.split()) > 3 or re.match(r'\(ע\d+\)|דף הרי"ף|[א-ת"]{1,4}(?:::|\.:)\s', ctx):
        ctx = head
    ctx = re.sub(r'^(?:\(רי"ף \S+\)\s*)?(?:פרק\s+(?:פרק\s+)?\S+\s+)?סימן\s+\S+?:\s*', "", ctx)
    ctx = re.sub(r'\((?:שם|סי\' [א-ת"]{1,4}|פ"[א-ת]|פ[א-ת]"[א-ת])\):?', " ", ctx)
    return [x for x in (norm(x) for x in ctx.split()) if re.search("[א-ת]", x)]


def near_match(seqs, ww, cw):
    """A decision whose context does not stand word for word (a mark set apart, a reference or a
    misprint fixed beside it): its words with as much of the context as still stands on each
    side, where that is found once only in the text. -> (tokens, their places) or None."""
    at = next((r for r in range(len(cw) - len(ww) + 1) if ww and cw[r:r + len(ww)] == ww), None)
    if at is None:
        return None
    left, right = at, len(cw) - at - len(ww)
    clean = []
    for toks, ws in seqs:
        ws = [(k, w) for k, w in ws if w]
        line = " " + " ".join(w for _k, w in ws) + " "
        if " " + " ".join(ww) + " " in line:
            clean.append((toks, ws, line))
    for size in range(left + right, -1, -1):
        for l_ in range(min(left, size), max(-1, size - right - 1), -1):
            r_ = size - l_
            if size == 0 and len(ww) < 3 or size == 1 and len(ww) == 1:
                continue
            want = cw[at - l_:at + len(ww) + r_]
            hits = []
            for toks, ws, line in clean:
                if " " + " ".join(want) + " " not in line:
                    continue
                w = [x[1] for x in ws]
                for q in range(len(w) - len(want) + 1):
                    if w[q:q + len(want)] == want:
                        hits.append((toks, [x[0] for x in ws[q + l_:q + l_ + len(ww)]]))
            if len(hits) == 1:
                return hits[0]
    return None


RIF_QUOTES = os.path.join(os.path.dirname(BOLD_DECISIONS.replace("tests", "data")), "rif_quotes.txt")


def rif_quotes(m, comm, rif, path=None, least=15, share=0.8):
    """The Rif's own words that the commentator brings at length in his name ("וכתב הרי"ף
    ז"ל ... עכ"ל"): bold like a dibbur. Only the stretches read by eye (data/rif_quotes.txt),
    and only while they are indeed in the Rif, near word for word. -> (done, not done)."""
    path = path or RIF_QUOTES
    if not os.path.exists(path):
        return [], []
    sk = lambda w: re.sub("[וי]", "", loose(str(w)))
    ref = [sk(t[0]) for p in rif for t in p["tokens"] if t[1] not in ("gem", "src", "star")]
    grams = {tuple(ref[q:q + 2]) for q in range(len(ref) - 1)}
    done, missing = [], []
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") != 2:
            continue
        mm, a, b = [x.strip() for x in line.split("|")]
        if mm != m:
            continue
        a_, b_ = decision_ctx(a), decision_ctx(b)
        hit = None
        for toks in (e["tokens"] for e in comm):
            idx = [k for k in range(len(toks)) if isinstance(toks[k][0], str) and toks[k][1] not in ("gem", "src")]
            tn = [norm(toks[k][0]) for k in idx]
            q = next((q for q in range(len(tn)) if tn[q:q + len(a_)] == a_), None)
            r = None if q is None else next((r for r in range(q, len(tn)) if tn[r:r + len(b_)] == b_), None)
            if r is not None:
                hit = (toks, idx[q:r + len(b_)])
                break
        if hit is None:
            missing.append(line.strip() + "  [לא נמצא]")
            continue
        toks, ks = hit
        ws = [sk(toks[k][0]) for k in ks]
        good = sum(1 for x in range(len(ws)) if tuple(ws[x:x + 2]) in grams or tuple(ws[max(0, x - 1):x + 1]) in grams)
        if len(ws) < least or good < share * len(ws):
            missing.append(line.strip() + f"  [{good} מתוך {len(ws)}]")
            continue
        for k in ks:
            if toks[k][1] in (False, "rashi"):
                toks[k][1] = True
        done.append(f"{len(ws)} מילים, {100 * good // len(ws)}%: {a} ... {b}")
    return done, missing


def bold_decisions(m, comm, rosh=None, path=None):
    """The decisions made reading the bold place by place (data/bold_decisions.txt), after
    all the rules: masechet | comm/rosh | plain/bold | the words to change | words around them
    that find the place (the words themselves among them). bold: in the commentary Rashi's
    wording, in the Rosh the Rif's. In place. -> (words changed, decisions not found)."""
    path = path or BOLD_DECISIONS
    if not os.path.exists(path):
        return 0, []
    seqs = {"comm": [e["tokens"] for e in comm],
            "rosh": [p for x in (rosh or []) for p in x["paras"]]}
    # (the commentator's own dibbur hamatchil is never touched: a reader may make it plain only
    # for want of a way to say "it is the dibbur")
    dhl = {id(e["tokens"]): e.get("dh_len", 0) for e in comm}
    n_, missing = 0, []
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") < 4:
            continue
        mm, part, what, words, ctx = [x.strip() for x in line.split("|", 4)]
        if mm != m or part not in seqs:
            continue
        # references in brackets "(נדה מו.)" are not words of the text (src), nor the line head
        # "דף הרי"ף ז.:" a reader may copy with the context
        ww, cw = decision_ctx(words), decision_ctx(ctx)
        found = found_all = False
        for toks in seqs[part]:
            idx = [k for k in range(len(toks)) if isinstance(toks[k][0], str) and toks[k][1] not in ("gem", "src")]
            tn = [norm(toks[k][0]) for k in idx]
            if found_all and tn != cw:
                continue
            found = False
            for q in range(len(tn) - len(cw) + 1):
                if tn[q:q + len(cw)] != cw:
                    continue
                for r in range(q, q + len(cw) - len(ww) + 1):
                    if tn[r:r + len(ww)] == ww:
                        for k in idx[r:r + len(ww)]:
                            if part == "comm" and k < dhl.get(id(toks), 0):
                                continue
                            if toks[k][1] in (False, True, "rashi"):
                                new = False if what == "plain" else ("rashi" if part == "comm" else True)
                                if toks[k][1] != new:
                                    toks[k][1] = new
                                    n_ += 1
                        found = True
                        break
                if found:
                    break
            # (the same short comment stands twice, "ולבסוף. כשנתחרט:" - every one of them is decided)
            if found and part != "comm":
                break
            found_all = found_all or found
        found = found or found_all
        if not found:
            hit = near_match([(toks, [(k, norm(toks[k][0])) for k in range(len(toks))
                                      if isinstance(toks[k][0], str) and toks[k][1] not in ("gem", "src", "star")])
                              for toks in seqs[part]], ww, cw)
            if hit:
                toks, ks = hit
                new = False if what == "plain" else ("rashi" if part == "comm" else True)
                for k in ks:
                    if part == "comm" and k < dhl.get(id(toks), 0):
                        continue
                    if toks[k][1] in (False, True, "rashi") and toks[k][1] != new:
                        toks[k][1] = new
                        n_ += 1
                continue
        if not found:
            missing.append(line.strip())
    return n_, missing


TYPOS_REVIEW = os.path.join(os.path.dirname(__file__), "..", "data", "typos_review.txt")


def typo_decisions(m, rosh, rif, comm, path=TYPOS_REVIEW, lines=None):
    """Misprints found reading line by line, each in its place (a word can be right elsewhere:
    "שהוא" / "שהיא"): masechet | rosh/rif/comm | typo | as printed | as it should be | words
    around it. Only those another text confirms (tools/merge_review.py). The words replaced keep
    the bold of the first of them. -> (fixed, not found)."""
    if not os.path.exists(path):
        return 0, []
    seqs = {"comm": [e["tokens"] for e in comm], "rif": [p["tokens"] for p in rif],
            "rosh": [p for x in (rosh or []) for p in x["paras"]]}
    n_, missing, done, again = 0, [], [], ([] if lines is None else None)
    for line in (lines or open(path, encoding="utf-8")):
        if line.startswith("#") or line.count("|") < 5:
            continue
        mm, part, _t, wrong, right, ctx = [x.strip() for x in line.split("|", 5)]
        if mm != m or part not in seqs:
            continue
        ww = [norm(x) for x in wrong.split()]
        cw = decision_ctx(ctx)
        found = False
        for toks in seqs[part]:
            idx = [k for k in range(len(toks)) if isinstance(toks[k][0], str) and toks[k][1] not in ("gem", "src")]
            tn = [norm(toks[k][0]) for k in idx]
            for q in range(len(tn) - len(cw) + 1):
                if tn[q:q + len(cw)] != cw:
                    continue
                for r in range(q, q + len(cw) - len(ww) + 1):
                    if tn[r:r + len(ww)] == ww and idx[r + len(ww) - 1] - idx[r] == len(ww) - 1:
                        a, b = idx[r], idx[r + len(ww) - 1] + 1
                        # the mark after the last word stays ("שהוא." -> "שהיא.")
                        tail = re.sub(r"^.*?([.:,;]*)$", r"\1", toks[b - 1][0])
                        new = right.split()
                        if tail and not new[-1].endswith(tail):
                            new[-1] += tail
                        toks[a:b] = [[w] + list(toks[a][1:]) for w in new]
                        n_ += 1
                        found = True
                        break
                if found:
                    break
            if found:
                break
        if found:
            done.append((mm, part, ww, [norm(x) for x in right.split()]))
        elif again is None:
            missing.append(line.strip())
        else:
            again.append(line)
    if again:
        # (the words around it were corrected by a fix before it: once more, with the words
        # around it as they stand now; found so, or already corrected -- not missing)
        for line in again:
            mm, part, _t, wrong, right, ctx = [x.strip() for x in line.split("|", 5)]
            ww, cw, cr = [norm(x) for x in wrong.split()], decision_ctx(ctx), None
            me, new_ = ww, [norm(x) for x in right.split()]
            def put(seq, a, b):
                for q in range(len(seq) - len(a) + 1):
                    if a and seq[q:q + len(a)] == a:
                        return seq[:q] + [x for x in b if x] + seq[q + len(a):]
                return seq
            for dm, dp, a, b in done:
                # (the same misprint twice in the words around it, "לא ממשפהת נכפין ולא ממשפהת
                # מצורעים", the first corrected already: the second is still to do)
                twice = sum(cw[q:q + len(me)] == me for q in range(len(cw))) > 1
                if dm == mm and dp == part and (a != me or twice):
                    cw = put(cw, a, b)
            cr = [x for x in put(cw, me, new_) if x]
            texts = [[x for x in (norm(t[0]) for t in toks if isinstance(t[0], str) and t[1] not in ("gem", "src")) if x]
                     for toks in seqs[part]]
            if any(tn[q:q + len(cr)] == cr for tn in texts for q in range(len(tn) - len(cr) + 1)):
                continue                # already as it should be
            if cw != decision_ctx(ctx):
                k, miss = typo_decisions(m, rosh, rif, comm, lines=[" | ".join([mm, part, _t, wrong, right, " ".join(cw)])])
                n_ += k
                if not miss:
                    continue
            missing.append(line.strip())
    return n_, missing


REF_REVIEW = os.path.join(os.path.dirname(__file__), "..", "data", "ref_review.txt")


def ref_decisions(m, rosh, rif, comm, path=REF_REVIEW):
    """References the reading corrected ("(הושע יד)" -> "(הושע יא)", "מגילה דף ג" ->
    "(מגילה ג.)"), each in its place by the words around it, as they stand in the book.
    -> (fixed, not found)."""
    if not os.path.exists(path):
        return 0, []
    seqs = {"comm": [e["tokens"] for e in comm or []], "rif": [p["tokens"] for p in rif or []],
            "rosh": [p for x in (rosh or []) for p in x["paras"]]}
    cl = lambda w: re.sub(r"[^א-ת0-9]", "", w)
    n, missing = 0, []
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") < 5:
            continue
        mm, part, _t, wrong, right, ctx = [x.strip() for x in line.split("|", 5)]
        if mm != m or part not in seqs:
            continue
        ww, cw = [cl(x) for x in wrong.split() if cl(x)], [cl(x) for x in ctx.split() if cl(x)]
        rw = [cl(x) for x in right.split() if cl(x)]
        at = next((i for i in range(len(cw)) if cw[i:i + len(ww)] == ww), None)
        found = False
        for toks in seqs[part] if at is not None else []:
            flat = [(cl(w), k) for k, t in enumerate(toks) for w in str(t[0]).split() if cl(w)]
            fw = [x[0] for x in flat]
            for q in range(len(fw)):
                if fw[q:q + len(cw)] == cw:
                    a, b = flat[q + at][1], flat[q + at + len(ww) - 1][1] + 1
                    kind = "gem" if right.startswith("[") else "src" if right.startswith("(") else None
                    # (what of the replaced words does not belong to the reference stays)
                    tail = re.search(r"[)\]]([.:,;]*)$", str(toks[b - 1][0]))
                    # ("-": what stands there is no part of the text, "דף טו עא" inside a sentence)
                    new = "" if right == "-" else right + (tail.group(1) if tail and kind else "")
                    toks[a:b] = [[new, kind] + list(toks[a][2:])] if kind else \
                        [[w, "src" if w.startswith("(") else "gem" if w.startswith("[") else False]
                         for w in re.findall(r"\([^)]*\)[.:,;]*|\S+", new)]
                    n += 1
                    found = True
                    break
                # (already so, by a rule)
                done = cw[:at] + rw + cw[at + len(ww):]
                short = cw[:at] + rw[-1:] + cw[at + len(ww):]
                if fw[q:q + len(done)] == done or fw[q:q + len(short)] == short:
                    found = True
                    break
            if found:
                break
        if not found:
            missing.append(line.strip())
    return n, missing


NOTES = os.path.join(os.path.dirname(__file__), "..", "data", "notes.txt")


def add_notes(m, rosh, rif, comm, path=NOTES):
    """The marginal notes the editor asked for (data/notes.txt): a star before the word in
    the text, the note small in the margin, as those the Rif has. After every check and
    comparison, so that the star parts no words. -> (added, not found)."""
    if not os.path.exists(path):
        return 0, []
    seqs = {"comm": [(e["tokens"], e) for e in comm], "rif": [(p["tokens"], None) for p in rif],
            "rosh": [(p, None) for x in (rosh or []) for p in x["paras"]]}
    n_, missing = 0, []
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") < 4:
            continue
        mm, part, word, note, ctx = [x.strip() for x in line.split("|", 4)]
        if mm != m or part not in seqs:
            continue
        cw, w0 = decision_ctx(ctx), norm(word)
        at = None
        for toks, e in seqs[part]:
            idx = [k for k in range(len(toks)) if isinstance(toks[k][0], str) and toks[k][1] not in ("gem", "src", "star")]
            tn = [norm(toks[k][0]) for k in idx]
            q = next((q for q in range(len(tn) - len(cw) + 1) if tn[q:q + len(cw)] == cw), None)
            if q is not None and w0 in cw:
                at = idx[q + cw.index(w0)]
                toks.insert(at, ["*", "star", "הגה:" + note])
                if e is not None and at < e.get("dh_len", 0):
                    e["dh_len"] += 1
                n_ += 1
                break
        if at is None:
            missing.append(line.strip())
    return n_, missing


def bracket_rashi(comm):
    """Words in square brackets just before or after Rashi's bold that Rashi has right there
    -- the editor's words of the dibbur he explains, "[עבדי מלוג] מה שאשה מכנסת לבעלה" for
    Rashi's "הכניסה לו עבדי מלוג - מה שהאשה מכנסת לבעלה" -- bold with it (as the user
    found: the bold stopped at the bracket). In place. -> words made bold."""
    n_ = 0

    def bare(w):
        return loose(str(w).strip("[].,:;"))

    def eq(a, b):
        return bool(a) and bool(b) and (same_word(a, b) or close_form(a, b))
    for e in comm:
        ents = []
        for q in e.get("rashi_loose") or []:
            i_ = q.index(None)
            ents.append([w for w in q[:i_] + q[i_ + 1:] if w])
        if not ents:
            continue
        toks = e["tokens"]
        n = len(toks)
        k = e.get("dh_len", 0)
        while k < n:
            if toks[k][1] != "rashi":
                k += 1
                continue
            a = k
            while k < n and toks[k][1] == "rashi":
                k += 1
            b = k
            if b - a < 2:
                continue
            # the bracket group before it, and after it
            groups = []
            if a - 1 >= 0 and str(toks[a - 1][0]).rstrip(".,:;").endswith("]"):
                j = a - 1
                while j >= 0 and j > a - 8 and not str(toks[j][0]).startswith("["):
                    j -= 1
                if j >= 0 and str(toks[j][0]).startswith("["):
                    groups.append(("before", j, a))
            if b < n and str(toks[b][0]).startswith("["):
                j = b
                while j < n and j < b + 7 and not str(toks[j][0]).rstrip(".,:;").endswith("]"):
                    j += 1
                if j < n and str(toks[j][0]).rstrip(".,:;").endswith("]"):
                    groups.append(("after", b, j + 1))
            for side, g0, g1 in groups:
                if any(toks[x][1] is not False or not isinstance(toks[x][0], str) for x in range(g0, g1)):
                    continue
                ws = [bare(toks[x][0]) for x in range(g0, g1)]
                run = [bare(toks[x][0]) for x in range(a, b)]
                hit = False
                for S in ents:
                    for p in range(len(S)):
                        if side == "before":
                            if p + 2 <= len(S) and eq(run[0], S[p]) and eq(run[1], S[p + 1]) and p >= len(ws) and \
                                    all(eq(w, S[p - len(ws) + i]) for i, w in enumerate(ws)):
                                hit = True
                        else:
                            L = len(run)
                            if p + L + len(ws) <= len(S) and eq(run[-1], S[p + L - 1]) and eq(run[-2], S[p + L - 2]) and \
                                    all(eq(w, S[p + L + i]) for i, w in enumerate(ws)):
                                hit = True
                        if hit:
                            break
                    if hit:
                        break
                if hit:
                    for x in range(g0, g1):
                        toks[x][1] = "rashi"
                        n_ += 1
                    if os.environ.get("SHOW_BRACKET"):
                        print("BRACKET", " ".join(str(toks[x][0]) for x in range(max(0, g0 - 2), min(n, g1 + 4))))
    return n_


def dibbur_then_comment(comm, look=30):
    """Words of a dibbur of Rashi's (three at least) that the commentator brings, with Rashi's
    comment on that dibbur right after them -- in his next dibbur too: "היא אומרת כליי אני
    נוטלת בשווייהן וכו': דמים אני נותן. כמו שקבלתים עלי בשומא" for Rashi's "היא אומרת כלי
    אני נוטלת והוא אומר דמים אני נותן - כמו שקבלתי עלי בשומא": built on Rashi, bold (as the
    user said: a dibbur with its comment is plainly Rashi's). In place. -> words made bold."""
    n_ = 0

    def bare(w):
        return loose(str(w).strip("[]().,:;"))

    def eq(a, b):
        return bool(a) and bool(b) and (same_word(a, b) or close_form(a, b))
    for i, e in enumerate(comm):
        ents = []
        for q in e.get("rashi_loose") or []:
            i_ = q.index(None)
            ents.append(([w for w in q[:i_] if w], [w for w in q[i_ + 1:] if w]))
        if not ents:
            continue
        toks = e["tokens"]
        # (this entry and the next: the commentator splits Rashi's dibbur over two of his)
        nxt = comm[i + 1]["tokens"] if i + 1 < len(comm) else []
        flat = [(0, k) for k in range(len(toks))] + [(1, k) for k in range(len(nxt))]
        words = [bare((toks if s_ == 0 else nxt)[k][0]) if isinstance((toks if s_ == 0 else nxt)[k][0], str) else ""
                 for s_, k in flat]
        for dh, wd in ents:
            if len(dh) < 3 or len(wd) < 3:
                continue
            for p in range(len(e["tokens"])):
                if toks[p][1] is not False:
                    continue
                # (three words or more of the dibbur, from its start or within it)
                for o in range(len(dh) - 2):
                    L = 0
                    while p + L < len(toks) and o + L < len(dh) and eq(words[p + L], dh[o + L]) and toks[p + L][1] is False:
                        L += 1
                    if L >= 3:
                        break
                else:
                    continue
                # (Rashi's comment, three words in a row, within look words after)
                end = p + L
                seen = False
                for q in range(end, min(len(flat) - 2, end + look)):
                    if all(eq(words[q + j], wd[j]) for j in range(3)):
                        seen = True
                        break
                if not seen:
                    continue
                for x in range(p, p + L):
                    toks[x][1] = "rashi"
                    n_ += 1
                if os.environ.get("SHOW_DHC"):
                    print("DHC", " ".join(str(toks[x][0]) for x in range(max(0, p - 3), min(len(toks), p + L + 4))))
                break
    return n_


def stray_rashi_plain(comm, most=5, alone=15):
    """A short stretch of Rashi's wording standing alone in the commentator's own discussion,
    that Rashi writes only on another dibbur, one the commentator is not explaining here --
    "ולמימר אדעתא דהכי לא גרשה" in the Nimukei Yosef on "לא מפקה מג' כתובתה", words Rashi
    writes on "מתקיף לה רב פפא": out of its context, plain (as the user decided). In place.
    -> words made plain."""
    n_ = 0

    def bare(w):
        return loose(str(w).strip("[]().,:;"))

    def eq(a, b):
        return bool(a) and bool(b) and (same_word(a, b) or close_form(a, b))
    for e in comm:
        ents = []
        for q in e.get("rashi_loose") or []:
            i_ = q.index(None)
            ents.append(([w for w in q[:i_] if w], [w for w in q[i_ + 1:] if w]))
        if not ents:
            continue
        toks = e["tokens"]
        n = len(toks)
        # the commentator's dibbur: its words to the first full stop
        d0 = []
        for t in toks[:10]:
            if isinstance(t[0], str):
                d0.append(bare(t[0]))
                if str(t[0]).rstrip().endswith((".", ":")):
                    break
        d0 = [w for w in d0 if w and len(w) >= 3]
        runs, k = [], e.get("dh_len", 0)
        while k < n:
            if toks[k][1] == "rashi":
                a = k
                while k < n and toks[k][1] == "rashi":
                    k += 1
                runs.append((a, k))
            else:
                k += 1
        ctx = e.get("rashi_ctx") or []
        if n < 40:
            continue
        near_dw = [([w for w in q[:q.index(None)] if w], [w for w in q[q.index(None) + 1:] if w])
                   for q in e.get("rashi_loose") or []]
        for i, (a, b) in enumerate(runs):
            if b - a > most or b - a < 2:
                continue
            # (in the middle of the commentator's own sentence, past his dibbur; and alone:
            # no other wording of Rashi's in all his comment -- he does not bring Rashi here)
            if a < 12 or str(toks[a - 1][0]).rstrip().endswith((".", ":")) or \
                    str(toks[b - 1][0]).rstrip().endswith((".", ":")) or b >= n or len(runs) > 1:
                continue
            ws = [bare(toks[x][0]) for x in range(a, b)]
            where = [(dh, wd) for dh, wd in ents
                     if any(all(eq(w, wd[q + j]) for j, w in enumerate(ws)) for q in range(len(wd) - len(ws) + 1))]
            if not where:
                continue
            # (Rashi's comment on the commentator's own dibbur has a word of it: in context)
            if any(any(eq(w, x) for w in d0 for x in dh + wd) for dh, wd in where):
                continue
            # (a whole dibbur of Rashi's near the place, word for word: the commentator
            # building on Rashi, short as it is, as the user said)
            # -- only a direction: with the words around it in the commentator's comment, two of
            # them at least, words of Rashi's comment on that dibbur (as the user said: not on
            # its own, or it would be unrelated)
            around = {bare(toks[x][0]) for x in list(range(max(0, a - 12), a)) + list(range(b, min(n, b + 12)))
                      if isinstance(toks[x][0], str)}
            around = {w for w in around if w and len(w) >= 4}
            if any(len(d) == len(ws) and all(same_word(w, x) for w, x in zip(ws, d)) and
                   sum(1 for w in around if any(eq(w, y) for y in wd)) >= 2 for d, wd in near_dw):
                continue
            # (Rashi has it in the context -- on the dibbur the commentator explains or the
            # comments around it: his, as the user decided; a long quote is his anywhere)
            if any(any(all(eq(w, S[q + j]) for j, w in enumerate(ws)) for q in range(len(S) - len(ws) + 1))
                   for dh, wd in ctx for S in (dh + wd,)):
                continue
            if os.environ.get("SHOW_STRAY"):
                print("STRAY", " ".join(str(toks[x][0]) for x in range(max(0, a - 4), min(n, b + 4))), "| on:", " ".join(where[0][0]))
            for x in range(a, b):
                toks[x][1] = False
                n_ += 1
    return n_


def dibbur_only_plain(comm):
    """A stretch bold as Rashi's whose words are all his dibbur hamatchil -- the Gemara's
    words, nothing of what he says on them -- the commentator saying them in his own words
    ("ולמימר אדעתא דהכי לא גרשה" for Rashi's dibbur "אדעתא דהכי לא גרשתיך"): plain, as the
    user decided ("שאני קונמות"). Its last word may be said a little differently.
    -> words made plain."""
    def has(w, ws, last):
        return any(close_form(w, x) or w == x or (last and len(w) >= 3 and x[:3] == w[:3]) for x in ws)
    n = 0
    for e in comm:
        ents = []
        for q in e.get("rashi_loose") or []:
            i_ = q.index(None)
            ents.append((q[:i_], q[i_ + 1:]))
        near_ents = list(ents)
        ents += e.get("rashi_all") or []
        if os.environ.get("DEBUG_DHO") and any(str(t[0]) == os.environ["DEBUG_DHO"] for t in e["tokens"]):
            print("DHO-E", len(near_ents), len(ents), e.get("dh_len"), [(str(t[0]), t[1]) for t in e["tokens"] if t[1] == "rashi"][:40])
        if not ents:
            continue
        toks, dl = e["tokens"], e.get("dh_len", 0)
        k = dl
        while k < len(toks):
            if toks[k][1] != "rashi":
                k += 1
                continue
            a = k
            while k < len(toks) and toks[k][1] == "rashi":
                k += 1
            ws = [loose(str(t[0])) for t in toks[a:k]]
            ws = [w for w in ws if w]
            if len(ws) < 2:
                continue
            in_dh = any(len(d) >= 2 and all(has(w, d, i == len(ws) - 1) for i, w in enumerate(ws)) for d, _ in ents)
            if os.environ.get("DEBUG_DHO") and os.environ["DEBUG_DHO"] in " ".join(str(t[0]) for t in toks[a:k]):
                print("DHO", ws, "in_dh", [d for d, _ in ents if len(d) >= 2 and all(has(w, d, i == len(ws) - 1) for i, w in enumerate(ws))][:3],
                      "in_words", [(d, wd) for d, wd in near_ents if any(all(has(w, [wd[q + i]], i == len(ws) - 1) for i, w in enumerate(ws))
                                                                          for q in range(len(wd) - len(ws) + 1))][:3])
            # (and not his comment's words, one after the other: common words, "לא", "דהכי",
            # are in every comment of his)
            in_words = any(any(all(has(w, [wd[q + i]], i == len(ws) - 1) for i, w in enumerate(ws))
                               for q in range(len(wd) - len(ws) + 1)) for _, wd in near_ents)
            if in_dh and not in_words:
                if os.environ.get("SHOW_DH_ONLY"):
                    print("DH_ONLY", " ".join(str(t[0]) for t in toks[max(0, a - 4):k + 3]))
                for t in toks[a:k]:
                    t[1] = False
                n += k - a
    return n


def _rabbi(x):
    """ר' as רבי (loose: ר, כר, דר ... as רב, כרב, דרב): the Rif's "כר' יהודה" is the
    commentary's "כרבי יהודה"."""
    return x + "ב" if x in ("ר", "כר", "דר", "לר", "ור", "וכר", "ודר", "ולר") else x


def _cf(a, b):
    """close_form, or the same word with another letter before it (דלא, לא): for the two
    words the bold already has at its edge, against the source's."""
    return close_form(a, b) or (len(_bare(a)) >= 2 and _bare(a) == _bare(b))


def _bare(w):
    """A word without one letter of ו, ד, ל, ב, ש, כ, מ or ה before it (two letters left)."""
    w = norm(w)
    return w[1:] if len(w) >= 3 and w[0] in "ודלבשכמה" else w
PEREK_NORM_ = {norm(w) for w in ("פרק", "בפרק", "ובפרק", "דפרק", "פ'", "בפ'", "ובפ'", "דפ'", "ריש", "בריש", "סוף", "בסוף", "שלהי", "בשלהי", "בהאשה", "בהבא")}


def edge_words(toks, val, srcs, start=0, most=8, quiet=None):
    """The bold carried on, word by word, over the words just before and after a bold
    stretch that its source has right there (the user's marks: "[שאם מת] בעלה",
    "להבחין [בין זרע כשר]", "[דלא יכנוס משום אחות] אשה:"), the stretch two words at least
    and the source's two words at its edge the same. Also over the words the Rosh writes
    for the Rif's "וגו'" (the rest of the verse) up to where the Rif goes on. Not over a word
    that cites or names a place ("דתנן", "בפרק"), a reference, nor into brackets. srcs: the
    source's sayings, each a list of loose words. -> words made bold."""
    global EDGE_QUIET
    if EDGE_QUIET is None:
        EDGE_QUIET = CITES | QUOTING | OWN_VOICE | EXPLAINS | {norm(x) for x in REF_WORDS + list(DAF_WORDS)} | \
            {norm(x) for x in ("כלומר", "פירוש", "פי'", "וכו'", "כו'", "וגו'", "ז\"ל", "גרסינן", "גרסי'",
                                "וגרסינן", "דאמר", "דאמרינן", "כדאמרינן", "אמרינן", "ואמרינן", "דקי\"ל",
                                "וקי\"ל", "קי\"ל", "וכתב", "כתב")}
    S_ = [[w for w in S if w] for S in srcs]
    S_ = [S for S in S_ if len(S) >= 3]
    if not S_:
        return 0
    count = 0
    n = len(toks)

    def ok(k):
        if not (start <= k < n):
            return False
        t = toks[k]
        if t[1] is not False or not isinstance(t[0], str):
            return False
        w = t[0]
        if any(c in w for c in "()[]") or norm(w) in (EDGE_QUIET if quiet is None else quiet):
            return False
        if not lseq([t], gentile=False)[0]:
            return False
        # (a name of a perek: "בפ' ב\"ש", "בפרק כיצד")
        if any(norm(str(toks[j][0])) in PEREK_NORM_ for j in range(max(start, k - 2), k) if toks[j][1] is False):
            return False
        return True

    def lw(k):
        return lseq([toks[k]], gentile=False)[0]

    def sentence_end(k):
        return str(toks[k][0]).rstrip().endswith((".", ":"))
    changed = True
    rounds = 0
    while changed and rounds < most:
        changed, rounds = False, rounds + 1
        k = start
        runs = []
        while k < n:
            if toks[k][1] == val:
                a = k
                while k < n and toks[k][1] in (val, "src", "gem"):
                    k += 1
                while k > a and toks[k - 1][1] != val:
                    k -= 1
                runs.append((a, k))
            k += 1
        for a, e in runs:
            inner = [x for x in range(a, e) if toks[x][1] == val]
            W = [w for x in inner for w in lw(x)]
            if len(W) < 2:
                continue
            # forward: two words that go on with the source's, or one where the sentence
            # ends with it or the next bold stretch begins after it; or a word said otherwise
            # between words that go on with it ("קם ליה [בקלא] דליתיה:" for the Rif's "קים
            # ליה לקליה דליתיה", as the user decided: other words in the source's place, bold)
            if e < n and ok(e) and not sentence_end(inner[-1]):
                one = sentence_end(e) or e + 1 >= n or toks[e + 1][1] in (val, "src", "label")

                def w1(x):
                    v = lw(x) if x < n else []
                    return v[0] if len(v) == 1 else None

                def match(i):
                    """-> the words to take, after the source's i, i+1 matched."""
                    x0, x1, x2 = w1(e), w1(e + 1) if e + 1 < n and ok(e + 1) else None, \
                        w1(e + 2) if e + 2 < n and toks[e + 2][1] in (False, val) else None
                    s2, s3, s4 = (S[i + 2] if i + 2 < len(S) else None), (S[i + 3] if i + 3 < len(S) else None), \
                        (S[i + 4] if i + 4 < len(S) else None)
                    if x0 is None or s2 is None:
                        return []
                    c0 = close_form(x0, s2)
                    if one:
                        return [e] if c0 else []
                    # (the Rosh's "וכו'" for the rest of the Rif's line: "מינאי [אינון וכו']")
                    if c0 and e + 1 < n and norm(str(toks[e + 1][0])) in (norm("וכו'"), norm("כו'"), norm("וגו'")):
                        return [e, e + 1]
                    # (a word of the Rosh's own and then the Rif's words going on: the word stays
                    # plain, as the user decided, and the Rif's after it bold: "שיש לו [לרבו]
                    # קורת רוח" for the Rif's "שיש לו קורת רוח")
                    xa = w1(e + 1) if e + 1 < n and ok(e + 1) else None
                    xb = w1(e + 2) if e + 2 < n and ok(e + 2) else None
                    if not c0 and xa is not None and xb is not None and s3 is not None and \
                            (close_form(xa, s2) or _bare(xa) == _bare(s2)) and close_form(xb, s3) and len(norm(xa)) >= 3:
                        return [e + 1, e + 2]
                    if x1 is None:
                        return []
                    c1 = s3 is not None and close_form(x1, s3)
                    if c0 and c1:
                        return [e, e + 1]
                    if not c0 and c1 and (sentence_end(e + 1) or (x2 is not None and s4 is not None and close_form(x2, s4))):
                        return [e, e + 1]
                    if c0 and not c1 and x2 is not None and s4 is not None and close_form(x2, s4) and ok(e + 2):
                        return [e, e + 1, e + 2]
                    return []
                take = []
                for S in S_:
                    for i in range(len(S) - 2):
                        if _cf(W[-2], S[i]) and _cf(W[-1], S[i + 1]):
                            take = match(i)
                            if take:
                                break
                    if take:
                        break
                if take:
                    for x in take:
                        toks[x] = [toks[x][0], val] + list(toks[x][2:])
                        count += 1
                    changed = True
                else:
                    # (the Rif's "וגו'": the rest of the verse the Rosh writes out, to where the
                    # Rif goes on in the next bold stretch, eight words at most)
                    nb = next((b for b, _ in runs if b > e), None)
                    if nb is not None and nb - e <= 8 and all(ok(x) for x in range(e, nb)):
                        Wn = [w for x in range(nb, min(n, nb + 3)) if toks[x][1] == val for w in lw(x)][:2]
                        for S in S_:
                            if len(Wn) < 2:
                                break
                            if any(close_form(W[-2], S[i]) and close_form(W[-1], S[i + 1]) and
                                   norm(S[i + 2]) in (norm("וגו"), norm("וכו"), norm("כו"), norm("וגומר")) and
                                   i + 4 < len(S) and close_form(Wn[0], S[i + 3]) and close_form(Wn[1], S[i + 4])
                                   for i in range(len(S) - 4)):
                                for x in range(e, nb):
                                    toks[x] = [toks[x][0], val] + list(toks[x][2:])
                                    count += 1
                                changed = True
                                break
            # backward
            if a - 1 >= start and ok(a - 1) and not sentence_end(a - 1):
                # (after the words that bring the quotation, "כתב רש\"י ז\"ל [דכל] מילי", one word)
                one = a - 1 == start or sentence_end(a - 2) or toks[a - 2][1] in (val, "src", "label") or \
                    norm(str(toks[a - 2][0])) in {norm(x) for x in ("ז\"ל", "ז\"ל:", "כתב", "פירש", "פרש\"י", "פירש\"י", "כלומר")}
                takes = [[a - 1]] if one else ([[a - 2, a - 1]] if ok(a - 2) and not sentence_end(a - 2) else [])
                # (or the one word, four letters at least and the very word: "קודם שינשאו
                # [להבחין] בין זרע כשר" for Rashi's "להבחין בין זרע כשר")
                if not one and len(lw(a - 1)) == 1 and len(norm(lw(a - 1)[0])) >= 4:
                    takes.append([a - 1])
                for S in S_:
                    take = []
                    for tk in takes:
                        prv = [w for x in tk for w in lw(x)]
                        strict = len(tk) == 1 and not one
                        if prv and any(_cf(W[0], S[i]) and _cf(W[1], S[i + 1]) and i - len(prv) >= 0 and
                                       all((same_word(x, S[i - len(prv) + z]) if strict else
                                            close_form(x, S[i - len(prv) + z]) or
                                            # (the first word of the quotation with another letter
                                            # before it: "דכל" for Rashi's "כל", as the user decided)
                                            (one and len(prv) == 1 and _bare(x) == _bare(S[i - 1])))
                                           for z, x in enumerate(prv))
                                       for i in range(len(S) - 1)):
                            take = tk
                            break
                    if take:
                        for x in take:
                            toks[x] = [toks[x][0], val] + list(toks[x][2:])
                            count += 1
                        changed = True
                        break
    return count


def mark_rashi_through_refs(e, near, gem, weak):
    """Rashi's wording in a commentary entry (mark_rashi, rashi_edges, rashi_whole), with the
    references in round brackets left out while comparing: a reference never stops the bold
    ("ואמרינן לקמן בהבא על יבמתו (נ:) דבאחי אביו ...", as the user decided); a reference
    between two stretches of Rashi's wording is inside the one stretch. -> words made bold."""
    toks = e["tokens"]
    groups = ref_groups(toks, e.get("dh_len", 0))
    inref = {k for g in groups for k in g}
    keep = [k for k in range(len(toks)) if k not in inref]
    view = dict(e)
    view["tokens"] = [toks[k] for k in keep]
    view["dh_len"] = sum(1 for k in keep if k < e.get("dh_len", 0))
    view["rashi_whole"] = {keep.index(k) for k in e.get("rashi_whole", ()) if k in keep}
    view["rashi_whole_text"] = e.setdefault("rashi_whole_text", set())
    why = [] if e.get("why") is not None else None
    n = mark_rashi(view["tokens"], near, gem, trace=why, weak=weak)
    rashi_edges(view, near)
    rashi_whole(view, near)
    rashi_extend(view, near)
    rashi_gaps(view, near)
    edge_words(view["tokens"], "rashi", [list(x["dh"]) + [None] + list(x["words"]) for x in near],
               view.get("dh_len", 0))
    for i, k in enumerate(keep):
        toks[k] = view["tokens"][i]
    e["rashi_whole"] = {keep[i] for i in view["rashi_whole"]}
    if why is not None:
        e["why"] = [(t[0], keep[t[1]] if isinstance(t[1], int) and t[1] < len(keep) else t[1],
                     keep[t[2]] if isinstance(t[2], int) and t[2] < len(keep) else t[2]) + tuple(t[3:])
                    for t in why]
    for g in groups:
        before = next((toks[k] for k in range(g[0] - 1, -1, -1) if k not in inref), None)
        after = next((toks[k] for k in range(g[-1] + 1, len(toks)) if k not in inref), None)
        if before is not None and after is not None and before[1] == "rashi" and after[1] == "rashi":
            for k in g:
                if toks[k][1] is False:
                    toks[k] = [toks[k][0], "rashi"] + list(toks[k][2:])
    return n


SKIP_DH = ("גמ", "גמרא", "מתני", "מתניתין", "וכו", "כו", "פי", "וגו")
SAID_RULE = False


def dh_words(e):
    """The loose words of a commentary entry's dibbur hamatchil, without גמ', וכו' and the
    like."""
    return [w for w in lseq(e["tokens"][:e.get("dh_len", 0)])[0] if w not in {loose(x) for x in SKIP_DH}]


def comm_gemara_marks(comm, amudim, gtoks, gamud):
    """Where the commentary comes to a new amud of the Gemara, the amud before the entry
    (e['gem'], set as [דף ב:]): the amud where its dibbur hamatchil is found in the Gemara,
    near the amud of the Rif's passage."""
    seq, src = lseq(gtoks)
    index = {}
    for k in range(len(seq) - 1):
        index.setdefault(tuple(seq[k:k + 2]), []).append(k)
    # the commentary begins on the masechet's first amud
    last, count = gem_daf("ב."), 0
    if comm:
        comm[0]["gem"] = "ב."
        count = 1
    for e in comm[1:]:
        # (the first entry stays on ב., though its words, the Mishna's, come again on ג:)
        a = amudim[e["para"]]
        dh = dh_words(e)
        if a is None or len(dh) < 2:
            continue
        found = []
        for k in index.get(tuple(dh[:2]), ()):
            if seq[k:k + min(len(dh), 4)] == dh[:4]:
                n, label = gamud[src[k]]
                if a - 1 <= n <= a + 3:
                    found.append((n, label))
        # forward from the last mark, or far back where the Rif goes on to a perek that
        # comes earlier in the Gemara
        back = last is not None and a < last - 6
        ahead = [x for x in found if last is None or x[0] >= last or (back and x[0] < last - 6)]
        if not ahead:
            continue
        n, label = min(ahead, key=lambda x: abs(x[0] - a))
        if last is None or n > last or (back and n < last - 6):
            e["gem"] = label
            last = n
            count += 1
    return count


def mishna_openers(comm, rif):
    """The first word of a commentary entry that opens a Mishna (its dibbur hamatchil is
    the Mishna's first words) large, in square letters (e['open'])."""
    starts = {}
    for j, p in enumerate(rif):
        # the passage's words without the references in parentheses ("(דף ב.)")
        toks, inside = [], False
        for t in p["tokens"]:
            if t[0].startswith("("):
                inside = True
            if not inside:
                toks.append(t)
            if t[0].endswith(")"):
                inside = False
        seq, src = lseq(toks)
        for k in range(len(seq)):
            t = toks[src[k]]
            if (k == 0 and j == 0) or (t[1] == "label" and norm(t[0]) in ("מתני", "מתניתין")
                                       and (k == 0 or src[k - 1] != src[k])):
                at = k + (0 if j == 0 and k == 0 else 1)
                starts.setdefault(j, []).append(tuple(seq[at:at + 2]))
    count = 0
    for e in comm:
        dh = dh_words(e)
        if len(dh) < 2:
            continue
        if any(tuple(dh[:2]) in starts.get(j, ()) for j in (e["para"] - 1, e["para"], e["para"] + 1)):
            e["open"] = True
            count += 1
    return count


def rif_marker(w):
    n = norm(w)
    return n.endswith("ריפ") or "אלפס" in n


def rashi_marker(w):
    n = norm(w)
    return n in ("רשי", "ורשי", "לרשי", "שרשי", "פרשי", "ופרשי", "פירשי", "ופירשי", "שפרשי", "כפרשי", "וכפרשי", "דרשי")


# ---------------------------------------------------------------- linking

def link_comm(comm, rif):
    """Attach each commentary entry to the passage of the Rif it explains: the passages on
    the entry's page of the Rif where its dibbur hamatchil is found are its candidates, and
    of all the ways to choose one for each entry that keep the order of the Rif, the one
    that agrees with the most (and the longest) dibburim is taken; an entry with none in
    that choice goes with the passage of the entry before it."""
    by_daf = {}
    for j, p in enumerate(rif):
        for _, d in p["dafs"]:
            by_daf.setdefault(d, []).append(j)
    texts = [lseq(p["tokens"])[0] for p in rif]
    skip = {loose(w) for w in ("וכו", "כו", "גמ", "מתני", "וגו", "רן", "פי")}
    cands = []
    for e in comm:
        dh = [w for w in lseq([t for t in e["tokens"][:12] if t[1] is True])[0] if w not in skip][:4]
        got = {}
        for j in by_daf.get(e["daf"], []):
            t = texts[j]
            for k in range(len(dh), 0, -1):
                if any(t[i:i + k] == dh[:k] for i in range(len(t) - k + 1)):
                    got[j] = k * k        # a longer agreement counts for more
                    break
        cands.append(got)
    # the heaviest chain (passages never going back), a tree of the best chain ending at a
    # passage or before it
    P = len(rif) + 1
    tree = [(0, -1, -1)] * (P + 1)

    def query(j):
        best, q = (0, -1, -1), j + 1
        while q > 0:
            if tree[q][0] > best[0]:
                best = tree[q]
            q -= q & -q
        return best

    def update(j, v):
        q = j + 1
        while q <= P:
            if v[0] > tree[q][0]:
                tree[q] = v
            q += q & -q

    back = {}
    end = (0, -1, -1)
    for k, got in enumerate(cands):
        vals = [(j, w, query(j)) for j, w in got.items()]
        for j, w, prev in vals:
            v = prev[0] + w
            back[(k, j)] = (prev[1], prev[2])
            update(j, (v, k, j))
            if v > end[0]:
                end = (v, k, j)
    chosen = {}
    k, j = end[1], end[2]
    while k >= 0:
        chosen[k] = j
        k, j = back[(k, j)]
    last = 0
    for k, e in enumerate(comm):
        if k in chosen:
            last = chosen[k]
        elif not cands[k]:
            # its dibbur is not in the Rif (a comment on the Gemara): when its page of the
            # Rif is further on, with the first passage of that page (not past the next
            # entry that was placed)
            later = [chosen[q] for q in chosen if q > k]
            nxt = min(later) if later else len(rif) - 1
            pages = [j for j in by_daf.get(e["daf"], []) if last < j <= nxt]
            if pages and last not in by_daf.get(e["daf"], []):
                last = pages[0]
        e["para"] = last


def align(rosh, rif, n=3):
    """For every siman of the Rosh, the passage of the Rif with the same material
    (monotonic, by the words they share). Where the Rif has the perakim in another
    order than the Rosh (Megilla: the Rif follows the order of the Mishna), each perek
    of the Rosh is aligned with its own stretch of the Rif."""
    rg = [grams([w for p in s["paras"] for w, *_ in p], n) for s in rosh]
    fg = [grams([w for w, *_ in p["tokens"]], n) for p in rif]
    S, P = len(rg), len(fg)
    if not P:
        return [0] * S
    score = [[len(a & b) for b in fg] for a in rg]
    blocks = []
    for i, s in enumerate(rosh):
        if blocks and rosh[blocks[-1][0]]["perek"] == s["perek"]:
            blocks[-1].append(i)
        else:
            blocks.append([i])

    def centre(b):
        # the middle of the perek in the Rif, by where each siman shares the most
        pts = sorted((max(range(P), key=score[i].__getitem__), max(score[i])) for i in b)
        half, acc = sum(w for _, w in pts) / 2, 0
        for j, w in pts:
            acc += w
            if acc >= half:
                return j
        return 0

    order = sorted(range(len(blocks)), key=lambda k: centre(blocks[k]))
    if order == sorted(order):
        return align_part(score, list(range(S)), 0, P)
    # the Rif cut into a stretch for each perek, in the Rif's order: the cuts that keep the
    # most of what each perek shares with its own stretch (best over all the cuts together)
    K = len(order)
    NEG = float("-inf")
    best = [[NEG] * (P + 1) for _ in range(K + 1)]
    back = [[0] * (P + 1) for _ in range(K + 1)]
    best[0][0] = 0.0
    for k in range(1, K + 1):
        sims = blocks[order[k - 1]]
        for c0 in range(P + 1):
            if best[k - 1][c0] == NEG:
                continue
            run = [0] * len(sims)
            got = best[k - 1][c0]
            # an empty stretch (a perek the Rif has not), then longer and longer ones
            if got > best[k][c0]:
                best[k][c0], back[k][c0] = got, c0
            for c in range(c0 + 1, P + 1):
                for q, i in enumerate(sims):
                    if score[i][c - 1] > run[q]:
                        run[q] = score[i][c - 1]
                v = got + sum(run)
                if v > best[k][c]:
                    best[k][c], back[k][c] = v, c0
    cuts, c = [], P
    for k in range(K, 0, -1):
        c = back[k][c]
        cuts.append(c)
    cuts = cuts[::-1][1:]
    out = [0] * S
    edges = [0] + cuts + [P]
    for k, b in enumerate(order):
        if edges[k + 1] <= edges[k]:
            # a perek the Rif has not: with the passage where its place would be
            for i in blocks[b]:
                out[i] = min(edges[k], P - 1)
            continue
        part = align_part(score, blocks[b], edges[k], edges[k + 1])
        for i, j in zip(blocks[b], part):
            out[i] = j
    return out


def align_part(score, simanim, lo, hi):
    """align() for the simanim given against the passages lo..hi-1."""
    S, P = len(simanim), max(1, hi - lo)
    sc = [[score[i][lo + j] if lo + j < len(score[i]) else 0 for j in range(P)] for i in simanim]
    dp = [[0.0] * P for _ in range(S)]
    back = [[0] * P for _ in range(S)]
    for i in range(S):
        best, arg = -1.0, 0
        for j in range(P):
            prev = 0.0
            if i:
                if dp[i - 1][j] > best:
                    best, arg = dp[i - 1][j], j
                prev = best
            dp[i][j] = sc[i][j] + prev
            back[i][j] = arg
    j = max(range(P), key=lambda x: dp[S - 1][x])
    out = [0] * S
    for i in range(S - 1, -1, -1):
        out[i] = j
        j = back[i][j]
    # where the siman's material begins in the Rif: the first passage after the previous
    # siman's that shares a good part of what the best one does
    for i in range(S):
        first = out[i - 1] + 1 if i else 0
        best = sc[i][out[i]]
        for j in range(min(first, out[i]), out[i]):
            if best and sc[i][j] >= 0.3 * best and sc[i][j] >= 3:
                out[i] = j
                break
    return [lo + j for j in out]


OWN = {"פי", "פירוש", "ופי", "ופירוש", "פירש", "כלומר", "ונראה", "נראה", "ולי", "ומיהו", "וקשה", "קשה", "והקשה"}


def complete_sentences(rosh, rif, al, most=6):
    """A quotation of the Rif that ends (or begins) a few words short of the end (or
    the start) of its sentence: the rest of the sentence bold too, where it is at most
    `most` words and half of them or more are in the Rif's passages of the siman (the
    Rosh says it a little differently, as the Oz Vehadar Rosh has it)."""
    count = 0
    for i, s in enumerate(rosh):
        lo = max(0, al[i] - 1)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 1
        bag = {stem(x) for p in rif[lo:hi + 1] for x in lseq(p["tokens"])[0]}
        for p in s["paras"]:
            # sentences: up to a word that ends with . or :
            start = 0
            for k in range(len(p) + 1):
                if k < len(p) and not re.search(r"[.:]$", p[k][0]):
                    continue
                sent = list(range(start, min(k + 1, len(p))))
                start = k + 1
                bold = [j for j in sent if p[j][1] is True]
                if not bold:
                    continue
                for part in (sent[sent.index(bold[-1]) + 1:], sent[:sent.index(bold[0])]):
                    words = [j for j in part if p[j][1] is False]
                    if not part or len(words) != len(part) or len(part) > most:
                        continue
                    # the Rosh explaining in his own words, or saying something else
                    if any(norm(p[j][0]) in OWN or norm(p[j][0]) in MEANING for j in part) or \
                            any(len(norm(p[j][0])) == 1 for j in part):
                        continue
                    stems = [stem(x) for j in part for x in lwords(p[j][0])]
                    if stems and sum(x in bag for x in stems) * 2 >= len(stems):
                        for j in part:
                            p[j][1] = True
                            count += 1
    return count


def canon_seq(toks):
    """The words of toks (as lseq) in one form for comparing a quotation with itself: the
    stem, and a number by its value (א' and אחד, ב' and שני: the same, as the user showed)."""
    seq, at = lseq(toks)
    many = {}
    for k in at:
        many[k] = many.get(k, 0) + 1
    out = []
    for w, k in zip(seq, at):
        n = number_of(toks[k][0]) if many[k] == 1 else None
        out.append(f"#{n}" if n is not None else stem2(w))
    return out


def plain_decided(m, which="rosh"):
    """The stretches the user decided plain in masechet m (tests/bold_decisions.txt): the
    words of each, normalized."""
    from .shas_check import DECISIONS
    out = []
    if m and os.path.exists(DECISIONS):
        for line in open(DECISIONS, encoding="utf-8"):
            if line.startswith("#") or line.count("|") < 3:
                continue
            mm, part, kind, text = [x.strip() for x in line.split("|", 3)]
            if mm == m and part == which and kind == "plain":
                t = text
                if "[[" in t:
                    t = t[t.index("[[") + 2:t.index("]]")]
                out.append([norm(w) for w in t.split()])
    return out


def first_quote(rosh, short=12, log=None, masechet=None):
    """A line bold where the Rosh brings it again in his discussion, plain where he first
    quotes it ("אמר רב אין כופין אותו" after the mishna, and again in ר"ת's explanation):
    bold the first time, plain the second, as the user decided. Not where the first is
    inside an explanation of his (פי'). -> stretches moved."""
    count = 0
    decided = plain_decided(masechet)
    for s in rosh:
        W, src, L = [], [], []
        for p in s["paras"]:
            W += canon_seq(p)
            seq, at = lseq(p)
            L += seq
            src += [(p, k) for k in at]
        bold = [p[k][1] is True for p, k in src]
        q = 0
        while q < len(W):
            if not bold[q]:
                q += 1
                continue
            e = q
            while e < len(W) and bold[e]:
                e += 1
            n = e - q
            if 3 <= n < short:
                key = W[q:e]
                grams = {tuple(key[z:z + 3]) for z in range(n - 2)}
                for x in range(0, q - n + 1):
                    if any(bold[x:x + n]) or not all(W[x + z] == key[z] or _same_cached(L[x + z], L[q + z])
                                                     for z in range(n)):
                        continue
                    # (not where the line was bold before that, the first time: then both are
                    # brought again)
                    if any(bold[y] and bold[y + 1] and bold[y + 2] and tuple(W[y:y + 3]) in grams
                           for y in range(0, x - 2)):
                        break
                    # (not where the user decided the first plain)
                    words = [norm(src[y][0][src[y][1]][0]) for y in range(x, x + n)]
                    if any(all(w in d for w in words) or all(w in words for w in d) for d in decided):
                        break
                    # (not in an explanation of his, nor a reference)
                    explain = False
                    for y in range(x - 1, max(-1, x - 20), -1):
                        tk = src[y][0][src[y][1]][0]
                        if bold[y] or tk.rstrip().endswith((".", ":")):
                            break
                        if norm(tk).lstrip("ו") in EXPLAINS:
                            explain = True
                            break
                    if explain or any(any(c in src[y][0][src[y][1]][0] for c in "()[]") for y in range(x, x + n)):
                        continue
                    for y in range(x, x + n):
                        p, k = src[y]
                        if p[k][1] is False:
                            p[k][1] = True
                        bold[y] = True
                    for y in range(q, e):
                        p, k = src[y]
                        if p[k][1] is True:
                            p[k][1] = False
                        bold[y] = False
                    count += 1
                    if log is not None:
                        log.append((s["perek"], s["num"], " ".join(src[y][0][src[y][1]][0] for y in range(x, x + n))))
                    break
            q = e
    return count


def drop_daf_echo(rosh):
    """A reference to the gemara's page left in the words of the Rosh by the source ("ד' קח:
    זה הכלל"), where the page itself is marked just by it ([קח:]): the mark is enough. Not a
    "דף קיח:" the Rosh himself names (no such mark by it). -> references dropped."""
    n = 0
    for s in rosh:
        for p in s["paras"]:
            k = 0
            while k < len(p) - 1:
                a, b = p[k][0], p[k + 1][0]
                if isinstance(a, str) and isinstance(b, str) and norm(a) in ("ד", "דף") and p[k][1] not in ("gem", "src") \
                        and re.fullmatch(r"[א-ת]{1,4}[.:]", b) and p[k + 1][1] not in ("gem", "src") \
                        and any(t[1] == "gem" and str(t[0]).strip("[]") == b for t in p[max(0, k - 6):k + 8]):
                    del p[k:k + 2]
                    n += 1
                    continue
                k += 1
    return n


def drop_requotes(rosh, rif, al, before=5, share=0.6, log=None):
    """A line of the Rif the Rosh brings again in its own words (after it has quoted the
    passage, in the discussion that follows: "ומקשינן ... למה האריך הש"ס לומר אי דקא טעין
    ..."): plain, as Oz Vehadar prints it; bold once, where the Rosh quotes it. Not where
    the Rif has it again too. -> words made plain."""
    count = 0
    carry, carry_prev, carry_perek = [], [], None   # (bold in the two simanim before, same perek)
    for i, s in enumerate(rosh):
        if s["perek"] != carry_perek:
            carry, carry_prev, carry_perek = [], [], s["perek"]
        lo = max(0, al[i] - 2)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 2
        R = [x for p in rif[lo:hi + 1] for x in canon_seq(p["tokens"])]
        rc = {}
        for q in range(len(R) - 2):
            g = tuple(R[q:q + 3])
            rc[g] = rc.get(g, 0) + 1
        W, src = [], []
        for p in s["paras"]:
            seq, at = lseq(p)
            W += canon_seq(p)
            src += [(p, k) for k in at]
        bold = [p[k][1] is True for p, k in src]
        # (a line bold in the two simanim before, brought again in this one's discussion:
        # "שאם היה הוא חולה או היא חולה", as the user showed)
        seen = {}
        for g, n in carry:
            seen[g] = max(seen.get(g, 0), n)
        own_carry = set(seen)
        q = 0
        while q < len(W):
            if not bold[q]:
                # (what the Rosh says before in its own words, plain, is not a quotation)
                q += 1
                continue
            # (a sentence at a time: a line brought again and the next one, quoted for the
            # first time, are judged each by itself: "...קודמת למצות ייבום. אמר רב אין כופין")
            e = q
            while e < len(W) and bold[e]:
                e += 1
                if src[e - 1][0][src[e - 1][1]][0].endswith((".", ":")) and (e >= len(W) or src[e][1] != src[e - 1][1]):
                    break
            plain = 0
            while q - plain - 1 >= 0 and not bold[q - plain - 1]:
                plain += 1
            # (the Rosh's quotation of the mishna or the Gemara at its place, right after
            # "מתני'" or "גמ'": the quotation itself, not a line brought again)
            if q and src[q - 1][0][src[q - 1][1]][1] == "label":
                plain = 0
            grams = [tuple(W[x:x + 3]) for x in range(q, e - 2)]
            # (a line brought again, short, beside a quotation of the passage that has it
            # within it; not a quotation as long as the one before, which may be the real one)
            again = [g for g in grams if seen.get(g, 0) >= min(e - q, 5)]
            twice = [g for g in grams if rc.get(g, 0) >= 2]
            # (in the Rosh's own explanation, "פי' ...", a line brought again is his words,
            # even where the Rif has the line twice, as the user showed)
            explain = False
            for x in range(q - 1, max(-1, q - 25), -1):
                tk = src[x][0][src[x][1]][0]
                if bold[x] or tk.rstrip().endswith((".", ":")):
                    break
                if norm(tk).lstrip("ו") in EXPLAINS:
                    explain = True
                    break
            # (where the Rif has the line twice, the Rosh may quote it twice: a long
            # quotation, not a line brought again in his own discussion)
            if plain >= before and e - q <= 15 and grams and len(again) >= share * len(grams) \
                    and (explain or len({(id(src[x][0]), src[x][1]) for x in range(q, e)}) < 12
                         or len(twice) < share * len(grams)):
                toks = {(id(p), k): (p, k) for p, k in src[q:e]}
                for p, k in toks.values():
                    if p[k][1] is True:
                        p[k][1] = False
                        count += 1
                for x in range(q, e):
                    bold[x] = False
                if log is not None:
                    log.append((s["perek"], s["num"], " ".join(p[k][0] for p, k in toks.values())))
            for x in range(q, e - 2):
                g = tuple(W[x:x + 3])
                if bold[x]:
                    # (the length of the bold stretch it stands in)
                    seen[g] = max(seen.get(g, 0), e - q)
            q = e
        # (only this siman's own, for the next two)
        mine = [(g, n) for g, n in seen.items() if g not in own_carry]
        carry = carry_prev + mine
        carry_prev = mine
    return count


def near_word(a, b):
    """Two loose words the same but for a letter (שכלו and שבלו, דם and דמים, לה and להם)."""
    if len(a) >= 3 and len(b) >= 3 and skel(a) == skel(b):
        return True      # (מנצו and מינצו, לדידן and לדידין)
    a, b = stem2(a), stem2(b)
    if a == b:
        return True
    if min(len(a), len(b)) >= 2 and (a.startswith(b) or b.startswith(a)) and abs(len(a) - len(b)) <= 2:
        return True
    if len(a) == len(b) >= 4 and sum(x != y for x, y in zip(a, b)) == 1:
        return True
    return False


NUMBER_WORDS = {}
for _n, _ws in enumerate(["אחד אחת", "שני שתי שנים שתים", "שלשה שלש שלשת שלושה", "ארבע ארבעה ארבעת",
                          "חמש חמשה חמשת", "שש ששה ששת", "שבע שבעה שבעת", "שמונה שמנה", "תשע תשעה",
                          "עשר עשרה עשרת"], 1):
    for _w in _ws.split():
        NUMBER_WORDS[norm(_w)] = _n


def number_of(w):
    """A number in words or in a letter (שני, ב', שתי) -> its value, or None."""
    n = norm(w)
    for pre in ("", "ו", "ב", "ל", "ד", "מ", "וב", "ול"):
        if n.startswith(pre) and n[len(pre):] in NUMBER_WORDS:
            return NUMBER_WORDS[n[len(pre):]]
    m = re.fullmatch(r"[ובלדמ]?([א-י])['׳]", w.strip(".,:;"))
    if m:
        return "אבגדהוזחטי".index(m.group(1)) + 1
    return None


def core(w):
    """A word in another spelling or form that says the same (the user: an inflection is the
    same word only where it does not change the meaning): without ו and י of full spelling,
    a ו, ד, ש or ה before it (and, that, the), the Aramaic plural ין as the Hebrew ים. Not
    ב, ל, מ, כ before it (in, to, from, as), nor an ending that may change who (גברא and
    גברה: her man; ביה and בה)."""
    w = w.replace("ך", "כ").replace("ם", "מ").replace("ן", "נ").replace("ף", "פ").replace("ץ", "צ")
    for _ in range(2):
        if len(w) > 3 and w[0] in "ודשה":
            w = w[1:]
    if w.endswith("ינ"):
        w = w[:-2] + "ימ"
    # (not א as ה at the end: גברא is the man, גברה may be her man)
    return w[:1] + re.sub("[וי]", "", w[1:])


INFLECTIONS = ("", "ה", "ו", "י", "ימ", "ינ", "ות", "תה", "תו", "ת", "יה", "הו", "א", "תא")


def inflected(a, b):
    """The same word with another ending (gender, number, his or hers): the rest of the word
    the same, two letters at least (not לו and לה, ביה and בה)."""
    a = a.replace("ם", "מ").replace("ן", "נ")
    b = b.replace("ם", "מ").replace("ן", "נ")
    if a == b:
        return False
    for ea in INFLECTIONS:
        if ea and not a.endswith(ea):
            continue
        ra = a[:len(a) - len(ea)] if ea else a
        if len(ra) < 2:
            continue
        for eb in INFLECTIONS:
            if eb and not b.endswith(eb):
                continue
            rb = b[:len(b) - len(eb)] if eb else b
            if ra == rb:
                return True
    return False


SAME_FORMS = [{"לקמנ", "לקמיה", "לקמנה"}, {"עי", "עלידי", "עלידיה"}, {"כלאימ", "הכלאימ"},
              # (the Rosh's "כתבו רבוואתא" for the Rif's "ופסקו רבואתא", as the user decided)
              {"פסקו", "ופסקו", "כתבו", "וכתבו"},
              # (רבן שמעון בן גמליאל, written ר' שמעון בן גמליאל)
              {"רב", "רבי", "רבנ"},
              # (כך וכך, the Rif's כן וכן: "so and so")
              {"ככ", "כנ"}, {"וככ", "וכנ"},
              # (נתארמלה, the Rif's נתאלמנה: widowed)
              {norm(w) for w in ("נתארמלה", "נתאלמנה", "ונתארמלה", "ונתאלמנה", "שנתארמלה", "שנתאלמנה")},
              {norm(w) for w in ("נתארמלו", "נתאלמנו", "ונתארמלו", "ונתאלמנו")}]


LOOKALIKE = {frozenset(x) for x in ("בכ", "דר", "הח", "וז", "וי", "זי", "סמ", "טמ", "גנ", "כנ")}


def same_word(a, b):
    """The same word in a quotation: near_word, or the same number (שני and ב'), or
    another form of it (לקמן and לקמיה). Not a word with another preposition before it
    (בבית and לבית): that changes the meaning."""
    na0, nb0 = norm(a), norm(b)
    # (ר of an abbreviation is רב or רבי)
    if {na0, nb0} & {"ר"} and (na0 in ("ר", "רב", "רבי", "רבנ") and nb0 in ("ר", "רב", "רבי", "רבנ")):
        return True
    # (a word cut short with ' at its end stands for the whole word, as the user said:
    # פי' is פירוש, גמ' is גמרא, דאמרי' is דאמרינן; two letters at least, so that the
    # cut word says which word it is)
    for x, y, nx, ny in ((a, b, na0, nb0), (b, a, nb0, na0)):
        if x.rstrip(".,:;").endswith(("'", "׳")) and not y.rstrip(".,:;").endswith(("'", "׳")) \
                and len(nx) >= 2 and len(ny) > len(nx) and ny.startswith(nx):
            return True
    # (כשפרעו and משפרעו, "when he paid" and "from when he paid": the same, as the user
    # decided; ואין and ולא, the same negation)
    if na0[:2] in ("כש", "מש") and nb0[:2] in ("כש", "מש") and na0[2:] == nb0[2:] and len(na0) > 3:
        return True
    # (אהא is "on this", the הא with א for על before it: אהא דתנן, הא דתנן)
    for x, y in ((na0, nb0), (nb0, na0)):
        if len(x) > 2 and x[0] == "א" and x[1:] == y and y[0] == "ה":
            return True
    if {na0, nb0} == {"לא", "אינ"} or (len(na0) > 1 and len(nb0) > 1 and na0[0] == nb0[0] and
                                         na0[0] in "ודש" and {na0[1:], nb0[1:]} == {"לא", "אינ"}):
        return True
    # (ב for כ at the head of a long word is a misprint, as the user decided: כערוה, בערוה)
    # (three letters at least, as the user said: a small change that does not change the
    # meaning is the same word, "כעד אחד" for Rashi's "בעד אחד"; not two, בה and כה)
    if len(na0) >= 3 and na0[1:] == nb0[1:] and {na0[0], nb0[0]} == {"ב", "כ"}:
        return True
    if na0 and nb0 and na0[0] != nb0[0] and na0[0] in "בלמכ" and nb0[0] in "בלמכ" and na0[1:] == nb0[1:]:
        return False
    # (א and ה at the end are the same word, as the user decided (גופא, גופה; בן בתירא,
    # בן בתירה), but for names they tell apart: רבה and רבא are two amoraim)
    if na0[:-1] == nb0[:-1] and {na0[-1:], nb0[-1:]} == {"א", "ה"} and na0.lstrip("ודל") in ("רבה", "רבא"):
        return False
    # (another inflection of the same word, as the user approved for a quotation: he and she
    # (אמר, אמרה), one and many (דם, דמים; חדש, חדשים), his or hers (צרה, צרתה; בעל, בעלה))
    if inflected(na0, nb0):
        return True
    # (a misprint: one letter for one that looks like it, the first too, in a word of four
    # letters or more: כערוה for the Rif's בערוה, as the user decided)
    if len(na0) == len(nb0) >= 4:
        diff = [(x, y) for x, y in zip(na0, nb0) if x != y]
        if len(diff) == 1 and frozenset(diff[0]) in LOOKALIKE:
            return True
    # (a letter mistaken for another inside the word, not its first: שכלו and שבלו)
    if len(na0) == len(nb0) >= 4 and na0[0] == nb0[0] and sum(x != y for x, y in zip(na0, nb0)) == 1:
        return True
    if near_word(a, b):
        return True
    na, nb = norm(a), norm(b)
    if any(na in f and nb in f for f in SAME_FORMS):
        return True
    # the same word in another form, Hebrew or Aramaic: its prefixes (ו ד ב ל כ ש ה מ) and
    # endings (ה/א, ים/ין, יה, הו, ייהו, תא, ות ...) aside, and full and defective spelling
    ca, cb = core(na), core(nb)
    if len(ca) >= 3 and ca == cb:
        return True
    x, y = number_of(a), number_of(b)
    return x is not None and x == y


def subject_passages(rif, al, i, n_rosh, wide):
    """The Rif's passages on a siman's subject: those by its place in the order (wide either
    side) and those on the same daf of the Gemara (two amudim either side)."""
    lo = max(0, al[i] - wide)
    hi = (al[i + 1] if i + 1 < n_rosh and al[i + 1] > al[i] else al[i]) + wide
    js = set(range(lo, min(len(rif), hi + 1)))
    here = [rif[j].get("amud_n") for j in range(max(0, al[i]), min(len(rif), (al[i + 1] if i + 1 < n_rosh else al[i]) + 1))]
    here = [a for a in here if a is not None]
    if here:
        a0, a1 = min(here) - 2, max(here) + 2
        js |= {j for j, p in enumerate(rif) if p.get("amud_n") is not None and a0 <= p["amud_n"] <= a1}
        # (and a passage that brings this daf from elsewhere, "(לקמן סד.) נשא אשה...": the
        # same words on the same subject)
        for j, p in enumerate(rif):
            t = " ".join(x[0] for x in p["tokens"][:60])
            for mm in re.finditer(r"\((?:לקמן|לעיל|דף)\s+([א-ת\"']+[.:])\)", t):
                n = gem_daf(mm.group(1))
                if n is not None and a0 <= n <= a1:
                    js.add(j)
    return [rif[j] for j in sorted(js)]


# (a mark of the Gemara's page in the Rif's text before it is typed one: "[מא:]")
RIF_MARK = re.compile(r"^\[[^\]]{1,8}[.:]\]$")


def rif_words_only(toks):
    """toks without the marks and references in them, before they are typed: "[מא:]",
    "(דף מא:)" (a reference of a few words in round brackets)."""
    out, k = [], 0
    while k < len(toks):
        t = toks[k]
        if t[1] in ("gem", "src") or RIF_MARK.match(t[0]):
            k += 1
            continue
        if t[0].startswith("(") and not t[0].rstrip(".,:;").endswith(")"):
            e = k + 1
            while e < len(toks) and e - k < 5 and not toks[e][0].rstrip(".,:;").endswith(")"):
                e += 1
            if e < len(toks) and e - k < 5:
                k = e + 1
                continue
        if t[0].startswith("(") and t[0].rstrip(".,:;").endswith(")") and len(t[0]) <= 12:
            k += 1
            continue
        out.append(t)
        k += 1
    return out


def all_rif_wording(rosh, rif, al, least=5, log=None):
    """All the Rif's wording in the Rosh bold, as the user put it (the rules are only there
    to keep it from mistakes): a plain stretch of least words or more that the Rif's
    passages on the subject have together, word for word (a little changed is still his),
    in the Rosh's discussion too ("אלמה תניא לא ישא אדם מעוברת חבירו ומינקת חבירו"). A line
    brought again is judged after, by the rule of a quotation brought again. Not across a
    reference, a mark or a sentence's end. -> words made bold."""
    count = 0
    prev, perek = [], None          # (the bold three-word lines of the two simanim before)
    for i, s in enumerate(rosh):
        if s["perek"] != perek:
            prev, perek = [], s["perek"]
        seen = set().union(*prev) if prev else set()
        mine = set()
        rt = [t for p in subject_passages(rif, al, i, len(rosh), 6) for t in rif_words_only(p["tokens"])]
        R, _ = lseq(rt)
        RS = [stem2(x) for x in R]
        at3 = {}
        for q in range(len(RS) - 1):
            at3.setdefault(tuple(RS[q:q + 2]), []).append(q)
        for p in s["paras"]:
            W, src = lseq(p)
            S_ = [stem2(w) for w in W]

            def plain(k):
                # (a word of the text, plain or bold already: the Rif's wording is found across
                # what is bold, and the plain words in it made bold, "*אמר *רב [אין כופין]")
                t = p[src[k]]
                return t[1] in (False, True) and not any(c in str(t[0]) for c in "()[]")

            def bold_before(k):
                # (the bold lines of this siman before k, and of the two before it)
                out = set(seen) | mine
                for x in range(min(k, len(W)) - 2):
                    if all(p[src[y]][1] is True for y in range(x, x + 3)):
                        out.add(tuple(S_[x:x + 3]))
                return out
            # (inside the Rosh's own explanation, "פי' בן שלש עשרה שנה ... אלא שהוא קטן מאחיו
            # הגדול", plain, as the user decided: from פי' to where its sentence ends or the
            # quotation goes on bold)
            expl = [False] * len(W)
            on = False
            for x in range(len(W)):
                t = p[src[x]]
                if norm(str(t[0])).lstrip("ו") in EXPLAINS:
                    on = True
                elif on and t[1] is True:
                    on = False
                expl[x] = on
                if str(t[0]).rstrip().endswith((".", ":")) and (x + 1 >= len(W) or src[x + 1] != src[x]):
                    on = False
            k = 0
            while k < len(W) - (least - 2):
                if expl[k] or not all(plain(x) for x in range(k, k + 2)) or tuple(S_[k:k + 2]) not in at3:
                    k += 1
                    continue
                best = 0
                hits = 0

                def eq(x, r):
                    return 0 <= r < len(R) and x < len(W) and plain(x) and (S_[x] == RS[r] or _same_cached(W[x], R[r]))
                for q in at3[tuple(S_[k:k + 2])]:
                    # (the Rif's words in order, a word changed, added or left out on either side
                    # where two words after it go on together, twice at most: "דסתם מעוברת
                    # [למניקה] קיימא [-וחיישינן] דלמא מיעברא ומיעכר [חלבה] וקטלה ליה")
                    L, r, got, skips = 0, q, 0, 0
                    while k + L < len(W) and not expl[k + L] and (plain(k + L) or p[src[k + L]][1] == "gem"):
                        if p[src[k + L]][1] == "gem":
                            L += 1                      # (a mark of the Gemara's amud: over it)
                            continue
                        if eq(k + L, r):
                            L, r, got = L + 1, r + 1, got + 1
                        elif skips < 2 and got >= 2 and eq(k + L + 1, r + 1) and eq(k + L + 2, r + 2):
                            L, r, skips = L + 1, r + 1, skips + 1          # (a word changed)
                        elif skips < 2 and got >= 2 and eq(k + L, r + 1) and eq(k + L + 1, r + 2):
                            r, skips = r + 1, skips + 1                    # (a word of the Rif's left out)
                        elif skips < 2 and got >= 2 and eq(k + L + 1, r) and eq(k + L + 2, r + 1):
                            L, skips = L + 1, skips + 1                    # (a word of the Rosh's added)
                        else:
                            break
                        # (a sentence's end in the Rosh ends it)
                        if L and str(p[src[k + L - 1]][0]).endswith((".", ":")) and (k + L >= len(W) or src[k + L] != src[k + L - 1]):
                            break
                    if got > hits or (got == hits and L > best):
                        best, hits = L, got
                # (printed words, an abbreviation one; the words that are the Rif's, not the
                # changed ones, counted for the length)
                n = len({src[x] for x in range(k, k + best)}) - (best - hits)
                # (at a sentence's start four are enough: "ייבום. אמר רב אין כופין")
                lst = least
                if k == 0 or str(p[src[k - 1]][0]).rstrip().endswith((".", ":")) or p[src[k - 1]][1] == "label":
                    lst = least - 1
                # (a line already bold before is brought again: the rule of a quotation brought
                # again, plain)
                if hits >= lst and n >= lst - 1:
                    gs = [tuple(S_[x:x + 3]) for x in range(k, k + best - 2)
                          if any(p[src[y]][1] is False for y in range(x, x + 3))]
                    before = bold_before(k)
                    # (not the quotation right after מתני' or גמ', nor one that goes on from the
                    # bold just before it: "מאי אמר ליה [היו מכין אותו...]". A line the Rosh
                    # brings again by the Rif's name is a line brought again all the same, as
                    # the user decided)
                    named = src[k] > 0 and (p[src[k] - 1][1] == "label" or p[src[k] - 1][1] is True)
                    if gs and not named and sum(g in before for g in gs) >= 0.5 * len(gs):
                        k += best
                        continue
                if hits >= lst and n >= lst - 1 and not any(p[src[y]][1] is False for y in range(k, k + best)):
                    k += best
                    continue
                if hits >= lst and n >= lst - 1:
                    for x in sorted({src[y] for y in range(k, k + best)}):
                        if p[x][1] is False:
                            p[x][1] = True
                            count += 1
                    if log is not None:
                        log.append((s["perek"], s["num"], " ".join(W[k:k + best])))
                    k += best
                else:
                    k += 1
            for x in range(len(W) - 2):
                if all(p[src[y]][1] is True for y in range(x, x + 3)):
                    mine.add(tuple(S_[x:x + 3]))
        prev = (prev + [mine])[-2:]
    return count


def extend_edges(rosh, rif, al, most=8, log=None):
    """The bold of a quotation on to the words before and after it that are the Rif's words
    before and after the same place, said a little differently ("היכא דאיכא שני אחין" for the
    Rif's "דהיכא דאיכא ב' אחין"; "ומקשינן אהא דתנן" for "מקשינן הא דתנן"), word by word, up
    to most words each way: over a mark of the Gemara's amud ([יד.]), and over one word of
    the Rosh's or of the Rif's that the other has not, where the words after it go on
    together (as the user decided: bold from where the Rif's sentence begins, to where it
    ends); not into a reference. -> words made bold.
    (again, up to three times, while it goes on: a quotation longer than most words is bold
    to its start, "והיכא דשהה עמה עשר שנים ולא ילדה ...")"""
    total = 0
    for _ in range(3):
        n = _extend_edges_once(rosh, rif, al, most, log)
        total += n
        if not n:
            break
    return total


def _extend_edges_once(rosh, rif, al, most, log):
    count = 0
    for i, s in enumerate(rosh):
        # (not the Rif's marks of the Gemara's pages: "האלמנה [מא:] מפני האיבול")
        rtoks = [t for p in subject_passages(rif, al, i, len(rosh), 6) for t in rif_words_only(p["tokens"])]
        R, rsrc = lseq(rtoks)
        RS = [stem2(x) for x in R]
        at3 = {}
        for q in range(len(RS) - 2):
            at3.setdefault(tuple(RS[q:q + 3]), []).append(q)
        for p in s["paras"]:
            W, src = lseq(p)
            bold = [p[k][1] is True for k in src]
            gem = [p[k][1] == "gem" for k in src]
            plain_ok = [p[k][1] is False and not any(c in p[k][0] for c in "()[]") for k in src]

            def same(x, r):
                return same_word(W[x], R[r]) or same_word(p[src[x]][0], rtoks[rsrc[r]][0])

            def joined(x, r, step):
                # (one word for the Rif's three, or three for its one: איזהו, "אי זו היא")
                w = norm(p[src[x]][0]).rstrip(".,:;")
                for n in (2, 3):
                    rr = [r + z * step for z in range(n)]
                    if all(0 <= y < len(R) for y in rr):
                        j = "".join(norm(rtoks[rsrc[y]][0]).rstrip(".,:;") for y in sorted(rr))
                        if any(w in g and j in g for g in CONTRACTED):
                            return n
                return 0

            def walk(x, r, step):
                """From Rosh word x and Rif word r outward (step -1 or 1): the Rosh words that
                go on with the Rif's."""
                got, skipped, last = [], False, []
                while 0 <= x < len(W) and 0 <= r < len(R) and len(got) < most:
                    if gem[x]:
                        x += step
                        continue
                    if not plain_ok[x] or bold[x]:
                        break
                    if same(x, r):
                        got.append(x)
                        last = list(got)
                        x, r = x + step, r + step
                        continue
                    jn = joined(x, r, step)
                    if jn:
                        got.append(x)
                        last = list(got)
                        x, r = x + step, r + jn * step
                        continue
                    # (the Rosh's "וכו'" for the rest of the Rif's line: "החרש שנחלץ וכו'"
                    # for "החרש שנחלץ והחרשת שחלצה חליצתן פסולה")
                    if norm(p[src[x]][0]) in (norm("וכו'"), norm("כו'")) and 0 <= x + step < len(W):
                        k2 = next((k for k in range(0, 9) if 0 <= r + k * step < len(R) and same(x + step, r + k * step)), None)
                        if k2 is not None:
                            got.append(x)
                            x, r = x + step, r + k2 * step
                            continue
                    if skipped:
                        break
                    x2, r2 = x + step, r + step
                    # one word of the Rif's the Rosh has not, or one of the Rosh's own
                    if 0 <= r2 < len(R) and same(x, r2) and 0 <= x + step < len(W) and \
                            0 <= r2 + step < len(R) and plain_ok[x + step] and same(x + step, r2 + step):
                        r, skipped = r2, True
                        continue
                    if 0 <= x2 < len(W) and plain_ok[x2] and not bold[x2] and same(x2, r) and \
                            0 <= x2 + step < len(W) and 0 <= r + step < len(R) and plain_ok[x2 + step] and \
                            same(x2 + step, r + step):
                        got.append(x)
                        x, skipped = x2, True
                        continue
                    # (a few words said otherwise, up to three on each side, where three words
                    # after them go on together: "הלכה [כרב אחא לקולא] וכבר ברירנא לה" for the
                    # Rif's "הלכה [כדברי המיקל] וכבר ברירנא לה": one sentence, bold through)
                    found = None
                    for dx in range(0, 4):
                        for dr in range(0, 4):
                            if dx + dr < 2:
                                continue
                            xx, rr = x + dx * step, r + dr * step

                            def goes(z):
                                return 0 <= xx + z * step < len(W) and 0 <= rr + z * step < len(R) and \
                                    plain_ok[xx + z * step] and not bold[xx + z * step] and same(xx + z * step, rr + z * step)

                            def at_label(z):
                                # (the start of the Mishna or the Gemara: "מתני' המגרש את [האשה]"
                                # for the Rif's "מתני' המגרש את [אשתו]")
                                y = xx + z * step
                                return step < 0 and (y < 0 or p[src[y]][1] == "label")
                            if (all(goes(z) for z in range(3)) or
                                    (dx == 1 and dr == 1 and all(goes(z) for z in range(2)) and at_label(2))) \
                                    and all(plain_ok[x + z * step] for z in range(dx)):
                                found = (dx, dr)
                                break
                        if found:
                            break
                    if found:
                        dx, dr = found
                        got += [x + z * step for z in range(dx)]
                        x, r, skipped = x + dx * step, r + dr * step, True
                        continue
                    break
                return last
            runs, q = [], 0
            while q < len(W):
                if bold[q]:
                    e = q
                    while e < len(W) and (bold[e] or gem[e]):
                        e += 1
                    if e - q >= 3:
                        runs.append((q, e))
                    q = e
                else:
                    q += 1
            for q, e in runs:
                for side in ("<", ">"):
                    if side == "<":
                        keys = at3.get(tuple(stem2(x) for x in W[q:q + 3]), [])
                    else:
                        keys = at3.get(tuple(stem2(x) for x in W[e - 3:e]), [])
                    if not keys:
                        # (the three words said a little differently: "רבוואתא דהלכתא כר'"
                        # for the Rif's "רבואתא הלכתא כרבי")
                        three = list(range(q, q + 3)) if side == "<" else list(range(e - 3, e))
                        keys = [r for r in range(len(R) - 2)
                                if all(_same_cached(W[x], R[r + z]) for z, x in enumerate(three))][:3]
                    if not keys:
                        # (or with a word of the Rif's between them: "חולצין בו [משום] שנאמר")
                        if side == ">":
                            keys = [r - 2 for r in range(2, len(R))
                                    if _same_cached(W[e - 1], R[r]) and _same_cached(W[e - 2], R[r - 2])
                                    and _same_cached(W[e - 3], R[r - 3] if r >= 3 else "")][:3]
                        else:
                            keys = [r for r in range(0, len(R) - 3)
                                    if _same_cached(W[q], R[r]) and _same_cached(W[q + 1], R[r + 2])
                                    and _same_cached(W[q + 2], R[r + 3])][:3]
                    # (of the places the Rif has the three words, the one its words go on from
                    # the longest: "...קודמת למצות ייבום. אמר רב [אין כופין]" where another place
                    # goes on "אמר רב יהודה")
                    tries = []
                    for r0 in keys:
                        g = walk(q - 1, r0 - 1, -1) if side == "<" else walk(e, r0 + 3, 1)
                        tries.append(g)
                    tries.sort(key=len, reverse=True)
                    for got in tries[:1]:
                        if got:
                            for y in range(min(got), max(got) + 1):
                                k = src[y]
                                if p[k][1] is False and not any(c in p[k][0] for c in "()[]"):
                                    p[k][1] = True
                                    count += 1
                                bold[y] = True
                            if log is not None:
                                log.append((s["perek"], s["num"], side, " ".join(W[min(got):max(got) + 1])))
                            break
    return count


CONTRACTED = [{norm(w) for w in g} for g in (("איזהו", "איזוהי", "איזוהי", "איזוהיא", "אזוהי", "איזהוא"),
                                              ("היכי", "היכא"), ("אהייא", "אהיא"))]
CONTRACTED[0] |= {norm(w) for w in ("אזהוא", "איזהוא", "אזוהיא", "איזוהיא", "איזההוא", "אזההוא", "אזהוהיא")}

NEGATIONS = {norm(w) for w in "לא ולא דלא שלא אין ואין דאין שאין אינו אינה אינן לית ולית ליכא לאו ולאו בלא".split()}


def bridge_one(rosh, side=4, log=None):
    """One word the Rosh adds inside a quotation, between two bold stretches of side words
    or more each ("ולא נמנעו ב"ש מלישא נשים מב"ה ולא ב"ה מב"ש" for the Rif's "וב"ה מב"ש"):
    bold, as Oz Vehadar prints a quotation said a little differently. Not a reference, nor
    a word that changes the meaning (לא, אבל ...) unless it goes on from the same word just
    before. -> words made bold."""
    count = 0
    for s in rosh:
        for p in s["paras"]:
            k = 1
            while k < len(p) - 1:
                if p[k][1] is False and p[k - 1][1] is True and p[k + 1][1] is True \
                        and not any(c in p[k][0] for c in "()[]"):
                    a = k - 1
                    while a >= 0 and p[a][1] is True:
                        a -= 1
                    b = k + 1
                    while b < len(p) and p[b][1] is True:
                        b += 1
                    w = norm(p[k][0])
                    before = {norm(t[0]).lstrip("ו") for t in p[max(0, k - 8):k]}
                    # (a small word only: "ולא", "וכן", "נמי"; not the Rosh's own "דמשמע",
                    # "ובספרים", which say it is his)
                    if k - 1 - a >= side and b - k - 1 >= side and len(re.sub(r"[\"'׳״]", "", w)) <= 3 and \
                            (w not in NEGATIONS or w.lstrip("ו") in before):
                        p[k][1] = True
                        count += 1
                        if log is not None:
                            log.append((s["perek"], s["num"], " ".join(t[0] for t in p[max(0, k - 4):k + 5])))
                k += 1
    return count


def other_subject(rosh, rif, al, stretches, sim, log=None):
    """A stretch of the Rosh made bold from the Rif where the Rif says the same words on
    another subject: in a passage far from the Rosh's place both by the Gemara (more than
    one daf away) and by the order of the two (more than three passages from the Rif's
    passages on this siman). Plain: the Rosh bolds the Rif's words only where the Rif
    speaks of the same thing, as the user decided. (rule_quotes after it bolds them again
    where the Rif's passage on the place has them.) -> words made plain."""
    amud, cur = {}, None
    for x in rosh:
        for p in x["paras"]:
            for t in p:
                if t[1] == "gem":
                    cur = gem_daf(re.sub(r"[\[\]]", "", t[0]).rstrip(",;"))
                amud[id(t)] = cur
    count = 0
    for toks, j, k in stretches:
        if not toks:
            continue
        a, b = amud.get(id(toks[0])), rif[j].get("amud_n")
        i = sim[k]
        lo = al[i]
        hi = al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]
        if a is None or b is None or abs(a - b) <= 2 or lo - 3 <= j <= hi + 3:
            continue
        # (the same words in the Rif of the place too: the same subject, they stay)
        near = [w for p in subject_passages(rif, al, i, len(rosh), 6) for w in lseq(rif_words_only(p["tokens"]))[0]]
        if said_whole(lseq(toks)[0], [near], share=0.85) or any(p is rif[j] for p in subject_passages(rif, al, i, len(rosh), 6)):
            continue
        for t in toks:
            if t[1] is True:
                t[1] = False
                count += 1
        if log is not None:
            log.append(" ".join(t[0] for t in toks))
    return count


@functools.lru_cache(maxsize=200000)
def _same_cached(a, b):
    return same_word(a, b)


def said_whole(words, seqs, share=0.75):
    """Whether words (loose) are, share of them or more in order, one stretch of one of
    seqs (loose words; None between a dibbur and its comment). (את, which the Rosh adds to
    the Rif's words, "מסריח את הפה" for "מסריח הפה", is not counted.)"""
    if any(w in ("את", "ית") for w in words) and len(words) > 4:
        words = [w for w in words if w not in ("את", "ית")]
    n = len(words)
    if n < 4:
        return False
    st = [stem2(w) for w in words]
    for S in seqs:
        ss = [stem2(w) if w else None for w in S]
        first = set(st[:3])
        second = set(st[1:5])
        for s in range(len(S)):
            if ss[s] is None or ss[s] not in first:
                continue
            # (two of its first words there, near each other: a start worth trying)
            if not any(x in second for x in ss[s + 1:s + 4]):
                continue
            seg = S[s:s + n + 4]
            sg = ss[s:s + n + 4]
            L = [[0] * (len(seg) + 1) for _ in range(n + 1)]
            for i in range(n):
                for j in range(len(seg)):
                    if seg[j] is not None and (st[i] == sg[j] or _same_cached(words[i], seg[j])):
                        L[i + 1][j + 1] = L[i][j] + 1
                    else:
                        L[i + 1][j + 1] = max(L[i][j + 1], L[i + 1][j])
            if L[n][len(seg)] >= share * n:
                return True
    return False


def whole_comments(seqs):
    """The whole comments of Rashi among seqs (dibbur, None, comment): the comment alone,
    and the dibbur with it."""
    out = set()
    for S in seqs:
        k = S.index(None) if None in S else 0
        out.add(tuple(S[k + 1:]))
        out.add(tuple(S[:k] + S[k + 1:]))
    return out


EXPLAINS = {norm(w) for w in ("פי'", "פירוש", "פירש", "פי׳", "כלומר")}


def joined_in(pieces, seqs, slack=1):
    """Whether the pieces (lists of stems) stand one after another in one of seqs, a word
    or so (slack) between them at most: the source says them as one saying, and what the
    quoting text has between them is its own addition."""
    first = pieces[0]
    for S in seqs:
        for s in range(len(S) - len(first) + 1):
            if S[s:s + len(first)] != first:
                continue
            q, ok = s + len(first), True
            for pc in pieces[1:]:
                for d in range(slack + 1):
                    if S[q + d:q + d + len(pc)] == pc:
                        q += d + len(pc)
                        break
                else:
                    ok = False
                    break
            if ok:
                return True
    return False


PAIR_FIRST = re.compile(r"^[ודלבמשכה]{0,3}עובד(?:י|ת|ות)?$")
PAIR_SECOND = re.compile(r"^כוכבים[.,:;]?$")


def whole_pairs(rosh):
    """"עובד כוכבים" is one word (the censor's for the Rif's גוי, כותי): never half of it
    bold ("דעובד *כוכבים מסיח לפי תומו"). Both bold where the bold half goes on with the
    bold beyond it, else both plain. -> words changed."""
    count = 0
    for s in rosh:
        for p in s["paras"]:
            for k in range(len(p) - 1):
                a, b = p[k], p[k + 1]
                if not (isinstance(a[0], str) and PAIR_FIRST.match(a[0]) and PAIR_SECOND.match(str(b[0]))):
                    continue
                if a[1] not in (True, False) or b[1] not in (True, False) or a[1] == b[1]:
                    continue
                if b[1] is True:
                    on = k + 2 < len(p) and p[k + 2][1] is True
                else:
                    on = k > 0 and p[k - 1][1] is True
                a[1] = b[1] = on
                count += 1
    # (the Rosh's own voice at the edge of a bold stretch, "ה"ג", "כתבתי", "מפרשים", a name
    # of an author: never the Rif's; word by word from the edge)
    for s in rosh:
        for p in s["paras"]:
            changed = True
            while changed:
                changed = False
                for k, t in enumerate(p):
                    if t[1] is not True or not isinstance(t[0], str):
                        continue
                    n = norm(t[0]).rstrip(".,:;")
                    if not (n in OWN_VOICE or rashi_marker(t[0]) or n.lstrip("ו") in EXPLAINS):
                        continue
                    edge = (k == 0 or p[k - 1][1] is not True) or (k + 1 == len(p) or p[k + 1][1] is not True)
                    if edge:
                        t[1] = False
                        count += 1
                        changed = True
    return count


OWN_VOICE = {norm(w) for w in ("ה\"ג", "וה\"ג", "גרסינן", "וגרסינן", "כתבתי", "וכתבתי", "פירשתי", "כדפירשתי",
                               "מפרשים", "ומפרשים", "מפרש", "ומפרש", "ז\"ל", "זצ\"ל",
                               "ונראה", "ויראה", "יראה")}


def scattered(rosh, comm, short=5, gap=8, log=None, rif=None, al=None):
    """Bold in pieces: two or more bold stretches close together (gap plain words or fewer
    between them) none of which is short words or longer, a few phrases scattered with no
    continuous saying of their own. Plain, as the user decided, even where a decision made
    them so (the rule holds over a mark on the review page). In the Rosh (the Rif's words)
    and in the commentary (Rashi's words, after its dibbur hamatchil). -> words made plain."""
    def cnt(toks, a, b):
        return sum(1 for t in toks[a:b] if t[1] not in ("gem", "src"))
    count = 0
    rif_loose = [lseq(p["tokens"])[0] for p in rif] if rif else []
    rif_seq = [[stem2(w) for w in S] for S in rif_loose]

    def rif_near_loose(i):
        if not rif_loose or al is None:
            return []
        lo = max(0, al[i] - 5)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 5
        return [w for S in rif_loose[lo:hi + 1] for w in S]

    def rif_near(i):
        if not rif_seq or al is None:
            return []
        lo = max(0, al[i] - 5)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 5
        return [w for S in rif_seq[lo:hi + 1] for w in S]
    def rif_sentences(i):
        if al is None or not rif:
            return set()
        lo = max(0, al[i] - 5)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 5
        out, cur = set(), []
        for p in rif[lo:hi + 1]:
            for t in p["tokens"]:
                if t[1] in ("gem", "src"):
                    continue
                cur.append(t)
                if t[0].endswith((":", ".")):
                    out.add(tuple(stem2(w) for w in lseq(cur)[0]))
                    cur = []
        return out
    seqs = [(p, 0, True, i) for i, x in enumerate(rosh) for p in x["paras"]] + \
           [(e["tokens"], e.get("dh_len", 0), "rashi", e) for e in comm]
    for toks, start, v, src in seqs:
        runs, k = [], start
        while k < len(toks):
            if toks[k][1] == v:
                a = k
                while k < len(toks) and (toks[k][1] == v or (toks[k][1] in ("gem", "src")
                                                            and k + 1 < len(toks) and toks[k + 1][1] == v)):
                    k += 1
                runs.append((a, k))
            else:
                k += 1
        groups = []
        for r in runs:
            if groups and cnt(toks, groups[-1][-1][1], r[0]) <= gap:
                groups[-1].append(r)
            else:
                groups.append([r])
        for g in groups:
            if len(g) >= 2 and max(cnt(toks, a, b) for a, b in g) < short:
                # (unless what is between them is the Rosh's or the commentator's own
                # addition inside one saying of the source: "שמחמת מכה או מעוך נמוקו" for
                # Rashi's "מחמת מכה נמקו")
                pieces = [[stem2(w) for w in lseq([t for t in toks[a:b] if t[1] == v])[0]] for a, b in g]
                # (the whole stretch, the words between the pieces too, the source's words
                # but for a few (most of them in order): the matching left words out; bold all)
                span = [t for t in toks[g[0][0]:g[-1][1]] if t[1] not in ("gem", "src")]
                if said_whole(lseq(span)[0], [rif_near_loose(src)] if v is True else src.get("rashi_loose", [])):
                    for t in span:
                        t[1] = v
                    continue
                source = [rif_near(src)] if v is True else src.get("rashi_seqs", [])
                if all(pieces) and joined_in(pieces, source):
                    continue
                # (or where every stretch between them opens with "פי'", "פירוש": the Rosh
                # explaining in his own words inside the quotation, as the user said)
                gaps = [[t for t in toks[g[q][1]:g[q + 1][0]] if t[1] not in ("gem", "src")] for q in range(len(g) - 1)]
                if all(x and norm(x[0][0]).lstrip("ו") in EXPLAINS for x in gaps):
                    continue
                # (a piece that is a whole saying of the source, short as it is, stays: a
                # whole comment of Rashi, a whole sentence of the Rif, as the user said)
                whole = rif_sentences(src) if v is True else whole_comments(src.get("rashi_seqs", []))
                for (a, b), pc in zip(g, pieces):
                    if pc and tuple(pc) in whole:
                        continue
                    for q in range(a, b):
                        if toks[q][1] == v:
                            toks[q] = [toks[q][0], False] + list(toks[q][2:])
                            count += 1
                if log is not None:
                    log.append(" ".join(t[0] for t in toks[g[0][0]:g[-1][1]]))
    return count


QUOTING = {norm(w) for w in ("דייקינן", "ודייקינן", "ודייק", "ופרכינן", "פרכינן", "ומקשינן", "מקשינן",
                               "ומשנינן", "ומשני", "ופרקינן", "ומסקינן", "מסקינן", "ומוקמינן", "ואוקימנא")}


def _canon(w):
    """A word with ו and י left out past its first letter."""
    return w[:1] + w[1:].replace("ו", "").replace("י", "")


def quoting_words(rosh, rif, al):
    """A word of the Rosh's own that tells how the Gemara goes on ("ודייקינן", "ופרכינן"),
    bold inside a quotation of the Rif where the Rif has not got it: plain, the Rosh's link
    between the pieces, as the user decided. -> words made plain."""
    count = 0
    for i, s in enumerate(rosh):
        lo = max(0, al[i] - 3)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 3
        have = {norm(t[0]).lstrip("ו") for p in rif[lo:hi + 1] for t in p["tokens"]}
        # (said a little differently is the same: "ואוקימנא" for the Rif's "אוקמינא")
        have |= {_canon(x) for x in have}
        for p in s["paras"]:
            for t in p:
                w = norm(t[0])
                if t[1] is True and w in QUOTING and w.lstrip("ו") not in have and _canon(w.lstrip("ו")) not in have:
                    t[1] = False
                    count += 1
    return count


def in_order(words, F, slack=2, strict=False):
    """Whether words (loose) are all in F in their order, close together (slack more words
    between them at most, in all): the Rif says them too."""
    st = [stem2(w) for w in words]
    fs = [stem2(w) for w in F]
    if not st:
        return False
    for q, x in enumerate(fs):
        if x != st[0]:
            continue
        k, r = 1, q + 1
        while k < len(st) and r < len(fs) and r - q < len(st) + slack:
            if fs[r] == st[k] or (not strict and _same_cached(words[k], F[r])):
                k += 1
            r += 1
        if k == len(st):
            return True
    return False


def ah_same(a, b):
    """The same word with א or ה at its end (אבה, the Rif's אבא), three letters at least; not
    רבה and רבא, two amoraim."""
    na, nb = norm(a).rstrip(".,:;"), norm(b).rstrip(".,:;")
    return len(na) >= 3 and na[:-1] == nb[:-1] and {na[-1:], nb[-1:]} == {"א", "ה"} and \
        na.lstrip("ודל") not in ("רבה", "רבא")


def read_as_text(rosh, rif, al, gap=6, short=5, alone=8, log=None):
    """The bold of the Rosh read as a text of its own, as the user asked:
      * a word at the edge of a bold stretch that the Rif has not after (or before) the
        stretch's own words there ("...כמכחול בשפופרת וכיון", the Rosh's "וכיון"): plain;
      * a few plain words between two bold stretches, where the whole is the Rif's saying
        ("כשמואל דאמר במנאפים עד שיראו כדרך מנאפים בכלאים" for "דאמר שמואל במנאפים משיראו
        כמנאפין ובכלאים"): bold, one quotation;
      * a short bold stretch (fewer than short words) standing alone in the Rosh's own words,
        no bold within alone words of it on either side, that is not a whole sentence of the
        Rif ("ראה דבר מכוער ... דבר מכוער לא מפקינן"): plain, torn from its context.
    -> words changed."""
    count = 0
    for i, s in enumerate(rosh):
        F, FR = [], []
        passages = subject_passages(rif, al, i, len(rosh), 8)
        for p in passages:
            tk = rif_words_only(p["tokens"])
            seq, at = lseq(tk)
            F += seq
            FR += [tk[k][0] for k in at]
        FS = [stem2(x) for x in F]
        F2 = {tuple(FS[q:q + 2]) for q in range(len(FS) - 1)}
        at3 = {}
        for q in range(len(FS) - 2):
            at3.setdefault(tuple(FS[q:q + 3]), []).append(q)
        sentences = set()
        cur = []
        for p in passages:
            for t in p["tokens"]:
                if t[1] in ("gem", "src"):
                    continue
                cur.append(t)
                if t[0].endswith((":", ".")):
                    sentences.add(tuple(stem2(w) for w in lseq(cur)[0]))
                    cur = []
        for p in s["paras"]:
            W, src = lseq(p)
            S_ = [stem2(w) for w in W]

            def runs():
                out, q = [], 0
                while q < len(W):
                    if p[src[q]][1] is True:
                        e = q
                        while e < len(W) and (p[src[e]][1] is True or p[src[e]][1] == "gem"):
                            e += 1
                        out.append((q, e))
                        q = e
                    else:
                        q += 1
                return out

            def variant(w):
                # (a word of another reading in brackets, "(עליו)", "(זו)": the text's, not a
                # reference, "(דף מא:)")
                return bool(re.fullmatch(r"\([^()\[\].:\d ]{1,12}\)[.,:;]?", w))

            def setv(a, b, v):
                nonlocal count
                for k in sorted({src[x] for x in range(a, b)}):
                    if p[k][1] in (True, False) and p[k][1] != v and \
                            not (v and any(c in p[k][0] for c in "()[]") and not variant(p[k][0])) and \
                            not (v and (rashi_marker(p[k][0]) or norm(p[k][0]) in ("זל", "זצל", "רת", "ורת"))):
                        p[k][1] = v
                        count += 1
            # the edges
            def follows(three, w, after):
                # whether the Rif has w just after (or before) its words three, said a little
                # differently or with one word between
                hit = False
                # (an abbreviation by its words: כ"ש is כל שכן, ר"א is רבי אלעזר)
                ws = expand(w) or [w]
                w1 = ws[0] if after else ws[-1]
                for q in at3.get(three, ()):
                    hit = True
                    # (one word for the Rif's two or three: איזהו, "אי זה הוא")
                    nw = norm(w).rstrip(".,:;")
                    for n in (2, 3):
                        part = FR[q + 3:q + 3 + n] if after else FR[max(0, q - n):q]
                        j = "".join(norm(x).rstrip(".,:;") for x in part)
                        if len(part) == n and any(nw in g and j in g for g in CONTRACTED):
                            return True, True
                    near = FR[q + 3:q + 5] if after else FR[max(0, q - 2):q]
                    nearl = lseq([[x, False] for x in near])[0]
                    near = [y for x in near for y in (expand(x) or [x])]
                    # (an abbreviation or a censor's word, by the words it reads as: כוכבים
                    # in מעובד כוכבים for the Rif's מכותי; not a plain word loosely like
                    # another, וכיון and וכן)
                    wl = lseq([[w, False]])[0]
                    if any(x in nearl for x in wl) and (wl != [loose(w)] or any(
                            lseq([[r, False]])[0] != [loose(r)] for r in FR[q + 3:q + 5] if after) or any(
                            lseq([[r, False]])[0] != [loose(r)] for r in FR[max(0, q - 2):q] if not after)):
                        return True, True
                    # (by the words as written: וכיון is not וכן, though loosely they are one)
                    # (an abbreviation's word by its loose form: א"ר's רבי is the Rif's רב)
                    if any(norm(v).lstrip("ו") == norm(x).lstrip("ו") or
                           (number_of(v) is not None and number_of(v) == number_of(x)) or ah_same(v, x) or
                           (v == w1 and w1 != w and loose(v) == loose(x)) or
                           (min(len(norm(v)), len(norm(x))) >= 4 and same_word(v, x))
                           for v in (w, w1) for x in near):
                        return True, True
                return hit, False
            for a, b in runs():
                if b - a >= 5:
                    # (from the end: back to the last three words the Rif has together,
                    # what is after them, if the Rif has not that after them, is the Rosh's
                    # own: "...על כל האחין דהכי קי"ל", up to four words)
                    for c in range(b, max(a + 3, b - 5) - 1, -1):
                        if c < b and src[c] == src[c - 1]:
                            continue            # (inside one printed word)
                        if tuple(S_[c - 3:c]) not in at3:
                            continue
                        # (the last of them as written, too: וכיון is not the Rif's וכן)
                        lastw = p[src[c - 1]][0]
                        lw = (expand(lastw) or [lastw])[-1]
                        if not any(norm(v).lstrip("ו") == norm(x).lstrip("ו") or
                                   (number_of(v) is not None and number_of(v) == number_of(x)) or ah_same(v, x) or
                                   ((lseq([[lastw, False]])[0] != [loose(lastw)] or lseq([[FR[q + 2], False]])[0] != [loose(FR[q + 2])]) and W[c - 1] in lseq([[FR[q + 2], False]])[0]) or
                                   (min(len(norm(v)), len(norm(x))) >= 4 and same_word(v, x))
                                   for q in at3[tuple(S_[c - 3:c])]
                                   for x in [(expand(FR[q + 2]) or [FR[q + 2]])[-1], FR[q + 2]] for v in (lastw, lw)):
                            continue
                        if c < b and not p[src[c - 1]][0].endswith((":", ".")):
                            hit, ok = follows(tuple(S_[c - 3:c]), p[src[c]][0], True)
                            # (the rest the Rif's all the same, with את that the Rosh adds:
                            # "מסריח את הפה ומשרביט את השפתים" for the Rif's "מסריח הפה
                            # ומשרביט השפתים")
                            if hit and not ok and any(w in ("את", "ית") for w in W[c:b]) and \
                                    in_order([w for w in W[c - 3:b] if w not in ("את", "ית")], F, strict=True):
                                ok = True
                            if hit and not ok:
                                setv(c, b, False)
                                if log is not None:
                                    log.append(("edge", s["num"], " ".join(W[c - 3:b])))
                                b = c
                        break
                    # (from the start, word by word: "מאחיו הגדול [וחליצת הגדול ...]", the
                    # end of the Rosh's explanation before the quotation goes on)
                    for _ in range(3):
                        if b - a < 5:
                            break
                        # (the printed word whole: ר"א is two words of the text)
                        a2 = a
                        while a2 < b and src[a2] == src[a]:
                            a2 += 1
                        if b - a2 < 3:
                            break
                        hit, ok = follows(tuple(S_[a2:a2 + 3]), p[src[a]][0], False)
                        if not hit or ok:
                            break
                        setv(a, a2, False)
                        if log is not None:
                            log.append(("edge", s["num"], " ".join(W[a:a2 + 3])))
                        a = a2
            # the gaps
            rs = runs()
            for (a1, b1), (a2, b2) in zip(rs, rs[1:]):
                # (a reference in it, "(נדרים עח.)", is not counted and stays as it is)
                between = [x for x in range(b1, a2) if p[src[x]][1] is False
                           and (variant(p[src[x]][0]) or not any(c in p[src[x]][0] for c in "()[]"))]
                if not between:
                    continue
                if len(between) > gap:
                    # (a longer one, up to 15 words, inside the sentence, its words the Rif's
                    # though in another order: "...דאיהו [פלוני וכדאמרי' בהאי גברא דטבע בדגלת
                    # ... דשני ת"ח] וה"ה לעד אחד במלחמה", the Rif's two clauses one after the
                    # other)
                    gw = [stem2(W[x]) for x in between]
                    if len(between) <= 15 and not any(str(p[src[x]][0]).rstrip().endswith((".", ":")) for x in range(b1 - 1, a2)):
                        # (each word the Rif's, said a little differently: בדגלת, בדיגלת)
                        gl = [W[x] for x in between]
                        # (two words that go on together in the Rif, each said a little
                        # differently; not the Rosh's own words in it, פירש, כלומר, ומסתמא)
                        own = any(norm(str(p[src[x]][0])).lstrip("ו") in EXPLAINS or norm(str(p[src[x]][0])) in OWN_VOICE
                                  or rashi_marker(str(p[src[x]][0])) for x in between)
                        firsts = {}
                        for q, f in enumerate(F):
                            firsts.setdefault(f[:1], []).append(q)
                        pairs = 0
                        for q in range(len(gl) - 1):
                            if any(q2 + 1 < len(F) and _same_cached(gl[q], F[q2]) and _same_cached(gl[q + 1], F[q2 + 1])
                                   for q2 in firsts.get(gl[q][:1], ())):
                                pairs += 1
                        if not own and len(gl) >= 4 and pairs >= 0.4 * (len(gl) - 1):
                            setv(b1, a2, True)
                            if log is not None:
                                log.append(("gap", s["num"], " ".join(W[b1:a2])))
                    continue
                around = [x for x in range(max(a1, b1 - 6), min(b2, a2 + 6))
                          if not any(c in p[src[x]][0] for c in "()[]")]
                # (or the stretch with the words after it alone, or before it alone: the start
                # of the Rif's sentence the right one quotes, "...הישנים [נפלו לה משנשאת] אלו
                # ואלו מודים", where the Rif begins a new mishna)
                gapw = [W[x] for x in range(b1, a2) if not any(c in p[src[x]][0] for c in "()[]")]
                right = gapw + [W[x] for x in range(a2, min(b2, a2 + 6))]
                left = [W[x] for x in range(max(a1, b1 - 6), b1)] + gapw
                if said_whole([W[x] for x in around], [F]) or \
                        (len(right) >= 5 and said_whole(right, [F], share=0.8)) or \
                        (len(left) >= 5 and said_whole(left, [F], share=0.8)):
                    setv(b1, a2, True)
                    if log is not None:
                        log.append(("gap", s["num"], " ".join(W[b1:a2])))
            # after the Rosh's own explanation inside a quotation ("איתמר ביאת קטן פי' ...
            # וחליצת הגדול"): the words after it that go on with the Rif's from where the
            # quotation stopped, bold, as the user decided
            rs = runs()
            for (a1, b1), (a2, b2) in zip(rs, rs[1:]):
                if a2 - b1 > 30 or a2 - b1 < 2:
                    continue
                ex = next((x for x in range(b1, a2) if norm(p[src[x]][0]).lstrip("ו") in EXPLAINS), None)
                if ex is None:
                    continue
                # (the last place the Rif's words go on from: what is before it, in the
                # explanation, plain even where it was bold)
                for t in range(ex + 1, min(b2 - 3, a2 + 4) + 1):
                    if said_whole(W[max(a1, b1 - 3):b1] + W[t:t + 3], [F], share=1.0):
                        # (all of it the Rif's, not the Rosh's own words that begin like it:
                        # "אבל יבומי לאחד מן השנים קודם..." for the Rif's "אבל יבומי ברישא")
                        if t < a2 and len(W[t:a2]) >= 4 and not said_whole(W[t:a2], [F], share=0.85):
                            break
                        setv(ex, t, False)
                        if t < a2:
                            setv(t, a2, True)
                        if log is not None:
                            log.append(("resume", s["num"], " ".join(W[t:a2 + 2])))
                        break
            # before the Rosh's explanation: the words of the quotation it explains, plain
            # before "פי'" while the quotation goes on bold after it ("איתמר ביאת קטן פי' ...
            # וחליצת הגדול"): bold, as the user decided
            rs = runs()
            for a2, b2 in rs:
                ex = None
                for x in range(a2 - 1, max(-1, a2 - 30), -1):
                    if p[src[x]][1] is True or W[x].endswith((".", ":")):
                        break
                    if norm(p[src[x]][0]).lstrip("ו") in EXPLAINS:
                        ex = x
                if ex is None:
                    continue
                for t in range(max(0, ex - 8), ex - 1):
                    if p[src[t]][1] is True or any(W[y].endswith((".", ":")) for y in range(t, ex - 1)):
                        continue
                    # (the words themselves the Rif's too, not only with the quotation after
                    # them: "הלכה כרב אחא מטעמי קמאי. פי' רב אלפס הא דאמר..." stays plain)
                    if said_whole(W[t:ex] + W[a2:min(b2, a2 + 6)], [F]) and in_order(W[t:ex], F):
                        setv(t, ex, True)
                        if log is not None:
                            log.append(("before", s["num"], " ".join(W[t:ex])))
                        break
            # (the Rif's ruling, "והלכה כרבא", said by the Rosh too where the Rif says it on
            # the subject: bold, the Rif's words)
            for x in range(len(W) - 1):
                if p[src[x]][1] is not False or W[x] not in ("והלכה", "הלכה", "והלכתא", "הלכתא"):
                    continue
                if x and src[x - 1] == src[x]:
                    continue
                y = x + 1
                while y < len(W) and src[y] == src[x + 1]:
                    y += 1
                tail = W[x:y]
                if not p[src[y - 1]][0].rstrip().endswith((".", ":")) and y < len(W):
                    continue
                if any(all(_same_cached(tail[z], F[q + z]) for z in range(len(tail))) and
                       FR[min(len(FR) - 1, q + len(tail) - 1)].rstrip().endswith((".", ":"))
                       for q in range(len(F) - len(tail) + 1)):
                    setv(x, y, True)
                    if log is not None:
                        log.append(("ruling", s["num"], " ".join(tail)))
            # alone
            rs = runs()
            for q, (a, b) in enumerate(rs):
                # (by printed words: "ור"ת מפרשים ניתנו ליכתב" is four, though the
                # abbreviation is two words of the text)
                n = len({src[x] for x in range(a, b) if p[src[x]][1] is True})
                if n >= short:
                    continue
                left = rs[q - 1][1] if q else -10 ** 6
                right = rs[q + 1][0] if q + 1 < len(rs) else 10 ** 6
                if a - left <= alone or right - b <= alone:
                    continue
                if tuple(S_[a:b]) in sentences:
                    continue
                # (the quotation right after מתני' or גמ', "גמ' טעמא דהשיאה וגירשה השיאה": the
                # Gemara's opening, not torn from its context)
                if a > 0 and p[src[a] - 1][1] == "label" if src[a] > 0 else False:
                    continue
                # (the quotation explained by the Rosh and going on after: "איתמר ביאת קטן
                # פי' ... וחליצת הגדול")
                if q + 1 < len(rs) and any(norm(p[src[x]][0]).lstrip("ו") in EXPLAINS for x in range(b, rs[q + 1][0])) \
                        and said_whole(W[a:b] + W[rs[q + 1][0]:rs[q + 1][0] + 6], [F], share=0.85):
                    continue
                # (far from the bold beside it, but one saying with it, the words between
                # the Rif's too: read on with it, bold all, as the user said)
                joined = False
                spans = ([(rs[q - 1][0], b)] if q else []) + ([(a, rs[q + 1][1])] if q + 1 < len(rs) else [])
                for c, d in spans:
                    if d - c <= 30 and said_whole(W[c:d], [F]):
                        setv(c, d, True)
                        joined = True
                        if log is not None:
                            log.append(("joined", s["num"], " ".join(W[c:d])))
                        break
                if joined:
                    continue
                setv(a, b, False)
                if log is not None:
                    log.append(("alone", s["num"], " ".join(W[a:b])))
    # (and the pairs that are one word, and the Rosh's own voice at an edge: after each pass)
    return count + whole_pairs(rosh)


def rule_quotes(rosh, rif, al, least=6, log=None):
    """A stretch the Rosh leaves plain that is the Rif's own wording, near the same place,
    when the bold rules count it the same word for word: abbreviations written out (א"נ is
    אי נמי, דא"ל is דאמר ליה), the same word inflected (שטרו/שטריה, יהבינן/יהבינא,
    נכסיה/נכסי), and at most one small word of the Rif left out. least words or more, four
    printed words or more; not a quotation the Rosh already brought bold in this siman.
    -> words made bold."""
    def words(toks, ok):
        out = []
        for k, t in enumerate(toks):
            if not ok(t) or any(c in t[0] for c in "()[]"):
                out.append((None, k))
                continue
            for w in (expand(t[0]) or [t[0].strip(".,:;")]):
                out.append((w, k))
        return out
    count = 0
    for i, s in enumerate(rosh):
        lo = max(0, al[i] - 2)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 2
        F = [w for p in rif[lo:hi + 1] for w, _ in words(p["tokens"], lambda t: t[1] not in ("src", "gem"))]
        idx = {}
        for j, w in enumerate(F):
            if w:
                idx.setdefault(stem2(w), []).append(j)
        seen = []
        for p in s["paras"]:
            R = words(p, lambda t: t[1] is False)
            a = 0
            while a < len(R):
                w, k = R[a]
                if w is None or (a and R[a - 1][1] == k) or stem2(w) not in idx:
                    a += 1
                    continue
                best = None
                for j in idx[stem2(w)]:
                    ra, rj, skip = a, j, 0
                    while ra < len(R) and R[ra][0] is not None and rj < len(F) and F[rj] is not None:
                        if same_word(R[ra][0], F[rj]):
                            ra, rj = ra + 1, rj + 1
                        elif not skip and rj + 1 < len(F) and F[rj + 1] and ra > a and \
                                same_word(R[ra][0], F[rj + 1]):
                            ra, rj, skip = ra + 1, rj + 2, 1
                        else:
                            break
                    # (whole printed words only)
                    while ra > a and ra < len(R) and R[ra][1] == R[ra - 1][1]:
                        ra -= 1
                    if best is None or ra > best:
                        best = ra
                ks = sorted({R[q][1] for q in range(a, best)}) if best else []
                if best and best - a >= least and len(ks) >= 4:
                    span = [stem2(w) for w in lseq(p[ks[0]:ks[-1] + 1])[0]]
                    gs = [tuple(span[q:q + 3]) for q in range(len(span) - 2)]
                    before = set()
                    for pp in seen + [p[:ks[0]]]:
                        W, src = lseq(pp)
                        for q in range(len(W) - 2):
                            if all(pp[src[q + z]][1] is True for z in range(3)):
                                before.add(tuple(stem2(x) for x in W[q:q + 3]))
                    if not (gs and sum(g in before for g in gs) >= 0.5 * len(gs)):
                        for k2 in ks:
                            p[k2][1] = True
                        count += len(ks)
                        if log is not None:
                            log.append((s["perek"], s["num"], " ".join(p[k2][0] for k2 in ks)))
                    a = best
                    continue
                a += 1
            seen.append(p)
    return count


def follow_quote(rosh, rif, al, most=10, share=0.7, log=None):
    """A few words left plain inside a quotation where the Rosh says the Rif's words a
    little differently (דמים for דם, the Rif's misprint שבלו for שכלו) and leaves out a
    sentence of it after them, so that no stretch of the same words is found: bold where
    they follow, word by word, the Rif's words after the bold before them (most of them,
    in order, the first one too; the last one too, unless bold comes right after them).
    Not across a word that changes the meaning, which the Rif has not there.
    -> words made bold."""
    count = 0
    for i, s in enumerate(rosh):
        lo = max(0, al[i] - 2)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 2
        R = [x for p in rif[lo:hi + 1] for x in lseq(p["tokens"])[0]]
        RS = [stem2(x) for x in R]
        at3 = {}
        for q in range(len(RS) - 2):
            at3.setdefault(tuple(RS[q:q + 3]), []).append(q)
        for p in s["paras"]:
            W, src = lseq(p)
            bold = [p[k][1] is True for k in src]
            q = 3
            while q < len(W):
                if bold[q] or not all(bold[q - 3:q]):
                    q += 1
                    continue
                e = q
                while e < len(W) and not bold[e]:
                    e += 1
                gap = W[q:e]
                after = e < len(W)
                # (not a reference: "בפרק חזקת הבתים (דף לד)" goes in its own letters)
                if not (2 <= len(gap) <= most) or any(p[k][1] not in (True, False) or "(" in p[k][0] or ")" in p[k][0]
                                                     or norm(p[k][0]) in ("דפ", "בדפ") for k in src[q:e]):
                    q = e
                    continue
                best = None
                for r0 in at3.get(tuple(stem2(x) for x in W[q - 3:q]), []):
                    seg = R[r0 + 3:r0 + 3 + len(gap) + 3]
                    # in order: each word of the gap against the Rif's words after the last one taken
                    hits, r, first, last = 0, 0, False, False
                    for g, w in enumerate(gap):
                        for d in range(r, min(len(seg), r + 3)):
                            if same_word(w, seg[d]):
                                hits += 1
                                r = d + 1
                                first = first or g == 0
                                last = g == len(gap) - 1
                                break
                    if hits >= share * len(gap) and first and (last or after):
                        theirs = {norm(x) for x in seg}
                        if any(norm(p[k][0]) in MEANING and norm(p[k][0]) not in theirs
                               for k in set(src[q:e])):
                            continue
                        best = r0
                        break
                if best is not None:
                    for k in sorted(set(src[q:e])):
                        if p[k][1] is False:
                            p[k][1] = True
                            count += 1
                    if log is not None:
                        log.append((s["perek"], s["num"], " ".join(W[max(0, q - 3):e + 2]), " ".join(R[best:best + len(gap) + 6])))
                q = e
    return count


def close_small_holes(rosh, rif, al, most=4):
    """A word or a few left plain between two bold words of the Rosh (after the check):
    bold where the Rif's passages of the siman have the same words in a row, the bold word
    before them and the one after them too (it is the Rif's wording, לא and אבל as well).
    -> words made bold."""
    count = 0
    for i, s in enumerate(rosh):
        lo = max(0, al[i] - 1)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 1
        seq = [stem2(x) for p in rif[lo:hi + 1] for x in lseq(p["tokens"])[0]]
        text = " " + " ".join(seq) + " "
        for p in s["paras"]:
            k = 1
            while k < len(p):
                if p[k][1] is False and p[k - 1][1] is True:
                    e = k
                    while e < len(p) and p[e][1] is False:
                        e += 1
                    if e < len(p) and p[e][1] is True and e - k <= most:
                        ws = [stem2(x) for t in p[k - 1:e + 1] for x in lwords(t[0])]
                        if ws and " " + " ".join(ws) + " " in text:
                            for q in range(k, e):
                                p[q][1] = True
                                count += 1
                    k = e
                else:
                    k += 1
    return count


def rif_page_marks(rosh, rif, al):
    """Mark in the Rosh where each page of the Rif begins: the place in the Rosh where the
    words that open the page are found (near the siman that matches its passage), or else
    the start of that siman. The label goes on the token (its third element)."""
    flat = [(i, pi, ti) for i, s in enumerate(rosh) for pi, p in enumerate(s["paras"]) for ti, t in enumerate(p)
            if loose(t[0])]
    if not flat:
        return
    seq = [loose(rosh[i]["paras"][pi][ti][0]) for i, pi, ti in flat]
    first_of = {}
    for k, (i, _, _) in enumerate(flat):
        first_of.setdefault(i, k)
    index = {}
    for k in range(len(seq) - 3):
        index.setdefault(tuple(seq[k:k + 4]), []).append(k)
    rflat = [(j, w) for j, p in enumerate(rif) for w in range(len(p["tokens"]))]
    rpos = {jw: k for k, jw in enumerate(rflat)}
    rwords = [loose(rif[j]["tokens"][w][0]) for j, w in rflat]
    last, seen = 0, set()
    for j, p in enumerate(rif):
        lo_s = max([i for i in range(len(rosh)) if al[i] <= j] or [0])
        hi_s = min([i for i in range(len(rosh)) if al[i] > j] or [len(rosh) - 1])
        lo_s, hi_s = max(0, lo_s - 1), min(len(rosh) - 1, hi_s + 1)
        for w, daf in p["dafs"]:
            if daf in seen:
                continue
            seen.add(daf)
            k0 = rpos.get((j, w), 0)
            rseq = [x for x in rwords[k0:k0 + 80] if x]
            found = None
            for q in range(len(rseq) - 3):
                for pos in index.get(tuple(rseq[q:q + 4]), []):
                    if pos >= last and lo_s <= flat[pos][0] <= hi_s:
                        found = pos
                        break
                if found is not None:
                    break
            if found is None:
                found = max(last, first_of.get(lo_s + (1 if lo_s < hi_s else 0), last))
            last = found
            i, pi, ti = flat[found]
            t = rosh[i]["paras"][pi][ti]
            label = f"רי\"ף {daf}"
            if len(t) > 2:
                if daf not in t[2].split():
                    t[2] = t[2] + " " + daf
            else:
                t.append(label)


GEM_MARK = re.compile(r"^\[[א-ת]+[.:]\]$")


def parse_gemara(lines):
    """The Gemara of the masechet -> (tokens, the amud of each: a sortable number, label)."""
    toks, amud = [], []
    cur = None
    for l in lines[1:]:
        m = re.match(r"\s*<h2>\s*דף\s*(.*?)\s*</h2>", l)
        if m:
            cur = (gem_daf(m.group(1)), m.group(1))
            continue
        if l.startswith("<h") or cur is None or cur[0] is None:
            continue
        for t in tokens(l, bold_tags=False):
            toks.append(t)
            amud.append(cur)
    return toks, amud


def gemara_marks(rosh, gem_lines):
    """Where the Rosh comes to a new amud of the Gemara, a mark in the line: [דף ב:]. The
    place is where the Gemara he brings first comes from that amud, following the main
    line of the Gemara through the siman (the order of the amudim, by the longest chain
    of quotations that goes forward), not a passing quotation from elsewhere."""
    gtoks, amud = parse_gemara(gem_lines)
    if not gtoks:
        return 0
    flat = [(i, pi, ti) for i, s in enumerate(rosh) for pi, p in enumerate(s["paras"]) for ti in range(len(p))]
    found = []
    mark_aligned([[rosh[i]["paras"][pi][ti][0], False] for i, pi, ti in flat], gtoks, found=found)
    found = sorted(x for x in found if rosh[flat[x[0]][0]]["paras"][flat[x[0]][1]][flat[x[0]][2]][1] != "hadran")
    # the heaviest chain of quotations whose amudim never go back (a tree of the best
    # chain ending at each amud or before it)
    top = max(x[0] for x in amud) + 2
    tree = [(0, -1)] * (top + 1)
    best, back = [], []
    for k, (a, b, c, d) in enumerate(found):
        n = amud[c][0] + 1
        w, arg, q = 0, -1, n
        while q > 0:
            if tree[q][0] > w:
                w, arg = tree[q]
            q -= q & -q
        best.append(w + (b - a + 1))
        back.append(arg)
        q = n
        while q <= top:
            if best[k] > tree[q][0]:
                tree[q] = (best[k], k)
            q += q & -q
    if not best:
        return 0
    k = max(range(len(best)), key=best.__getitem__)
    chain = []
    while k >= 0:
        chain.append(found[k])
        k = back[k]
    chain.reverse()
    marks, cur = [], None
    for a, b, c, d in chain:
        n, label = amud[c]
        if cur is None or n > cur:
            marks.append((a, label))
            cur = n
    # the first amud at the start of the Rosh (its first words, the Mishna, are often
    # matched to where the Gemara brings them again a little later)
    if marks:
        marks[0] = (0, marks[0][1])
    # into the text, from the end so that the places stay right
    for a, label in reversed(marks):
        i, pi, ti = flat[a]
        rosh[i]["paras"][pi].insert(ti, [f"[{label}]", "gem"])
    return len(marks)


def rif_gemara_marks(rif, gem_lines, log=None):
    """The amudim the Rif's source does not mark (the Rif of Yevamot from ב. to ג: has
    none): found as in the Rosh (gemara_marks), by the Gemara the Rif brings, and put in
    where the Rif has no mark of that amud and the order of its own marks allows it.
    -> marks added."""
    import copy
    tmp = [{"paras": [copy.deepcopy([t for t in p["tokens"] if t[1] != "gem"])]} for p in rif]
    if not gemara_marks(tmp, gem_lines):
        return 0
    have = {gem_daf(re.sub(r"[\[\]]", "", t[0]).rstrip(",;")) for p in rif for t in p["tokens"] if t[1] == "gem"}
    # (passage, place among its words that are not marks, label)
    new = []
    for j, x in enumerate(tmp):
        q = 0
        for t in x["paras"][0]:
            if t[1] == "gem":
                new.append((j, q, t[0].strip("[]")))
            else:
                q += 1
    # the Rif's own marks in order, by (passage, place)
    own = []
    for j, p in enumerate(rif):
        q = 0
        for t in p["tokens"]:
            if t[1] == "gem":
                own.append(((j, q), gem_daf(re.sub(r"[\[\]]", "", t[0]).rstrip(",;"))))
            else:
                q += 1
    # (the masechet begins on ב.: the Rif's first words too, as in the Rosh)
    if new and new[0][:2] != (0, 0):
        new.insert(0, (0, 0, "ב."))
    elif new:
        new[0] = (0, 0, "ב.")
    count = 0
    for j, q, lab in reversed(new):
        n = gem_daf(lab)
        if n is None or n in have:
            continue
        before = [v for pos, v in own if pos <= (j, q) and v is not None]
        after = [v for pos, v in own if pos > (j, q) and v is not None]
        if (before and before[-1] >= n) or (after and after[0] <= n):
            continue
        toks, seen = rif[j]["tokens"], 0
        for at, t in enumerate(toks):
            if t[1] != "gem":
                if seen == q:
                    break
                seen += 1
        else:
            at = len(toks)
        toks.insert(at, [f"[{lab}]", "gem"])
        have.add(n)
        count += 1
        if log is not None:
            log.append((j, lab, " ".join(t[0] for t in toks[at:at + 6])))
    return count


# ---------------------------------------------------------------- units of text

@dataclass
class Unit:
    kind: str          # p: paragraph, h: heading, d: day marker
    words: list        # [Word]
    ref: object = None  # siman / passage index
    first: bool = True  # first paragraph of its siman / passage


LONG_COMM = 15
# the commentary's name in the head of a page of the Rif, in two (as in Oz Vehadar: נמוקי ... יוסף)
COMM_HEAD = {"נימוקי יוסף": ("נימוקי", "יוסף"), 'ר"ן': ("רבנו", "ניסים"), "רבינו יונה": ("רבינו", "יונה"),
             "רבינו יהונתן": ("רבינו", "יהונתן")}
COMM_AHEAD = 12     # words of the Rif after a page whose comments may still come on it
COMM_TIGHT = 0.8    # how far the commentary's spaces may close
TEXT_TIGHT = 0.85   # and the Rosh's and the Rif's (as InDesign's word spacing, down to 80%)
ROSH_MARKS = True   # "רי״ף עמ' ..." in the Rosh's margin, where a siman begins
LONE_TIGHT = (0.8, 0.75, 0.7, 0.65)   # tried in turn, only where a page's Rif would end with one word on its line


def lone_word(lines):
    """Whether the Rif of a page ends with one word alone on its line."""
    return (len(lines) > 2 and len(lines[-1].words) == 1 and lines[-1].align != "center"
            and lines[-2].align != "center" and not lines[-2].last)


ORDINALS = ["ראשון", "שני", "שלישי", "רביעי", "חמישי", "ששי", "שביעי", "שמיני", "תשיעי", "עשירי",
            "אחד עשר", "שנים עשר", "שלשה עשר", "ארבעה עשר", "חמשה עשר", "ששה עשר", "שבעה עשר",
            "שמונה עשר", "תשעה עשר", "עשרים", "עשרים ואחד", "עשרים ושנים", "עשרים ושלשה", "עשרים וארבעה"]
RIF_FONT = "Drugulin CLM"    # Culmus (GPL); the one face it has is a book weight


class Book:
    def __init__(self, name, rosh, rif, comm, comm_name, page=(210, 297), margin=14, rosh_size=12, rif_size=11.5,
                 comm_size=10, head_size=9, rif_lead=1.34, inner=None, outer=None):
        self.name = name
        self.rosh, self.rif, self.comm, self.comm_name = rosh, rif, comm, comm_name
        self.pw, self.ph = page[0] * PT_PER_MM, page[1] * PT_PER_MM
        self.m = margin * PT_PER_MM          # at the head and the foot
        # at the sides: wider at the binding (inner) than at the edge (outer)
        self.m_in = (inner if inner is not None else margin) * PT_PER_MM
        self.m_out = (outer if outer is not None else margin) * PT_PER_MM
        self.W = self.pw - self.m_in - self.m_out
        self.hs = head_size
        # the head: the perek great, the amudim under it, a rule, and a little space
        self.head_h = head_size * 1.9 * 0.9 + head_size * 1.15 + 4.5 * PT_PER_MM
        self.H = self.ph - 2 * self.m - self.head_h
        self.gap = float(os.environ.get("COL_GAP_MM", "4")) * PT_PER_MM
        self.vgap = 2.5 * PT_PER_MM
        self.ugap = 1.5 * PT_PER_MM        # between the Rif and the commentary under it
        # (the Rosh in Bona Nova too, as the commentary, narrowed to 92%, as the user chose)
        self.st_rosh = Style(os.environ.get("ROSH_FONT", "Bona Nova Condensed"), rosh_size)
        # the Rif in the letters of the Gemara of the Vilna Shas (Drugulin), the commentary in
        # square letters (Frank Ruhl) with its dibbur hamatchil in the Rif's letters
        self.st_rif = Style(RIF_FONT, rif_size)
        # (the commentary in Bona Nova, as the user chose)
        self.st_comm = Style(os.environ.get("COMM_FONT", "Bona Nova Condensed"), comm_size)
        self.lh_rosh = rosh_size * float(os.environ.get("ROSH_LEAD", "1.2"))
        self.lh_rif = rif_size * rif_lead     # the Rif's lines: its size times rif_lead
        self.lh_comm = comm_size * 1.26
        self.head_style = Style("Frank Ruhl Libre", head_size)
        self.cw = self.W * 0.25            # a commentary column beside the Rif
        self.ktop = 4                      # lines of the commentary above the Rif
        self.wide = (self.W - self.gap) / 2  # a commentary column under it

    # -------------------------------------------------- words
    def words(self, toks, st):
        b = st.with_bold(True)
        # מתני' and גמ': in the Rif great, as in the Gemara of Vilna; elsewhere a little larger
        # (in the Rosh too, as in the Rif)
        lab = Style(RIF_FONT, st.size * 1.6, True)
        big = Style(st.family, st.size * 1.3, True)
        # the Gemara's amud [נה:] and a reference (גיטין ו.): small, in square letters
        gem = Style("Frank Ruhl Libre", st.size * 0.8)
        # the dibbur hamatchil bold and a quarter larger, to stand out over Rashi's wording
        copen = Style(RIF_FONT, st.size * 1.45, True)
        dh = Style(RIF_FONT, st.size * 1.25, True)
        # Rashi's wording in the commentary: a little heavier than the text (not the bold
        # of the dibbur); מתני' that opens a Mishna great, as in the Rif
        # (for checking, in Rashi's script bold, as the user asked: RASHI_SCRIPT=0 for the square)
        # (semi-bold, between the regular and the bold: plainly apart from the dibbur's bold,
        # as the user chose)
        # (in Mekorot Rashi Bold, the font the user gave for it; its letters a tenth taller
        # than the Noto Rashi it replaces, so a tenth smaller, as high as the text's)
        # (lighter, its strokes drawn in: a little lighter than option ב of the samples, as the user chose)
        # (and narrowed to 88% of its width, less spread, as the user chose)
        rashi = Style("Mekorot Rashi Narrow", st.size * 0.9) if os.environ.get("RASHI_SCRIPT", "1") == "1" \
            else Style("Frank Ruhl Libre Medium", st.size)
        # (מתני' and גמ' where the commentary comes to a Mishna or to its Gemara: great, as in the
        # Rif and in the Vilna commentary, as the user asked; not where they are said in the
        # course of a comment, or in a dibbur that says them)
        clab = Style(RIF_FONT, st.size * 1.6, True)
        out = []
        for t in toks:
            w, bold = t[0], t[1]
            s_ = {"label": lab, "open": big, "gem": gem, "rashi": rashi, "hadran": b, "dh": dh, "copen": copen, "src": gem, "star": Style("Frank Ruhl Libre", st.size * 0.7, True),
                  "clab": clab}.get(bold) or (b if bold else st)
            out.append(Word(w, s_, width(s_, w), t[2] if len(t) > 2 else None))
            # its part in the text, for the character styles of InDesign
            out[-1].role = ROLES.get(bold) if isinstance(bold, str) else ("ציטוט" if bold else "טקסט")
            if bold in ("label", "clab"):
                out[-1].keep_next = True
        return out

    def marker(self, day, st):
        s = Style(st.family, st.size * 1.25, True)
        t = f"יום {heb(day)}"
        return Unit("d", [Word(t, s, width(s, t))])

    def heading(self, text, st, k=1.3, role="כותרת"):
        s = Style(st.family, st.size * k, True)
        ws = [Word(w, s, width(s, w)) for w in text.split()]
        for w in ws:
            w.role = role
        return Unit("h", ws)

    def rosh_units(self, day_at):
        """day_at: siman index -> day number starting there."""
        units, perek, nperek = [], None, -1
        for i, s in enumerate(self.rosh):
            if s["perek"] != perek:
                perek = s["perek"]
                nperek += 1
                if perek:
                    # as in Oz Vehadar: "פרק שני", great, in the letters of the Rif
                    name = "פרק " + ORDINALS[nperek] if nperek < len(ORDINALS) else perek
                    u = self.heading(name, Style(RIF_FONT, self.st_rosh.size), 1.6, "כותרת פרק")
                    u.space = 1.9
                    units.append(u)
            for k, p in enumerate(s["paras"]):
                if p and p[0][1] == "hadran":
                    # "הדרן עלך ...": on its own line in the middle, bold, a little larger
                    u = self.heading(" ".join(w for w, *_ in p), Style(RIF_FONT, self.st_rosh.size), 1.15, "הדרן")
                    u.space = 1.8
                    units.append(u)
                    continue
                toks = p
                if k == 0:
                    # the siman's letter and its first word large, as in the printed Rosh
                    # (a mark of the Gemara's page before it stays between them)
                    toks = [list(t) for t in p]
                    w = next((t for t in toks if t[1] != "gem"), None)
                    if w is not None and w[1] != "label":
                        w[1] = "open"
                    toks = [[s["num"], "open"] + ([f"יום {heb(day_at[i])}"] if i in day_at else [])] + toks
                units.append(Unit("p", self.words(toks, self.st_rosh), i, k == 0))
        return units

    def rif_units(self, day_at):
        """The Rif's passages; they run on with no break between them, but for the perakim,
        as in the Rif of Vilna: "הדרן עלך ..." on a line of its own in the middle at the end
        of a perek, and the next perek on a new line, its first word large. The masechet's
        first word great, in a frame, on a line of its own. (self.rif_perek: passage that
        begins a perek -> the הדרן of the one before it, or None when the Rif has it.)"""
        units, self.rif_day_at = [], dict(day_at)
        perek = getattr(self, "rif_perek", {})
        hst = Style(RIF_FONT, self.st_rif.size, True)

        def hadran_unit(text):
            ws = [Word(w, hst, width(hst, w)) for w in text.split()]
            for w in ws:
                w.line = "center"
                w.role = "הדרן"
            return Unit("h", ws)
        # "סליק פירקא" at the head of a passage: the perek's הדרן in its place (as in Oz
        # Vehadar), not both of them one after the other
        consumed, end_done, skip_start = set(), False, set()
        for j, p in enumerate(self.rif):
            toks = p["tokens"]
            lead = [k for k, t in enumerate(toks) if t[1] not in ("gem", "src")][:2]
            slq = len(lead) == 2 and norm(toks[lead[0]][0]) == "סליק" and norm(toks[lead[1]][0]) == "פירקא"
            if slq:
                # (the perek that begins within a passage or three of it; else, a Rif's own
                # section, as the Mishnayot it brings from another masechet: its own words)
                nxt = [k for k in perek if j <= k <= j + 3 and k > 0 and perek[k] and k not in consumed]
                if nxt:
                    text = perek[min(nxt)]
                    consumed.add(min(nxt))
                elif getattr(self, "rif_end", None) and not end_done and j >= len(self.rif) - 3:
                    text, end_done = self.rif_end, True
                elif any(j < k <= j + 40 and perek[k] and k not in consumed for k in perek):
                    # (the perek's הדרן comes a little later, after a section of the Rif's
                    # own: "סליק פירקא" here is not printed, once is enough)
                    text = None
                else:
                    text = "סליק פירקא"
                toks = [t for k, t in enumerate(toks) if k not in lead]
                rest = [t for t in toks if t[1] not in ("gem", "src")]
                if j in perek and j > 0 and perek[j] and j not in consumed:
                    units.append(hadran_unit(perek[j]))
                if text:
                    units.append(hadran_unit(text))
                if not rest:
                    continue
                if j not in perek and norm(rest[0][0]).startswith("וסליק"):
                    # (וסליק מסכת ...: on its own line in the middle, after it)
                    units.append(hadran_unit(" ".join(t[0] for t in rest)))
                    continue
            elif j in perek and j > 0 and perek[j] and j not in consumed:
                units.append(hadran_unit(perek[j]))
            ws = self.words(toks, self.st_rif)
            # the Rif's own הדרן: its line in the middle
            q = hadran_at(toks)
            if q is not None:
                # (on a line of its own, its own font: not the size of a perek's first word;
                # where the next perek goes on in the same passage, after its amud's mark,
                # that one begins on a new line, its first word large)
                r = next((k for k in range(q + 1, len(toks)) if toks[k][1] in ("gem", "src")), None)
                f = next((k for k in range(r, len(toks)) if toks[k][1] not in ("gem", "src", "label")), None) if r is not None else None
                for w in ws[q:r if f is not None else None]:
                    if w.style.family == self.st_rif.family and w.style.size == self.st_rif.size:
                        # (as the הדרן put in where the Rif has none: bold, in its letters)
                        w.style, w.w = hst, width(hst, w.text)
                    w.role = "הדרן"
                    w.line = "center"
                    w.brk = False
                if f is not None:
                    w = ws[f]
                    st = Style(RIF_FONT, self.st_rif.size * 1.6, True)
                    big = Word(w.text, st, width(st, w.text), w.ref)
                    big.brk, big.role = True, "פתיחת פרק"
                    for x in ws[r:]:
                        x.brk = False
                    ws = ws[:r] + [big] + ws[r:f] + ws[f + 1:]
                    skip_start.add(j + 1)
            first = next((k for k, t in enumerate(toks) if t[1] not in ("gem", "src", "label")), None)
            if j == 0 and first is not None:
                # the masechet's first word: great, framed, alone in the middle
                w = ws[first]
                st = Style(RIF_FONT, self.st_rif.size * 2.2, True)
                big = Word(w.text, st, width(st, w.text), w.ref)
                big.line, big.framed = "center", True
                big.role = "מילה פותחת מסכת"
                # (a mark before it, as of the amud, goes on after it, in the text)
                ws = [big] + ws[:first] + ws[first + 1:]
            elif j in perek and first is not None and j not in skip_start:
                # a perek begins: on a new line, its first word large
                w = ws[first]
                st = Style(RIF_FONT, self.st_rif.size * 1.6, True)
                big = Word(w.text, st, width(st, w.text), w.ref)
                big.role = "פתיחת פרק"
                # (the amud's mark before it goes on after it, not on a line of its own)
                ws = [big] + ws[:first] + ws[first + 1:]
                for w in ws:
                    w.brk = False
                ws[0].brk = True
            units.append(Unit("p", ws, j))
        if getattr(self, "rif_end", None) and not end_done:
            units.append(hadran_unit(self.rif_end))
        return units

    # -------------------------------------------------- the Rosh: two columns
    def lines_of(self, units, w, st, lh):
        out = []
        for u in units:
            if u.kind == "p":
                ls = break_lines(u.words, st, lh, full_width(w), tight=TEXT_TIGHT)
                if len(ls) > 1 and len(ls[-1].words) <= 2:
                    # a word or two alone on the paragraph's last line: the spaces close a
                    # little more (to 80%, as InDesign's), if that takes them back
                    ls2 = break_lines(u.words, st, lh, full_width(w), tight=0.8)
                    if len(ls2) < len(ls):
                        ls = ls2
            else:
                hl = lh * getattr(u, "space", 1.35)
                ls = break_lines(u.words, u.words[0].style, hl, full_width(w), 0.0, "center")
                for l in ls:
                    l.last = True
            for l in ls:
                l.unit = u
            out.extend(ls)
        return out

    def layout_rosh(self, units):
        self.rosh_units_list = units
        colw = (self.W - self.gap) / 2
        # the masechet's last "הדרן עלך ... וסליקא לה מסכת": one line under both columns,
        # across the page, larger, as the user asked
        foot = []
        if units and units[-1].kind == "h" and units[-1].words and units[-1].words[0].role == "הדרן":
            u = units[-1]
            units = units[:-1]
            st_ = u.words[0].style
            big = Style(st_.family, st_.size * 1.4 / 1.15, True)
            ws_ = [Word(w.text, big, width(big, w.text)) for w in u.words]
            for w in ws_:
                w.role = "הדרן"
            fu = Unit("h", ws_)
            fu.space = 2.4
            foot = self.lines_of([fu], self.W, self.st_rosh, self.lh_rosh)
        lines = self.lines_of(units, colw, self.st_rosh, self.lh_rosh)
        pages, i, n = [], 0, len(lines)
        while i < n:
            cols = []
            for _ in range(2):
                col, h = [], 0.0
                while i < n and h + lines[i].h <= self.H + EPS:
                    col.append(lines[i])
                    h += lines[i].h
                    i += 1
                # no heading or day marker alone at the bottom of a column
                while col and col[-1].unit.kind != "p" and i < n:
                    i -= 1
                    col.pop()
                cols.append(col)
            last = i >= n
            if last and len(cols) == 2:
                # the last page: both columns the same length (the right one a line more at most)
                flat_ = cols[0] + cols[1]
                tot = sum(l.h for l in flat_)
                # the cut that leaves the right column as long as the left or a little longer
                best, acc = None, 0.0
                for k in range(len(flat_) + 1):
                    if k:
                        acc += flat_[k - 1].h
                    if acc >= tot - acc - EPS and acc <= self.H + EPS and tot - acc <= self.H + EPS:
                        best = k
                        break
                k = best if best is not None else len(cols[0])
                # (not a heading alone at the foot of the right column)
                while 0 < k < len(flat_) and flat_[k - 1].unit.kind != "p":
                    k -= 1
                cols = [flat_[:k], flat_[k:]]
            for col in cols:
                tot = sum(l.h for l in col)
                spare = self.H - tot
                # (a heading and a day marker carried together to the next column leave
                # up to about four lines)
                if col and not last and 0 < spare < self.lh_rosh * 4.5:
                    for l in col:
                        l.h += spare / len(col)
                y = 0.0
                for l in col:
                    l.y = y
                    y += l.h
            pages.append({"kind": "rosh", "cols": cols, "colw": colw})
        if foot:
            fh = sum(l.h for l in foot)
            pg = pages[-1] if pages else None
            used = max((sum(l.h for l in c) for c in pg["cols"]), default=0.0) if pg else self.H
            if pg is None or used + fh > self.H + EPS:
                pg = {"kind": "rosh", "cols": [[], []], "colw": colw}
                pages.append(pg)
                used = 0.0
            y = used
            for l in foot:
                l.y = y
                y += l.h
            pg["foot"] = foot
        return pages

    # -------------------------------------------------- the Rif with the commentary around it
    def rif_flow(self, units):
        """The Rif as a list of words with positions, for cutting pages anywhere."""
        self.units = units
        self.off, t = [], 0
        for u in units:
            self.off.append(t)
            t += len(u.words)
        self.total = t
        # the commentary as one run of words, entry after entry
        self.cwords, self.c_end_of_para = [], {}
        self.c_ends, self.c_pmax = [], []
        # where a day begins in the commentary: its first entry on the day's passages of the
        # Rif (a day with no commentary on them has no mark in it)
        starts = sorted(getattr(self, "rif_day_at", {}).items())
        day_entry = {}
        for q, (j, day) in enumerate(starts):
            end = starts[q + 1][0] if q + 1 < len(starts) else len(self.rif)
            k = next((k for k, e in enumerate(self.comm) if j <= e["para"] < end), None)
            if k is not None:
                day_entry[k] = day
        self.comm_days = len(day_entry)
        # the perakim in the commentary too: "הדרן עלך ..." in the middle on a line of its
        # own at the end of a perek (the commentator's own, or the Rif's where he has none),
        # and the next perek on a new line
        perek_at = getattr(self, "rif_perek", {}) or {}
        pstarts = sorted(j for j in perek_at if j > 0)
        hst = Style(RIF_FONT, self.st_comm.size * 1.1, True)

        def centered(words_):
            out_ = []
            for w_ in words_:
                x = Word(w_, hst, width(hst, w_))
                x.line, x.brk, x.role = "center", False, "הדרן"
                out_.append(x)
            return out_

        def perek_name(j):
            if perek_at.get(j):
                return perek_at[j]
            # (the Rif's own הדרן in the passage before)
            ws_ = [t[0] for t in self.rif[j - 1]["tokens"]] if j > 0 else []
            q_ = hadran_at(self.rif[j - 1]["tokens"]) if j > 0 else None
            return " ".join(ws_[q_:q_ + 6]).split(":")[0].strip(" .") if q_ is not None else None
        pk, said = 0, False
        for k, e in enumerate(self.comm):
            toks = e["tokens"]
            new_perek = None
            while pk < len(pstarts) and e["para"] >= pstarts[pk]:
                new_perek = pstarts[pk]
                pk += 1
            # the dibbur hamatchil in its own letters (square, bold), also where it is Rashi's
            # (and a dibbur the comment comes to in its course, bold in the source: the same)
            toks = [[t[0], "dh"] + list(t[2:]) if (q < e.get("dh_len", 0) and t[1] in (True, "rashi", "dh")) or t[1] is True
                    else t for q, t in enumerate(toks)]
            if k in day_entry and toks:
                toks = [[toks[0][0], toks[0][1], f"יום {heb(day_entry[k])}"]] + toks[1:]
            mis = [q for q in range(min(len(toks), e.get("dh_len", 0) + 1))
                   if norm(toks[q][0]) in ("מתני", "מתניתין", "גמ", "גמרא") and (q == 0 or toks[q - 1][1] in ("gem", "src"))]
            if mis:
                # מתני' that opens a Mishna: great, beyond the dibbur's size
                q = mis[0]
                toks = toks[:q] + [[toks[q][0], "clab"] + list(toks[q][2:])] + toks[q + 1:]
            elif e.get("open"):
                # the word that opens a Mishna, large in square letters
                k = next((i for i, t in enumerate(toks) if norm(t[0]) not in SKIP_DH), 0)
                toks = toks[:k] + [[toks[k][0], "copen"] + list(toks[k][2:])] + toks[k + 1:]
            if e.get("gem"):
                toks = [[f"[{e['gem']}]", "gem"]] + toks
            ws = self.words(toks, self.st_comm)
            # a long comment (its dibbur and what it says to the next dibbur, LONG_COMM lines
            # or more across the commentary's half of the page) begins a line of its own
            sp = space(self.st_comm)
            if ws and sum(w.w + sp for w in ws) >= LONG_COMM * self.wide:
                ws[0].brk = True
            # the commentator's own הדרן: on its line in the middle (to its end, or to a
            # stop), the rest on a new line
            q = hadran_at([[w.text] for w in ws])
            # ("סליק פירקא" of his at a comment's start: his own words, in place of our הדרן)
            own = next((i for i in range(min(2, len(ws) - 1)) if norm(ws[i].text) == "סליק"
                        and norm(ws[i + 1].text) in ("פירקא", "פירקינ")), None)
            if q is None:
                q = own
            if q is not None:
                end = next((i + 1 for i in range(q, min(len(ws), q + 10)) if re.search(r"[.:]$", ws[i].text)), None)
                end = end or (len(ws) if len(ws) - q <= 10 else q + 4)
                if q == own:
                    end = q + 2
                ws = ws[:q] + centered([w.text.strip(":.") for w in ws[q:end]]) + ws[end:]
                if end < len(ws):
                    ws[end].brk = True
                said = True
            if new_perek is not None and ws:
                ws[0].brk = True
                if not said:
                    name = perek_name(new_perek)
                    if name:
                        ws = centered(name.split()) + ws
                said = False
            e["c_start"] = len(self.cwords)
            self.cwords.extend(ws)
            self.c_end_of_para[e["para"]] = len(self.cwords)
        # where each comment belongs in the Rif: the word its dibbur hamatchil ends on (or,
        # where it is not found, the end of its passage); the comments in their order, so a
        # comment waits for those before it
        unit_k = {u.ref: k for k, u in enumerate(units) if u.kind == "p"}
        loose_of = {}
        top = -1
        self.c_at, dhs = [], []
        last_k, last_q = None, 0
        for e in self.comm:
            k = unit_k.get(e["para"])
            at = found = None
            if k is not None:
                if k not in loose_of:
                    loose_of[k] = [_rabbi(loose(w.text)) for w in units[k].words]
                ws = loose_of[k]
                dh = [loose(t[0]) for t in e["tokens"][:e.get("dh_len", 0)] if norm(t[0]) not in SKIP_DH]
                dh = [_rabbi(x) for x in dh if x][:3]
                # (the dibbur's words in the passage, from where the comment before it is
                # on: the comments go in the Rif's order, and the same words may come twice;
                # a dibbur of one word too, of three letters or more)
                # (one word only where it is a dibbur, ending with its full stop: not
                # "כתב" of "כתב הריטב"א")
                one = len(dh) == 1 and len(dh[0]) >= 3 and e.get("dh_len", 0) and \
                    re.search(r"[.:]$", e["tokens"][e["dh_len"] - 1][0])
                dhs.append((k, dh) if (len(dh) >= 2 or one) else None)
                if len(dh) >= 2 or one:
                    start = last_q if last_k == k else 0
                    hit = lambda r: next((q for q in r if ws[q:q + len(dh)] == dh), None)
                    q = hit(range(start, len(ws) - len(dh) + 1))
                    if q is None and start:
                        q = hit(range(0, len(ws) - len(dh) + 1))
                    if q is not None:
                        found = at = self.off[k] + q + len(dh) - 1
                        last_k, last_q = k, q
                if found is None:
                    # (the dibbur in a spelling of its own: "וש"מ דיינין המכירין" for the
                    # Rif's "ושמע מינה דיינים המכירים")
                    q = near_dibbur(e, [w.text for w in units[k].words], last_q if last_k == k else 0)
                    if q is not None:
                        found = at = self.off[k] + q[1]
                        last_k, last_q = k, q[0]
                if at is None:
                    # (words of the Gemara the Rif does not bring, "גרסי' בגמ' ...": with the
                    # comment before it, in the commentary's order; before, at the end of the
                    # passage, where the comments after it waited for it and left a hole)
                    at = max(self.off[k], self.c_pmax[-1] if self.c_pmax else 0)
            if k is None:
                dhs.append(None)
            self.c_at.append(found)
            self.c_pmax.append(at if at is not None else (self.c_pmax[-1] if self.c_pmax else -1))
        # (the same words twice in a passage: a comment found further on than the comments
        # after it takes the place of its words before theirs, where they are there too)
        # (one comment found too early -- "ההוא גברא כו' קטינא דארעא", by the "ההוא גברא" of the
        # case before -- among several in their order: it is the one out of place, not they. The
        # longest run of places going forward stays; the rest are looked for again)
        def in_order(at_, pm_):
            """The places settled in the commentary's order -> those left with none."""
            lim, lost = float("inf"), set()
            for i in range(len(at_) - 1, -1, -1):
                at = at_[i]
                if at is not None and at > lim and dhs[i]:
                    k, dh = dhs[i]
                    ws = loose_of[k]
                    qs = [q for q in range(len(ws) - len(dh) + 1) if ws[q:q + len(dh)] == dh
                          and self.off[k] + q + len(dh) - 1 <= lim]
                    if qs:
                        at = self.off[k] + qs[-1] + len(dh) - 1
                        at_[i] = pm_[i] = at
                    else:
                        # (its words only further on, after the words of the comments that come
                        # after it: not its place -- the same words said again later; it goes
                        # with the comments around it)
                        at_[i] = at = None
                        lost.add(i)
                if at is not None:
                    lim = min(lim, at)
            return lost

        # (and those not found: again, between the comments found before and after them,
        # where a dibbur written otherwise than the Rif has it can be told; without it such a
        # comment went only by its order, and over a turn of the page could be printed a
        # page before its words or after them)
        flat = [w.text for u in units for w in u.words]

        def between(at_, pm_):
            nxt, after, got = len(flat) - 1, [0] * len(at_), []
            for i in range(len(at_) - 1, -1, -1):
                after[i] = nxt
                if at_[i] is not None:
                    nxt = at_[i]
            low_ = 0
            for i, e in enumerate(self.comm):
                if at_[i] is None:
                    k = unit_k.get(e["para"])
                    if k is None:
                        continue
                    a0, a1 = self.off[k], self.off[k] + len(units[k].words) - 1
                    q = None
                    if max(low_, a0) <= min(after[i], a1):
                        q = place_between(e, flat, max(low_, a0), min(after[i], a1))
                    if q is None and after[i] - low_ <= 2500:
                        q = place_between(e, flat, low_, after[i])
                    if q is None:
                        continue
                    at_[i] = pm_[i] = q
                    got.append((i, q))
                low_ = max(low_, at_[i])
            return got

        at_, pm_ = list(self.c_at), list(self.c_pmax)
        lost = in_order(at_, pm_)
        between(at_, pm_)
        for i in self.off_run(self.c_at, {i for i in lost if at_[i] is None}):
            self.c_at[i] = None
        in_order(self.c_at, self.c_pmax)
        self.c_near = getattr(self, "c_near", []) + between(self.c_at, self.c_pmax)
        # (a comment with no place of its own goes with the one before it, where that one was
        # settled in the end: left with the first guess it drew the comment before it back to
        # a page before its words)
        seen_ = -1
        for k in range(len(self.c_pmax)):
            if self.c_at[k] is None:
                # (no dibbur at all, only a word that goes on with the matter, "הלכך נקטינן",
                # "ומיהו": with the comment before it, not with the passage after)
                e_ = self.comm[k]
                goes_on = (e_.get("dh_len") or 0) <= 1 and e_["tokens"] \
                    and not str(e_["tokens"][0][0]).rstrip().endswith((".", ":"))
                self.c_pmax[k] = seen_ if goes_on and seen_ >= 0 else max(self.c_pmax[k], seen_)
            else:
                seen_ = max(seen_, self.c_pmax[k])
        # (in the commentary's order: a comment on a place further on, among comments on
        # this one, goes with them; each at the latest where the comments after it are)
        low = float("inf")
        for k in range(len(self.c_pmax) - 1, -1, -1):
            low = min(low, self.c_pmax[k])
            self.c_pmax[k] = low
        # the end of each comment's words
        starts = [e["c_start"] for e in self.comm] + [len(self.cwords)]
        self.c_ends = starts[1:]

    @staticmethod
    def off_run(at, lost):
        """The single places (None: not found) that go back before two or more of the places
        found just before them, where those would be left with none (lost) for it, and are
        not in the longest run of places going forward. -> their indices."""
        found = [i for i, a in enumerate(at) if a is not None]
        ends, idx, back = [], [], {}
        for i in found:
            k = bisect.bisect_right(ends, at[i])
            back[i] = idx[k - 1] if k else None
            ends[k:k + 1] = [at[i]]
            idx[k:k + 1] = [i]
        run, i = set(), idx[-1] if idx else None
        while i is not None:
            run.add(i)
            i = back[i]
        kept = [i for i in found if i in run]
        over = {}
        for i in found:
            if i not in run:
                n = bisect.bisect_left(kept, i)
                over[i] = {j for j in kept[max(0, n - 12):n] if at[j] > at[i] and j in lost}
        # (more of them than of those that would go: two against two, the later ones stay)
        return [i for i, o in over.items() if len(o) >= 2 and len(o) > sum(bool(o & p) for p in over.values())]

    def c_until(self, b):
        """How many commentary words belong to the Rif before word b: the comments whose
        dibbur (and every comment before them) is there."""
        k = bisect.bisect_left(self.c_pmax, b)
        return self.c_ends[k - 1] if k else 0

    def c_upto(self, para):
        """How many commentary words belong to passages up to para (inclusive)."""
        best = 0
        for p, end in self.c_end_of_para.items():
            if p <= para and end > best:
                best = end
        return best

    def unit_at(self, g):
        lo, hi = 0, len(self.off) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.off[mid] <= g:
                lo = mid
            else:
                hi = mid - 1
        return lo

    def text_lines(self, a, b, width_at, y0=0.0):
        """Lines of the Rif words a..b laid out with width_at(y), from y0 down: one run of
        text, a passage going on in the line where the one before it ended. Each line
        knows its first passage (unit) and all the passages in it (refs)."""
        words, owner = [], []
        for k in range(self.unit_at(a), self.unit_at(max(a, b - 1)) + 1):
            u = self.units[k]
            s = max(a, self.off[k]) - self.off[k]
            e = min(b, self.off[k] + len(u.words)) - self.off[k]
            words += u.words[s:e]
            owner += [k] * max(0, e - s)
        if not words:
            return [], y0
        out = break_lines(words, self.st_rif, self.lh_rif, width_at, y0, tight=TEXT_TIGHT)
        if getattr(self, "take_up", False) and lone_word(out):
            # (the last word alone on its line: the lines above close a little more to take it)
            for tight in LONE_TIGHT:
                ls = break_lines(words, self.st_rif, self.lh_rif, width_at, y0, tight=tight)
                if len(ls) < len(out):
                    out = ls
                    break
        i = 0
        for l in out:
            n = len(l.words)
            l.unit = self.units[owner[i]]
            l.refs = [self.units[k].ref for k in sorted(set(owner[i:i + n]))]
            i += n
        if b < self.total:
            out[-1].last = False
            out[-1].cut = True
        return out, out[-1].y + out[-1].h

    def take_cols(self, words, width_at, H, y0=0.0, band=None):
        """Fill the right column and then the left one, from y0 down; width_at(y) ->
        (right, width). band (y1, y2): no lines there (the Rif across the page); a column
        goes on under it."""
        cols, i, n = [], 0, len(words)
        # the spaces may close a little, so that a line takes another word more often
        sp = space(self.st_comm) * COMM_TIGHT
        for _ in range(2):
            col, y = [], y0
            while i < n:
                if band and band[0] - EPS <= y < band[1] - EPS:
                    y = band[1]
                if y + self.lh_comm > H + EPS:
                    break
                right, w = width_at(y)
                cur, nat, j = [words[i]], words[i].w, i + 1
                if getattr(words[i], "line", None) == "center":
                    # "הדרן עלך ...": a line of its own in the middle
                    while j < n and getattr(words[j], "line", None) == "center" and nat + sp + words[j].w <= w + 0.01:
                        nat += sp + words[j].w
                        cur.append(words[j])
                        j += 1
                    col.append(Line(cur, right, w, nat, self.lh_comm, self.st_comm, "center", True, y))
                    y += self.lh_comm
                    i = j
                    continue
                while j < n and nat + sp + words[j].w <= w + 0.01 and not getattr(words[j], "brk", False) \
                        and getattr(words[j], "line", None) != "center":
                    nat += sp + words[j].w
                    cur.append(words[j])
                    j += 1
                # (a label, גמ' or מתני', never the last word of a line: it goes on to the
                # next line with the words it opens)
                if len(cur) > 1 and j < n and getattr(cur[-1], "keep_next", False):
                    nat -= sp + cur.pop().w
                    j -= 1
                # a line before a long comment that begins a line of its own: not stretched
                end = j >= n or getattr(words[j], "brk", False) or getattr(words[j], "line", None) == "center"
                col.append(Line(cur, right, w, nat, self.lh_comm, self.st_comm, "justify", end, y))
                y += self.lh_comm
                i = j
            # (a label, גמ' or מתני', at the very end of a column, cut off from the words it
            # opens: it goes on to the next column with them, as the user marked)
            if col and i < n and len(col[-1].words) > 1 and getattr(col[-1].words[-1], "keep_next", False):
                ln = col[-1]
                last_w = ln.words.pop()
                ln.natural -= sp + last_w.w
                ln.last = True
                i -= 1
            cols.append(col)
        return cols, i

    def around(self, T, end):
        """The commentary's width at y: across its half of the page in the top block (above
        T) and under the Rif (from end), beside the Rif between them."""
        return lambda y: (0.0, self.wide) if y < T - EPS or y >= end - EPS else (0.0, self.cw)

    def beside(self, cws, limit):
        """The commentary cws as short as it goes: in the top block, then beside the Rif,
        no lower than limit. -> (cols, height, top block height) or None."""
        top = self.ktop * self.lh_comm
        # (fewer rows than the bare width of the words needs are not tried)
        sp = space(self.st_comm) * COMM_TIGHT
        need, lo = sum(w.w for w in cws) + sp * len(cws), 0
        room = lambda k: 2 * (min(k, self.ktop + 1) * self.wide + max(0, k - self.ktop - 1) * self.cw + k * (sp + 0.02))
        while room(lo) < need and lo <= int(self.H // self.lh_comm):
            lo += 1
        for rows in range(lo, int(self.H // self.lh_comm) + 1):
            h = rows * self.lh_comm
            if h > min(limit, self.H) + EPS:
                return None
            T = min(h, top)
            cs, k = self.take_cols(cws, self.around(T, self.H + 1), h)
            if k >= len(cws):
                return cs, h, T
        return None

    def off_label(self, a, b):
        """The end b of a page from word a, moved back off a label (גמ', מתני') that would be
        its last word."""
        while a + 1 < b < self.total:
            k = self.unit_at(b - 1)
            if not getattr(self.units[k].words[b - 1 - self.off[k]], "keep_next", False):
                break
            b -= 1
        return b

    def compose(self, a, b, cptr, comm_only=False):
        """A page of the Rif from word a to b with the commentary from cptr. As on a page of
        the Gemara: the commentary's first lines (ktop) across its two columns at the top,
        the Rif under them in the middle with the commentary on its two sides, and the
        commentary under the Rif when it is longer; when it is shorter, the Rif widens
        under it."""
        Wt = self.W - 2 * (self.cw + self.gap)
        narrow = lambda y: (self.cw + self.gap, Wt)
        # (a label, גמ' or מתני', never the last word of the page: it goes over with the words
        # it opens, as at the end of a line)
        b = self.off_label(a, b)
        r = {"a": a, "b": b, "cptr": cptr, "at_end": b >= self.total}
        if b > a and not comm_only:
            last_unit = self.unit_at(b - 1)
            u = self.units[last_unit]
            done_unit = last_unit if self.off[last_unit] + len(u.words) <= b else last_unit - 1
            started = [x.ref for x in self.units[:last_unit + 1] if x.kind == "p"]
            completed = [x.ref for x in self.units[:done_unit + 1] if x.kind == "p"]
            # may come: the comments on the passages begun; owed: those on the passages
            # ended, and every comment whose dibbur is on the page or before it
            # (but not those on words further on than a line or two after the page)
            avail = self.c_upto(started[-1]) if started else cptr
            req = self.c_upto(completed[-1]) if completed else cptr
            if getattr(self, "strict", True):
                req = max(req, self.c_until(b))
            # (and none ahead of its dibbur over a turn of the page: a comment on words of
            # the next page only on a page that opens an opening, the next page facing it,
            # and not further on than about half of what this page has of the Rif)
            ahead = int(getattr(self, "ahead_frac", 0.0) * (b - a))
            avail = max(req, min(avail, self.c_until(min(self.total, b + ahead))))
        else:
            avail = req = cptr
            back = [x.ref for x in self.units[:self.unit_at(a) if a < self.total else len(self.units)] if x.kind == "p"]
            if a < self.total and self.off[self.unit_at(a)] < a:
                back = back[:-1]
            avail = req = max(cptr, self.c_until(a))
        if r["at_end"]:
            avail = req = len(self.cwords)
        avail, req = max(avail, cptr), max(req, cptr)
        if getattr(self, "comm_cap", None) is not None:
            avail = req = self.comm_cap
        cws = self.cwords[cptr:avail]
        T = self.ktop * self.lh_comm if cws else 0.0
        t0 = T + self.vgap / 2 if T else 0.0
        r["T"] = T
        if comm_only or b <= a:
            text, th = [], 0.0
        else:
            text, th = self.text_lines(a, b, narrow, t0)
        r["t0"] = t0
        lim = th + self.vgap if text else T
        cols, n = self.take_cols(cws, self.around(T, lim), self.H)
        mode = "long"
        total = self.H
        if n >= len(cws):
            hcol = max((len(c) for c in cols), default=0) * self.lh_comm
            # the commentary is shorter: can it stay above and beside the Rif?
            fit = self.beside(cws, th if text else 0.0) if text else None
            if fit is not None:
                cols, hc, T2 = fit
                mode = "short"
                r["T"] = T2
                t02 = T2 + self.vgap / 2 if T2 else 0.0
                lim2 = hc + self.ugap if hc > T2 else 0.0
                wa = lambda y: (self.cw + self.gap, Wt) if y < lim2 else (0.0, self.W)
                text, th = self.text_lines(a, b, wa, t02)
                hc = self.close_gap(cols, T2, hc, text, Wt)
                total = th
                r["hc"], r["t0"] = hc, t02
                if th > self.H + EPS and req < avail:
                    # all of it beside the Rif pushes the Rif off the page: what is owed (the
                    # passages ended) and as much more as the page holds, so that it stays
                    # full (no hole at its foot); the rest goes on with its passage
                    best = None
                    lo_, hi_ = req, avail - 1
                    while lo_ <= hi_:
                        k_ = (lo_ + hi_) // 2
                        alt = self.short_layout(a, b, self.cwords[cptr:k_], th)
                        if alt is not None and alt[3] <= self.H + EPS:
                            best, lo_ = (k_, alt), k_ + 1
                        else:
                            hi_ = k_ - 1
                    if best is not None:
                        k_, alt = best
                        cols, hc, text, th, t02 = alt
                        total = th
                        r.update(hc=hc, t0=t02, T=max(0.0, t02 - self.vgap / 2))
                        cws = self.cwords[cptr:k_]
            else:
                # under the Rif, as far down as it goes: balance the two columns
                best = (cols, hcol)
                for rows in range(1, int(self.H // self.lh_comm) + 1):
                    h = rows * self.lh_comm
                    cs, k = self.take_cols(cws, self.around(T, lim), h)
                    if k >= len(cws):
                        best = (cs, h)
                        break
                cols, total = best
                total = max(total, th)
                mode = "under"
        if mode == "long" and text and (th > self.H + EPS or cptr + n < req):
            # the Rif doesn't fit narrow (or the commentary owed doesn't fit around it): keep
            # the commentary owed above and beside the Rif and let the Rif widen under it;
            # the commentary of the passage that goes on follows it to the next page
            alt = self.short_layout(a, b, self.cwords[cptr:req], th)
            k_ = req
            if alt is not None and alt[3] <= self.H + EPS and req < avail:
                # and as much more of the commentary as the page holds (no hole at its foot)
                lo_, hi_ = req + 1, avail - 1
                while lo_ <= hi_:
                    mid_ = (lo_ + hi_) // 2
                    alt2 = self.short_layout(a, b, self.cwords[cptr:mid_], th)
                    if alt2 is not None and alt2[3] <= self.H + EPS:
                        alt, k_, lo_ = alt2, mid_, mid_ + 1
                    else:
                        hi_ = mid_ - 1
            # (looking for a page whose last comment runs on: the commentary around the Rif
            # as far as it goes, not the Rif widened under more commentary than the page has)
            if alt is not None and not (getattr(self, "runon", False) and alt[3] > self.H + EPS):
                cols, hc, text, th2, t02 = alt
                r.update(text=text, th=th2, cols=cols, n=k_ - cptr, mode="short", total=th2, req=req, avail=avail,
                         hc=hc, t0=t02, T=max(0.0, t02 - self.vgap / 2))
                r["cnext"] = k_
                r["fits"] = th2 <= self.H + EPS
                return r
        r.update(text=text, th=th, cols=cols, n=n if mode == "long" else len(cws), mode=mode, total=total,
                 req=req, avail=avail)
        r["cnext"] = cptr + r["n"]
        r["fits"] = total <= self.H + EPS and th <= self.H + EPS and cptr + r["n"] >= req
        return r

    def short_layout(self, a, b, cws, th):
        """The commentary cws above and beside the Rif, as short as it goes, and the Rif
        widening under it. -> (cols, hc, text lines, text bottom, text top) or None."""
        Wt = self.W - 2 * (self.cw + self.gap)
        fit = self.beside(cws, th)
        if fit is None:
            return None
        cs, h, T = fit
        t0 = T + self.vgap / 2 if T else 0.0
        lim = h + self.ugap if h > T else 0.0
        wa = lambda y: (self.cw + self.gap, Wt) if y < lim else (0.0, self.W)
        text, t = self.text_lines(a, b, wa, t0)
        h = self.close_gap(cs, T, h, text, Wt)
        return cs, h, text, t, t0

    def close_gap(self, cols, T, hc, text, Wt):
        """The commentary beside the Rif ending a little above the line where the Rif widens
        under it: its lines beside the Rif spread a little (a fifth at most) so that the two
        end together, with no empty strip on both sides of the Rif (the user's marks). -> the
        commentary's new bottom."""
        wide = [l.y for l in text if l.width > Wt + 1.0]
        if not wide or hc <= T + EPS:
            return hc
        target = min(wide) - self.ugap
        if target <= hc + 0.5:
            return hc
        f = (target - T) / (hc - T)
        if f > 1.2:
            return hc
        for col in cols:
            for l in col:
                if l.y >= T - EPS:
                    l.y = T + (l.y - T) * f
        return target

    def rif_page(self, a, cptr, min_text):
        """The page of the Rif from word a with the commentary from cptr (not yet finished)."""
        lo, hi, g = a + 1, min(self.total, a + 800), 0
        while lo <= hi:
            mid = (lo + hi) // 2
            if self.compose(a, mid, cptr)["fits"]:
                g, lo = mid, mid + 1
            else:
                hi = mid - 1
        if g:
            x, miss = g + 1, 0
            while x <= min(self.total, g + 40) and miss < 8:
                if self.compose(a, x, cptr)["fits"]:
                    g, miss = x, 0
                else:
                    miss += 1
                x += 1
        r = self.compose(a, g, cptr) if g else None
        if r is None or r["th"] - r.get("t0", 0.0) < min_text and not r["at_end"]:
            # a commentary longer than a page (or owed for passages already set): a few
            # lines of the Rif in the middle, the commentary around them, and the rest of
            # it runs on; never a page of commentary alone while the Rif goes on
            x = a + 1
            narrow = lambda y: (0, self.W - 2 * (self.cw + self.gap))
            while x < self.total and self.text_lines(a, x, narrow)[1] < min_text:
                x += 1
            # and its last line full: the words that still go on it
            n0 = len(self.text_lines(a, x, narrow)[0])
            while x < self.total and len(self.text_lines(a, x + 1, narrow)[0]) == n0:
                x += 1
            r = self.compose(a, x, cptr)
            r["cnext"] = cptr + r["n"]
            r["forced"] = True
            r = self.pull_back(a, cptr, r, narrow)
        if not r["at_end"] and r["b"] > a:
            # end the page at the end of a passage (the Rif's colon) when it stays full
            for k in range(self.unit_at(r["b"] - 1), -1, -1):
                e = self.off[k] + len(self.units[k].words)
                if e > r["b"]:
                    continue
                if e <= a or r["b"] - e > 70:
                    break
                if self.units[k].kind != "p":
                    continue
                q = self.compose(a, e, cptr)
                # (not a page of a line or two of the Rif)
                if q["fits"] and self.full(q) and q["th"] - q.get("t0", 0.0) >= min_text:
                    r = q
                    break
        if r["mode"] == "short" and not r["at_end"] and self.H - r["total"] > 1.5 * self.lh_rif:
            # the Rif widened under a short commentary and still leaves a hole: rather a
            # little less of the Rif, with the commentary filling the page around it
            x = r["b"] - 1
            while x > a + 1:
                q = self.compose(a, x, cptr)
                if q["fits"] and q["mode"] == "long" and q["th"] - q.get("t0", 0.0) >= min_text:
                    r = q
                    break
                x -= 3
        r = self.end_on_line(r)
        # (no commentary under a Rif that widened over the page: never Rif between commentary)
        return r

    def pull_back(self, a, cptr, r, narrow=None):
        """A comment on words of page r that finds no room to begin on it (the commentary
        owed from before fills it): the page ends before those words, at the end of a line
        -- less of the Rif, so that every comment on the Rif of the page begins on it (and
        runs on, as in the Gemara of Vilna)."""
        if r.get("at_end") or r["b"] <= a + 1:
            return r
        narrow = narrow or (lambda y: (0, self.W - 2 * (self.cw + self.gap)))
        cs = [(self.c_at[k], e["c_start"]) for k, e in enumerate(self.comm)
              if self.c_at[k] is not None and e.get("c_start") is not None]
        late = [at for at, c0 in cs if a <= at < r["b"] and c0 >= r["cnext"]]
        if not late:
            return r
        y = min(late)
        ro = not r.get("forced")
        limit = max(self.hole(r), PULL_HOLE * self.lh_comm)
        def comp(x):
            best = None
            for ro_ in ((True, False) if ro else (False,)):
                self.runon = ro_
                q_ = self.compose(a, x, cptr)
                self.runon = False
                q_["cnext"] = cptr + q_["n"]
                if best is None or self.hole(q_) < self.hole(best):
                    best = q_
                if self.hole(q_) <= limit:
                    return q_
            return best
        while y > a + 1:
            q = comp(y)
            if self.hole(q) > limit:
                # (less of the Rif would leave a hole: not that way)
                return r
            if not any(a <= at < y and c0 >= q["cnext"] for at, c0 in cs):
                # (the last line of the Rif full: back to the end of the line before)
                n0 = len(self.text_lines(a, y, narrow)[0])
                z = y
                while n0 > 1 and z > a + 1 and len(self.text_lines(a, z - 1, narrow)[0]) == n0:
                    z -= 1
                if n0 > 1 and z > a + 1:
                    q2 = comp(z - 1)
                    if self.hole(q2) <= limit and not any(a <= at < z - 1 and c0 >= q2["cnext"] for at, c0 in cs):
                        q = q2
                q["forced"] = r.get("forced")
                q["runs_on"] = ro
                q["pulled"] = True
                return q
            y -= 1
        return r

    def hole(self, r):
        lines = list(r["text"]) + [l for c in r["cols"] for l in c]
        return self.H - max((l.y + l.h for l in lines), default=0.0)

    def page_at(self, a, cptr, min_text, opens=False):
        """The page the rules give from word a of the Rif and cptr of the commentary (the
        Rif as far as it goes on it)."""
        r = self.rif_page(a, cptr, min_text)
        # (comments left for the next page only where it faces this one: never over a turn)
        if opens and not r["at_end"] and self.hole(r) > 3 * self.lh_comm:
            # the comments on the next words of the Rif are too long for it: rather the
            # rule of the passages (their comments when they end) than a hole here
            self.strict = False
            r2 = self.rif_page(a, cptr, min_text)
            self.strict = True
            if self.hole(r2) < self.hole(r):
                r = r2
                r["loose"] = True
        if not r["at_end"] and not r.get("forced") and self.hole(r) > 3 * self.lh_comm:
            # still a hole (at the end of an opening, nothing may wait or come ahead): a
            # line or more of the Rif more, and the comment too long for the page begins
            # on it and runs on to the next one, as in the Gemara of Vilna -- every comment
            # on the Rif of the page begins on the page
            starts = [e["c_start"] for e in self.comm]
            for x in range(r["b"] + 1, min(self.total, r["b"] + 60) + 1):
                self.runon = True
                q = self.compose(a, x, cptr)
                self.runon = False
                if q["fits"]:
                    continue
                if q["mode"] != "long" or q["th"] > self.H + EPS or q["total"] > self.H + EPS:
                    break
                n_ = cptr + q["n"]
                # (the comments owed by the words of the page, in the commentary's order: the
                # last of them begins on it)
                # (the comments owed by the words of the page, in the commentary's order: the
                # last of them begins on it -- or, where it is one very long comment with
                # another on the same words after it, at least the first of those new)
                due = bisect.bisect_left(self.c_pmax, x)
                first_new = bisect.bisect_left(self.c_pmax, r["b"])
                # (a comment with no dibbur in the Rif has no page of its own: it may wait)
                while due > first_new + 1 and self.c_at[due - 1] is None:
                    due -= 1
                if n_ <= cptr or (due and starts[due - 1] >= n_ and
                                  (first_new >= len(starts) or starts[first_new] >= n_ or n_ - starts[first_new] < 200)) \
                        or self.hole(q) > 1.5 * self.lh_comm:
                    continue
                q["cnext"] = n_
                q["runs_on"] = True
                r = q
                break
        if not r["at_end"] and not r.get("forced") and self.hole(r) > 3 * self.lh_comm:
            r = self.part_beside(a, cptr, r) or r
        return self.pull_back(a, cptr, r)

    def part_beside(self, a, cptr, r):
        """A page with a hole because the next comment is too long for it, and the Rif would not
        fit narrow beside all of it: the comment begins on the page, as much of it above and
        beside the Rif as leaves the Rif room to widen under it down to the foot of the page,
        and runs on to the next page. Every comment with a dibbur on the page begins on it.
        -> the page, or None."""
        starts = [e["c_start"] for e in self.comm]
        first_new = bisect.bisect_left(self.c_pmax, r["b"])
        th, near, opener = r["th"], None, None
        for x in range(r["b"] + 1, min(self.total - 1, r["b"] + 60) + 1):
            if self.off_label(a, x) != x:
                continue
            due = bisect.bisect_left(self.c_pmax, x)
            while due > first_new + 1 and self.c_at[due - 1] is None:
                due -= 1
            lo, hi = max(cptr, starts[due - 1] + 12 if due else cptr), self.c_until(x) - 1
            lo0, best = lo, None
            while lo <= hi:
                k = (lo + hi) // 2
                alt = self.short_layout(a, x, self.cwords[cptr:k], th)
                if alt is not None and alt[3] <= self.H + EPS:
                    best, lo = (k, alt), k + 1
                else:
                    hi = k - 1
            if best is None:
                continue
            # (the same with a little less of the comment: where the last line of the Rif comes
            # out full)
            for k in range(best[0], max(lo0 - 1, best[0] - 60), -4):
                alt = best[1] if k == best[0] else self.short_layout(a, x, self.cwords[cptr:k], th)
                if alt is None or alt[3] > self.H + EPS:
                    continue
                cols, hc, text, th2, t02 = alt
                last = text[-1]
                short = getattr(last, "cut", False) and last.natural < last.width * 0.85
                # (the opening words of a perek or a mishna alone on the last line, half a line
                # of them or more, as in Vilna: only where no full line closes the page)
                opening = short and last.natural >= last.width * 0.5 and x - len(last.words) in self.off
                if short and not opening:
                    continue
                q = dict(r)
                q.update(b=x, at_end=False, text=text, th=th2, cols=cols, n=k - cptr, mode="short", total=th2,
                         req=self.c_until(x), avail=self.c_until(x), hc=hc, t0=t02, T=max(0.0, t02 - self.vgap / 2),
                         cnext=k, fits=True, runs_on=True)
                if self.hole(q) > BIG_HOLE * self.H or self.misplaced(a, cptr, q):
                    continue
                if short:
                    if opener is None or self.hole(q) <= self.hole(opener):
                        opener = q
                    continue
                if self.hole(q) <= 1.5 * self.lh_comm:
                    return q
                if near is None or self.hole(q) < self.hole(near):
                    near = q
        # (none down to the foot: the nearest to it, a hole that is let be rather than a big one)
        near = near or opener
        if near is not None and self.hole(near) < self.hole(r):
            return near
        return None

    def page_choices(self, a, cptr, min_text, opens=False):
        """The pages that may begin here, all within the rules: as far as the Rif goes, and
        ending a passage or two sooner (less of the Rif now, so that its commentary, which
        must come with it, sits better on the pages after it). On the first page of an
        opening also the page whose comments may wait for the page facing it (the rule: a
        comment on the page of its words, or the other page of the same opening)."""
        # (a comment on the page of its words only -- not on the page facing it either,
        # as the user asked: none ahead, none left for the next page)
        opens = False
        self.ahead_frac = 0.0
        first = self.page_at(a, cptr, min_text, opens)
        out = [first]
        if opens and not first["at_end"]:
            self.strict = False
            r2 = self.rif_page(a, cptr, min_text)
            self.strict = True
            if (r2["b"], r2["cnext"]) != (first["b"], first["cnext"]) and r2["b"] > a:
                r2["loose"] = True
                r2["lag_ok"] = True
                out.append(r2)
        if first["at_end"] or first["b"] <= a:
            return out
        if self.wide_search:
            out += self.line_choices(a, cptr, first, min_text)
        if first.get("forced"):
            return out
        seen = {(q["b"], q["cnext"]) for q in out}
        k = self.unit_at(first["b"] - 1)
        tried = 0
        while k >= 0 and tried < 2:
            e = self.off[k] + len(self.units[k].words)
            k -= 1
            if e >= first["b"] or self.units[k + 1].kind != "p":
                continue
            if e <= a:
                break
            q = self.compose(a, e, cptr)
            tried += 1
            if not q["fits"] or q["th"] - q.get("t0", 0.0) < min_text or self.hole(q) > 3 * self.lh_comm:
                continue
            q = self.end_on_line(q)
            key = (q["b"], q["cnext"])
            if key not in seen:
                seen.add(key)
                out.append(q)
        return out

    wide_search = False     # layout_rif: a window with a big hole is tried again, with line_choices
    fine_search = False     # and where that leaves one still: many more ends for each page

    def line_choices(self, a, cptr, first, min_text, keep=5):
        """Other ends for the page, line by line, a little before and after the usual one:
        only full pages with every comment on the page of its words. So a page before a hole
        may take a line or two less or more, and the hole after it closes."""
        got, line = {}, max(1, round((first["b"] - a) / max(1, len(first["text"]))))
        back, on, step, most = 9, 5, max(1, line // 2), 2 * self.lh_comm
        if self.fine_search:
            # (a page a little short of the foot is let be, as a hole up to BIG_HOLE is)
            keep, back, on, step, most = 14, 16, 8, max(1, line // 3), BIG_HOLE * self.H
        for x in range(max(a + 1, first["b"] - back * line), min(self.total - 1, first["b"] + on * line) + 1, step):
            for ro in (False, True):
                self.runon = ro
                q = self.compose(a, x, cptr)
                self.runon = False
                if not q["text"] or q["th"] > self.H + EPS or q["total"] > self.H + EPS:
                    continue
                if not ro and not q["fits"]:
                    continue
                if ro:
                    q["cnext"] = cptr + q["n"]
                    q["runs_on"] = True
                else:
                    q = self.end_on_line(q)
                last = q["text"][-1]
                if q["cnext"] <= cptr and cptr < len(self.cwords) and self.c_until(q["b"]) > cptr:
                    continue
                if getattr(last, "cut", False) and last.natural < last.width * 0.85:
                    continue
                if q["th"] - q.get("t0", 0.0) < min_text or self.hole(q) > most:
                    continue
                key = (q["b"], q["cnext"])
                if key in got or key == (first["b"], first["cnext"]) or self.misplaced(a, cptr, q):
                    continue
                got[key] = q
        qs = [got[k] for k in sorted(got)]
        if len(qs) > keep:
            qs = [qs[round(i * (len(qs) - 1) / (keep - 1))] for i in range(keep)]
        return qs

    def misplaced(self, a, cptr, r):
        """How many comments the page r (from word a of the Rif and cptr of the commentary)
        puts away from the page of their words: a comment on its words left for a later
        page, or a comment printed here on words of a later page."""
        b, cn = r["b"], r["cnext"]
        if r.get("at_end"):
            return 0
        if getattr(self, "_mis_of", None) is not self.c_at:
            self._mis = [(at, e["c_start"]) for at, e in zip(self.c_at, self.comm)
                         if at is not None and e.get("c_start") is not None]
            self._mis_of = self.c_at
        return sum(1 for at, c0 in self._mis if (a <= at < b and c0 >= cn) or (at >= b and cptr <= c0 < cn))

    def progress(self, a, cptr):
        """How much of the Rif and its commentary is set, by the room they take."""
        return a * self.rif_unit + cptr * self.comm_unit

    def layout_rif(self, units, window=10, beam=3):
        """The pages of the Rif, ten at a time: the ways the next ten pages may go within
        the rules are tried (each page as far as it goes, or ending a passage or two sooner),
        the one that sets the most of the text in them is kept, and the next ten follow."""
        self.rif_flow(units)
        pages, a, cptr, guard, memo = [], 0, 0, 0, {}
        min_text = 3 * self.lh_rif
        # the room a word of each takes (its width times its line's height), on average
        rw = sum(w.w for u in self.units for w in u.words) / max(1, self.total)
        cwid = sum(w.w for w in self.cwords) / max(1, len(self.cwords))
        self.rif_unit = rw * self.lh_rif / (self.W - 2 * (self.cw + self.gap))
        self.comm_unit = cwid * self.lh_comm / self.cw
        while (a < self.total or cptr < len(self.cwords)) and guard < 3000:
            guard += 1
            if a >= self.total:
                r = self.compose(a, a, cptr, comm_only=True)
                if r["n"] == 0:
                    break
                pages.append(self.finish(r))
                cptr = r["cnext"]
                continue
            def cost(st):
                """comments away from their words; then room left empty beyond a few lines"""
                big = [max(0.0, self.hole(q) / self.H - BIG_HOLE) for q in st[2] if not q.get("at_end")]
                return sum(q.get("misplaced", 0) for q in st[2]), round(sum(x * x for x in big), 4)

            def choices(sa, sc, opens):
                k = (sa, sc, self.wide_search, self.fine_search)
                if k not in memo:
                    memo[k] = self.page_choices(sa, sc, min_text, opens=opens)
                return memo[k]

            def search(beam):
              # (a, cptr, pages so far in the window)
              states = [(a, cptr, [])]
              for _ in range(window):
                nxt = []
                for sa, sc, path in states:
                    if sa >= self.total:
                        nxt.append((sa, sc, path))
                        continue
                    # (the Rif begins on a left-hand page: its pages 1, 3, 5 ... open an
                    # opening; a page after one whose comments waited must catch up)
                    n = len(pages) + len(path)
                    prev_lag = bool(path) and path[-1].get("lag_ok") or (not path and pages and pages[-1].get("lag_ok"))
                    for r in choices(sa, sc, n % 2 == 1 and not prev_lag):
                        if prev_lag and r["cnext"] < self.c_until(r["b"]) and not r["at_end"]:
                            continue
                        r.setdefault("misplaced", self.misplaced(sa, sc, r))
                        nxt.append((r["b"], r["cnext"], path + [r]))
                # the furthest on, the fewest holes; the same place once
                best = {}
                for st in nxt:
                    key = (st[0], st[1])
                    if key not in best or (cost(st), len(st[2])) < (cost(best[key]), len(best[key][2])):
                        best[key] = st
                # (first the fewest comments away from the page of their words, as the user
                # asked: then the furthest on)
                states = sorted(best.values(), key=lambda st: (cost(st), -self.progress(st[0], st[1])))[:beam]
                if all(st[0] >= self.total for st in states):
                    break
              return states
            self.wide_search = False
            states = search(beam)
            if cost(states[0]) > (0, 0.0):
                self.wide_search = True
                more = search(WIDE_BEAM)
                self.wide_search = False
                if cost(more[0]) < cost(states[0]):
                    states = more
                if cost(states[0]) > (0, 0.0) and FINE_BEAM:
                    self.wide_search = self.fine_search = True
                    more = search(FINE_BEAM)
                    self.wide_search = self.fine_search = False
                    if cost(more[0]) < cost(states[0]):
                        states = more
            path = states[0][2]
            done = path if states[0][0] >= self.total else path[:COMMIT]
            for r in done:
                a, cptr = r["b"], r["cnext"]
                pages.append(self.finish(r))
        return pages

    def fill_below(self, r):
        """A page where the Rif widened under a short commentary and ended (at the end of a
        passage) with room left at the bottom: the commentary goes on under the Rif in its
        two columns, as on a page of the Gemara (each column: the top block, beside the
        Rif, and on under it)."""
        if r["mode"] != "short" or r["at_end"] or not r["text"]:
            return r
        y0 = r["th"] + self.vgap
        rows = int((self.H - y0 + EPS) // self.lh_comm)
        if rows < 2 or r["avail"] <= r["cnext"]:
            return r
        hc, T = r.get("hc", 0.0), r.get("T", 0.0)
        top = self.around(T, self.H + 1)
        width_at = lambda y: top(y) if y < hc - EPS else (0.0, self.wide)
        words = self.cwords[r["cptr"]:r["avail"]]
        cs, k = self.take_cols(words, width_at, y0 + rows * self.lh_comm, 0.0, (hc, y0))
        if k <= r["cnext"] - r["cptr"]:
            return r
        for c in cs:
            for l in c:
                l.keep = l.y < hc - EPS
        r["cols"] = cs
        r["cnext"] = r["cptr"] + k
        r["below"] = y0
        return r

    def full(self, q):
        if q["mode"] == "long":
            # the Rif ends at the bottom, or high enough for the commentary to go on under
            # it; not a line or two above the bottom with nothing under it
            rest = self.H - q["th"]
            return rest < 0.6 * self.lh_rif or rest >= self.vgap + 2 * self.lh_comm
        if q["mode"] == "short":
            return self.H - q["total"] < 1.5 * self.lh_rif
        return self.H - q["total"] < 2 * self.lh_comm

    def end_on_line(self, r):
        """A page that cuts the Rif in a passage ends it on a full line, as in the Gemara:
        the last line filled with a few words more where the page takes them, or else the
        page ends at the line before it (where it stays full, or where a short last line
        would be a word or two alone)."""
        t = r["text"]
        if r["at_end"] or not t or not getattr(t[-1], "cut", False):
            return r
        last = t[-1]
        if last.natural >= last.width * 0.85 or len(t) < 2:
            return r
        # 1. a few words more, on the same lines
        for b3 in range(r["b"] + 1, min(self.total, r["b"] + 25) + 1):
            r3 = self.compose(r["a"], b3, r["cptr"])
            if not r3["fits"] or len(r3["text"]) != len(t) or not r3["text"]:
                break
            l3 = r3["text"][-1]
            if l3.natural >= l3.width * 0.85:
                return r3
        # 2. the page ends at the line before
        b2 = r["b"] - len(last.words)
        if b2 <= r["a"]:
            return r
        r2 = self.compose(r["a"], b2, r["cptr"])
        lone = last.natural < last.width * 0.5
        if r2["fits"] and (lone or (self.full(r2) if r2["mode"] == "long" else self.H - r2["total"] < self.lh_rif * 1.5)):
            return r2
        if lone and not r["fits"] and len(r2["text"]) >= 3:
            # a page of more commentary than it holds (it runs on): its few lines of the Rif
            # end on a full one all the same
            r2["cnext"] = r2["cptr"] + r2["n"]
            return r2
        return r

    def take_up_lone(self, r):
        """A page whose Rif ends with one word alone on its line: the same page (the same
        words of the Rif and of the commentary), that word taken up into the lines above;
        the page as it was if that leaves a word alone still or a hole at the foot."""
        if not lone_word(r["text"]):
            return r
        self.take_up, self.comm_cap = True, r["cnext"]
        try:
            q = self.compose(r["a"], r["b"], r["cptr"])
        finally:
            self.take_up, self.comm_cap = False, None
        ok = (q["fits"] and q["cnext"] == r["cnext"] and q["text"] and not lone_word(q["text"])
              and self.hole(q) <= max(self.hole(r), 2 * self.lh_comm) + EPS)
        if not ok:
            return r
        for k, v in r.items():
            q.setdefault(k, v)
        even_out(q["text"])
        ends = [c for c in q["cols"] if c]
        if ends and r["cnext"] not in self.c_ends:
            # (a comment that goes on overleaf: its last line here is not the end of it)
            ends[-1][-1].last = False
        return q

    def finish(self, r):
        """Stretch the lines so that every column and the text reach the bottom (and first
        even the spaces of every paragraph on the page)."""
        even_out(r["text"])
        # (only where the even spacing of the lines did not bring it words from above)
        r = self.take_up_lone(r)
        for c in r["cols"]:
            even_out(c)
        def stretch(lines, target, cap):
            if not lines:
                return
            h = sum(l.h for l in lines)
            spare = target - (lines[0].y + h)      # the lines may begin lower (the Rif under the top block)
            if 0 < spare <= cap:
                for l in lines:
                    l.h += spare / len(lines)
            y = lines[0].y if lines else 0.0
            for l in lines:
                l.y = y
                y += l.h

        def together(groups, target, cap):
            """lines of several columns opened by the same amount each, so that the lines of
            the two columns stay side by side (even spacing across the page); the longer
            column reaches target"""
            groups = [g for g in groups if g]
            if not groups:
                return
            adds = []
            for g in groups:
                spare = target - (g[0].y + sum(l.h for l in g))
                adds.append(spare / len(g) if 0 < spare <= cap else None)
            ok = [a for a in adds if a is not None]
            add = min(ok) if ok and all(a is not None or len(g) < 2 for a, g in zip(adds, groups)) else 0.0
            for g in groups:
                y = g[0].y
                for l in g:
                    l.h += add
                    l.y = y
                    y += l.h

        last = r["at_end"] and r["cnext"] >= len(self.cwords)
        T = r.get("T", 0.0) if r["text"] else 0.0

        def below_top(c):
            # the top block above the Rif stays as it is
            return [l for l in c if l.y >= T - EPS]

        lim = r["th"] + self.vgap if r["text"] else T

        def open_under(c, target, cap):
            # where the commentary goes on under the Rif only the lines under it open, so
            # that the lines beside the Rif stay by it (no blank band under the Rif)
            under = [l for l in c if l.y >= lim - EPS]
            if under and r["text"]:
                stretch(under, target, min(cap, self.lh_comm * 0.4 * len(under)))
            else:
                stretch(below_top(c), target, cap)
        if r["mode"] in ("long", "under") and r["text"]:
            # the commentary under the Rif begins on its own line: the Rif's lines open a
            # little, so that it ends just above it (no blank line between them)
            under = [l for c in r["cols"] for l in c if l.y >= lim - EPS]
            if under:
                t0 = r["text"][0].y
                tb = max(l.y + l.h for l in r["text"])
                target = min(l.y for l in under) - self.ugap
                if 0 < target - tb <= self.lh_comm * 1.3 and tb > t0 and (target - t0) / (tb - t0) <= 1.12:
                    f = (target - t0) / (tb - t0)
                    for l in r["text"]:
                        l.y = t0 + (l.y - t0) * f
                        l.h *= f
        if r["mode"] == "long":
            # (the space left at the bottom goes to all the lines of the page alike, so that no
            # part of it stands out, as the user asked; only what is too much for that to the
            # lines under the Rif)
            if not last:
                self.open_page(r, 0.0, 0.04)
            if r["text"]:
                together([[l for l in c if l.y >= lim - EPS] for c in r["cols"]], self.H, self.lh_comm * 1.5)
            else:
                together([below_top(c) for c in r["cols"]], self.H, self.lh_comm * 1.5)
        elif r["mode"] == "short" and "below" in r:
            T = r.get("T", 0.0)
            for c in r["cols"]:
                # the top block stays as it is: only the lines beside the Rif open
                side = [l for l in c if getattr(l, "keep", False) and l.y >= T - EPS]
                under = [l for l in c if not getattr(l, "keep", False)]
                stretch(side, r.get("hc", 0.0), self.lh_comm * 1.5)
                stretch(under, self.H, self.lh_comm * 1.5)
            stretch(r["text"], r["below"] - self.vgap, self.lh_rif * 0.25 * max(1, len(r["text"])))
        elif r["mode"] == "short":
            hc, T = r.get("hc", 0.0), r.get("T", 0.0)
            # both columns down to where the Rif widens, by the same amount
            together([[l for l in c if l.y >= T - EPS] for c in r["cols"]], hc, self.lh_comm * 2.2)
            if not last:
                self.open_page(r, T)
        elif not last:
            self.open_page(r, T)
        r["kind"] = "rif"
        return r

    def open_page(self, r, T, most=0.08):
        """A page that ends a little above the bottom: everything under the top block
        (the Rif and the commentary beside and under it) opens evenly to the bottom, so
        that the Rif and the commentary stay as they were with each other."""
        lines = [l for l in r["text"]] + [l for c in r["cols"] for l in c if l.y >= T - EPS]
        if not lines:
            return
        bottom = max(l.y + l.h for l in lines)
        if bottom <= T + EPS or bottom >= self.H - EPS:
            return
        f = (self.H - T) / (bottom - T)
        if f - 1 > most:
            return
        for l in lines:
            l.y = T + (l.y - T) * f
            l.h *= f

    # -------------------------------------------------- pages
    def render(self, rosh_pages, rif_pages, xref, title_rosh, title_rif, first=1, rif_off=None, day_at=None):
        out = []
        allp = rosh_pages + rif_pages
        for n, pg in enumerate(allp):
            page = Page(self.pw, self.ph)
            # the binding: on the right of a left-hand page (in a Hebrew book the first page,
            # and every other one after it, is a left-hand page), on the left of a right-hand one
            if n % 2 == 0:
                L, R = self.m_out, self.pw - self.m_in
            else:
                L, R = self.m_in, self.pw - self.m_out
            T = self.m
            mr, ml = (R + self.pw) / 2, L / 2        # the middles of the margins
            right = f"{self.name} · {title_rosh if pg and pg['kind'] == 'rosh' else title_rif}"
            center = xref[n]
            # the Rosh and the Rif each numbered from א
            num = heb(first + n) if rif_off is None or n < rif_off else heb(n - rif_off + 1)
            day = (day_at or {}).get(n)
            if day is not None:
                # a day begins on this page: its number in a grey box, with the day
                num = f"יום {heb(day)} · {num}"
            if n % 2 == 1:
                right, num = num, right
            if pg is None:
                # a blank page, so that the Rif begins on a left-hand page
                out.append(page)
                continue
            # the head as in Oz Vehadar (center: (the perek, the amudim))
            title, sub = center if isinstance(center, tuple) else (center, "")
            big = Style(RIF_FONT, self.hs * 1.9, True)
            base = T + big.size * 0.9
            page.head = (right, title, num, self.head_style, base)
            page.oz_head = {
                "st": self.head_style, "big": big, "numst": Style(RIF_FONT, self.hs * 1.7, True), "subst": Style("Frank Ruhl Libre", self.hs * 0.95),
                "title": title, "sub": sub, "base": base, "sub_base": base + self.hs * 1.15,
                "num": heb(first + n) if rif_off is None or n < rif_off else heb(n - rif_off + 1),
                # the work's name on the two sides of the perek: רבינו ... אשר
                "work": (("רבנו", "אשר") if pg["kind"] == "rosh" else COMM_HEAD.get(self.comm_name, ("הלכות", "רב אלפס"))),
                "inner": self.name, "outer": "left" if n % 2 == 0 else "right", "box": day is not None}
            if day is not None:
                page.oz_head["day"] = f"יום {heb(day)}"
            # (no rule under the head, as in Oz Vehadar: only its span)
            page.head_span = (L, R)
            top = T + self.head_h
            page.marks, page.boxes = [], []
            # where a day begins: "יום" over its number in a grey box, in the margin beside
            # the line (beside the Rif: in the space between it and the commentary)
            bst = Style("Frank Ruhl Libre", 8, True)
            sst = Style("Frank Ruhl Libre", 5.8, True)

            mst = Style("Frank Ruhl Libre", 7.5, True)

            nst = Style("Frank Ruhl Libre", 6.2)
            outer_x0, outer_x1 = (0.0, L) if n % 2 == 0 else (R, self.pw)
            note_y = [0.0]
            notes_ = []
            taken = []          # the lines of the outer margin that hold a mark already

            def margin_note(l, text):
                # an editor's note: small, in the outer margin by its line, a few lines if need be
                w_ = outer_x1 - outer_x0 - 4 * PT_PER_MM
                xc = (outer_x0 + outer_x1) / 2
                y = max(top + l.y + l.h * 0.72, note_y[0])
                line, lines = "", []
                for wd in ("* " + text).split():
                    t = (line + " " + wd).strip()
                    if line and width(nst, t) > w_:
                        lines.append(line)
                        line = wd
                    else:
                        line = t
                if line:
                    lines.append(line)
                # (never over a mark of the same margin: under it)
                for q in sorted(taken):
                    if y - mst.size < q < y + len(lines) * nst.size * 1.25:
                        y = q + nst.size * 1.6
                for t in lines:
                    page.marks.append((xc, y, t, nst))
                    y += nst.size * 1.25
                note_y[0] = y + nst.size * 0.4

            def day_box(x, l, st):
                for lab in [w.ref for w in l.words if isinstance(w.ref, str) and w.ref.startswith("הגה:")]:
                    notes_.append((l.y, l, lab[4:]))
                labs = [w.ref for w in l.words if isinstance(w.ref, str) and not w.ref.startswith("הגה:")]
                days = [lab for lab in labs if lab.startswith("יום ")]
                for lab in days:
                    word, num_ = lab.split(" ", 1)
                    page.boxes.append((x, top + l.y + l.h * 0.5, word, num_, st))
                # another note in the margin (where the Rif has the place): under the day's
                # box when the line has one
                below = (st.size * 1.4 + 6) if days else 0.0
                for lab in labs:
                    if not lab.startswith("יום "):
                        page.marks.append((x, top + l.y + l.h * 0.72 + below, lab, mst))
            if pg["kind"] == "rosh":
                for col in pg["cols"]:
                    even_out(col)
                for k, col in enumerate(pg["cols"]):
                    if col:
                        page.frames.append(Frame(col, R - k * (pg["colw"] + self.gap), top))
                if pg.get("foot"):
                    page.frames.append(Frame(pg["foot"], R, top))
                # (the editor's notes of both columns, on every page)
                for col in pg["cols"] + [pg.get("foot") or []]:
                    for l in col:
                        for w in l.words:
                            if isinstance(w.ref, str) and w.ref.startswith("הגה:"):
                                notes_.append((l.y, l, w.ref[4:]))
                # the place in the Rif beside each siman: only if asked for (ROSH_MARKS)
                if ROSH_MARKS:
                    for k, col in enumerate(pg["cols"]):
                        for l in col:
                            if getattr(l, "note", None):
                                # (in two short lines, "רי״ף" over "עמ' קסא": far enough from
                                # the text and from the edge where the page is cut)
                                for q, t in enumerate(l.note.split(" ", 1)):
                                    y = top + l.y + l.h * 0.72 + q * mst.size * 1.1
                                    page.marks.append((mr if k == 0 else ml, y, t, mst))
                                    if (k == 0) == (n % 2 == 1):
                                        taken.append(y)     # in the outer margin
            else:
                for l in pg["text"]:
                    day_box(R - l.right + self.gap / 2 if l.right > 1 else mr, l, sst if l.right > 1 else bst)
                if pg["cols"]:
                    for l in pg["cols"][0]:
                        day_box(mr, l, bst)
                if len(pg["cols"]) > 1:
                    for l in pg["cols"][1]:
                        day_box(ml, l, bst)
                if pg["text"]:
                    page.frames.append(Frame(pg["text"], R, top))
                    for l in pg["text"]:
                        if any(getattr(w, "framed", False) for w in l.words):
                            # the masechet's first word: a frame round it
                            cx = R - l.right - l.width / 2
                            pad = l.h * 0.9
                            page.deco = getattr(page, "deco", []) + [
                                (cx - l.natural / 2 - pad, top + l.y + 1, l.natural + 2 * pad, l.h - 2)]
                cols = pg["cols"]
                if cols and cols[0]:
                    page.frames.append(Frame(cols[0], R, top))
                if len(cols) > 1 and cols[1]:
                    # the left column: lines beside the Rif sit at its left edge
                    for l in cols[1]:
                        l.right = (self.wide - l.width) if l.width < self.wide - 0.5 else 0.0
                    page.frames.append(Frame(cols[1], L + self.wide, top))
            # (every star on the page has its note in the margin)
            stars = sum(isinstance(w.ref, str) and w.ref.startswith("הגה:")
                        for f_ in page.frames for l in f_.lines for w in l.words)
            if stars != len(notes_):
                self.lost_notes = getattr(self, "lost_notes", []) + [
                    {"kind": "star_note", "page": n + 1, "detail": f"{stars} כוכביות ו-{len(notes_)} הערות בשוליים"}]
            for _, l_, text_ in sorted(notes_, key=lambda t: t[0]):
                margin_note(l_, text_)
            out.append(page)
        return out


# ---------------------------------------------------------------- the whole Shas

MASECHTOT = ["ברכות", "שבת", "עירובין", "פסחים", "יומא", "סוכה", "ביצה", "ראש השנה", "תענית", "מגילה", "מועד קטן",
             "יבמות", "כתובות", "נדרים", "גיטין", "קידושין", "בבא קמא", "בבא מציעא", "בבא בתרא", "סנהדרין", "מכות",
             "שבועות", "עבודה זרה", "מנחות", "חולין", "בכורות", "נידה"]
DAYS = 354


def find_file(root, *names):
    for name in names:
        for base, _, files in os.walk(root):
            if name in files:
                return os.path.join(base, name)
    return None


def sources(root, m):
    """The files of masechet m under the Otzaria library folder root."""
    rish = os.path.join(root, "אוצריא", "תלמוד בבלי", "ראשונים")
    comm, comm_name = None, ""
    for fname, nm in ((f"רן על {m}.txt", 'ר"ן'), (f"נימוקי יוסף על {m}.txt", "נימוקי יוסף"),
                      (f"רבינו יונה על {m}.txt", "רבינו יונה"),
                      (f"רבינו יהונתן מלוניל על {m}.txt", "רבינו יהונתן")):
        p = find_file(os.path.join(rish, "ריף", "מפרשים"), fname)
        if p:
            comm, comm_name = p, nm
            break
    # (the Gemara and Rashi of נידה are named נדה in the library)
    alias = {"נידה": "נדה"}.get(m, m)
    gem = [find_file(os.path.join(root, "אוצריא", "תלמוד בבלי"), f"{m}.txt", f"{alias}.txt"),
           find_file(os.path.join(root, "OraytaToOtzaria"), f"{m}.txt")]
    rashi = [find_file(os.path.join(rish, "רשי"), f"רשי על {m}.txt", f"רשי על {alias}.txt"),
             find_file(os.path.join(root, "OraytaToOtzaria"), f"תלמוד בבלי - {m} - רשי.txt")]
    # where Rashi's commentary stops, the Rashbam's printed in its place (Bava Batra from
    # 29a, Pesachim perek 10)
    rashbam = find_file(os.path.join(rish, "רשבם"), f"רשבם על {m}.txt")
    return {
        "rosh": find_file(os.path.join(rish, "ראש"), f"פסקי הראש על {m}.txt"),
        "rif": find_file(os.path.join(rish, "ריף"), f"ריף {m}.txt", f"הלכות קטנות לריף ({m}).txt"),
        "comm": comm, "comm_name": comm_name,
        "gemara": [p for p in gem if p], "rashi": [p for p in rashi if p], "rashbam": rashbam,
    }


def count_words(path):
    if not path:
        return 0
    with open(path, encoding="utf-8") as f:
        return len(re.sub(r"<[^>]+>", " ", f.read()).split())


def day_plan(root):
    """How many days each masechet gets (of DAYS, by the length of its texts), and the
    number of its first day."""
    w = {}
    for m in MASECHTOT:
        s = sources(root, m)
        w[m] = count_words(s["rosh"]) + count_words(s["rif"]) + count_words(s["comm"])
    tot = sum(w.values())
    raw = {m: DAYS * w[m] / tot for m in MASECHTOT}
    days = {m: max(1, int(raw[m])) for m in MASECHTOT}
    left = DAYS - sum(days.values())
    for m in sorted(MASECHTOT, key=lambda x: raw[x] - int(raw[x]), reverse=True)[:max(0, left)]:
        days[m] += 1
    first, n = {}, 1
    for m in MASECHTOT:
        first[m] = n
        n += days[m]
    return days, first


AMUD = re.compile(r"^([א-ת\"״׳']{1,6})(?:\s+ע(?:\"|''|״|')([אב])|([.:]))$")


def amud_label(text):
    """'ב ע"א', 'י"ט ע"ב', 'נה:' -> 'ב.', 'יט:', 'נה:'; or None."""
    m = AMUD.match(text.strip())
    # (a number, not a word: "(סוטה ספק:)" is the Gemara's words, not סוטה, amud ספק)
    if not m or not heb_num(m.group(1)):
        return None
    side = m.group(3) or ("." if m.group(2) == "א" else ":")
    return re.sub(r"[\"״׳']", "", m.group(1)) + side


BAVLI = ["ברכות", "שבת", "עירובין", "ערובין", "פסחים", "שקלים", "יומא", "סוכה", "ביצה", "ראש השנה", "תענית",
         "מגילה", "מועד קטן", "חגיגה", "יבמות", "כתובות", "נדרים", "נזיר", "סוטה", "גיטין", "קידושין", "קדושין",
         "בבא קמא", "בבא מציעא", "בבא בתרא", "ב\"ק", "ב\"מ", "ב\"ב", "סנהדרין", "מכות", "שבועות", "עבודה זרה",
         "ע\"ז", "הוריות", "זבחים", "מנחות", "חולין", "בכורות", "ערכין", "תמורה", "כריתות", "מעילה", "תמיד",
         "נדה", "נידה"]
DAF_WORDS = ("דף", "בדף", "ובדף", "לדף")


# the parts of the text, as the character styles are named for InDesign
ROLES = {"label": "מתני גמ", "open": "פתיחת סימן", "gem": "דף גמרא", "src": "מראה מקום", "rashi": "לשון רשי",
         "dh": "דיבור המתחיל", "copen": "פתיחת משנה", "clab": "מתני גמ", "star": "כוכבית", "hadran": "הדרן"}

TANACH = ["בראשית", "שמות", "ויקרא", "במדבר", "דברים", "יהושע", "שופטים", "שמואל", "ש\"א", "ש\"ב",
          "מלכים", "מ\"א", "מ\"ב", "ישעיה", "ישעיהו", "ירמיה", "ירמיהו", "יחזקאל", "הושע", "יואל", "עמוס",
          "עובדיה", "יונה", "מיכה", "נחום", "חבקוק", "צפניה", "חגי", "זכריה", "מלאכי", "תהלים", "תהילים",
          "משלי", "איוב", "שיר", "רות", "איכה", "קהלת", "אסתר", "דניאל", "עזרא", "נחמיה", "דברי", "דה\"א", "דה\"ב"]
MISHNA_ONLY = ["פאה", "דמאי", "כלאים", "שביעית", "תרומות", "מעשרות", "מעשר", "חלה", "ערלה", "ביכורים",
               "עדיות", "אבות", "מדות", "מידות", "קנים", "כלים", "אהלות", "נגעים", "פרה", "טהרות", "מקואות",
               "מכשירין", "זבים", "עוקצין", "ידים", "תוספתא", "ירושלמי", "רמב\"ם", "מרדכי", "במרדכי", "הגהות",
               "בהגהות", "טור", "ספרי", "ספרא", "מכילתא"]
REF_WORDS = ["פרק", "פ'", "בפרק", "ריש", "סוף", "סי'", "סימן", "הלכה", "הל'", "הלכות", "מהל'", "מהלכות", "משנה",
             "מ\"ב", "שם", "ושם", "פירקין", "בפירקין", "דפירקין", "ועיין", "עיין", "וע'", "ע'", "דף", "עמוד"]


HEB_VAL = {c: v for c, v in zip("אבגדהוזחטיכלמנסעפצקרשת", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 20, 30, 40, 50,
                                                               60, 70, 80, 90, 100, 200, 300, 400])}
HEB_VAL.update({"ך": 20, "ם": 40, "ן": 50, "ף": 80, "ץ": 90})


def heb_num(w):
    """A Hebrew numeral as a reference writes it (כ״ה, ה׳, טו, קטז, ב'): its letters from the
    greatest down (ט"ו, ט"ז as they are written), not a word (ספק, נמי)."""
    w = re.sub(r"[׳'״\"]", "", w.strip(".,:;"))
    if not re.fullmatch(r"[א-ת]{1,4}", w) or any(c not in HEB_VAL for c in w):
        return False
    vals = [HEB_VAL[c] for c in w]
    if w.endswith(("טו", "טז")):
        vals = vals[:-2] + [9, 9]
    return all(a >= b for a, b in zip(vals, vals[1:])) and not (len(w) > 1 and vals[-1] >= 10 and vals[-2] == vals[-1] and vals[-1] < 100)


def other_ref(words):
    """The words inside round brackets, when they are a reference to a verse or another work
    ((דברים כ״ה:ה׳), (שם ג), (פי"ב מהל' אישות), (ה"ד), (סי' ב), (תוספתא קידושין ה)): the
    reference as Oz Vehadar prints it ((דברים כה, ה)), else None."""
    if not words:
        return None
    ws = [w.strip(".,;") for w in words]
    first = ws[0]
    # (a masechet of the Bavli is a reference by its amud, set_refs: not first here, only
    # after the name of a work, (תוספתא קידושין ה))
    names = {norm(x) for x in TANACH} | {norm(x) for x in MISHNA_ONLY}
    tract = {norm(x) for n in BAVLI for x in n.split()}
    refw = {norm(x) for x in REF_WORDS}

    def verse(w):
        # כ״ה:ה׳ -> כה, ה
        if re.fullmatch(r"[א-ת״׳'\"]{1,5}:[א-ת״׳'\"]{1,5}(?:-[א-ת״׳'\"]{1,5})?", w):
            a, b = w.split(":")
            return re.sub(r"[׳״'\"]", "", a) + ", " + re.sub(r"[׳״'\"]", "", b)
        return None
    if norm(first) in {norm(x) for x in TANACH}:
        rest = ws[1:]
        if len(rest) <= 3 and all(verse(w) or heb_num(w) or norm(w) in {norm(x) for x in ("השירים", "הימים", "א", "ב")}
                                  for w in rest):
            return " ".join(verse(w) or w.replace("׳", "").replace("״", "") for w in ws)
        return None
    if norm(first) in ("שמ", "ושמ") and len(ws) <= 3 and all(heb_num(w) or verse(w) for w in ws[1:]):
        return " ".join(verse(w) or w for w in ws)
    # a halacha of the Yerushalmi, a perek of the Rambam: ה"ד, פי"ב, פ"ז
    if len(ws) <= 8 and re.fullmatch(r"(?:ה|פ|פר|ס)[א-ת]?[\"״][א-ת]|הלט[\"״][א-ת]", first.replace("'", "")):
        return " ".join(ws)
    if len(ws) <= 9 and (norm(first) in refw or norm(first) in names) and \
            any(heb_num(w) or norm(w) in refw for w in ws[1:]) and \
            all(heb_num(w) or norm(w) in refw or norm(w) in names or (k > 0 and norm(w) in tract) or re.fullmatch(r"[א-ת]+[\"״][א-ת]+", w)
                or k > 0 and norm(ws[k - 1]) in (norm("מהל'"), norm("מהלכות"), norm("הלכות"), norm("אישות"))
                or norm(w) in {norm(x) for x in ("ד", "דכתובות", "דגיטין", "דפאה", "דיבמות", "בתרא", "חיי", "מלוה",
                                                  "ולוה", "אישות", "גירושין", "יבום", "וחליצה", "במרדכי", "בגיטין")}
                for k, w in enumerate(ws)):
        return " ".join(ws)
    if norm(first) in (norm("ועיין"), norm("עיין")) and len(ws) <= 6:
        return " ".join(ws)
    return None


def drop_stray_closers(toks, back=40):
    """A closing bracket standing alone ("בתלמוד תורה ) עד", the source's leftover of a mark
    taken out) with no opening one before it: out, its stop kept. -> new list."""
    out = []
    for t in toks:
        w = t[0]
        if isinstance(w, str) and t[1] in (True, False) and re.fullmatch(r"[)\]][.,:;]?", w):
            o, c = ("(", ")") if w[0] == ")" else ("[", "]")
            opened = sum(x[0].count(o) - x[0].count(c) for x in out[-back:] if isinstance(x[0], str))
            if opened <= 0:
                if len(w) > 1 and out:
                    out[-1] = [out[-1][0] + w[1:]] + list(out[-1][1:])
                continue
        out.append(t)
    return out


def stray_marks(seqs, tol=4):
    """The amud marks of a text that runs in the Gemara's order (the Rif, the commentary),
    [(list of tokens), ...] in order: a mark far out of that order ("[נז:]" among [ב.], [ב:])
    is the text quoting another place of the masechet, not where it is: a reference,
    (לקמן נז:), in place. The order is the longest run of marks that does not go back.
    -> marks made references."""
    at = [(toks, k, gem_daf(re.sub(r"[\[\]]", "", t[0]).rstrip(",;")))
          for toks in seqs for k, t in enumerate(toks) if t[1] == "gem"]
    at = [x for x in at if x[2] is not None]
    n = len(at)
    if n < 3:
        return 0
    # longest non-decreasing subsequence (patience, with the way back)
    import bisect as _b
    tails, tail_i, prev = [], [], [-1] * n
    for i, (_, _, v) in enumerate(at):
        j = _b.bisect_right(tails, v)
        if j == len(tails):
            tails.append(v)
            tail_i.append(i)
        else:
            tails[j], tail_i[j] = v, i
        prev[i] = tail_i[j - 1] if j else -1
    keep, i = set(), tail_i[-1]
    while i >= 0:
        keep.add(i)
        i = prev[i]
    count, last = 0, None
    for i, (toks, k, v) in enumerate(at):
        if i in keep:
            last = v
            continue
        nxt = next((at[q][2] for q in range(i + 1, n) if q in keep), None)
        lo = last if last is not None else (nxt if nxt is not None else v)
        hi = nxt if nxt is not None else lo
        if lo - tol <= v <= hi + tol:
            continue
        lab = re.sub(r"[\[\]]", "", toks[k][0])
        trail = ""
        m = re.match(r"(.*?[.:])([,;:]*)$", lab)
        if m:
            lab, trail = m.group(1), m.group(2)
        toks[k] = [f"({'לקמן' if v > lo else 'לעיל'} {lab}){trail}", "src"] + list(toks[k][2:])
        count += 1
    return count


_PERAKIM = None
# the last daf of each masechet (a reference past it is to another masechet)
LAST_DAF = {"ברכות": "סד", "שבת": "קנז", "עירובין": "קה", "פסחים": "קכא", "יומא": "פח", "סוכה": "נו", "ביצה": "מ",
            "ראש השנה": "לה", "תענית": "לא", "מגילה": "לב", "מועד קטן": "כט", "חגיגה": "כז", "יבמות": "קכב",
            "כתובות": "קיב", "נדרים": "צא", "נזיר": "סו", "סוטה": "מט", "גיטין": "צ", "קידושין": "פב",
            "בבא קמא": "קיט", "בבא מציעא": "קיט", "בבא בתרא": "קעו", "סנהדרין": "קיג", "מכות": "כד",
            "שבועות": "מט", "עבודה זרה": "עו", "הוריות": "יד", "זבחים": "קכ", "מנחות": "קי", "חולין": "קמב",
            "בכורות": "סא", "ערכין": "לד", "תמורה": "לד", "כריתות": "כח", "מעילה": "כב", "נדה": "עג"}


def skel(w):
    """A word without its ו and י after the first letter (ניזונית, ניזונת), for names."""
    w = norm(w)
    return w[:1] + re.sub(r"[וי]", "", w[1:])


def perakim():
    """{the perek's name in loose words (a tuple): {masechtot}} from data/perakim.txt."""
    global _PERAKIM
    if _PERAKIM is None:
        _PERAKIM = {}
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "perakim.txt")
        for line in open(path, encoding="utf-8"):
            if ":" not in line or line.startswith("#"):
                continue
            m, rest = line.split(":", 1)
            m = m.lstrip("+")
            for name in rest.split("|"):
                key = tuple(skel(w) for w in name.split())
                if key:
                    _PERAKIM.setdefault(key, set()).add(m.strip())
    return _PERAKIM


PEREK_AFTER = {skel(w) for w in ("בגיטין", "בקידושין", "בקדושין", "דקדושין", "דקידושין", "דגיטין", "קמא", "בתרא")}
PEREK_WORDS = {skel(w) for w in ("פרק", "בפרק", "ובפרק", "דפרק", "פ'", "בפ'", "ובפ'", "דפ'", "ריש", "בריש", "סוף", "בסוף", "שלהי", "בשלהי")}


def perek_named(out, most=8):
    """The masechtot of the perek the text names just before a reference ("בפרק יש נוחלין
    (דף קלא.)", "דאלו נערות (דף לט.)"): a set, or None."""
    names = perakim()
    raw = [norm(t[0]) for t in out[-most:] if t[1] in (True, False, "rashi", "dh")]
    words = [skel(w) for w in raw]
    best = None
    for i in range(len(words)):
        for key, ms in names.items():
            n = len(key)
            got = words[i:i + n]
            if len(got) < n:
                continue
            ok = got == list(key) or (raw[i][:1] in "בדוהל" and [skel(raw[i][1:])] + got[1:] == list(key)) \
                or (raw[i][:2] in ("וב", "וד", "דב", "וה", "בה", "דה") and [skel(raw[i][2:])] + got[1:] == list(key))
            if not ok:
                continue
            # (a name of one word only after "פרק": "פרק המביא")
            if n == 1 and not (i > 0 and words[i - 1] in PEREK_WORDS) and not (raw[i][:1] in "בד" and got != list(key)):
                continue
            if i + n < len(words) - 3:
                continue
            # ("פרק האשה שלום" is not the "האשה" of Pesachim)
            if n == 1 and key[0] in (skel("האשה"), skel("האומר"), skel("השואל")) and i + n < len(words) and \
                    words[i + n] not in PEREK_AFTER and not raw[i + n].startswith("ד"):
                continue
            rank = (n, got == list(key))
            if best is None or rank > best[0]:
                best = (rank, ms)
    return best[1] if best else None


def self_refs(seqs, masechet):
    """A reference in a text without its own place in the masechet (the Rif) to an amud of
    this masechet by name, "(כתובות טו:)" in Ketubot: (לעיל טו:) or (לקמן טו:), by the amud
    the text is at (its last mark). One pair of brackets. -> references changed."""
    count, here = 0, None
    pre = f"({masechet} "
    for toks in seqs:
        for k, t in enumerate(toks):
            if t[1] == "gem":
                n = gem_daf(re.sub(r"[\[\]]", "", t[0]).rstrip(",;"))
                here = n if n is not None else here
            elif t[1] == "src":
                w = t[0]
                if w.count("(") == 1 and w.count(")") > 1:
                    w = w.replace("))", ")")
                if w.startswith(pre) and here is not None:
                    m = re.match(r"\((?:%s) ([א-ת]{1,4}[.:])\)(.*)$" % re.escape(masechet), w)
                    n = gem_daf(m.group(1)) if m else None
                    if n is not None and n != here:
                        w = f"({'לקמן' if n > here else 'לעיל'} {m.group(1)}){m.group(2)}"
                        count += 1
                if w != t[0]:
                    toks[k] = [w] + list(t[1:])
    return count


def drop_repeated_marks(seqs):
    """A mark of the amud the text is already at ([יב.] ... [יב.]: the Rif's source marks
    each Gemara it brings): once. -> marks taken out."""
    count, last = 0, None
    for toks in seqs:
        k = 0
        while k < len(toks):
            t = toks[k]
            if t[1] == "gem":
                n = gem_daf(re.sub(r"[\[\]]", "", t[0]).rstrip(",;"))
                if n is not None and n == last:
                    trail = re.sub(r"^.*\]", "", t[0])
                    if trail and k > 0:
                        toks[k - 1] = [toks[k - 1][0] + trail] + list(toks[k - 1][1:])
                    del toks[k]
                    count += 1
                    continue
                last = n if n is not None else last
            k += 1
    return count


def rashi_not_rif(comm, rif, share=0.6, log=None):
    """Rashi's wording in the commentary is bold as his explanation; a stretch the
    commentator brings that is the Rif's own words there too (the Gemara it quotes, a verse:
    "שדות בכסף יקנו וכתוב בספר וחתום") is not his: plain. -> words made plain."""
    count = 0
    grams = {}
    for e in comm:
        j = e.get("para")
        if j is None:
            continue
        if j not in grams:
            R = [stem2(x) for jj in range(max(0, j - 1), min(len(rif), j + 2))
                 for x in lseq([t for t in rif[jj]["tokens"] if t[1] not in ("src", "gem")])[0]]
            grams[j] = {tuple(R[q:q + 3]) for q in range(len(R) - 2)}
        g = grams[j]
        toks = e["tokens"]
        # (after the dibbur hamatchil, which is the Rif's words and stays bold)
        k = e.get("dh_len", 0)
        while k < len(toks) and toks[k][1] in ("rashi", True, "dh"):
            k += 1
        while k < len(toks):
            if toks[k][1] != "rashi":
                k += 1
                continue
            a = k
            while k < len(toks) and (toks[k][1] == "rashi" or (k > a and toks[k][1] == "src" and k + 1 < len(toks) and toks[k + 1][1] == "rashi")):
                k += 1
            W = [stem2(x) for x in lseq(rif_words_only(toks[a:k]))[0]]
            gs = [tuple(W[q:q + 3]) for q in range(len(W) - 2)]
            # (Rashi's wording is four words at least, never a word or two torn from what he
            # says: "פרק יוצא דופן" before a reference is the commentator's)
            short = len({x for x in range(a, k)}) < 4 and \
                tuple(toks[x][0] for x in range(a, k) if toks[x][1] == "rashi") not in e.get("rashi_whole_text", ())
            # (but copied from Rashi, six words of his in a row, though the Rif has them too:
            # "כעד אחד אומר מת והתירוה לינשא ובא אחר ואמר לא מת", as the user decided)
            copied = False
            if not short and gs:
                for R_ in e.get("rashi_seqs", ()):
                    for q0 in range(len(W) - 5):
                        six = W[q0:q0 + 6]
                        if any(R_[r0:r0 + 6] == six for r0 in range(len(R_) - 5)):
                            copied = True
                            break
                    if copied:
                        break
            if short or (not copied and gs and sum(x in g for x in gs) >= share * len(gs)):
                for q in (x for x in range(a, k) if toks[x][1] != "src"):
                    toks[q] = [toks[q][0], False] + list(toks[q][2:])
                    count += 1
                if log is not None:
                    log.append(" ".join(t[0] for t in toks[a:k]))
    return count


def rashi_repeats(comm, most=12, share=0.6):
    """A saying of Rashi's the commentator brings again in his discussion ("אין אדם מקדיש
    דבר שלא בא לעולם" six times in one entry): bold the first time only, as the user
    decided. A stretch of most words or fewer, share of its lines already bold before in
    the entry. -> words made plain."""
    count = 0
    for e in comm:
        toks = e["tokens"]
        seen = set()
        k = e.get("dh_len", 0)
        while k < len(toks):
            if toks[k][1] != "rashi":
                k += 1
                continue
            a = k
            while k < len(toks) and toks[k][1] == "rashi":
                k += 1
            W = [stem2(x) for x in lseq(rif_words_only(toks[a:k]))[0]]
            gs = [tuple(W[q:q + 3]) for q in range(len(W) - 2)]
            if gs and len(W) <= most and sum(g in seen for g in gs) >= share * len(gs):
                for q in range(a, k):
                    toks[q] = [toks[q][0], False] + list(toks[q][2:])
                    count += 1
            seen.update(gs)
    return count


def rif_own_amudim(rif):
    """The amud each passage of the Rif is on by its own marks, "(דף מא.)" or "(מכילתין דף
    מא.)" (not one with another masechet's name): the last mark before its end ... the
    first in it, carried on to the passages after it. -> [amud number or None]."""
    marks = []      # (passage, amud)
    for j, p in enumerate(rif):
        toks = p["tokens"]
        for k, t in enumerate(toks):
            w = t[0]
            if not isinstance(w, str) or not w.startswith("("):
                continue
            grp = " ".join(x[0] for x in toks[k:k + 4])
            m = re.match(r"\((?:מכילתין |במכילתין )?(?:דף|ד') ([א-ת\"״']{1,5}[.:])", grp)
            if m:
                n = gem_daf(amud_label(m.group(1)) or "")
                if n is not None:
                    marks.append((j, n))
    # (only the marks in the Rif's order: one far out of it is a quotation of another place)
    import bisect as _b
    tails, tail_i, prev = [], [], [-1] * len(marks)
    for i, (_, v) in enumerate(marks):
        q = _b.bisect_right(tails, v)
        if q == len(tails):
            tails.append(v)
            tail_i.append(i)
        else:
            tails[q], tail_i[q] = v, i
        prev[i] = tail_i[q - 1] if q else -1
    keep, i = set(), tail_i[-1] if tail_i else -1
    while i >= 0:
        keep.add(i)
        i = prev[i]
    good = [x for i, x in enumerate(marks) if i in keep or
            any(abs(x[1] - marks[q][1]) <= 4 for q in (i - 1, i + 1) if 0 <= q < len(marks) and q in keep)]
    firsts = {}
    for j, n in good:
        firsts.setdefault(j, n)
    lasts = {j: n for j, n in good}
    out, cur = [], None
    for j in range(len(rif)):
        out.append(firsts.get(j, cur))
        cur = lasts.get(j, cur)
    # (a passage before any mark: the next one's)
    nxt = None
    for j in range(len(out) - 1, -1, -1):
        if out[j] is None:
            out[j] = nxt
        else:
            nxt = out[j]
    return out


def perakim_of(masechet):
    """The names of the perakim of a masechet in their order (data/perakim.txt), or []."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "perakim.txt")
    for line in open(path, encoding="utf-8"):
        if ":" in line and not line.startswith(("#", "+")) and line.split(":", 1)[0].strip() == masechet:
            return [x.strip() for x in line.split(":", 1)[1].split("|")]
    return []


GEM_GRAMS = set()     # (the Gemara's three-word lines of the masechet being prepared)
GEMARA_IN_RASHI = True   # (the Gemara's words Rashi brings bold with his, as the user decided)
QUOTE_PLAIN = False   # (a quotation after "דכתיב (...)" plain: no longer, as the user decided)
RESUME = {norm(w) for w in ("דאע\"ג", "ואע\"ג", "אע\"ג", "אבל", "הלכך", "הילכך", "ולהכי", "כלומר", "דהא", "שהרי",
                            "ויש", "ומשמע", "אלמא", "ש\"מ", "דכיון", "וכיון", "ולפיכך", "לפיכך", "ואם", "ואי")}
CITES = {norm(p + w) for w in ("כתיב", "שנאמר", "נאמר", "תנן", "תניא", "תנא", "תנינא") for p in ("", "ו", "ד", "כד", "וכד", "דה")}


def rashi_after_ref(comm):
    """A stretch bold as Rashi's that comes right after a reference ("דכתיב (בראשית ב, ח)
    ויטע...", "כדתנן בערכין (כא:) מוסיף עוד דינר...") is the verse or the Mishna quoted
    there, not Rashi's wording: plain. And "בפרק X" at the end of a stretch, before a
    reference, is the commentator's. -> words made plain."""
    count = 0
    for e in comm:
        toks = e["tokens"]
        k = e.get("dh_len", 0)
        while k < len(toks):
            if toks[k][1] != "rashi":
                k += 1
                continue
            a = k
            while k < len(toks) and toks[k][1] == "rashi":
                k += 1
            # (not where the stretch goes on from Rashi's wording before the reference:
            # "ואמרינן לקמן בהבא על יבמתו (נ:) דבאחי אביו", a reference never stops the bold)
            # (but a verse or a Mishna after "דכתיב (...)", "כדתנן בערכין (...)" is that one's)
            cites = a > 1 and any(norm(toks[z][0]) in CITES for z in range(max(0, a - 4), a - 1))
            # (Rashi's before it: just before the reference, or a few words before it across
            # the perek's name, "מבני יעקב [בפ' שני] (לקמן יז:) מה להלן", in one sentence)
            goes_on = False
            for z in range(a - 2, max(-1, a - 7), -1):
                if toks[z][1] == "rashi":
                    goes_on = True
                    break
                if str(toks[z][0]).rstrip().endswith((".", ":")) or toks[z][1] not in (False, "src"):
                    break
            # (a quotation Rashi brings is bold with his words, verse, Mishna or baraita, as
            # the user decided: "if it is brought in Rashi, bold, though a quotation"; the
            # stretch is bold only where it matched Rashi's words)
            if QUOTE_PLAIN and a > 0 and toks[a - 1][1] == "src" and (cites or not goes_on):
                # (the verse or the Mishna only, by its words in the Gemara: "ערות אשה ובתה לא
                # תגלה את בת בנה ואת בת בתה", and Rashi's own words after it, "ויש בכלל זה
                # חמותו...", stay bold)
                end = k
                if GEM_GRAMS:
                    Wv, sv = lseq(toks[a:k], gentile=False)
                    x = 0
                    while x < len(Wv) and any(tuple(Wv[y:y + 3]) in GEM_GRAMS for y in range(max(0, x - 2), x + 1)):
                        x += 1
                    if x >= 3 and x < len(Wv) and len(Wv) - x >= 4:
                        end = a + sv[x]
                    elif x < 3:
                        # (not found in the Gemara as it is written: up to וגו' or כו', or a
                        # word where the explanation goes on, "דאע"ג דיהיב לה גט...", ten words
                        # at most)
                        z = a
                        while z < k and z - a < 10:
                            w0 = norm(str(toks[z][0])).rstrip(".,:;")
                            if z > a and w0 in RESUME:
                                break
                            z += 1
                            if w0 in (norm("וגו'"), norm("כו'"), norm("וכו'")):
                                break
                        if k - z >= 4:
                            end = z
                # (a quotation that is part of Rashi's words the commentator copies, his bold
                # just before it and going on after it, "...צריכה גט למאמרו כדתנן ... עשה מאמר
                # וחלץ צריכה הימנו גט דאע"ג דיהיב לה גט...": bold with them, one text, as the
                # user decided; one at the end of what he copies, or alone, stays plain)
                if goes_on and end < k:
                    continue
                for q in range(a, end):
                    toks[q] = [toks[q][0], False] + list(toks[q][2:])
                    count += 1
                continue
            if k < len(toks) and toks[k][1] == "src":
                # (the perek named before the reference)
                q = k - 1
                while q >= a and k - q <= 5 and skel(toks[q][0]) not in PEREK_WORDS:
                    q -= 1
                # (no longer: what was matched with Rashi is his, "דתנן בפרק הכותב (לקמן
                # פז.)" as Rashi writes it; the user decided that what Rashi brings is bold)
                if QUOTE_PLAIN and q >= a and skel(toks[q][0]) in PEREK_WORDS and q - a >= 4:
                    for z in range(q, k):
                        toks[z] = [toks[z][0], False] + list(toks[z][2:])
                        count += 1
        # (what is left of a stretch, fewer than four words alone, "דאמר" before a reference
        # whose words after it were the Mishna's: torn from Rashi's saying, plain)
        k = e.get("dh_len", 0)
        while k < len(toks) and toks[k][1] in ("rashi", True, "dh"):
            k += 1
        while k < len(toks):
            if toks[k][1] != "rashi":
                k += 1
                continue
            a = k
            while k < len(toks) and (toks[k][1] == "rashi" or (k > a and toks[k][1] == "src" and k + 1 < len(toks)
                                                               and toks[k + 1][1] == "rashi")):
                k += 1
            words = [x for x in range(a, k) if toks[x][1] == "rashi"]
            if len(words) < 4 and tuple(toks[x][0] for x in words) not in e.get("rashi_whole_text", ()):
                for z in words:
                    toks[z] = [toks[z][0], False] + list(toks[z][2:])
                    count += 1
    return count


def split_glued(toks):
    """A bracket stuck to a word ("(יבמות יח.)הלכך", "שנאמר(ויקרא כ״ב:י״ג)"): two tokens."""
    out = []
    for t in toks:
        w = t[0]
        m = re.fullmatch(r"(.*[)\]][.,:;]?)([א-ת].*)", w) if isinstance(w, str) and ")" in w else None
        m2 = re.fullmatch(r"([א-ת][^()]*)(\(.*)", w) if isinstance(w, str) else None
        if m is None and isinstance(w, str):
            # ("[דף ט.]דכי אמרי'", "(שאין אדם)[שאדם]")
            m = re.fullmatch(r"([^\[\]]*[.:]\][.,:;]?)([א-ת].*)", w) or re.fullmatch(r"([^()\[\]]*\))(\[.*)", w)
        if isinstance(w, str) and out and out[-1][0] == "(דף" and re.fullmatch(r"[א-ת]{1,4}[.:]?\)\[דף", w):
            # ("בבבא בתרא (דף נ)[דף קלו:]": the editors' correction of the daf, alone)
            out[-1] = ["[דף"] + list(t[1:])
        elif m and t[1] in (True, False):
            out.append([m.group(1)] + list(t[1:]))
            out.append([m.group(2)] + list(t[1:]))
        elif m2 and t[1] in (True, False):
            out.append([m2.group(1)] + list(t[1:]))
            out.append([m2.group(2)] + list(t[1:]))
        else:
            out.append(t)
    return out


_NUM = r"[א-ת]{1,4}(?:[\"'׳״][א-ת]?)*[.:]?"
SQUARE_REF = re.compile(
    r"^(?:(?:ריש|סוף|בריש|בסוף|דף|בדף|כאן|שם|זה|ע\"ל|ועי'|וע\"ש|כן פסק|כ\"כ|שהביאו|ד?גמרא)\s+)*"
    r"(?:[בד]?פרק(?:ין)?\b|[בד]?פירקין|[בד]?פרקין|[בד]?פ[\"'][א-ת]?|[דב]?ירושלמי|[בד]?תוספתא|[בד]?ערך\b|"
    r"ה[\"'][א-ת]|הלכה\s+" + _NUM + r"(?:\s|$)|הל['\"]\s?[א-ת]|[בד]?סימן\s+" + _NUM + r"(?:\s|$)|[בד]?סי'\s+\S+|"
    r"(?:הרי\"ף|הר\"ן|בר\"ן|ברי\"ף)\s|כאן$|גיטין פ|ר\"ה פ)|^שם$|^מ\"ב ו$|^(?:ב?דף)\s+" + _NUM)


def square_refs(seqs):
    """A reference the edition gives in square brackets, "[פרק ו דכתובות הלכה ג]", "[שם]",
    "[סי' קיד]": in round ones and small, as every reference in the book (the square are for
    words of the text, and [נה:] for the Gemara's amud). In place. -> how many."""
    n = 0
    for toks in seqs:
        k = 0
        while k < len(toks):
            w = str(toks[k][0])
            if not w.startswith("[") or toks[k][1] == "gem":
                k += 1
                continue
            e = next((q for q in range(k, min(len(toks), k + 14)) if "]" in str(toks[q][0])), None)
            if e is None:
                k += 1
                continue
            text = " ".join(str(t[0]) for t in toks[k:e + 1])
            inner, _, tail = text[1:].partition("]")
            if SQUARE_REF.search(inner) and re.fullmatch(r"[.,:;]*", tail):
                # ("דף נג." and "דף צח א": without the word דף, the amud by its mark)
                g = re.fullmatch(r"דף ([א-ת]{1,4})(?: ([אב])|([.:]))", inner)
                if g:
                    inner = g.group(1) + (g.group(3) or {"א": ".", "ב": ":"}[g.group(2)])
                ws = f"({inner}){tail}".split()
                toks[k:e + 1] = [[x, "src"] for x in ws]
                n += 1
                k += len(ws)
            else:
                k = e + 1
    return n


def twice_marked(seqs):
    """The amud marked by both files, in round brackets and in square ones, side by side or a
    few words apart ("תרחם (יב:) [יב:]", "(מד:) ומטה שיש [מד:] עליה", "(ביצה קלט:) [קלט:]"):
    the square one alone. A place in another masechet stays, unless it stands next to the
    mark. In place. -> how many."""
    n = 0
    for toks in seqs:
        k = 0
        while k < len(toks):
            m = re.fullmatch(r"\((?:(.+) )?([א-ת]{1,4}[.:])\)([.,:;]*)", str(toks[k][0])) if toks[k][1] == "src" else None
            if m:
                at = next((q for q in range(max(0, k - 4), min(len(toks), k + 5))
                           if toks[q][1] == "gem" and str(toks[q][0]).strip("[].,: ") == m.group(2)[:-1]
                           and m.group(2) in str(toks[q][0])), None)
                if at is not None and (abs(at - k) == 1 or m.group(1) in (None, "לקמן", "לעיל")):
                    if m.group(3) and k:
                        toks[k - 1][0] = str(toks[k - 1][0]) + m.group(3)
                    del toks[k]
                    n += 1
                    continue
            k += 1
    return n


def daf_of(name, word):
    """Whether the word can be a daf of the masechet: the letters in the order of a number,
    and not past its last daf."""
    w = re.sub(r"[^א-ת]", "", word)
    val = dict(zip("אבגדהוזחטיכלמנסעפצקר", (*range(1, 10), *range(10, 100, 10), 100, 200)))
    v = [val.get(c) for c in w]
    if not v or None in v or (w not in ("טו", "טז", "קטו", "קטז") and any(len(str(x)) <= len(str(y)) for x, y in zip(v, v[1:]))):
        return False
    last = LAST_DAF.get(name)
    return last is None or sum(v) <= sum(val[c] for c in last)


def set_refs(toks, start=0, here=None, masechet=None, cues=False):
    """The Gemara's amudim and references, as printed by Oz Vehadar: an amud of the
    masechet in square brackets, without "דף" ([נה:], "gem"); a reference to another place
    in round brackets, small, without "דף" ((גיטין ו.), "src"), also where the text writes
    it without brackets ("כדתנן סוטה ב.", "בפרק אלמנה ניזונית דף ק:"); a reference to a
    place in this masechet as (לקמן לה:) or (לעיל ה.), by the amud the text is at
    (here: {"n": ...}, kept from one call to the next; None: no such word). Each becomes
    one word. Tokens before start are left as they are (the dibbur hamatchil). -> new list."""
    toks = list(toks[:start]) + drop_stray_closers(split_glued(toks[start:]))
    # (in the dibbur hamatchil too, the amud in square brackets is a mark: "[דף כא:] אמימר")
    head, q = [], 0
    while q < start and q < len(toks):
        w = toks[q][0]
        if isinstance(w, str) and w.startswith("[") and q + 1 < len(toks) and norm(w[1:]) == "דפ" \
                and toks[q + 1][0].rstrip(",;:").endswith("]") and amud_label(toks[q + 1][0].rstrip(",;:").rstrip("]")):
            lab = amud_label(toks[q + 1][0].rstrip(",;:").rstrip("]"))
            trail = toks[q + 1][0][len(toks[q + 1][0].rstrip(",;:")):]
            head.append([f"[{lab}]{trail}", "gem"] + list(toks[q][2:]))
            if here is not None:
                here["n"] = gem_daf(lab)
            q += 2
            start -= 1
            continue
        if isinstance(w, str) and w[:1] in ("(", "[") and toks[q][1] not in ("src", "gem"):
            # (a reference inside the dibbur: "גרסי' בפרק אלו נערות (דף לו.) החרשת", "גמ' [בגמ'
            # כאן דף קה.] קרנא": only the daf, small)
            e = next((x for x in range(q, min(start, q + 4)) if re.search(r"[)\]][.,:;]?$", str(toks[x][0]))), None)
            ws = [str(x[0]).strip("([") for x in toks[q:(e or q) + 1]]
            core_ = re.sub(r"[)\]][.,:;]?$", "", ws[-1])
            if e is not None and e > q and ws[-2] == "דף" and amud_label(core_) \
                    and all(norm(x) in ("בגמ", "בגמרא", "כאנ", "לעיל", "לקמנ") for x in ws[:-2]):
                head.append([f"({amud_label(core_)}){ws[-1][len(core_) + 1:]}", "src"] + list(toks[q][2:]))
                start -= e - q
                q = e + 1
                continue
        head.append(toks[q])
        q += 1
    toks = head + list(toks[q:])
    set_refs.last_start = start      # (the dibbur's length now)
    out, k = list(toks[:start]), start
    names = sorted(((n.split(), n) for n in BAVLI), key=lambda x: -len(x[0]))
    mine = masechet.split() if masechet else None

    def where_said():
        """לקמן or לעיל just before: the text sends to another place"""
        return any(norm(t[0]) in ("לקמנ", "כדלקמנ", "דלקמנ", "ולקמנ", "לעיל", "כדלעיל", "דלעיל", "ולעיל", "התמ", "שמ")
                   for t in out[-4:])

    def where(lab):
        """לקמן or לעיל, for an amud of this masechet (none where the text has just said it)"""
        if any(norm(t[0]) in ("לקמנ", "כדלקמנ", "דלקמנ", "ולקמנ", "לעיל", "כדלעיל", "דלעיל", "ולעיל")
               for t in out[-4:]):
            return ""
        n = gem_daf(lab)
        if here is None or here.get("n") is None or n is None:
            return None
        end = gem_daf(LAST_DAF[" ".join(mine)] + ":") if mine and " ".join(mine) in LAST_DAF else None
        if end is not None and n > end:
            return ""     # (past the end of the masechet: another one's, not לקמן)
        return "לקמן" if n > here["n"] else "לעיל"

    def name_at(j):
        """the masechet named by the words from j: (its words, how many tokens) or None"""
        for ws, nm in names:
            got = [norm(t[0]) for t in toks[j:j + len(ws)]]
            if got == [norm(w) for w in ws]:
                return ws, len(ws)
        return None

    def ref(place, lab, trail, extra):
        out.append([f"({' '.join(place + [lab])}){trail}", "src"] + extra)

    def elsewhere(lab):
        """A place for an amud with no masechet of its own, by the perek named before it:
        [masechet] of another masechet, [] where it is not known, None: this masechet."""
        ms = perek_named(out)
        if not ms or (mine and " ".join(mine) in ms):
            return None
        return [sorted(ms)[0]] if len(ms) == 1 else []

    def named_before(most=8):
        """The masechet the text names a few words before ("שלהי נדרים דכיון דאיהו [דף צא.]"):
        (its name, how far back), or None. Not past a reference already given."""
        for back in range(1, min(most, len(out)) + 1):
            t = out[-back]
            if t[1] in ("src", "gem"):
                return None
            for ws, nm in names:
                got = [norm(x[0]) for x in out[len(out) - back:len(out) - back + len(ws)]]
                want = [norm(w) for w in ws]
                if len(got) == len(ws) and (got == want or (got[0][:1] in "בדומלשכ" and [got[0][1:]] + got[1:] == want)):
                    return ws, back
        return None

    while k < len(toks):
        w = toks[k][0]
        if toks[k][1] == "gem":
            n = gem_daf(w.strip("[]"))
            if here is not None and n is not None:
                here["n"] = n
        if w[:1] in "([":
            close = ")" if w[0] == "(" else "]"
            e = next((q for q in range(k, min(len(toks), k + 7)) if toks[q][0].rstrip(".,:;").endswith(close)), None)
            if e is not None:
                text = " ".join(t[0] for t in toks[k:e + 1])
                end = text.rindex(close)
                inner, trail = text[1:end].strip(), text[end + 1:]
                # ((גיטין (דף סו.)): one pair of brackets)
                if "(" in inner or ")" in inner:
                    inner = inner.replace("(", " ").replace(")", " ")
                    trail = trail[1:] if trail.startswith(")") else trail
                words = inner.split()
                rest = [x for x in words if x not in DAF_WORDS and x not in ("ד'", "ד׳")]
                lab = amud_label(" ".join(rest)) if rest else None
                extra = list(toks[k][2:])
                # (square brackets: the amud the text is at; one far from it is a reference)
                far_ = (close == "]" and toks[k][1] != "gem" and here is not None and here.get("n") is not None
                        and lab and gem_daf(lab) is not None and abs(gem_daf(lab) - here["n"]) > 3)
                if far_ or (close == "]" and toks[k][1] != "gem" and lab and named_before() is not None
                            and not (mine and [norm(x) for x in named_before()[0]] == [norm(x) for x in mine])):
                    # (far from the amud, or of a masechet just named: a reference)
                    far_ = True
                    close = ")"
                    words = ["דף"] + rest
                if lab and not far_ and (words[0] == "דף" or close == "]") and len(rest) <= 2 and (close == "]" or here is None):
                    nb = named_before(3)
                    prev = norm(out[-1][0]) if out and out[-1][1] in (True, False) else ""
                    if nb is not None and not (mine and [norm(x) for x in nb[0]] == [norm(x) for x in mine]):
                        # (of another masechet, named just before it: "בגיטין [כו:]")
                        ref([], lab, trail, extra)
                        k = e + 1
                        continue
                    if elsewhere(lab) is not None:
                        # (in a perek of another masechet: "בפרק יש נוחלין (דף קלא.)")
                        ref(elsewhere(lab), lab, trail, extra)
                        k = e + 1
                        continue
                    if prev in ("לעיל", "לקמנ", "כדלעיל", "כדלקמנ", "דלעיל", "דלקמנ", "ולעיל", "ולקמנ"):
                        # ("לעיל [סד.]": a reference to that amud, not the amud the text is at)
                        ref([], lab, trail, extra)
                        k = e + 1
                        continue
                    cue = {norm(x[0]) for x in out[-3:] if x[1] in (True, False, "rashi")}
                    if close == "]" and cues and cue & {norm(x) for x in ("בגמרא", "בגמ'", "דלעיל", "לעיל", "לקמן", "בפרק",
                                                                          "פרקין", "בפרקין", "בגמרין")}:
                        # (the commentary sending to the Gemara: "דלעיל בגמרא [כב.]")
                        rel = where(lab)
                        ref([rel] if rel and not cue & {"לעיל", "דלעיל", "לקמנ"} else [], lab, trail, extra)
                        k = e + 1
                        continue
                    # an amud of this masechet
                    out.append([f"[{lab}]{trail}", "gem"] + extra)
                    if here is not None:
                        here["n"] = gem_daf(lab)
                    k = e + 1
                    continue
                if close == "]" and lab is None and rest and any(w in DAF_WORDS for w in words):
                    # an editor's reference in square brackets ([דף צא. ע"ש], [סוף דף כב:]):
                    # a reference, in round brackets
                    lab2 = next((amud_label(x) for x in rest if amud_label(x)), None)
                    if lab2:
                        nb = named_before()
                        place = [] if nb is None or nb[1] <= 2 else list(nb[0])
                        inside = perek_named([[x, False] for x in rest], most=len(rest))
                        if inside:
                            nb = None
                            place = [] if (mine and " ".join(mine) in inside) or len(inside) > 1 else [sorted(inside)[0]]
                        if nb is None and elsewhere(lab2) is not None and not inside:
                            place = elsewhere(lab2)
                        elif nb is None and not inside and here is not None and where(lab2):
                            place = [where(lab2)]
                        out.append([f"({' '.join(place + [amud_label(x) or x for x in rest])}){trail}", "src"] + extra)
                        k = e + 1
                        continue
                if close == ")" and len(rest) <= 5 and ("דף" in words or (rest and amud_label(rest[-1]))):
                    if rest and amud_label(rest[-1]):
                        rest[-1] = amud_label(rest[-1])
                    place, at = rest[:-1], rest[-1]
                    if not place:
                        # (no masechet of its own: the one the text has just named, not this one)
                        nb = named_before()
                        if nb is not None and not (mine and [norm(x) for x in nb[0]] == [norm(x) for x in mine]):
                            place = [] if nb[1] <= 2 else list(nb[0])
                            ref(place, at, trail, extra)
                            k = e + 1
                            continue
                    if place and norm(place[0]) in ("מכילתינ", "במכילתינ", "דמכילתינ"):
                        if here is None and len(place) == 1:
                            # (the Rif's "(מכילתין דף יא:)": where it is in this masechet, a mark)
                            out.append([f"[{at}]{trail}", "gem"] + extra)
                            k = e + 1
                            continue
                        place = list(mine or []) + place[1:]     # (מכילתין: this masechet)
                    if mine and [norm(x) for x in place[:len(mine)]] == [norm(x) for x in mine]:
                        # this masechet: לקמן or לעיל
                        rel = where(at)
                        if rel is not None:
                            place = ([rel] if rel else []) + place[len(mine):]
                    elif not place and elsewhere(at) is not None:
                        place = elsewhere(at)
                    elif not place and here is not None and here.get("n") is not None and gem_daf(at) is not None \
                            and -1 <= gem_daf(at) - here["n"] <= 2 and not where_said() and named_before() is None:
                        # (the amud the text is at, or the next: where the Gemara it brings is,
                        # a mark [י.], not a reference (י.))
                        out.append([f"[{at}]{trail}", "gem"] + extra)
                        here["n"] = gem_daf(at)
                        k = e + 1
                        continue
                    elif not place and here is not None:
                        rel = where(at)
                        if rel:
                            place = [rel]
                    ref(place, at, trail, extra)
                    k = e + 1
                    continue
                am_ = next((q for q, x in enumerate(rest) if amud_label(x)), None)
                if close == ")" and am_ is not None and 0 < len(rest) - am_ - 1 <= 3 and "[" not in inner and "]" not in inner \
                        and all(re.fullmatch(r"ו?(?:ע[\"״]ש|ב?תוס'|ב?תוספות|ב?רש\"י|ד\"ה|עיין|שם)", x) for x in rest[am_ + 1:]) and (
                        "דף" in words or any([norm(x) for x in rest[:len(ws)]] == [norm(x) for x in ws] for ws, _ in names)):
                    # ("(בכורות דף כב. ע\"ש)", "(שבת לו. ע\"ש בתוס')": one small reference)
                    out.append([f"({' '.join(amud_label(x) or x for x in rest)}){trail}", "src"] + extra)
                    k = e + 1
                    continue
                many = [amud_label(x) or (amud_label(x[1:]) and "ו" + amud_label(x[1:])) for x in rest]
                if close == ")" and "דף" in words and sum(map(bool, many)) >= 2 and all(many[next(q for q, x in enumerate(many) if x):]):
                    # ("חולין (דף צה. וקי:)": two places in the masechet named)
                    first = next(q for q, x in enumerate(many) if x)
                    out.append([f"({' '.join(rest[:first] + many[first:])}){trail}", "src"] + extra)
                    k = e + 1
                    continue
                if close == ")":
                    # a verse, the Yerushalmi, the Rambam ...: a reference too
                    r = other_ref(words)
                    if r:
                        out.append([f"({r}){trail}", "src"] + extra)
                        k = e + 1
                        continue
        # without brackets: (a masechet) (דף) an amud
        nm = name_at(k)
        j = k + (nm[1] if nm else 0)
        has_daf = j < len(toks) and norm(toks[j][0]) in [norm(x) for x in DAF_WORDS]
        if has_daf:
            j += 1
        opened = "(" in str(toks[k][0]) or "(" in str(toks[max(k, j - 1)][0]) or "[" in str(toks[max(k, j - 1)][0])
        if (nm or has_daf) and j < len(toks) and toks[j][1] != "gem" and \
                (not opened or re.search(r"[)\]]", str(toks[j][0])) or not (
                    # (two places in one bracket, or "ע\"ש" after the amud: read above, as one)
                    j + 1 < len(toks) and re.fullmatch(r"(?:ו?[א-ת]{1,4}[.:]|ו?ע\"ש)\)[.,:;]*", str(toks[j + 1][0])))):
            raw = toks[j][0]
            core = raw.rstrip(",;)")
            if re.search(r"[.:]:$", core):
                core = core[:-1]         # ("ברכות דף לו.: החושש": the amud, and a colon)
            lab = amud_label(core)
            if lab is None and has_daf and (toks[k][1] in (True, False)) and re.fullmatch(r"[א-ת]{1,3}", core) \
                    and not (j + 1 < len(toks) and re.match(r"ע[\"״]", str(toks[j + 1][0]))) \
                    and not re.search(r"[\[(]", str(toks[k][0]) + str(toks[j - 1][0])) \
                    and daf_of(" ".join(nm[0]) if nm else "", core):
                lab = core               # ("בע\"ז דף כז איתמר": a daf without its amud)
            if lab and nm and not has_daf and not daf_of(" ".join(nm[0]), core):
                lab = None       # ("לבשל ביצה קלה.", "למוצאי שבת מיד.": words, not a daf)
            if lab and (nm or has_daf):
                trail = raw[len(core):]
                if opened and trail[:1] == ")":
                    trail = trail[1:]        # ("גיטין (דף סו.)": the bracket is the reference's own)
                place = list(nm[0]) if nm else []
                if nm and mine and [norm(x) for x in nm[0]] == [norm(x) for x in mine]:
                    rel = where(lab)
                    place = ([rel] if rel else []) if rel is not None else place
                elif not nm:
                    prev = norm(out[-1][0]) if out else ""
                    if elsewhere(lab) is not None:
                        ref(elsewhere(lab), lab, trail, list(toks[k][2:]))
                        k = j + 1
                        continue
                    if prev in ("לקמנ", "לעיל") and out[-1][1] in (False, True):
                        place = [out.pop()[0]]
                    elif where(lab) is not None:
                        place = [where(lab)] if where(lab) else []
                    elif (re.search(r"[.:]$", core) and gem_daf(lab) is not None) or lab == core:
                        # ("דהא בסוטה דף יח: פסיק", "בסוף האשה שהלכה דף קיח:": what the text
                        # has just named says of which masechet; only the daf in brackets)
                        place = []
                    else:
                        out.append(toks[k])
                        k += 1
                        continue
                # ("במסכת שבת (דף נה.)": the name said in the text, after מסכת, stays in it --
                # "במסכת שבת (נה.)", not "במסכת (שבת נה.)")
                if nm and place == list(nm[0]) and out and out[-1][1] in (False, True, "rashi") and \
                        norm(out[-1][0]) in ("מסכת", "במסכת", "דמסכת", "ממסכת", "למסכת", "ובמסכת"):
                    for q in range(nm[1]):
                        out.append(toks[k + q])
                    place = []
                    if trail.startswith(")") and str(toks[k + nm[1]][0]).startswith("("):
                        trail = trail[1:]
                ref(place, lab, trail, list(toks[k][2:]))
                k = j + 1
                continue
        out.append(toks[k])
        k += 1
    # ("במסכת (ערכין טז:)": after מסכת the masechet's name in the text, only the amud in
    # the brackets -- "במסכת ערכין (טז:)", as the user asked)
    q = 1
    while q < len(out):
        t, p_ = out[q], out[q - 1]
        if t[1] == "src" and p_[1] in (False, True, "rashi") and \
                norm(str(p_[0])) in ("מסכת", "במסכת", "דמסכת", "ממסכת", "למסכת", "ובמסכת"):
            m_ = re.match(r"\((.+) ([א-ת]{1,4}[.:])\)(.*)$", t[0])
            if m_ and any(m_.group(1) == " ".join(ws) for ws, _ in names):
                nw = [[w] + list(p_[1:2]) for w in m_.group(1).split()]
                out[q:q + 1] = nw + [[f"({m_.group(2)}){m_.group(3)}"] + list(t[1:])]
                q += len(nw)
        q += 1
    return out


def daf_before_mishna(toks, most=5):
    """An amud that begins a few words after מתני' is marked before it. In place."""
    k = 0
    while k < len(toks):
        if toks[k][1] == "gem":
            for j in range(k - 1, max(-1, k - most - 2), -1):
                if toks[j][1] == "gem":
                    break
                if norm(toks[j][0]) in ("מתני", "מתניתין"):
                    toks.insert(j, toks.pop(k))
                    break
        k += 1
    return toks


def plain_refs(toks):
    """A reference in round brackets ("(סנהדרין פו.)", "(דף ב.)") is not part of a
    quotation: never bold."""
    for k, t in enumerate(toks):
        if not t[0].startswith("("):
            continue
        # to the closing bracket, if it comes within a few words (a reference is short)
        e = next((q for q in range(k, min(len(toks), k + 6)) if toks[q][0].endswith(")")), None)
        if e is None:
            continue
        for q in range(k, e + 1):
            if toks[q][1] in (True, "rashi"):
                toks[q][1] = False


TYPOS = os.path.join(os.path.dirname(__file__), "..", "data", "typos.txt")


FINAL = {"כ": "ך", "מ": "ם", "נ": "ן", "פ": "ף", "צ": "ץ"}


def shas_counts(root):
    """How often each word, and each two words one after the other, come in the whole
    Talmud of the library (the Gemara of every masechet, Rashi, the Rif, the Rosh and the
    commentaries on the Rif): (one, two). Counted once, kept beside the library."""
    import pickle
    from collections import Counter
    cache = os.path.join(root, ".shas_counts.pkl")
    if os.path.exists(cache):
        try:
            return pickle.load(open(cache, "rb"))
        except Exception:
            pass
    one, two = Counter(), Counter()
    base = os.path.join(root, "אוצריא", "תלמוד בבלי")
    for dirpath, _, files in os.walk(base):
        rel = os.path.relpath(dirpath, base)
        if not (rel.startswith("סדר") or rel.startswith(os.path.join("ראשונים", "רשי"))
                or rel.startswith(os.path.join("ראשונים", "ריף")) or rel.startswith(os.path.join("ראשונים", "רא"))):
            continue
        for f in files:
            if not f.endswith(".txt"):
                continue
            t = open(os.path.join(dirpath, f), encoding="utf-8", errors="ignore").read()
            ws = re.findall(r"[א-ת]+", re.sub(r"<[^>]+>", " ", t))
            one.update(ws)
            two.update(zip(ws, ws[1:]))
    two = Counter({k: v for k, v in two.items() if v >= 2})
    try:
        tmp = cache + f".{os.getpid()}"
        pickle.dump((one, two), open(tmp, "wb"))
        os.replace(tmp, cache)
    except Exception:
        pass
    return one, two


def split_glued_words(rosh, rif, comm, counts):
    """Two words glued in the source, a space lost ("שלאהפילה" for "שלא הפילה"): a word
    found nowhere else in the whole Talmud (shas_counts), that splits into two words which
    come one after the other there again and again. -> words split."""
    one, two = counts
    n = 0
    for lists in ([p for x in rosh for p in x["paras"]], [p["tokens"] for p in rif], [e["tokens"] for e in comm]):
        for toks in lists:
            k = 0
            while k < len(toks):
                t = toks[k]
                w = t[0]
                m_ = re.fullmatch(r"([^א-ת]*)([א-ת]{6,})([^א-ת]*)", w) if isinstance(w, str) and t[1] in (False, True, "rashi", "dh") else None
                # (an infinitive cut short, "מיבעיא ליה לאחמור אנפשיה": לאחמורי, no "לא חמור")
                if not m_ or one[m_.group(2)] > 1 or (m_.group(2)[:2] == "לא" and one[m_.group(2) + "י"] > 1):
                    k += 1
                    continue
                core_, best = m_.group(2), None
                # (a whole word with letters joined before it, rare only in this form, is no two
                # words: "דעד שמטהרה", "דלא להויין", "ותיבעל בליל ששי", "איצטרובילי דרחייא")
                whole = any(set(core_[:i]) <= set("ומשהכלבד") and len(core_) - i >= 4 and one[core_[i:]] >= 3
                            for i in (1, 2, 3))
                for i in range(2, len(core_) - 2):
                    a, b = core_[:i], core_[i:]
                    a = a[:-1] + FINAL.get(a[-1], a[-1])
                    sc = two[(a, b)]
                    ok = sc >= 3 and one[a] >= 30 and one[b] >= 5 and (
                        not whole or a in ("של", "כל", "בכל", "וכל", "לא", "ולא", "שלא", "דלא", "הוא", "כלל"))
                    if ok and (best is None or sc > best[0]):
                        best = (sc, a, b)
                if best:
                    if os.environ.get("SHOW_GLUED"):
                        print("GLUED", w, "->", best[1], best[2], best[0])
                    a = best[1] + ("'" if best[1] in ("ר", "דר", "ור", "כר", "לר", "מר") and best[2] not in ("זוטרא",) else "")
                    toks[k:k + 1] = [[m_.group(1) + a] + list(t[1:]), [best[2] + m_.group(3)] + list(t[1:])]
                    n += 1
                k += 1
    return n


def fix_typos(m, rosh, rif, comm, path=TYPOS):
    """Misprints in the source's text the user found ("דמשמום" for "דמשום"), one per line
    of data/typos.txt: masechet | rosh/rif/comm | the word as printed | as it should be.
    -> words corrected."""
    if not os.path.exists(path):
        return 0
    fixes = {}
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") < 3:
            continue
        mm, part, wrong, right = [x.strip() for x in line.split("|", 3)]
        if mm == m:
            fixes.setdefault(part, {})[wrong] = right
    n = 0
    seqs = {"rosh": [p for x in rosh for p in x["paras"]], "rif": [p["tokens"] for p in rif],
            "comm": [e["tokens"] for e in comm]}
    # (a word cut short with ' glued to the next one, "וכדאמרי'בהאי": a space lost, two words)
    glued = re.compile(r"^([א-ת\"]{2,}['׳])([א-ת]{2,}.*)$")
    for part, lists in seqs.items():
        for toks in lists:
            k = 0
            while k < len(toks):
                w = toks[k][0]
                # (a bare number, "דקי"ל. 8 דאין למדין": the mark of a note of the digital
                # edition left in the text without its note; nothing of the text)
                if isinstance(w, str) and re.fullmatch(r"\d+", w) and toks[k][1] in (True, False):
                    del toks[k]
                    n += 1
                    continue
                mm = glued.match(w) if isinstance(w, str) else None
                if mm and toks[k][1] in (True, False):
                    toks[k:k + 1] = [[mm.group(1)] + list(toks[k][1:]), [mm.group(2)] + list(toks[k][1:])]
                    n += 1
                k += 1
    # (a closing bracket with no bracket opened before it, "לא החרים)רבינו גרשון ז"ל (על
    # אשתו)": a slip of the source; out, the words kept -- printed alone it is a bracket
    # turned the wrong way)
    for part, lists in seqs.items():
        for toks in lists:
            depth = 0
            for t in toks:
                w = t[0]
                if not isinstance(w, str):
                    continue
                if os.environ.get("SHOW_PARENS") and ")" in w:
                    print("PAREN", part, depth, " ".join(str(x[0]) for x in toks[max(0, toks.index(t) - 5):toks.index(t) + 3]))
                out_ = []
                for ch in w:
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        if depth == 0:
                            n += 1
                            out_.append(" ")       # (between two words: a space)
                            continue
                        depth -= 1
                    out_.append(ch)
                if "".join(out_) != w:
                    t[0] = "".join(out_)
            # (a bracket alone, taken out: nothing left of its word; between two words, two)
            new = []
            for t in toks:
                if isinstance(t[0], str) and " " in t[0]:
                    new += [[x] + list(t[1:]) for x in t[0].split()]
                else:
                    new.append(t)
            toks[:] = [t for t in new if not (isinstance(t[0], str) and t[0] == "")]
    # (a misprint of more than one word: the words around it say where, "אין כאן. מקח")
    for part, table in fixes.items():
        for toks in seqs.get(part, []):
            for wrong, right in table.items():
                ws, rs = wrong.split(), right.split()
                if len(ws) < 2 or len(ws) != len(rs):
                    continue
                for k in range(len(toks) - len(ws) + 1):
                    if all(isinstance(toks[k + q][0], str) and toks[k + q][0] == ws[q] for q in range(len(ws))):
                        for q in range(len(ws)):
                            toks[k + q][0] = rs[q]
                        n += 1
    for part, table in fixes.items():
        for toks in seqs.get(part, []):
            k = 0
            while k < len(toks):
                t = toks[k]
                core_ = t[0].rstrip(".,:;") if isinstance(t[0], str) else None
                if core_ in table:
                    # (a correction of more than one word: the words glued in the source,
                    # "אכולהואחייבילאוין", each a word of its own)
                    ws = table[core_].split()
                    ws[-1] = ws[-1] + t[0][len(core_):]
                    toks[k:k + 1] = [[w] + list(t[1:]) for w in ws]
                    n += 1
                    k += len(ws)
                    continue
                k += 1
    return n


def page_seams(rif, most=12):
    """The digital Rif gives a page's last words again at the head of the next page ("וכן הלכתא:"
    ends כב: and opens כג., in the Vilna print it is there once): two words or more, the same at
    both sides of a page's turn, are left once, where the page turned to has them. One word is left
    ("הן | הן פירי פירות" is the text). In place. -> [the words]."""
    out = []
    for j in range(len(rif) - 1):
        a, b = rif[j]["tokens"], rif[j + 1]["tokens"]
        if rif[j]["dafs"][-1][1] == rif[j + 1]["daf"]:
            continue
        A, B = [norm(t[0]) for t in a], [norm(t[0]) for t in b]
        n = next((n for n in range(min(most, len(A) - 1, len(B)), 1, -1) if A[-n:] == B[:n]), 0)
        if n:
            out.append(f"{rif[j + 1]['daf']} " + " ".join(t[0] for t in a[-n - 2:]))
            del a[-n:]
            # (the sentence goes on over the turn: one passage, as wherever a page turns in one)
            rif[j + 1]["dafs"] = rif[j]["dafs"] + [(k + len(a), d) for k, d in rif[j + 1]["dafs"]]
            rif[j + 1]["daf"] = rif[j]["daf"]
            rif[j + 1]["tokens"] = a + b
            rif[j]["tokens"] = []
    rif[:] = [p for p in rif if p["tokens"]]
    return out


COMM_JOIN = os.path.join(os.path.dirname(__file__), "..", "data", "comm_join.txt")
COMM_SPLIT = os.path.join(os.path.dirname(__file__), "..", "data", "comm_split.txt")


def join_comments(m, comm, path=COMM_JOIN):
    """Two entries of the commentary that are one, cut in the digital text after the dibbur
    ("דאמר מר אם מתו וכו':" | "מתני' בעבדי צאן ברזל:"): masechet | the dibbur | how the rest begins.
    The rest is joined to it, its first words no dibbur of their own. -> (joined, not found)."""
    if not os.path.exists(path):
        return 0, []
    n, missing = 0, []
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") < 2:
            continue
        mm, one, two = [x.strip() for x in line.split("|")[:3]]
        if mm != m:
            continue
        w1, w2 = [norm(x) for x in one.split()], [norm(x) for x in two.split()]
        for k in range(len(comm) - 1):
            a, b = comm[k]["tokens"], comm[k + 1]["tokens"]
            if [norm(t[0]) for t in a] == w1 and [norm(t[0]) for t in b[:len(w2)]] == w2:
                a[-1][0] = re.sub(r"(?<![.,:])[.,:]*$", ".", a[-1][0])
                a.extend([t[0], False] + list(t[2:]) for t in b)
                del comm[k + 1]
                n += 1
                break
        else:
            missing.append(line.strip())
    return n, missing


def split_comments(m, comm, path=COMM_SPLIT):
    """A comment whose dibbur the digital text runs on at the end of the one before it:
    masechet | how the earlier one ends | the dibbur. Two entries. -> (split, not found)."""
    if not os.path.exists(path):
        return 0, []
    n, missing = 0, []
    for line in open(path, encoding="utf-8"):
        if line.startswith("#") or line.count("|") < 2:
            continue
        mm, one, two = [x.strip() for x in line.split("|")[:3]]
        if mm != m:
            continue
        w1, w2 = [norm(x) for x in one.split()], [norm(x) for x in two.split()]
        w = w1 + w2
        for k, e in enumerate(comm):
            t = [norm(x[0]) for x in e["tokens"]]
            at = next((q for q in range(len(t) - len(w) + 1) if t[q:q + len(w)] == w), None)
            if at is None:
                continue
            cut = at + len(w1)
            new = dict(e, tokens=e["tokens"][cut:])
            e["tokens"] = e["tokens"][:cut]
            e["tokens"][-1][0] = re.sub(r"(?<![.,:])[.,:]*$", ":", e["tokens"][-1][0])
            for x in new["tokens"][:len(w2)]:
                x[1] = True
            new["tokens"][len(w2) - 1][0] = re.sub(r"(?<![.,:])[.,:]*$", ".", new["tokens"][len(w2) - 1][0])
            comm.insert(k + 1, new)
            n += 1
            break
        else:
            missing.append(line.strip())
    return n, missing


def other_sugyot(rif, m, reach=8):
    """For each passage of the Rif, the places in other masechtot it or the passages about it
    name ("(נדה מז.)", "(גיטין דף יח:)"): [{(masechet, amud)}], where the sugya it brings may be."""
    names = sorted((n for n in BAVLI if n != m), key=len, reverse=True)
    pat = re.compile(r"(?<![א-ת])[בדו]?(" + "|".join(re.escape(n) for n in names) + r")\s+(?:פ\S+\s+)?(?:דף\s+)?([א-ת]{1,4}(?:[.:]|\s+ע?[\"']?[אב](?![א-ת])))")
    own = []
    for p in rif:
        got = set()
        for x in pat.finditer(" ".join(str(t[0]) for t in p["tokens"])):
            lab = amud_label(x.group(2))
            n = gem_daf(lab) if lab else None
            if n is not None:
                name = {"ב\"ק": "בבא קמא", "ב\"מ": "בבא מציעא", "ב\"ב": "בבא בתרא", "ע\"ז": "עבודה זרה",
                        "נידה": "נדה", "קדושין": "קידושין", "ערובין": "עירובין"}.get(x.group(1), x.group(1))
                if name != m:
                    got.add((name, n))
        own.append(got)
    return [set().union(*own[max(0, j - reach):j + reach + 1]) for j in range(len(own))]


_RASHI_OF = {}


def other_rashi(root, m, rif, e, refs, far=12):
    """Rashi of another masechet on the sugya of it the Rif brings: his comments near the place
    named whose dibbur is the entry's and is in the Rif's passage."""
    j = e.get("para")
    if j is None or not refs[j]:
        return []
    dh = [stem2(w) for w in dh_words(e)]
    if not dh:
        return []
    text = " " + " ".join(stem2(w) for w in lseq(rif[j]["tokens"])[0]) + " "
    out = []
    for name in {n for n, _ in refs[j]}:
        if name not in _RASHI_OF:
            src = sources(root, name)["rashi"]
            _RASHI_OF[name] = parse_rashi(read(src[0])) if src else []
            for x in _RASHI_OF[name]:
                x["id"] = f"{name} {x['id']}"      # (never one of this masechet's)
        for x in _RASHI_OF[name]:
            if not any(n == name and abs(x["amud"] - a) <= far for n, a in refs[j]):
                continue
            xd = [stem2(w) for w in x["dh"]]
            L = min(len(xd), len(dh), 3)
            if not L or (L == 1 and (len(xd) != len(dh) or len(xd[0]) < 3)):
                continue
            same = xd[:L] == dh[:L] or any(dh[o:o + L] == xd[:L] for o in range(len(dh) - L + 1)) \
                or any(xd[o:o + L] == dh[:L] for o in range(len(xd) - L + 1))
            if same and f" {' '.join(xd[:L])} " in text:
                out.append(x)
    return out


def perek_ends(m, comm):
    """"סליקו להו כלל גדול המוציא" | "יין. חי:": the digital text took the great first word of
    the next perek into the line that closes the one before. What follows the closing perek's
    name (data/perakim.txt) is the head of the next comment, or a comment of its own when it has
    its explanation ("הבונה. שאמרו באבות מלאכות"). A bare "פרק י\"ג" is a heading. -> what was set."""
    names = [[norm(w) for w in x.split()] for x in perakim_of(m)]
    out, k = [], 0
    while k < len(comm):
        t = comm[k]["tokens"]
        w = [norm(str(x[0])) for x in t]
        if w[:2] != ["סליקו", "להו"]:
            k += 1
            continue
        if k + 1 < len(comm) and len(comm[k + 1]["tokens"]) == 2 and norm(str(comm[k + 1]["tokens"][0][0])) == "פרק":
            out.append("כותרת: " + " ".join(str(x[0]) for x in comm.pop(k + 1)["tokens"]))
        # (by their letters run together: "השב ת" for השבת; ר"א for רבי אליעזר)
        full = lambda q: "".join(w[2:2 + q]).replace("רא", "רביאליעזר", 1) if w[2:3] == ["רא"] else "".join(w[2:2 + q])
        n = max((q for a in names for q in range(1, len(w) - 1) if full(q) == "".join(a)), default=0)
        # the next perek's name begins where its first word stands
        at = max((a for a in range(len(names)) if "".join(names[a]) == full(n)), default=None) if n else \
            next((a for a in range(len(names)) if w[2:3] == names[a][:1]), None)
        heads = [nm[0] for nm in names[at + 1:at + 3]] if at is not None else []
        cut = next((c for c in range(2 + max(n, 1), len(w)) if w[c] in heads), None)
        bare = k + 1 < len(comm) and not any(x[1] is True for x in comm[k + 1]["tokens"][:1])
        if cut is None:
            cut = 2 + n if n and bare else len(t)
        if cut >= len(t) or w[cut].startswith("וסליק"):
            for x in t:
                if n and x[1] not in ("gem", "src"):
                    x[1] = True
            k += 1
            continue
        rest = t[cut:]
        stop = next((q for q, x in enumerate(rest) if re.search(r"[.:]$", str(x[0]))), None)
        head = len(rest) if stop is None else stop + 1
        for x in t[:cut] + rest[:head]:
            if x[1] not in ("gem", "src"):
                x[1] = True
        comm[k]["tokens"] = t[:cut]
        t[cut - 1][0] = re.sub(r"[.,:]*$", ":", str(t[cut - 1][0]))
        nxt = comm[k + 1]["tokens"] if k + 1 < len(comm) else None
        if nxt is not None and (stop is None or head == len(rest) and not any(x[1] is True for x in nxt[:1])):
            comm[k + 1]["tokens"] = rest + nxt
        else:
            comm.insert(k + 1, dict(comm[k], tokens=rest))
        out.append(" ".join(str(x[0]) for x in t[:cut]) + " ‖ " + " ".join(str(x[0]) for x in comm[k + 1]["tokens"][:6]))
        k += 1
    return out


ROSH_BRACKETS = os.path.join(os.path.dirname(__file__), "..", "data", "rosh_brackets.txt")
SIMAN_RIF = os.path.join(os.path.dirname(__file__), "..", "data", "siman_rif.txt")


def siman_places(m, path=SIMAN_RIF):
    """The places in the Rif decided by reading, for simanim whose opening words are on another
    page than their passage: [(letters the siman opens with, letters of the Rif)]."""
    out = []
    for line in open(path, encoding="utf-8") if os.path.exists(path) else []:
        p = [re.sub("[^א-ת]", "", x) for x in line.split("|")]
        if not line.startswith("#") and len(p) == 3 and line.split("|")[0].strip() == m:
            out.append((p[1], p[2]))
    return out


def rosh_brackets(m, rosh, path=ROSH_BRACKETS):
    """The brackets of the Vilna Rosh, that the digital text dropped with their words left
    ("רבה רבא אמר" for "(רבה) [רבא] אמר"): masechet | words before | the words in their
    brackets | words after (data/rosh_brackets.txt, in their order). -> (put back, not found)."""
    n, missing = 0, []
    bare = lambda w: re.sub("[^א-ת]", "", str(w))
    toks = [t for x in rosh for p in x["paras"] for t in p if isinstance(t[0], str)]
    words = [(bare(t[0]), t) for t in toks if bare(t[0])]
    flat, at = [w for w, _ in words], 0
    for line in open(path, encoding="utf-8") if os.path.exists(path) else []:
        p = [x.strip() for x in line.split("|")]
        if line.startswith("#") or len(p) < 4 or p[0] != m:
            continue
        b, a = [bare(w) for w in p[1].split() if bare(w)], [bare(w) for w in p[3].split() if bare(w)]
        txt = [w for w in p[2].split() if bare(w)]
        w = [bare(x) for x in txt]
        for start in (max(0, at - 40), 0):
            k = next((q for q in range(start, len(flat)) if flat[q:q + len(w)] == w and
                      flat[max(0, q - len(b)):q] == b[-q:] * bool(q) and flat[q + len(w):q + len(w) + len(a)] == a), None)
            if k is not None:
                break
        if k is None:
            missing.append(line.strip())
            continue
        at = k
        if not any(c in str(t[0]) for _, t in words[k:k + len(w)] for c in "()[]"):
            for (_, t), new in zip(words[k:k + len(w)], txt):
                t[0] = new
            n += 1
    return n, missing


def load_masechet(root, m, found=None):
    s = sources(root, m)
    rosh = parse_rosh(vilna_add(m, "rosh", read(s["rosh"]))) if s["rosh"] else []
    rif = parse_rif(vilna_add(m, "rif", read(s["rif"]))) if s["rif"] else []
    comm = parse_comm(vilna_add(m, "comm", read(s["comm"]))) if s["comm"] else []
    report = []
    _b, _bm = rosh_brackets(m, rosh)
    if _b or _bm:
        report.append(f"ברא\"ש {_b} סוגריים של וילנא הוחזרו (data/rosh_brackets.txt)" + (" || שלא נמצא מקומם: " + " | ".join(_bm) if _bm else ""))
    _h = split_hadran(rif, m)
    if _h:
        report.append(f"ברי\"ף {_h} פרקים שנמשכו מיד אחרי ההדרן קיבלו פתיחה כשאר הפרקים")
    for _x in page_seams(rif):
        report.append(f"ברי\"ף מילים שנכתבו פעמיים במעבר עמוד, הושארו פעם אחת: {_x}")
    _j, _jm = join_comments(m, comm)
    if _j:
        report.append(f"{_j} דיבורים שנקטעו בקובץ חוברו להמשכם (data/comm_join.txt)")
    for _x in _jm:
        report.append(f"חיבור דיבורים שלא נמצא מקומו: {_x}")
    _s, _sm = split_comments(m, comm)
    if _s:
        report.append(f"{_s} דיבורים שנדבקו לסוף הפירוש הקודם הופרדו (data/comm_split.txt)")
    for _x in _sm:
        report.append(f"דיבור דבוק שלא נמצא מקומו: {_x}")
    _pe = perek_ends(m, comm)
    if _pe:
        report.append(f"{len(_pe)} סופי פרקים במפרש הופרדו מתחילת הפרק הבא: " + " | ".join(_pe))
    report.append(f"{fix_typos(m, rosh, rif, comm)} טעויות דפוס בטקסט שתוקנו (data/typos.txt)")
    report.append(f"{split_glued_words(rosh, rif, comm, shas_counts(root))} מילים דבוקות שהופרדו (שלאהפילה: שלא הפילה)")
    # (a passage of the Rif whose words are strewn with quotation marks in the middle,
    # "דמ"אן דאיפ"סיקא רג"ליה": marks of the source's, not abbreviations; left out)
    for p_ in rif:
        odd = [t for t in p_["tokens"] if re.search(r'[א-ת]"[א-ת]{2,}', t[0])]
        if len(odd) >= 5:
            for t in p_["tokens"]:
                letters = re.sub(r"[^א-ת]", "", t[0])
                if '"' in t[0] and (len(letters) >= 4 or not expand(t[0])):
                    t[0] = t[0].replace('"', "")
    if comm and comm[0]["tokens"] and norm(comm[0]["tokens"][0][0]) == "רנ":
        # the title at the head of the commentary ("ר"ן מגילה")
        k = 1 + len(m.split())
        if [norm(w) for w, *_ in comm[0]["tokens"][1:k]] == [norm(w) for w in m.split()]:
            comm[0]["tokens"] = comm[0]["tokens"][k:]
        else:
            comm[0]["tokens"] = comm[0]["tokens"][1:]
    # the commentary's own heads of perakim ("פרק ראשון"): the page's head says it
    ords = {norm(w) for w in ORDINALS}
    for e in comm:
        t = e["tokens"]
        # (פרק אחד עשר, שנים עשר ...: its two words as one)
        if len(t) >= 3 and norm(t[0][0]) == "פרק" and norm(t[2][0]) == "עשר" and norm(t[1][0]) in \
                {norm(w.split()[0]) for w in ORDINALS if w.endswith(" עשר")} | {"אחד", "שנימ"}:
            e["tokens"] = t[3:]
        elif len(t) >= 2 and norm(t[0][0]) == "פרק" and norm(t[1][0]) in ords:
            k = 2
            while k < len(t) and norm(t[k][0]) in ords | {"ואחד", "עשר", "ושנים"}:
                k += 1
            e["tokens"] = t[k:]
    comm = [e for e in comm if e["tokens"]]
    if comm:
        link_comm(comm, rif)
    mark_labels([t for x in rosh for t in x["paras"]])
    mark_labels([p["tokens"] for p in rif])
    if rif:
        flat = [t for x in rosh for p in x["paras"] for t in p]
        para_of = [k for k, p in enumerate(p for x in rosh for p in x["paras"]) for _ in p]
        rflat = [t for p in rif for t in p["tokens"]]
        here = []
        n = mark_aligned(flat, rflat, loose_words=True, fill=(3, 5), found=here)
        n += bridge_quotes(flat, rflat, here, para_of)
        if found is not None:
            found.extend(here)
        report.append(f"ברא\"ש הודגשו {n} מילים מהרי\"ף")
    GENTILE[0] = False
    if comm:
        # the commentary's own dibbur hamatchil in plain type (as in the Oz Vehadar Rif);
        # bold is what it takes from Rashi on the Gemara of the place
        for e in comm:
            e["dh_len"] = 0
            for t in e["tokens"]:
                if t[1] is True:
                    t[1] = "dh"
                    e["dh_len"] += 1
        report.append(f"ב{s['comm_name']} {extend_dibburim(comm, rif)} מילים שהושלמו לדיבור המתחיל")
        if s["rashi"] and s["gemara"]:
            rashi = parse_rashi(read(s["rashi"][0]))
            if s.get("rashbam"):
                # the Rashbam on the amudim Rashi has not
                have = {x["amud"] for x in rashi}
                for x in parse_rashi(read(s["rashbam"])):
                    if x["amud"] not in have:
                        x["id"] = len(rashi)
                        rashi.append(x)
            gl = read(s["gemara"][0])
            # (every dibbur of Rashi on the masechet, with his words: for a stretch of the
            # commentary that is a dibbur of his alone, wherever it is)
            all_rashi = [(list(x["dh"]), list(x["words"])) for x in rashi]
            amudim = passage_amudim(rif, gl)
            # (where the Gemara alignment goes far from the Rif's own marks, "(דף מא.)", the
            # Rif's marks are right: the passage is on the amud its marks say)
            own = rif_own_amudim(rif)
            aligned = list(amudim)
            fixed_ = 0
            for j in range(len(rif)):
                if own[j] is not None and (amudim[j] is None or abs(amudim[j] - own[j]) > 4):
                    amudim[j] = own[j]
                    fixed_ += 1
            report.append(f"ברי\"ף {fixed_} קטעים שדף הגמרא שלהם תוקן לפי סימני הרי\"ף")
            gtoks, gamud = parse_gemara(gl)
            # each passage of the Rif: the amud of the Gemara it is on (for the page's head)
            label = dict(gamud)
            for j, p in enumerate(rif):
                p["amud"], p["amud_n"] = label.get(amudim[j]), amudim[j]
            g, gsrc_ = lseq(gtoks, gentile=False)
            gem = {tuple(g[k:k + 3]) for k in range(len(g) - 2)}
            GEM_GRAMS.clear()
            GEM_GRAMS.update(gem)
            # (each word of the Gemara's amud, and a two-word index, to find an entry's dibbur)
            GSq = [stem2(w) for w in g]
            gpos_amud = [gamud[gsrc_[k]][0] for k in range(len(g))]
            g_bi = {}
            for k in range(len(GSq) - 1):
                g_bi.setdefault((GSq[k], GSq[k + 1]), []).append(k)
            # the commonest words of the commentary: a match of them alone is no quotation
            freq = {}
            for e in comm:
                for w in lseq(e["tokens"])[0]:
                    w = stem(w)
                    freq[w] = freq.get(w, 0) + 1
            weak = frozenset(sorted(freq, key=freq.get, reverse=True)[:120])
            # the subject of each passage of the Rif: the stretch of the Gemara it brings,
            # from where the passage before it ends to where the one after it starts (the
            # lines the Rif leaves out between them are on its subject too). A comment of
            # Rashi is on the same subject when its dibbur hamatchil is in that stretch, or
            # is the commentary's own dibbur there; Rashi on other lines of the same daf is
            # another subject.
            G_, gsrc_ = lseq(gtoks)
            GS = [stem2(w) for w in G_]
            gam = [gamud[gsrc_[q]][0] for q in range(len(G_))]
            tri = {}
            for q in range(len(GS) - 2):
                tri.setdefault((GS[q], GS[q + 1], GS[q + 2]), []).append(q)
            spans = []
            for j, p in enumerate(rif):
                R_ = [stem2(w) for w in lseq(p["tokens"])[0]]
                at = amudim[j]
                pos = sorted(q for k in range(len(R_) - 2) for q in tri.get((R_[k], R_[k + 1], R_[k + 2]), ())
                             if at is None or abs(gam[q] - at) <= 3)
                if len(pos) < 3:
                    spans.append(None)
                    continue
                cut = len(pos) // 10
                spans.append((pos[cut], pos[len(pos) - 1 - cut]))
            region = []
            for j, sp in enumerate(spans):
                if sp is None:
                    region.append(None)
                    continue
                prev = next((spans[k][1] for k in range(j - 1, max(-1, j - 4), -1) if spans[k]), sp[0] - 300)
                nxt = next((spans[k][0] for k in range(j + 1, min(len(spans), j + 4)) if spans[k]), sp[1] + 300)
                region.append((min(sp[0], max(prev, sp[0] - 600)) - 30, max(sp[1], min(nxt, sp[1] + 600)) + 30))
            bi = {}
            for q in range(len(GS) - 1):
                bi.setdefault((GS[q], GS[q + 1]), []).append(q)
            one = {}
            for q, w in enumerate(GS):
                one.setdefault(w, []).append(q)
            comm_dh = {}
            for e in comm:
                if e.get("para") is not None:
                    comm_dh.setdefault(e["para"], set()).update(
                        stem2(w) for w in lseq([t for t in e["tokens"] if t[1] == "dh"])[0])

            def rashi_at(x):
                d = [stem2(w) for w in x["dh"]]
                cand = bi.get((d[0], d[1]), []) if len(d) >= 2 else one.get(d[0], []) if d else []
                return [q for q in cand if abs(gam[q] - x["amud"]) <= 1]

            def on_subject(x, j):
                d = {stem2(w) for w in x["dh"] if len(w) >= 3}
                if d and d <= comm_dh.get(j, set()):
                    return True
                if region[j] is None:
                    return True
                where = rashi_at(x)
                if not where:
                    return True
                return any(region[j][0] <= q <= region[j][1] for q in where)
            SUBJECT = os.environ.get("RASHI_SUBJECT", "1") == "1"
            rashi5 = {}
            for x in rashi:
                xs = [stem2(w) for w in x["words"]]
                for q in range(len(xs) - 4):
                    rashi5.setdefault(tuple(xs[q:q + 5]), set()).add(x["id"])
            n = _other_n = 0
            _other_refs = other_sugyot(rif, m)
            for e in comm:
                a = amudim[e["para"]]
                # (Rashi of the amud the passage is on, by the Rif's marks and by the Gemara
                # it brings: both, where they differ)
                b = aligned[e["para"]]
                near = [x for x in rashi if (a is not None and a - 2 <= x["amud"] <= a + 2)
                        or (b is not None and b - 2 <= x["amud"] <= b + 2)]

                if SUBJECT:
                    near = [x for x in near if on_subject(x, e["para"])]
                # (and, on the subject by its place, Rashi of the amud where the entry's own dibbur is in the Gemara, and
                # the Rashi whose dibbur is the entry's: the first entry of the masechet, on
                # ב., where its passage is reckoned on ד.)
                if a is not None:
                    dhw = [stem2(w) for w in dh_words(e)]
                    if len(dhw) >= 2:
                        places = set()
                        for o in range(0, max(1, len(dhw) - 1)):
                            want = dhw[o:o + 4]
                            if len(want) < 2:
                                break
                            places = {gpos_amud[q] for q in g_bi.get(tuple(want[:2]), ())
                                      if abs(gpos_amud[q] - a) <= 6 and GSq[q:q + len(want)] == want}
                            if places:
                                break
                        have_ids = {x["id"] for x in near}
                        for x in rashi:
                            if x["id"] in have_ids:
                                continue
                            xd = [stem2(w) for w in x["dh"]]
                            if any(abs(x["amud"] - c) <= 1 for c in places) or \
                                    (len(xd) >= 2 and abs(x["amud"] - a) <= 6 and
                                     any(dhw[o:o + len(xd)] == xd for o in range(len(dhw) - len(xd) + 1))):
                                near.append(x)
                                have_ids.add(x["id"])
                # (and any comment of Rashi within eight amudim that has five words in a row of
                # the entry's: the commentator copying Rashi, "אמו. אנוסת אביו שנשאה אחיו מאביו
                # אחרי כן ומת בלא בנים" for Rashi's on "אמו אנוסת אביו")
                if a is not None or b is not None:
                    es = [stem2(w) for w in lseq(e["tokens"][e.get("dh_len", 0):])[0]]
                    have_ids = {x["id"] for x in near}
                    for q in range(len(es) - 4):
                        for rid in rashi5.get(tuple(es[q:q + 5]), ()):
                            x = rashi[rid]
                            if rid not in have_ids and any(c is not None and abs(x["amud"] - c) <= 8 for c in (a, b)):
                                near.append(x)
                                have_ids.add(rid)
                # (where the Rif brings a sugya of another masechet, the commentator explains it in the
                # words of Rashi there: Rashi's wording in its context, as the user approved)
                _o = other_rashi(root, m, rif, e, _other_refs)
                if _o:
                    near = near + _o
                    _other_n += 1
                e["why"] = [] if a is not None else None     # None: no Gemara of ours, Rashi not looked at
                e["near"] = near
                e["rashi_seqs"] = [[stem2(w) for w in x["dh"]] + [None] + [stem2(w) for w in x["words"]] for x in near]
                e["rashi_loose"] = [list(x["dh"]) + [None] + list(x["words"]) for x in near]
                e["rashi_all"] = all_rashi
                # (the context: Rashi's comment on the dibbur the commentator explains -- its
                # dibbur the entry's -- and the comments next to it in Rashi, the sugya around it)
                ctx = set()
                dhw_ = [stem2(w) for w in dh_words(e)]
                if len(dhw_) >= 1:
                    for x in near:
                        xd = [stem2(w) for w in x["dh"]]
                        if not xd or isinstance(x["id"], str):      # (another masechet's)
                            continue
                        L = min(len(xd), len(dhw_), 3)
                        if L >= 2 and (xd[:L] == dhw_[:L] or any(dhw_[o:o + L] == xd[:L] for o in range(len(dhw_) - L + 1))) \
                                or (L == 1 and xd[0] == dhw_[0] and len(xd[0]) >= 3):
                            ctx.update(range(x["id"] - 3, x["id"] + 4))
                e["rashi_ctx"] = [(list(rashi[i]["dh"]), list(rashi[i]["words"])) for i in sorted(ctx) if 0 <= i < len(rashi)] + \
                    [(list(x["dh"]), list(x["words"])) for x in _o]
                n += mark_rashi_through_refs(e, near, gem, weak)
            report.append(f"ב{s['comm_name']} הודגשו {n} מילים מרש\"י")
            report.append(f"ב{s['comm_name']} {_other_n} דיבורים על סוגיה שהרי\"ף מביא ממסכת אחרת הושוו לרש\"י של אותה מסכת")
            # (a stretch with no saying of Rashi like it near the place, about the same daf
            # as the passage, is the commentator's: plain, as the user decided; Rashi on
            # another daf is another subject, as the Rif's parallel for the Rosh)
            grams_of = {}
            for r in rashi + [x for v in _RASHI_OF.values() for x in v]:
                R_ = [stem2(x) for x in r["words"]] + [None] + [stem2(x) for x in r["dh"]]
                grams_of[r["id"]] = {tuple(R_[q:q + 3]) for q in range(len(R_) - 2)}
            nr = 0
            for e in comm:
                nears = [grams_of[r["id"]] for r in e.pop("near", [])]
                allr = set().union(*nears)
                toks = e["tokens"]
                k = e.get("dh_len", 0)
                while k < len(toks) and toks[k][1] in ("rashi", True, "dh"):
                    k += 1
                while k < len(toks):
                    if toks[k][1] != "rashi":
                        k += 1
                        continue
                    a = k
                    while k < len(toks) and toks[k][1] == "rashi":
                        k += 1
                    W = [stem2(x) for x in lseq(rif_words_only(toks[a:k]))[0]]
                    gs = [tuple(W[q:q + 3]) for q in range(len(W) - 2)]
                    # (and where the closest comment of Rashi on the subject has less than a
                    # third of it, it is the commentator's words: plain unless the user
                    # decided otherwise, as the user decided)
                    best = max((sum(g in r_ for g in gs) for r_ in nears), default=0)
                    if gs and (not any(g in allr for g in gs) or best < 0.35 * len(gs)):
                        for q in range(a, k):
                            toks[q] = [toks[q][0], False] + list(toks[q][2:])
                            nr += 1
            report.append(f"ב{s['comm_name']} {nr} מילים בלי רש\"י מקביל (לא מודגשות)")
            # (a stretch most of which is the Gemara's own words, which Rashi brings too:
            # the commentator quoting the Gemara, not Rashi's wording)
            gq = 0
            for e in comm:
                toks = e["tokens"]
                k = 0
                while k < len(toks):
                    if toks[k][1] != "rashi":
                        k += 1
                        continue
                    a = k
                    while k < len(toks) and toks[k][1] == "rashi":
                        k += 1
                    if a < e.get("dh_len", 0) + 1:
                        continue
                    W = lseq(rif_words_only(toks[a:k]))[0]
                    gs = [tuple(W[q:q + 3]) for q in range(len(W) - 2)]
                    if not GEMARA_IN_RASHI and len(gs) >= 2 and sum(x in gem for x in gs) >= 0.75 * len(gs):
                        for q in range(a, k):
                            toks[q] = [toks[q][0], False] + list(toks[q][2:])
                            gq += 1
            report.append(f"ב{s['comm_name']} {gq} מילים שהן לשון הגמרא ולא לשון רש\"י")
            report.append(f"ב{s['comm_name']} {comm_gemara_marks(comm, amudim, gtoks, gamud)} סימני דפי הגמרא")
        report.append(f"ב{s['comm_name']} {mishna_openers(comm, rif)} פתיחות של משנה")
    GENTILE[0] = True
    for x in rosh:
        for p in x["paras"]:
            plain_refs(p)
    for e in comm:
        plain_refs(e["tokens"])
    return rosh, rif, comm, s["comm_name"], report


def day_starts(rosh, rif, comm, ndays, al):
    """Where each day begins: (siman index, passage index) pairs, the Rosh at the start of a
    siman and the Rif at the start of a passage, both about the same place; the days as
    even as they can be (first_starts, then balance_days)."""
    starts = first_starts(rosh, rif, comm, ndays, al)
    return balance_days(starts, rosh, rif, comm, al)


def day_amounts(starts, rw_cum, rif_cum, nrif):
    """The words of each day: the Rosh from its siman to the next day's, the Rif (with the
    commentary) from its passage to the next day's marker in the Rif's own order."""
    ks = [k for k, _ in starts] + [len(rw_cum) - 1]
    js = sorted(j for _, j in starts)
    nxt = {a: b for a, b in zip(js, js[1:] + [nrif])}
    return [rw_cum[ks[d + 1]] - rw_cum[ks[d]] + (rif_cum[nxt[j]] - rif_cum[j] if nrif else 0)
            for d, (_, j) in enumerate(starts)]


def balance_days(starts, rosh, rif, comm, al, reach=10, rif_reach=(-1, 4)):
    """Make the days as even as they can be: each day's start moved a few simanim (and its
    passage in the Rif a passage or two from the siman's own, or anywhere in Rif that has
    nothing in the Rosh before the siman's) while that makes the largest
    day's distance from the mean smaller, or (the largest the same) all of them together."""
    if len(starts) < 2:
        return starts
    rw = [sum(len(p) for p in s["paras"]) for s in rosh]
    fw = [len(p["tokens"]) for p in rif]
    for e in comm:
        fw[e["para"]] += len(e["tokens"])
    rw_cum, rif_cum = [0], [0]
    for x in rw:
        rw_cum.append(rw_cum[-1] + x)
    for x in fw:
        rif_cum.append(rif_cum[-1] + x)
    nrif = len(rif)
    mean = (rw_cum[-1] + rif_cum[-1]) / len(starts)

    def cost(st):
        a = day_amounts(st, rw_cum, rif_cum, nrif)
        dev = [abs(x - mean) / mean for x in a]
        return (round(max(dev), 4), sum(d * d for d in dev))

    def options(d, st):
        lo = st[d - 1][0] + 1
        hi = (st[d + 1][0] - 1) if d + 1 < len(st) else len(rosh) - 1
        k0 = st[d][0]
        taken = {j for i, (_, j) in enumerate(st) if i != d}
        for k in range(max(lo, k0 - reach), min(hi, k0 + reach) + 1):
            if not nrif:
                yield (k, 0)
                continue
            # about the siman's place in the Rif: between the places of the simanim a few
            # before and after it (where the Rosh is short against the Rif, its simanim are
            # far apart there); or, where the passages before it are Rif the Rosh has
            # nothing against (Shevuot: the Rif's first perakim), any of them
            near = [al[i] for i in range(max(0, k - 3), min(len(al), k + 4)) if abs(al[i] - al[k]) <= 40]
            below = [a for a in al if a < al[k]]
            lo_j = min(min(near) + rif_reach[0], (max(below) + 1) if below else 1)
            hi_j = max(near) + rif_reach[1]
            # in the order of the days, unless the Rif goes back here (perakim in another order)
            pj, pk = st[d - 1][1], st[d - 1][0]
            if al[k] >= al[pk] - 6:
                lo_j = max(lo_j, pj + 1)
            if pj < min(al):
                # the day before begins in the Rif before anything of the Rosh: this one may
                # too (that stretch shared among the first days)
                lo_j = min(lo_j, pj + 1)
            if d + 1 < len(st) and al[st[d + 1][0]] >= al[k] - 6:
                hi_j = min(hi_j, st[d + 1][1] - 1)
            for j in range(max(1, lo_j, al[k] - 80), hi_j + 1):
                if 0 < j < nrif and j not in taken:
                    yield (k, j)

    st, best = list(starts), cost(starts)
    for _ in range(60):
        better = False
        for d in range(1, len(st)):
            for o in options(d, st):
                if o == st[d]:
                    continue
                trial = st[:d] + [o] + st[d + 1:]
                c = cost(trial)
                if c < best:
                    st, best, better = trial, c, True
        if better:
            continue
        # stuck: two neighbouring starts moved together, around the day furthest from the
        # mean (making one day smaller makes the next one larger)
        a = day_amounts(st, rw_cum, rif_cum, nrif)
        worst = max(range(len(a)), key=lambda i: abs(a[i] - mean))
        for d in {x for x in (worst - 1, worst, worst + 1, worst + 2) if 1 <= x < len(st) - 1}:
            for o in list(options(d, st)):
                t1 = st[:d] + [o] + st[d + 1:]
                for o2 in options(d + 1, t1):
                    trial = t1[:d + 1] + [o2] + t1[d + 2:]
                    c = cost(trial)
                    if c < best:
                        st, best, better = trial, c, True
        if not better:
            break
    return st


def first_starts(rosh, rif, comm, ndays, al):
    """A first division into days: each day's start the siman nearest to where its share of
    the masechet begins."""
    rw = [sum(len(p) for p in s["paras"]) for s in rosh]
    fw = [len(p["tokens"]) for p in rif]
    cw = [0] * len(rif)
    for e in comm:
        cw[e["para"]] += len(e["tokens"])
    total = sum(rw) + sum(fw) + sum(cw)
    cum_r = [0]
    for x in rw:
        cum_r.append(cum_r[-1] + x)
    # the Rif's share of each siman: its passages up to where the next siman's (in the
    # Rif's order) begin; so the days follow the Rosh even where the Rif has the perakim
    # in another order
    share = [0] * len(rosh)
    if rif:
        firsts = sorted(set(al))
        nxt = {a: b for a, b in zip(firsts, firsts[1:] + [len(rif)])}
        owner = {}
        for k, j in enumerate(al):
            owner.setdefault(j, k)
        for j, k in owner.items():
            share[k] = sum(fw[x] + cw[x] for x in range(j, nxt[j]))
    cum_f = [0]
    for x in share:
        cum_f.append(cum_f[-1] + x)
    starts, used = [(0, 0)], {al[0] if rif else 0}
    for d in range(1, ndays):
        target = total * d / ndays
        best = None
        # leave a siman for each day that comes after this one
        for k in range(starts[-1][0] + 1, len(rosh) - (ndays - 1 - d)):
            j = al[k] if rif else 0
            if rif and (j in used or j == al[k - 1]):
                # the Rif's passage of the siman is taken: the next one that is not (the
                # day then begins in the Rif a passage later)
                j = next((x for x in range(al[k] + 1, len(rif)) if x not in used), None)
                if j is None:
                    continue
            w = cum_r[k] + cum_f[k]
            if best is None or abs(w - target) < abs(best[0] - target):
                best = (w, k, j)
        if best is None:
            break
        starts.append((best[1], best[2]))
        used.add(best[2])
    return starts


def unnest_refs(lists):
    """A reference set apart inside a longer one ("(פאה פ"ג משנה ז ועי' (ב"ב קלב.)"): one pair
    of brackets round the whole, all of it a reference. -> how many."""
    n = 0
    for toks in lists:
        start = None
        for k, t in enumerate(toks):
            w = str(t[0])
            if w.startswith("(") and ")" not in w or w.startswith("(") and start is not None:
                if start is not None and k - start <= 12:
                    e = next((q for q in range(k, min(len(toks), k + 6)) if ")" in str(toks[q][0])), None)
                    if e is not None and str(toks[e][0]).count(")") == 1 and \
                            next((str(x[0]) for x in toks[e + 1:e + 60] if re.search("[()]", str(x[0]))), "(").count("("):
                        t[0] = w[1:]
                        for x in toks[start:e + 1]:
                            x[1] = "src"
                        n += 1
                start = k if ")" not in w else None
            elif ")" in w:
                start = None
    return n


def named_refs(seqs, masechet):
    """A reference whose masechet the text itself names just before it ("בפ"ק דיומא דף יט:",
    "בסוטה פ"ז דף מב."): only the daf in the brackets, "בפ"ק דיומא (יט:)" -- not (לקמן יט:), as
    if it were of this masechet, and not another masechet's name. Between the name and the
    reference only words of a perek ("פ"ז", "פרק השואל", "התם") may stand; one pair of words
    said twice ("(לקמן לקמן ק.)"): once. -> what was changed."""
    alias = {'ר"ה': "ראש השנה", 'יו"ט': "ביצה", 'י"ט': "ביצה", "יום טוב": "ביצה", 'ע"ז': "עבודה זרה", 'ב"ק': "בבא קמא",
             'ב"ב': "בבא בתרא", 'מו"ק': "מועד קטן", 'מ"ק': "מועד קטן", "מגלה": "מגילה", "תעניות": "תענית",
             "תעניתא": "תענית", "קדושין": "קידושין", "נידה": "נדה", "עכו\"ם": "עבודה זרה", 'ב"מ': "בבא מציעא",
             'בב"מ': "בבא מציעא", "מציעא": "בבא מציעא", "גטין": "גיטין", "ערובין": "עירובין", "סנהד'": "סנהדרין",
             "סנהדרי'": "סנהדרין", "יבמו'": "יבמות", "כתובו'": "כתובות", "קידושי'": "קידושין", "קדושי'": "קידושין",
             "משקין": "מועד קטן"}
    # (one word after "פ\"ק ד": "דבתרא", "דקמא" are masechtot only there, not "בפרק בתרא")
    ONLY_D = {"בתרא": "בבא בתרא", "קמא": "בבא קמא"}
    q_ = lambda w: re.sub(r"[^א-ת\"' ]", "", str(w).replace("״", '"').replace("׳", "'"))
    names = [(n.split(), n) for n in LAST_DAF] + [(a.split(), n) for a, n in alias.items() if n in LAST_DAF]
    names.sort(key=lambda x: -len(x[0]))
    PEREK = re.compile(r"^(ב?פרק|ב?פ'|ב?פ\"[א-ת]|ב?פ[א-ת]?\"[א-ת]|קמא|בתרא|ב?שילהי|ב?שלהי|ב?ריש|ב?סוף|התם|שם|ראשון|שני|שלישי|[א-ט]')$")
    out = []

    def named(toks, k):
        before = [i for i in range(max(0, k - 5), k)]
        for a in reversed(before):
            if toks[a][1] in ("src", "gem", "star"):
                return None
            w1 = q_(toks[a][0])
            if a + 1 == k and w1[:1] == "ד" and w1[1:] in ONLY_D and re.match(r"^ב?(פ\"[א-ת]|פ[א-ת]?\"[א-ת]|ריש|סוף|שלהי)$", q_(toks[a - 1][0]) if a else ""):
                return ONLY_D[w1[1:]], [], "ד"
            for ws, nm in names:
                got = [q_(t[0]) for t in toks[a:a + len(ws)]]
                if len(got) < len(ws) or a + len(ws) > k:
                    continue
                bare = got == ws
                # (every length of the prefix: "דכתובות" is ד + כתובות, not דכ + תובות)
                m = None if bare else next((x for x in (re.match(r"^([ובדמלשכה]{%d})(.+)$" % n, got[0]) for n in (1, 2, 3))
                                            if x and [x.group(2)] + got[1:] == ws), None)
                if not (bare or m):
                    continue
                if nm == "מועד קטן" and ws == ["משקין"] and q_(toks[a - 1][0] if a else "") not in ("מסכת", "במסכת", "דמסכת"):
                    continue
                if any(re.search(r"[.:]$", str(t[0])) for t in toks[a:k]):
                    return None         # (a new sentence)
                rest = [q_(t[0]) for t in toks[a + len(ws):k]]
                ok = not rest or all(PEREK.match(w) for w in rest) or \
                    (re.match(r"^ב?(פרק|פ')$", rest[0]) and len(rest) <= 3)
                pre = q_(toks[a - 1][0]) if a else ""
                if bare and pre not in ("מסכת", "במסכת", "מס'", "במס'", "דמס'", "דמסכת") and rest and not PEREK.match(rest[0]):
                    ok = False
                return (nm, rest, m.group(1) if m else "") if ok else None
        return None

    for toks in seqs:
        for k, t in enumerate(toks):
            if t[1] != "src":
                continue
            was = str(t[0])
            w = re.sub(r"\((לקמן|לעיל) (?:לקמן|לעיל) ", r"(\1 ", was)
            m = re.match(r"\((.+?) ([א-ת]{1,4}[.:])\)(.*)$", w)
            nm = named(toks, k) if m else None
            if nm:
                nm, rest, pre = nm
                here, n = m.group(1), gem_daf(m.group(2))
                other = {"נידה": "נדה", "קדושין": "קידושין", "ערובין": "עירובין"}.get(here, alias.get(here, here))
                # (another masechet's name: wrong only after "בחולין", "דיו\"ט" -- not "בכל יומא
                # ויומא (ערכין י:)" -- or where that masechet has no such daf)
                wrong = here in ("לקמן", "לעיל") or (other in LAST_DAF and other != nm and n is not None and (
                    re.search("[בד]", pre) or n > gem_daf(LAST_DAF[other] + ":")))
                if wrong and nm != masechet and n is not None and n <= gem_daf(LAST_DAF[nm] + ":"):
                    w = f"({nm + ' ' if rest else ''}{m.group(2)}){m.group(3)}"
            if w != was:
                t[0] = w
                out.append(" ".join(str(x[0]) for x in toks[max(0, k - 4):k]) + f" {was} -> {w}")
    return out


_SHAS_PAIRS = None


def shas_pairs(root):
    """{(two adjacent loose words): {(masechet, amud)}} of all the Gemara in the library."""
    global _SHAS_PAIRS
    if _SHAS_PAIRS is None:
        _SHAS_PAIRS = {}
        for d, _, files in os.walk(root):
            if "תלמוד בבלי" not in d or "על" in os.path.basename(d).split():
                continue
            for f in files:
                n = f[:-4]
                if not f.endswith(".txt") or n not in LAST_DAF:
                    continue
                am, last = None, None
                for l in open(os.path.join(d, f), encoding="utf-8"):
                    h = re.match(r"\s*<h\d>\s*(דף .*?)</h\d>", l)
                    if h:
                        am = gem_daf(h.group(1))
                        continue
                    for w in re.sub(r"<[^>]*>|\([^)]*\)", "", l).split():
                        w = pair_word(w)
                        if w:
                            if last:
                                _SHAS_PAIRS.setdefault((last, w), set()).add((n, am))
                            last = w
    return _SHAS_PAIRS


def pair_word(w):
    w = norm(w)
    return re.sub(r"[ויא]", "", w)[:7] if len(w) > 2 else w


def ref_masechet(rosh, rif, comm, masechet, root):
    """The masechet of a reference by the words of the Gemara: "בפרק התקבל (לעיל סה.)" in
    Yevamot is Gittin, "פרק האשה שלום (פסחים קיד:)" Yevamot -- the words beside the reference
    stand on that amud of another masechet and not of the one it names. Only the same amud
    number, only for (לעיל / לקמן / a masechet's name / שם); where the text names no masechet
    and the brackets neither, nothing is claimed. Also the odd forms ("(לעיל שם מח:)",
    "(לעיל כתובות נב:)", "(בגיטין ו:)", "(לעיל בגמרא לא:)"). -> what was changed."""
    pairs = shas_pairs(root)
    alias = {'ב"ק': "בבא קמא", 'ב"מ': "בבא מציעא", 'ב"ב': "בבא בתרא", 'ר"ה': "ראש השנה", 'מו"ק': "מועד קטן",
             'ע"ז': "עבודה זרה", "קדושין": "קידושין", "נידה": "נדה", "ערובין": "עירובין", "מגלה": "מגילה", "גטין": "גיטין"}
    out = []

    def score(ws):
        sc = {}
        for a, b in zip(ws, ws[1:]):
            hits = pairs.get((a, b), ())
            if hits and len(hits) <= 400:
                v = min(3.0, 12 / len(hits) + .3) if len(hits) < 60 else .15
                for h in hits:
                    sc[h] = sc.get(h, 0) + v
        return sc

    amud = lambda ts, h: next((gem_daf(str(t[0]).strip("[]")) for t in ts[::-1] if t[1] == "gem"), None) or h
    seqs, at, h = [], [], None
    for p in rif or []:
        seqs.append((p["tokens"], h))
        h = amud(p["tokens"], h)
        at.append(h)
    for e in comm or []:
        j = e.get("para")
        seqs.append((e["tokens"], at[j] if j is not None and j < len(at) else None))
    h = None
    for x in rosh:
        for p in x["paras"]:
            seqs.append((p, h))
            h = amud(p, h)
    for toks, here in seqs:
        for k, t in enumerate(toks):
            if t[1] == "gem":
                here = gem_daf(str(t[0]).strip("[]")) or here
                continue
            if t[1] != "src":
                continue
            was = w = str(t[0])
            m = re.match(r"\((.*?)\s*([א-ת]{1,4}[.:])((?: (?:ודף )?[א-ת]{1,4}[.:])*)\)(.*)$", w)
            if not m:
                continue
            place, lab, more, tail = m.groups()
            # the odd forms
            p2 = re.sub(r"^(?:לעיל|לקמן) (?=(?:כן הוא|הכל|עי'|מימר|בגמ|גמ'))", "", place)
            p2 = re.sub(r"^גמ'$", "בגמ'", p2)
            p2 = re.sub(r"^(לעיל|לקמן) (?:כאן|מכילתין|%s)$" % re.escape(masechet), r"\1", p2)
            p2 = "" if p2 == "כאן" else p2
            q = re.match(r"^ב(.+)$", p2)
            if q and (q.group(1) in LAST_DAF or q.group(1) in alias) and p2 not in LAST_DAF:
                p2 = q.group(1)
            if p2 in ("קדושין", "נידה", "ערובין", "גטין"):
                p2 = alias[p2]
            rel = p2 in ("לעיל", "לקמן", "לעיל שם", "לקמן שם")
            name = masechet if rel else alias.get(p2, p2)
            am = gem_daf(lab)
            words = lambda ts: [x for x in (pair_word(a[0]) for a in ts if a[1] not in ("src", "gem", "star")) if x]
            if (rel or name in LAST_DAF) and am is not None and not more:
                sc = score(words(toks[k + 1:k + 18]))
                for h, v in score(words(toks[max(0, k - 14):k])).items():
                    sc[h] = sc.get(h, 0) + v
                mine = max(sc.get((name, am + d), 0) for d in (-1, 0, 1))
                best = max(((v, n) for (n, a), v in sc.items() if a == am and n != name), default=(0, ""))
                by = perek_named([list(a[:2]) for a in toks[max(0, k - 8):k]]) or set()
                new = None
                if best[0] >= 4.5 and mine < best[0] * .4:
                    new = best[1]
                elif best[0] >= 2 and mine < 1 and best[1] in by and name not in by:
                    new = best[1]
                elif rel and len(by) == 1 and masechet not in by and mine < 1 and am <= gem_daf(LAST_DAF.get(min(by), "א") + ":"):
                    new = min(by)
                if new and not (name in by and name != masechet and best[0] < 8):
                    prev = norm(str(toks[k - 1][0])) if k else ""
                    if new != masechet:
                        p2 = new
                    elif prev in ("לקמנ", "לעיל"):
                        p2 = ""
                    else:
                        p2 = "" if here in (None, am) else "לקמן" if am > here else "לעיל"
            w = f"({p2 + ' ' if p2 else ''}{lab}{more}){tail}"
            if w != was:
                t[0] = w
                out.append(" ".join(str(x[0]) for x in toks[max(0, k - 5):k]) + f" {was} -> {w} " +
                           " ".join(str(x[0]) for x in toks[k + 1:k + 6]))
    # "דבשילהי (נדרים צא.)": the name is the text's own -- "דבשילהי נדרים (צא.)"; and a
    # reference to this very amud beside its mark ("(לקמן נ:) [נ:]"): the mark alone
    OPEN = re.compile(r"^[ודבמכש]{0,3}(?:סוף|שילהי|שלהי|ריש|מסכת)$")
    for toks, _ in seqs:
        k = 1
        while k < len(toks):
            m = re.match(r"\((?:(.+?) )?([א-ת]{1,4}[.:])\)(.*)$", str(toks[k][0])) if toks[k][1] == "src" else None
            if m:
                name = m.group(1) or ""
                if k + 1 < len(toks) and toks[k + 1][1] == "gem" and name in ("", "לעיל", "לקמן", masechet) and \
                        str(toks[k + 1][0]).startswith("[" + m.group(2)):
                    out.append(f"{toks[k - 1][0]} {toks[k][0]} {toks[k + 1][0]} -> {toks[k + 1][0]}")
                    if m.group(3) and re.fullmatch(r"[.:,]+", m.group(3)) and not re.search(r"[.:]$", str(toks[k - 1][0])):
                        toks[k - 1][0] = str(toks[k - 1][0]) + m.group(3)
                    del toks[k]
                    continue
                if OPEN.match(str(toks[k - 1][0])) and (name in LAST_DAF or name in alias) and toks[k - 1][1] in (True, False, "rashi"):
                    out.append(f"{toks[k - 1][0]} {toks[k][0]} -> {name} ({m.group(2)})")
                    toks[k][0] = f"({m.group(2)}){m.group(3)}"
                    toks[k:k] = [[w, toks[k - 1][1]] for w in name.split()]
            k += 1
    return out


def refs_past_end(rosh, rif, comm, masechet):
    """A reference to a daf the masechet does not have ("(ערכין פז.)": Arachin ends at לד) was
    given that name only because it stands near it; the daf is of this masechet. Beside the amud
    the text is at: its mark ([צו:]); else (לעיל / לקמן). -> what was changed."""
    out = []

    def one(toks, here, marks):
        for k, t in enumerate(toks):
            if t[1] == "gem":
                here = gem_daf(str(t[0]).strip("[]")) or here
                continue
            q = re.match(r"\((.+?) ([א-ת]{1,4}[.:])\)(.*)$", str(t[0])) if t[1] == "src" else None
            name = q.group(1).replace("קדושין", "קידושין") if q else None
            if name not in LAST_DAF or name == masechet or masechet not in LAST_DAF:
                continue
            n = gem_daf(q.group(2))
            if n is None or n <= gem_daf(LAST_DAF[name] + ":") or n > gem_daf(LAST_DAF[masechet] + ":"):
                continue
            was = str(t[0])
            if marks and here is not None and abs(n - here) <= 2:
                t[0], t[1] = f"[{q.group(2)}]{q.group(3)}", "gem"
                here = n
            else:
                rel = "" if here is None else "לקמן " if n > here else "לעיל "
                t[0] = f"({rel}{q.group(2)}){q.group(3)}"
            out.append(f"{was} -> {t[0]}")
        return here

    at, here = [], None
    for p in rif or []:
        here = next((gem_daf(str(t[0]).strip("[]")) for t in p["tokens"][::-1] if t[1] == "gem"), None) or here
        at.append(here)
    for e in comm or []:
        j = e.get("para")
        one(e["tokens"], at[j] if j is not None and j < len(at) else None, False)
    here = None
    for x in rosh:
        for p in x["paras"]:
            here = one(p, here, True)
    return out


def whole_dibbur(comm, rif):
    """The dibbur hamatchil whole: where the source marks only its first word and it goes on
    with the Rif's own next words ("ואשת | אחי האם" for the Rif's "ואשת אחי האם"), all of them
    are the dibbur; no stop is put in (Vilna has none there). And a word after the dibbur's own
    stop is no part of it. -> the dibburim changed."""
    out = []
    for e in comm:
        toks, dl, j = e["tokens"], e.get("dh_len", 0), e.get("para")
        if not dl or j is None or dl >= len(toks):
            continue
        if dl >= 3 and re.search(r"[א-ת]{3}\.$", str(toks[dl - 2][0])) and toks[dl - 1][1] not in ("src", "gem"):
            e["dh_len"] = dl - 1
            out.append("-" + " ".join(str(t[0]) for t in toks[:dl]))
            continue
        if str(toks[dl - 1][0]).endswith((".", ":")) or toks[dl][1] != "rashi":
            continue
        ref = [loose(str(t[0])) for p in rif[max(0, j - 1):j + 2] for t in p["tokens"] if t[1] not in ("gem", "src")]
        near = lambda a, b: a == b or re.sub("[וי]", "", a) == re.sub("[וי]", "", b) != ""
        dh = [loose(str(t[0])) for t in toks[:dl] if norm(str(t[0])) not in SKIP_DH and t[1] not in ("gem", "src")]
        if not dh:
            continue
        best = 0
        for q in range(len(ref) - len(dh)):
            if ref[q:q + len(dh)] == dh:
                x = 0
                while (dl + x < len(toks) and x < 5 and q + len(dh) + x < len(ref) and toks[dl + x][1] == "rashi"
                       and near(ref[q + len(dh) + x], loose(str(toks[dl + x][0])))):
                    x += 1
                    if str(toks[dl + x - 1][0]).endswith((".", ":")):
                        break
                best = max(best, x)
        if best and len(dh) + best >= 3:
            e["dh_len"] = dl + best
            for t in toks[:dl + best]:      # (printed by their mark: all of them the dibbur)
                if t[1] is False:
                    t[1] = "dh"
            out.append(" ".join(str(t[0]) for t in toks[:dl + best]))
    # only the first word marked, and the commentary goes on with the Rif's words ("של | מנה
    # נוטלת חמשים ובגמ' פריך"): all of them, to where it leaves the Rif
    sk = lambda w: re.sub("[וי]", "", loose(str(w)))
    for e in comm:
        toks, dl, j = e["tokens"], e.get("dh_len", 0), e.get("para")
        if not dl or j is None or dl >= len(toks) or re.search(r"[.:]$", str(toks[dl - 1][0])):
            continue
        head = [t for t in toks[:dl] if t[1] not in ("gem", "src", "star") and norm(str(t[0])) not in SKIP_DH]
        if len(head) != 1 or str(head[0][0]).startswith("[") or sk(head[0][0]) in {sk(w) for w in ("ירושלמי", "סליק", "סליקו", "הדרן", "גרסינן", "גרסי'")}:
            continue
        ref = [sk(t[0]) for p in rif[max(0, j - 1):j + 2] for t in p["tokens"] if t[1] not in ("gem", "src", "star")]
        best = 0
        for q in range(len(ref) - 1):
            x = 0
            while ref[q] == sk(head[0][0]) and dl + x < len(toks) and q + 1 + x < len(ref) and \
                    toks[dl + x][1] not in ("gem", "src", "star") and sk(toks[dl + x][0]) == ref[q + 1 + x] != "":
                x += 1
                if re.search(r"[.:]$", str(toks[dl + x - 1][0])):
                    break
            best = max(best, x)
        if best and not any(norm(str(t[0])) in ("מסכת", "סליק", "סליקא") for t in toks[dl:dl + best]):
            e["dh_len"] = dl + best
            for t in toks[:dl + best]:      # (printed by their mark: all of them the dibbur)
                if t[1] is False:
                    t[1] = "dh"
            out.append(" ".join(str(t[0]) for t in toks[:dl]) + " ‖ " + " ".join(str(t[0]) for t in toks[dl:dl + best]))
    # a dibbur of two words or more that breaks off in the middle of the Rif's words ("אמר ליה
    # חוזר | לראש פי' טעה ..."): to where the commentary leaves them (one word may differ)
    for e in comm:
        toks, dl, j = e["tokens"], e.get("dh_len", 0), e.get("para")
        if dl < 2 or j is None or dl >= len(toks) or re.search(r"[.:]$|^וכו|^וגו", str(toks[dl - 1][0])):
            continue
        ref = [loose(str(t[0])) for p in rif[max(0, j - 1):j + 2] for t in p["tokens"] if t[1] not in ("gem", "src", "star")]
        have = [loose(str(t[0])) for t in toks[:dl] if t[1] not in ("gem", "src", "star") and norm(str(t[0])) not in SKIP_DH]
        near = lambda a, b: a == b or re.sub("[וי]", "", a) == re.sub("[וי]", "", b) != ""
        if len(have) < 2:
            continue
        best = 0
        for q in range(len(ref) - 2):
            if ref[q:q + 2] != have[-2:]:
                continue
            x, y, last, miss = dl, q + 2, 0, 0
            while x < len(toks) and y < len(ref) and x - dl < 40:
                if toks[x][1] in ("gem", "src", "star"):
                    x += 1
                    continue
                w = loose(str(toks[x][0]))
                if near(w, ref[y]):
                    x, y = x + 1, y + 1
                    last = x - dl
                    if re.search(r"[.:]$", str(toks[x - 1][0])):
                        break
                elif not miss and x + 2 < len(toks) and y + 2 < len(ref) and \
                        near(loose(str(toks[x + 1][0])), ref[y + 1]) and near(loose(str(toks[x + 2][0])), ref[y + 2]):
                    miss, x, y = 1, x + 1, y + 1
                else:
                    break
            best = max(best, last)
        if best and not any(norm(str(t[0])) in ("מסכת", "סליק", "סליקא") for t in toks[dl:dl + best]):
            e["dh_len"] = dl + best
            for t in toks[:dl + best]:      # (printed by their mark: all of them the dibbur)
                if t[1] is False:
                    t[1] = "dh"
            out.append(" ".join(str(t[0]) for t in toks[:dl]) + " ‖ " + " ".join(str(t[0]) for t in toks[dl:dl + best]) +
                       " ‖ " + " ".join(str(t[0]) for t in toks[dl + best:dl + best + 2]))
    # nothing of the dibbur marked but "גמ'" or its one first word ("גמ' | הא דאפשר הא דלא אפשר
    # פירוש ...", "ר' | יהושע אומר עד ג' שעות שכן ...", "גמ' | בשבתך בביתך פרט לעוסק"): the
    # Rif's words there, as far as the commentary goes with them, to its first stop
    full = lambda w: {"ר": "רב", "רבי": "רב"}.get(norm(str(w)).replace("'", ""), sk(w))
    for e in comm:
        toks, dl, j = e["tokens"], e.get("dh_len", 0), e.get("para")
        if j is None or dl >= len(toks) or dl and re.search(r"[א-ת]{2}[.:]$", str(toks[dl - 1][0])) or \
                hadran_at(toks[:3]) is not None:
            continue
        head = [t for t in toks[:dl] if t[1] not in ("gem", "src", "star") and norm(str(t[0])) not in SKIP_DH]
        if len(head) > 1 or not dl and len(toks) < 2:
            continue
        # (the words of the comment from its head, with their places)
        mine = [(k, full(t[0])) for k, t in enumerate(toks[:dl + 45]) if t[1] not in ("gem", "src", "star")
                and not (k < dl and norm(str(t[0])) in SKIP_DH) and full(t[0])]
        end = 0
        for reach, least in ((1, 2), (4, 4)):
            if end:
                break
            ref = [full(t[0]) for p in rif[max(0, j - reach):j + reach + 1] for t in p["tokens"] if t[1] not in ("gem", "src", "star")]
            ref = [w for w in ref if w]
            for q in range(len(ref)):
                x, y, last, miss = 0, q, 0, 0
                while x < len(mine) and y < len(ref):
                    if mine[x][1] == ref[y]:
                        x, y = x + 1, y + 1
                        last = x
                        if re.search(r"[א-ת]{2}[.:]$", str(toks[mine[x - 1][0]][0])):
                            break
                    elif last and not miss and [w for _, w in mine[x + 1:x + 3]] == ref[y + 1:y + 3] and x + 2 < len(mine):
                        miss, x, y = 1, x + 1, y + 1
                    else:
                        break
                end = max(end, last)
            end = end if end >= least else 0
        if end < (3 if not dl or not head else 2) or mine[end - 1][0] < dl:
            continue
        n = mine[end - 1][0] + 1
        if n < len(toks) and re.match(r"(וכו|וגו|כו)['׳.:]", str(toks[n][0])) and not re.search(r"[א-ת]{2}[.:]$", str(toks[n - 1][0])):
            n += 1
        if any(norm(str(t[0])) in ("מסכת", "סליק", "סליקא") for t in toks[dl:n]):
            continue
        e["dh_len"] = n
        for t in toks[:n]:
            if t[1] not in ("gem", "src", "star", "label"):
                t[1] = "dh"
        out.append(" ".join(str(t[0]) for t in toks[:dl]) + " ‖ " + " ".join(str(t[0]) for t in toks[dl:n]) +
                   " ‖ " + " ".join(str(t[0]) for t in toks[n:n + 3]))
    return out


DH_END = os.path.join(os.path.dirname(__file__), "..", "data", "dh_end.txt")


def set_dibbur(e, n):
    """The dibbur hamatchil is the first n words: they are marked as it, and the words after
    them that were taken for it are Rashi's; its stop moves with it."""
    toks, dl = e["tokens"], e.get("dh_len", 0)
    fixed = ("gem", "src", "star", "label")
    for t in toks[:n]:
        if t[1] not in fixed and t[1] != "dh":
            t[1] = "dh"
    if n < dl:
        for t in toks[n:dl]:
            if t[1] not in fixed:
                t[1] = "rashi"
        if str(toks[dl - 1][0]).endswith(".") and dl < len(toks):
            toks[dl - 1][0] = str(toks[dl - 1][0])[:-1]
        if not re.search(r"[.:]$", str(toks[n - 1][0])):
            toks[n - 1][0] = str(toks[n - 1][0]) + "."
    e["dh_len"] = n


def plain_dibbur(m, comm, was):
    """Where a dibbur was lengthened over words the user decided plain ("קשיא | הלכתא אהלכתא
    ל\"ק"): it is as it was (was: the length of each before). -> those taken back."""
    out = []
    decided = plain_decided(m, "comm")
    # (and the lasting checks, tests/text_checks.txt: masechet | comm | plain | words)
    path = os.path.join(os.path.dirname(__file__), "..", "tests", "text_checks.txt")
    for line in open(path, encoding="utf-8") if os.path.exists(path) else []:
        p = [x.strip() for x in line.split("|")]
        if not line.startswith("#") and len(p) >= 4 and p[:3] == [m, "comm", "plain"]:
            decided.append([norm(w) for w in p[3].split()])
    for e, dl in zip(comm, was):
        toks, n = e["tokens"], e.get("dh_len", 0)
        if n <= dl:
            continue
        rest = [norm(str(t[0])) for t in toks[dl:dl + 25] if t[1] not in ("gem", "src")]
        if any(w and rest[:len(w)] == w[:len(rest)] for w in decided):
            out.append(" ".join(str(t[0]) for t in toks[:n]))
            for t in toks[dl:n]:
                if t[1] == "dh":
                    t[1] = False
            e["dh_len"] = dl
    return out


def dibbur_ends(m, comm, rif, rashi=None, path=DH_END):
    """Where the dibbur hamatchil ends, when the digital text marks more than it or less:
      * it runs on after its own stop ("הנערה. | קראי הכי כתיבי") -> to the stop;
      * the text took the first words of Rashi's comment into it ("פטורה אף מן החליצה." where
        Rashi has "פטורה - אף מן החליצה דיוצאה ...") and the Rif does not go on so -> the
        words after the dibbur are Rashi's opinion, in his letters;
      * what was settled reading (data/dh_end.txt: masechet | dibbur | the words after it).
    -> (changed, not found)."""
    sk = lambda w: re.sub("[וי]", "", loose(str(w)))
    fixed = ("gem", "src", "star", "label")
    out, missing = [], []
    by = {}
    for r in rashi or []:
        A, B = [sk(w) for w in r["dh"]], [sk(w) for w in r["words"]]
        if A and B:
            by.setdefault(A[0], []).append((A, B))
    show = lambda e, n: " ".join(str(t[0]) for t in e["tokens"][:n]) + " ‖ " + " ".join(str(t[0]) for t in e["tokens"][n:n + 4])
    for e in comm:
        toks, dl, j = e["tokens"], e.get("dh_len", 0), e.get("para")
        if not dl or dl > len(toks):
            continue
        st = next((k for k in range(dl - 1) if re.search(r"[א-ת]{2}['\"]?[א-ת]?\.$", str(toks[k][0])) and toks[k][1] not in fixed), None)
        if st is not None and all(t[1] != "dh" for t in toks[st + 1:dl]):
            e["dh_len"] = dl = st + 1
            out.append(show(e, dl))
        at = [k for k in range(dl) if toks[k][1] not in fixed and norm(str(toks[k][0])) not in SKIP_DH and sk(toks[k][0])]
        w = [sk(toks[k][0]) for k in at]
        if len(w) < 2 or j is None:
            continue
        ref = [sk(t[0]) for p in rif[max(0, j - 2):j + 3] for t in p["tokens"] if t[1] not in fixed]
        pairs = set(zip(ref, ref[1:]))
        for A, B in by.get(w[0], []):
            n = len(A)
            if n < len(w) and w[:n] == A and w[n:] == B[:len(w) - n] and (A[-1], B[0]) not in pairs:
                set_dibbur(e, at[n - 1] + 1)
                out.append(show(e, at[n - 1] + 1))
                break
    for line in open(path, encoding="utf-8") if os.path.exists(path) else []:
        if line.startswith("#") or line.count("|") < 2:
            continue
        mm, one, two = [x.strip() for x in line.split("|")[:3]]
        if mm != m:
            continue
        w1, w2 = [norm(x) for x in one.split()], [norm(x) for x in two.split()]
        for e in comm:
            at = [k for k, t in enumerate(e["tokens"][:len(w1) + len(w2) + 6]) if t[1] not in ("gem", "src", "star")]
            if [norm(str(e["tokens"][k][0])) for k in at[:len(w1) + len(w2)]] == w1 + w2:
                set_dibbur(e, at[len(w1) - 1] + 1)
                out.append(show(e, at[len(w1) - 1] + 1))
                break
        else:
            missing.append(line.strip())
    return out, missing


def perek_breaks(rosh, rif, al, masechet=None):
    """Where the perakim begin in the Rif (it has no headings): at the passage of the first
    siman of each perek of the Rosh, or after the Rif's own הדרן. -> ({passage: the הדרן of
    the perek before it, or None where the Rif has its own}, the last הדרן or None)."""
    if not rif or not rosh:
        return {}, None
    hadran, order = {}, []
    for i, x in enumerate(rosh):
        if x["perek"] not in order:
            order.append(x["perek"])
        for p in x["paras"]:
            if p and p[0][1] == "hadran" and p[0][0].startswith("הדרן"):
                hadran[x["perek"]] = " ".join(t[0] for t in p)
    own = {j + 1 for j, p in enumerate(rif) if hadran_at(p["tokens"]) is not None}
    # "סליק פירקא" at the head of a passage: the perek ends there (the next begins after it,
    # or in the same passage when more follows)
    slq = set()
    for j, p in enumerate(rif):
        ws = [norm(t[0]) for t in p["tokens"] if t[1] not in ("gem", "src")]
        if ws[:2] == ["סליק", "פירקא"] and not (len(ws) > 2 and ws[2].startswith("וסליק")):
            slq.add(j if len(ws) > 2 else j + 1)

    names = perakim_of(masechet)

    def fallback(start, k=None):
        # (the perek's name as it is called, from data/perakim.txt, by its number)
        if names and k is not None and 0 <= k < len(names):
            return "הדרן עלך " + names[k]
        return fallback_words(start)

    def fallback_words(start):
        # (a perek the Rosh closes with no הדרן of its own: "הדרן עלך" and the first two
        # words of the perek in the Rif, its name)
        ws = [re.sub(r"[^\u05d0-\u05ea\"']", "", t[0]) for t in rif[start]["tokens"]
              if t[1] not in ("gem", "src", "label") and not any(c in t[0] for c in "()[]") and norm(t[0]) != "דפ" and norm(t[0]) not in ("מתני", "מתניתינ", "גמ", "גמרא", "סליק", "פירקא")]
        ws = [w for w in ws if w][:2]
        return "הדרן עלך " + " ".join(ws) if ws else None
    out, last = {}, 0
    for k, name in enumerate(order[1:], 1):
        i0 = next(i for i, x in enumerate(rosh) if x["perek"] == name)
        j = al[i0]
        # the Rif's own הדרן just before it decides the place
        near = [x for x in own if j - 3 <= x <= j + 3] or [x for x in slq if j - 3 <= x <= j + 3]
        if near:
            j = min(near, key=lambda x: abs(x - j))
        if j <= last or j >= len(rif):
            continue
        out[j] = None if j in own else hadran.get(order[k - 1]) or fallback(last, k - 1)
        last = j
    end = None if hadran_at(rif[-1]["tokens"]) is not None else hadran.get(order[-1]) or fallback(last, len(order) - 1)
    return out, end


def even_out(lines):
    """Each paragraph's lines broken again as one (even_lines), so that their spaces come out
    even; the lines keep their number, places and widths."""
    run = []
    for l in lines:
        run.append(l)
        if l.last or l.align == "center":
            if len(run) >= 2 and l.align != "center":
                even_lines(run)
            run = []
    if len(run) >= 2:
        even_lines(run)


def day_split(npages, ndays):
    """The first page of each of ndays days over npages pages: the same number each day,
    or one more for the last days (they take the pages left over). A day that gets no
    page of its own (more days than pages) begins with the day before it: None."""
    if not npages or not ndays:
        return [None] * ndays
    base, extra = divmod(npages, ndays)
    out, at = [], 0
    for d in range(ndays):
        size = base + (1 if d >= ndays - extra else 0)
        out.append(at if size else None)
        at += size
    return out


def check_layout(book, rosh_pages, rif_pages):
    """What is wrong in the layout of a masechet: text beyond the bottom of the page, a
    page left with a hole at the bottom (not the last), a page of the Rif without the Rif
    (commentary only), a column of the Rosh left empty. -> [{'kind', 'page', 'detail'}]
    (page: 1-based, in the masechet's numbering)."""
    out, H = [], book.H
    for n, pg in enumerate(rosh_pages):
        for k, col in enumerate(pg["cols"]):
            bottom = max((l.y + l.h for l in col), default=0.0)
            if bottom > H + 0.5:
                out.append({"kind": "overflow", "page": n + 1, "detail": f"טור {k + 1} של הרא\"ש יוצא מהעמוד"})
            if not col and n < len(rosh_pages) - 1:
                out.append({"kind": "empty", "page": n + 1, "detail": f"טור {k + 1} של הרא\"ש ריק"})
            elif n < len(rosh_pages) - 1 and H - bottom > 3 * book.lh_rosh:
                out.append({"kind": "hole", "page": n + 1, "detail": f"חלל בתחתית טור {k + 1} של הרא\"ש"})
    off = len(rosh_pages) + (1 if rif_pages and len(rosh_pages) % 2 == 1 else 0)
    for n, pg in enumerate(rif_pages):
        last = n == len(rif_pages) - 1
        lines = list(pg["text"]) + [l for c in pg["cols"] for l in c]
        bottom = max((l.y + l.h for l in lines), default=0.0)
        if bottom > H + 0.5:
            out.append({"kind": "overflow", "page": off + n + 1, "detail": "טקסט יוצא מתחתית העמוד"})
        if not last and H - bottom > 3 * book.lh_comm:
            out.append({"kind": "hole", "page": off + n + 1, "detail": "חלל בתחתית העמוד"})
        if not pg["text"]:
            out.append({"kind": "comm_only", "page": off + n + 1, "detail": "עמוד של מפרש בלבד"})
        if lone_word(pg["text"]) and not last:
            out.append({"kind": "lone_end", "page": off + n + 1, "detail": f"הרי\"ף מסתיים במילה בודדת בשורה: {pg['text'][-1].words[0].text}"})
        # a label (גמ', מתני') never the last word of a line, cut off from the words it opens
        # (in the Rif and in the commentary)
        for col in [pg["text"][:-1]] + [c[:-1] for c in pg["cols"]]:
            for l in col:
                if len(l.words) > 1 and getattr(l.words[-1], "keep_next", False):
                    out.append({"kind": "label_end", "page": off + n + 1, "detail": "גמ'/מתני' בסוף שורה"})
        # (nor of the page)
        if not last and pg["text"] and getattr(pg["text"][-1].words[-1], "keep_next", False):
            out.append({"kind": "label_end", "page": off + n + 1, "detail": "גמ'/מתני' בסוף העמוד"})
        # no line of the Rif on a line of the commentary
        R, cw = book.W, book.wide
        boxes = [(R - l.right - l.width, R - l.right, l.y, l.y + l.h) for l in pg["text"]]
        for k, col in enumerate(pg["cols"]):
            for l in col:
                if k == 0:
                    x1, x2 = R - l.width, R
                else:
                    right = (cw - l.width) if l.width < cw - 0.5 else 0.0
                    x2 = cw - right
                    x1 = x2 - l.width
                for a1, a2, b1, b2 in boxes:
                    if a1 < x2 - 1 and x1 + 1 < a2 and b1 < l.y + l.h - 1 and l.y + 1 < b2:
                        out.append({"kind": "overlap", "page": off + n + 1, "detail": "שורת רי\"ף על שורת מפרש"})
                        break
                else:
                    continue
                break
    # each comment on the page of the words of its dibbur hamatchil in the Rif (not the
    # page facing it either, as the user asked)
    if rif_pages and book.comm and getattr(book, "c_at", None):
        spread = lambda n: (off + n + 1) // 2
        bs = [pg.get("b", 0) for pg in rif_pages]
        cs = [pg.get("cptr", 0) for pg in rif_pages]
        for k, e in enumerate(book.comm):
            at = book.c_at[k]
            c0 = e.get("c_start")
            if at is None or at < 0 or c0 is None:
                continue
            pw = bisect.bisect_right(bs, at)           # the page with Rif word at
            pc = bisect.bisect_right(cs, c0) - 1       # the page the comment begins on
            if pw >= len(rif_pages) or pc < 0:
                continue
            if pw != pc:
                out.append({"kind": "dh_page", "page": off + pc + 1, "entry": id(e),
                            "detail": f"עמ' {off + pw + 1} -> {off + pc + 1}: " + " ".join(t[0] for t in e["tokens"][:6])})
    # a comment of the commentary in its own order, away from its passage: is it printed on
    # a page that has the passage, or the page after it?
    if rif_pages and book.comm:
        first, last, c_page = {}, {}, []
        for n, pg in enumerate(rif_pages):
            for l in pg["text"]:
                for ref in getattr(l, "refs", [l.unit.ref]):
                    first.setdefault(ref, n)
                    last[ref] = n
            c_page += [n] * sum(len(l.words) for c in pg["cols"] for l in c)
        for e in book.comm:
            j = e.get("dh_at")
            if j is None or e.get("c_start", len(c_page)) >= len(c_page) or j not in first:
                continue
            pc = c_page[e["c_start"]]
            # the same opening of the book is as good: page 1 is a left-hand page, so pages
            # 2k and 2k+1 face each other
            spread = lambda n: (off + n + 1) // 2
            if not (first[j] <= pc <= last[j] + 1 or spread(pc) == spread(first[j])):
                out.append({"kind": "link", "page": off + pc + 1, "entry": id(e),
                            "detail": " ".join(t[0] for t in e["tokens"][:10])})
    # every word on the pages once, in its order: the Rosh, the Rif, the commentary
    def same(name, laid, src):
        if [id(w) for w in laid] != [id(w) for w in src]:
            lost = len({id(w) for w in src} - {id(w) for w in laid})
            twice = len(laid) - len({id(w) for w in laid})
            out.append({"kind": "words", "page": 0,
                        "detail": f"{name}: {lost} מילים חסרות, {twice} כפולות, או סדר שונה"})
    if rosh_pages:
        same("הרא\"ש", [w for pg in rosh_pages for c in pg["cols"] for l in c if l.unit.kind == "p" for w in l.words],
             [w for u in book.rosh_units_list if u.kind == "p" for w in u.words])
    if rif_pages:
        same("הרי\"ף", [w for pg in rif_pages for l in pg["text"] for w in l.words],
             [w for u in book.units for w in u.words])
        same("המפרש", [w for pg in rif_pages for c in pg["cols"] for l in c for w in l.words], book.cwords)
    return out


def prepare_masechet(root, m, fix=None):
    """The text of masechet m, ready to print, before the layout: the Rosh with the Rif's
    wording bold, the Rif, the commentary, the amud marks and references as printed.
    -> (rosh, rif, comm, comm_name, report, issues, al)."""
    found = []
    rosh, rif, comm, comm_name, report = load_masechet(root, m, found)
    al = align(rosh, rif) if rif and rosh else [0] * len(rosh)
    if comm and rif:
        report.append(f"ב{comm_name} {rashi_not_rif(comm, rif)} מילים שהן לשון הרי\"ף ולא לשון רש\"י")
    if rif and rosh:
        report.append(f"ברא\"ש {complete_sentences(rosh, rif, al)} מילים בהשלמת משפטים")
        report.append(f"ברא\"ש {drop_requotes(rosh, rif, al)} מילים בציטוט שחוזר בדברי הרא\"ש (לא מודגשות שוב)")
    gem = sources(root, m)["gemara"]
    # each stretch bold from the Rif: its words and the Rif's passage it was found in
    flat = [t for x in rosh for p in x["paras"] for t in p]
    rpara = [j for j, p in enumerate(rif) for _ in p["tokens"]]
    stretches = [(flat[f[0]:f[1] + 1], rpara[f[2]], f[0]) for f in found
                 if f[1] < len(flat) and f[2] < len(rpara)]
    sim = [i for i, x in enumerate(rosh) for p in x["paras"] for _ in p]
    if rosh and gem:
        report.append(f"ברא\"ש {gemara_marks(rosh, read(gem[0]))} סימני דפי הגמרא")
        report.append(f"ברא\"ש {other_subject(rosh, rif, al, stretches, sim)} מילים שנמצאו ברי\"ף בנושא אחר (לא מודגשות)")
    issues = fix(rosh, rif, comm, al, found) if fix else []
    if rif and rosh:
        report.append(f"ברא\"ש {close_small_holes(rosh, rif, al)} מילים בחורים קטנים בציטוטים")
        report.append(f"ברא\"ש {follow_quote(rosh, rif, al)} מילים בציטוט בשינוי לשון קל")
        report.append(f"ברא\"ש {all_rif_wording(rosh, rif, al)} מילים בלשון הרי\"ף שנמצאו בדיון הרא\"ש (מודגשות)")
        report.append(f"ברא\"ש {extend_edges(rosh, rif, al)} מילים בקצות ציטוטים")
        report.append(f"ברא\"ש {bridge_one(rosh)} מילים בודדות בתוך ציטוטים")
        report.append(f"ברא\"ש {quoting_words(rosh, rif, al)} מילות קישור של הרא\"ש בתוך ציטוט (לא מודגשות)")
        report.append(f"ברא\"ש {first_quote(rosh, masechet=m)} שורות שהודגשו בפעם הראשונה שהרא\"ש מביא אותן ולא בחזרה")
        report.append(f"ברא\"ש {drop_requotes(rosh, rif, al)} מילים בציטוט שחוזר (אחרי ההשלמות, לא מודגשות)")
        report.append(f"ברא\"ש {rule_quotes(rosh, rif, al)} מילים בלשון הרי\"ף לפי כללי ההטיות וראשי התיבות")
        report.append(f"ברא\"ש {read_as_text(rosh, rif, al)} מילים שתוקנו כדי שההדגשה תיקרא כטקסט")
    from .shas_check import marked, marked_comm
    # the amudim and the references as Oz Vehadar prints them ([נה:], (גיטין ו.))
    at = {"n": None}
    for x in rosh:
        x["paras"] = [daf_before_mishna(set_refs(p, here=at, masechet=m)) for p in x["paras"]]
    for p in rif:
        p["tokens"] = daf_before_mishna(set_refs(p["tokens"]))
    report.append(f"ברי\"ף {stray_marks([p['tokens'] for p in rif])} סימני דף שאינם במקומם הפכו להפניה")
    if gem:
        report.append(f"ברי\"ף {rif_gemara_marks(rif, read(gem[0]))} סימני דף שנוספו לפי הגמרא")
    drop_repeated_marks([p["tokens"] for p in rif])
    drop_repeated_marks([p for x in rosh for p in x["paras"]])
    self_refs([p["tokens"] for p in rif], m)
    for e in comm:
        # (in the commentary every reference in round brackets is a reference; its own
        # amud marks come from comm_gemara_marks)
        here = {"n": rif[e["para"]].get("amud_n") if rif and e.get("para") is not None else None}
        e["tokens"] = daf_before_mishna(set_refs(e["tokens"], e.get("dh_len", 0), here=here, masechet=m, cues=True))
        if e.get("dh_len"):
            e["dh_len"] = set_refs.last_start
    report.append(f"ב{comm_name} {unnest_refs([e['tokens'] for e in comm])} סוגריים כפולים במראי מקומות אוחדו")
    report.append(f"ב{comm_name} {stray_marks([e['tokens'] for e in comm])} סימני דף שאינם במקומם הפכו להפניה")
    self_refs([e["tokens"] for e in comm], m)
    report.append(f"ב{comm_name} {rashi_after_ref(comm)} מילים אחרי מראה מקום (פסוק, משנה) שאינן לשון רש\"י")
    report.append(f"ב{comm_name} {rashi_repeats(comm)} מילים בביטוי של רש\"י שחוזר בדיון (מודגש רק בפעם הראשונה)")
    # (the words between and at the edges of Rashi's bold once more, all of it now bold:
    # a stretch made bold by a later pass has its edges too)
    _again = 0
    for e in comm:
        if not e.get("rashi_loose"):
            continue
        ents = []
        for q in e["rashi_loose"]:
            i_ = q.index(None)
            ents.append({"dh": q[:i_], "words": q[i_ + 1:]})
        toks = e["tokens"]
        groups = ref_groups(toks, e.get("dh_len", 0))
        inref = {k for g in groups for k in g}
        keep = [k for k in range(len(toks)) if k not in inref]
        view = {"tokens": [toks[k] for k in keep], "dh_len": sum(1 for k in keep if k < e.get("dh_len", 0))}
        before = [t[1] for t in view["tokens"]]
        rashi_gaps(view, ents)
        edge_words(view["tokens"], "rashi", e["rashi_loose"], view["dh_len"])
        for i_, k in enumerate(keep):
            toks[k] = view["tokens"][i_]
        _again += sum(1 for i_, t in enumerate(view["tokens"]) if t[1] != before[i_])
    report.append(f"ב{comm_name} {_again} מילים נוספו בקצות לשון רש\"י ובין חלקיה")
    report.append(f"ב{comm_name} {bracket_rashi(comm)} מילים בסוגריים מרובעים בקצה לשון רש\"י שרש\"י כותב שם - מודגשות")
    report.append(f"ב{comm_name} {stray_rashi_plain(comm)} מילים של לשון רש\"י מדיבור אחר, לבד בדברי המפרש - רגילות")
    report.append(f"ב{comm_name} {name_only_plain(comm)} מילים שהן רק שם של חכם (כר' יוחנן בן ברוקה) - רגילות")
    report.append(f"ב{comm_name} {dibbur_only_plain(comm)} מילים של דיבור המתחיל של רש\"י בלבד (לשון הגמרא) בלי פירושו - רגילות")
    report.append(f"ב{comm_name} {dibbur_then_comment(comm)} מילים של דיבור של רש\"י שהמפרש מביא עם פירושו אחריו - מודגשות")
    report.append(f"ברא\"ש הוסרו {drop_daf_echo(rosh)} הפניות דף כפולות שבתוך הלשון")
    _bd, _bdm = bold_decisions(m, comm, rosh)
    _br, _brm = bold_decisions(m, comm, rosh, BOLD_REVIEW)
    _bd += _br
    _bdm += _brm
    _tf, _tfm = typo_decisions(m, rosh, rif, comm)
    report.append(f"{_tf} טעויות דפוס שתוקנו במקומן, אחרי השוואה לטקסט אחר (data/typos_review.txt)")
    # (two stops together, "בשבת::.", "(ירמיה מד)::": the strongest alone)
    for _p in [p for x in rosh for p in x["paras"]] + [p["tokens"] for p in rif] + [e["tokens"] for e in comm]:
        for _t in _p:
            if isinstance(_t[0], str) and _t[1] != "star" and re.search(r":[.,:]+$|[.,]+:$", _t[0]):
                _t[0] = re.sub(r"[.,:]+$", ":", _t[0])
    for _x in _tfm:
        report.append(f"תיקון דפוס שלא נמצא מקומו: {_x}")
    report.append(f"{_bd} מילים שונו לפי החלטות ההדגשה שבקריאה (data/bold_decisions.txt)")
    for _x in _bdm:
        report.append(f"החלטת הדגשה שלא נמצא מקומה: {_x}")
    # ("עובד כוכבים" one word in the commentary too: never half of it Rashi's bold)
    _pairs = 0
    for e in comm:
        p = e["tokens"]
        for k in range(len(p) - 1):
            a, b = p[k], p[k + 1]
            if isinstance(a[0], str) and PAIR_FIRST.match(a[0]) and PAIR_SECOND.match(str(b[0])) and \
                    {a[1], b[1]} == {"rashi", False}:
                # (bold only inside a stretch of Rashi's that goes on on both sides of it:
                # "דפסלי לה עובד כוכבים ועבד" for Rashi's "דפסיל לה עבד" is the commentator's)
                on = k > 0 and p[k - 1][1] == "rashi" and k + 2 < len(p) and p[k + 2][1] == "rashi"
                v = "rashi" if on else False
                p[k] = [a[0], v] + list(a[2:])
                p[k + 1] = [b[0], v] + list(b[2:])
                _pairs += 1
    report.append(f"ב{comm_name} {_pairs} צמדים של עובד כוכבים שהושלמו")
    drop_repeated_marks([e["tokens"] for e in comm])
    self_refs([p for x in rosh for p in x["paras"]], m)
    from .shas_check import text_checks, apply_decisions
    issues += apply_decisions(rosh, comm, m)
    if rif and rosh:
        # (a line brought again after one the decisions made bold; the decisions themselves stay)
        drop_requotes(rosh, rif, al)
        # (and the bold read as a text once more, all the passes done)
        read_as_text(rosh, rif, al)
        apply_decisions(rosh, comm, m)
    report.append(f"{scattered(rosh, comm, rif=rif, al=al)} מילים בהדגשה מקוטעת (לא מודגשות)")
    _edge = 0
    for i, s_ in enumerate(rosh):
        srcs = [lseq(rif_words_only(p_["tokens"]))[0] for p_ in subject_passages(rif, al, i, len(rosh), 6)]
        for p_ in s_["paras"]:
            _edge += edge_words(p_, True, srcs, quiet=OWN_VOICE | EXPLAINS)
    report.append(f"ברא\"ש {_edge} מילים בקצה ההדגשה שהרי\"ף ממשיך בהן")
    # what was settled reading by eye comes after every rule (only the editor's own marks after it):
    # before, 226 of those places were undone again by the passes above
    _last, _ = bold_decisions(m, comm, rosh, BOLD_REVIEW)
    apply_decisions(rosh, comm, m)
    report.append(f"{_last} מילים הוחזרו להכרעת הקריאה בעין אחרי כל הכללים")
    issues += marked(rosh, m) + marked_comm(comm, m)
    if comm and rif:
        _was = [e.get("dh_len", 0) for e in comm]
        _wd = whole_dibbur(comm, rif)
        _back = plain_dibbur(m, comm, _was)
        _wd = [w for w in _wd if w not in _back]
        report.append(f"ב{comm_name} {len(_wd)} דיבורי המתחיל הושלמו לפי לשון הרי\"ף: " + " | ".join(_wd))
        _rs = sources(root, m).get("rashi")
        _de, _dm = dibbur_ends(m, comm, rif, parse_rashi(read(_rs[0])) if _rs else None)
        # (words that were the dibbur's when the decisions were made, and are not any more:
        # "צרתה חולצת. שאין קדושיה | קדושי תורה" stayed half plain)
        bold_decisions(m, [e for e, w in zip(comm, _was) if e.get("dh_len", 0) < w], None, BOLD_REVIEW)
        report.append(f"{len(_de)} דיבורי המתחיל שגבולם תוקן: " + " | ".join(_de) + (" || לא נמצאו: " + " | ".join(_dm) if _dm else ""))
    unnest_refs([e["tokens"] for e in comm])
    _rp = refs_past_end(rosh, rif, comm, m)
    # (before the rules below, that would change the words a decision is found by; and after them)
    _rn1, _rm1 = ref_decisions(m, rosh, rif, comm)
    # ("כדאיתא במסכת י\"ט [ד:]": after another masechet's name it is a reference, not our own daf)
    _al = {norm(x) for x in list(BAVLI) + ['י"ט', 'יו"ט', 'ר"ה', 'ע"ז', "קדושין", "נידה", "סוטה"]} - {norm(m)}
    for _p in [p for x in rosh for p in x["paras"]] + [p["tokens"] for p in rif or []]:
        for q in range(2, len(_p)):
            w2 = [norm(str(_p[q - 2][0])), norm(str(_p[q - 1][0]))]
            two = norm(str(_p[q - 3][0])) if q > 2 else ""
            if _p[q][1] == "gem" and (re.fullmatch("[ובדמלכ]{0,2}מסכת", w2[0]) and w2[1] in _al or
                                      re.fullmatch("[ובדמלכ]{0,2}מסכת", two) and (" ".join(w2) in _al or w2 == ["יום", "טוב"])):
                _p[q][0], _p[q][1] = re.sub(r"\[(.*?)\]", r"(\1)", str(_p[q][0])), "src"
                report.append("ציון דף שהוא הפניה למסכת אחרת: " + " ".join(str(t[0]) for t in _p[max(0, q - 3):q + 1]))
    _nr = named_refs([p for x in rosh for p in x["paras"]] + [e["tokens"] for e in comm] +
                     [p["tokens"] for p in rif or []], m)
    report.append(f"{len(_nr)} הפניות שהמסכת שלהן נזכרה בלשון לפניהן תוקנו: " + " | ".join(_nr))
    _mr = ref_masechet(rosh, rif, comm, m, root)
    report.append(f"{len(_mr)} הפניות שהמסכת שלהן נקבעה לפי לשון הגמרא באותו דף: " + " | ".join(_mr))
    _rn, _rm = ref_decisions(m, rosh, rif, comm)
    _rn, _rm = _rn + _rn1, [x for x in _rm if x in _rm1]
    _lat = 0
    for _t in [p["tokens"] for p in rif or []] + [e["tokens"] for e in comm] + [p for x in rosh for p in x["paras"]]:
        _bad = [q for q, x in enumerate(_t) if re.fullmatch(r"[A-Za-z]+", str(x[0]))]
        for q in _bad[::-1]:         # ("[צ:] U המצניע": a key pressed by mistake)
            del _t[q]
        _lat += len(_bad)
        if _t and re.match(r"-[א-ת]", str(_t[0][0])):
            _t[0][0] = str(_t[0][0])[1:]
    if _lat:
        report.append(f"{_lat} אותיות לועזיות שנשתרבבו נמחקו")
    _tw = twice_marked([p["tokens"] for p in rif or []])
    report.append(f"{_tw} ציוני דף שנרשמו פעמיים (בעגולים ובמרובעים) ברי\"ף: נשאר אחד")
    report.append(f"{_rn} הפניות שתוקנו בקריאה; טעויות דפוס בהפניות שלא נמצאו: " + " | ".join(_rm))
    report.append(f"{len(_rp)} הפניות לדף שאין במסכת שנזכרה הוחזרו למסכת זו: " + " | ".join(_rp))
    report.append(f"ב{comm_name} {square_refs([e['tokens'] for e in comm])} מראי מקומות שהיו בסוגריים מרובעים - בעגולים ובקטן ככל ההפניות")
    # (a stop left alone where a mark before it was taken out: to the word before it)
    def lone_stops(toks, holder=None):
        k = 1
        while k < len(toks):
            w = str(toks[k][0])
            # (after a star, "להחמיר * :": to the word before the star; a closing bracket with a
            # space before it, "[לפי מעות ]:", to its word too)
            q_ = k - 2 if k > 1 and toks[k - 1][1] == "star" else k - 1
            if re.fullmatch(r"[.,:]+|[\])}]+[.,:]*", w) and toks[q_][1] not in ("star", "gem"):
                toks[q_][0] = str(toks[q_][0]) + w if w[0] in "])}" else re.sub(r"[.,:]+$", "", str(toks[q_][0])) + w[-1]
                toks.pop(k)
                if holder and holder.get("dh_len", 0) > k:
                    holder["dh_len"] -= 1
                if holder and "dafs" in holder:
                    holder["dafs"] = [(q - (q > k), d) for q, d in holder["dafs"]]
            else:
                k += 1
    # ("[ * לנכסים]": the star before the bracket, the bracket on its word; "עדות:אלא": two words)
    def star_bracket(toks, holder=None):
        dafs = holder.get("dafs") if holder else None
        k = 0
        while k < len(toks):
            w = str(toks[k][0])
            if re.fullmatch(r"[\[(]+", w) and k + 2 < len(toks) and toks[k + 1][1] == "star":
                toks[k + 2][0] = w + str(toks[k + 2][0])
                del toks[k]
                if dafs:
                    holder["dafs"] = dafs = [(q - (q > k), d) for q, d in dafs]
            m_ = re.fullmatch(r"([א-ת'\"]{2,}[.:])([א-ת'\"]{2,}[.:,]?)", str(toks[k][0]))
            if m_ and toks[k][1] not in ("src", "gem", "star"):
                toks[k:k + 1] = [[m_.group(1)] + list(toks[k][1:]), [m_.group(2)] + list(toks[k][1:])]
                if dafs:
                    holder["dafs"] = dafs = [(q + (q > k), d) for q, d in dafs]
            k += 1

    for x in rosh:
        for p_ in x["paras"]:
            star_bracket(p_)
    for p_ in rif + comm:
        star_bracket(p_["tokens"], p_)
    for x in rosh:
        for p_ in x["paras"]:
            lone_stops(p_)
    for p_ in rif + comm:
        lone_stops(p_["tokens"], p_)
    # (a siman of the Rosh that ends with no stop at all, "כתבתי בפ\"ק דב\"ק": the colon that ends
    # every other siman; not one cut in the middle of a sentence, "קילא ליה מנדה דהא")
    for x in rosh:
        t = next((t for p_ in reversed(x["paras"]) for t in reversed(p_)), None)
        if t is not None and t[1] not in ("gem", "src", "star", "hadran", "label") and re.fullmatch(r"[א-ת'\"״׳]+", str(t[0])) \
                and norm(str(t[0])) not in ("דהא", "כי", "אבל", "אלא", "דאמר", "ואמר", "אמר", "אי"):
            t[0] = str(t[0]) + ":"
    # (a geresh the source parted from its word, "מתני '": back to the word)
    for p_, e_ in [(p_, None) for x in rosh for p_ in x["paras"]] + [(e["tokens"], e) for e in rif + comm]:
        for k in range(len(p_) - 1, 0, -1):
            if str(p_[k][0]).strip() in ("'", "׳") and p_[k - 1][1] not in ("gem", "src"):
                p_[k - 1][0] = str(p_[k - 1][0]) + "'"
                p_.pop(k)
                if e_ is not None and e_.get("dafs"):
                    e_["dafs"] = [(q - 1 if q >= k else q, d) for q, d in e_["dafs"]]
                if e_ is not None and k < e_.get("dh_len", 0):
                    e_["dh_len"] -= 1
    # (גמ' and מתני' that open a paragraph: the label's font, whatever a rule made of them)
    # (in the Rif too: "[טו:] מתני' ומודה ר' יהושע")
    # (the Rif's "מתניתין דקתני" written in full is his own talk of the Mishna, no label)
    for p_, w_ in [(p_, ("גמ", "גמרא", "מתני", "מתניתינ")) for x in rosh for p_ in x["paras"]] + \
            [(p["tokens"], ("גמ", "מתני")) for p in rif or []]:
        k = next((k for k, t in enumerate(p_) if t[1] not in ("gem", "src")), None)
        if k is not None and norm(str(p_[k][0])) in w_:
            p_[k][1] = "label"
    # (the amud's mark before the הדרן belongs to the perek that begins there)
    for j in range(len(rif) - 1):
        t, u = rif[j]["tokens"], rif[j + 1]["tokens"]
        if len(t) > 1 and t[0][1] == "gem" and hadran_at(t) == 1 and len(t) <= 12 and u:
            g = t.pop(0)
            rif[j]["dafs"] = [(max(0, k - 1), d) for k, d in rif[j]["dafs"]]
            if u[0][1] != "gem":
                u.insert(0, g)
                rif[j + 1]["dafs"] = [(k + 1 if k else 0, d) for k, d in rif[j + 1]["dafs"]]
    # (and before the masechet's last הדרן, no Gemara after it: a mark of nothing)
    if rif and len(rif[-1]["tokens"]) > 1:
        t = rif[-1]["tokens"]
        if t[0][1] == "gem" and hadran_at(t) == 1 and len(t) <= 12:
            t.pop(0)
            rif[-1]["dafs"] = [(max(0, k - 1), d) for k, d in rif[-1]["dafs"]]
    # (the same in the commentary: the mark alone on a line over his "הדרן עלך")
    for j, e in enumerate(comm):
        if e.get("gem") and hadran_at(e["tokens"]) == 0:
            g = e.pop("gem")
            if j + 1 < len(comm) and not comm[j + 1].get("gem"):
                comm[j + 1]["gem"] = g
    report.append(f"ברא\"ש {whole_pairs(rosh)} מילים בצמדים שהם מילה אחת (עובד כוכבים) ובלשון הרא\"ש עצמו בקצה הדגשה")
    # (מתני'/גמ' at the head of a passage with no geresh in the source, "מתני (קלג.) עושין";
    # and the amud after it in the round brackets of a reference: the page's own mark)
    for p_, e_ in [(p_, None) for x in rosh for p_ in x["paras"]] + [(e["tokens"], e) for e in rif + comm]:
        k = next((k for k, t in enumerate(p_) if t[1] != "gem"), None)
        if k is None or str(p_[k][0]).strip("'׳") not in ("מתני", "גמ"):
            continue
        # (not "מתני לה", "רב אשי מתני": a verb; at a passage's head it is the label)
        p_[k][0] = str(p_[k][0]).strip("'׳") + "'"
        x = p_[k + 1] if k + 1 < len(p_) else None
        if x is not None and x[1] == "src" and re.fullmatch(r"\([א-ת]{1,3}[.:]\)", str(x[0])):
            x[0], x[1] = "[" + str(x[0])[1:-1] + "]", "gem"
    # (the suspect places, against Rashi's words the entry was compared with and the Rif's
    # passages on the subject, before those are let go)
    from .shas_check import suspects
    issues += suspects(rosh, comm, m, rif=rif, al=al)
    for e in comm:
        e.pop("rashi_seqs", None)
        e.pop("rashi_loose", None)
        e.pop("rashi_all", None)
        e.pop("rashi_ctx", None)
    issues += text_checks(rosh, rif, comm, m)
    from .shas_check import general_checks
    issues += general_checks(rosh, rif, comm, m)
    _nn, _nm = add_notes(m, rosh, rif, comm)
    if _nn:
        report.append(f"{_nn} הגהות נוספו בשוליים לפי בקשת העורך (data/notes.txt)")
    for _x in _nm:
        report.append(f"הגהה שלא נמצא מקומה: {_x}")
        issues.append({"kind": "regress", "where": m, "text": "הגהה שלא נמצא מקומה: " + _x, "fixed": False})
    # (a stop put after a word that had one, where a dibbur was joined: "אית ליה..")
    for t_ in [t_ for e in comm for t_ in e["tokens"]]:
        t_[0] = re.sub(r"(?<!\.)\.\.$", ".", str(t_[0]))
    # (last of all, so that no rule of Rashi's letters touches them)
    if comm and rif:
        _rq, _rqm = rif_quotes(m, comm, rif)
        if _rq or _rqm:
            report.append(f"ב{comm_name} {len(_rq)} קטעים ארוכים מלשון הרי\"ף הודגשו: " + " | ".join(_rq))
        for _x in _rqm:
            report.append(f"קטע מלשון הרי\"ף שלא הודגש: {_x}")
    return rosh, rif, comm, comm_name, report, issues, al


def dibbur_in(e, words):
    """Where the dibbur of a comment is in a passage's words: (first, last), or None. Its first
    three words as they are, or most of it a little otherwise; one word only where it is a whole
    dibbur, with its stop, of four letters or more."""
    toks = [t for t in e["tokens"][:e.get("dh_len", 0)] if t[1] not in ("gem", "src")]
    dh = [_rabbi(x) for x in (loose(t[0]) for t in toks if norm(t[0]) not in SKIP_DH) if x]
    ws = [_rabbi(loose(w)) for w in words]
    want = dh[:3]
    whole = bool(toks) and re.search(r"[.:]$", str(toks[-1][0]))
    if len(want) >= 2 or (len(want) == 1 and whole and len(want[0]) >= 4):
        for q in range(len(ws) - len(want) + 1):
            if ws[q:q + len(want)] == want:
                return q, q + len(want) - 1
    return near_dibbur(e, words) if len(dh) >= 2 else None


def stray_comments(book, rif_pages, reach=8):
    """The comments that begin on a page without the words they explain, where the Rif has those
    words in a passage near by, on another page: [([its index, and of those after it that go on
    from it], the passage)]."""
    comm, rif = book.comm, book.rif
    bs = [pg.get("b", 0) for pg in rif_pages]
    cs = [pg.get("cptr", 0) for pg in rif_pages]
    words = [[str(t[0]) for t in p["tokens"] if t[1] not in ("gem", "src", "label")] for p in rif]
    first = {}                                    # (the pages each passage is on)
    for n, pg in enumerate(rif_pages):
        for l in pg["text"]:
            for ref in getattr(l, "refs", [l.unit.ref]):
                first.setdefault(ref, set()).add(n)
    out, k = [], 0
    while k < len(comm):
        e = comm[k]
        j, c0 = e.get("para"), e.get("c_start")
        k += 1
        if j is None or c0 is None or not e.get("dh_len") or dibbur_in(e, words[j]) or dibbur_inflected(e, words[j]):
            continue
        page = bisect.bisect_right(cs, c0) - 1
        at = [q for q in range(max(0, j - reach), min(len(rif), j + reach + 1)) if q != j and dibbur_in(e, words[q])]
        if not at or any(page in first.get(q, ()) for q in at):
            continue
        # (said in several places near by: which of them it explains is not known)
        if len(at) > 1 and abs(at[0] - j) == abs(at[-1] - j):
            continue
        go = min(at, key=lambda q: abs(q - j))
        group = [k - 1]
        while k < len(comm) and comm[k].get("para") == j and goes_on(comm[k]):
            group.append(k)
            k += 1
        out.append((group, go, j))
    # (one after another, to the same passage: moved or left together. They go only where the
    # order of the commentary stays -- not over the comments beside them, that go on with the
    # same matter -- or where the Rif has the dibbur itself, word for word, close by; or where
    # three of them in a row have their words there)
    runs = []
    for group, go, j in out:
        if runs and runs[-1][1:] == (go, j) and runs[-1][0][-1][-1] + 1 == group[0]:
            runs[-1][0].append(group)
        else:
            runs.append(([group], go, j))

    def exact(k, ws):
        e = comm[k]
        dh = [loose(str(t[0])) for t in e["tokens"][:e.get("dh_len", 0)] if t[1] not in ("gem", "src") and
              norm(str(t[0])) not in SKIP_DH and not re.match(r"וכו|כו'", str(t[0]))]
        ws = [loose(w) for w in ws]
        return len(dh) >= 2 and any(ws[q:q + len(dh)] == dh for q in range(len(ws) - len(dh) + 1))

    res = []
    for groups, go, j in runs:
        a, b = groups[0][0], groups[-1][-1]
        before = next((comm[q]["para"] for q in range(a - 1, -1, -1) if comm[q].get("para") is not None), 0)
        after = next((comm[q]["para"] for q in range(b + 1, len(comm)) if comm[q].get("para") is not None), len(rif))
        keeps = before <= go if go < j else after >= go
        n = sum(exact(g[0], words[go]) for g in groups)
        if keeps or (n and abs(go - j) <= 2) or (len(groups) >= 3 and n):
            res += [(g, go) for g in groups]
    return res


def dibbur_inflected(e, words):
    """Whether the dibbur is in a passage with other endings ("ולא מאכיל", where the mishna has
    "פוסלין ולא מאכילין"): each of its words, one after another, the same or longer or shorter
    by an ending. Such a comment is in its place: not to be moved to where the Gemara says the
    very words again."""
    def same(a, b):
        a, b = sorted((a, b), key=len)
        return a == b or (len(a) >= 3 and b.startswith(a) and len(b) - len(a) <= 2)
    dh = [x for x in (loose(t[0]) for t in e["tokens"][:e.get("dh_len", 0)] if t[1] not in ("gem", "src") and
                      norm(t[0]) not in SKIP_DH and not re.match(r"וכו|כו'", str(t[0]))) if x]
    ws = [x for x in map(loose, words) if x]
    return len(dh) >= 2 and any(all(same(a, b) for a, b in zip(dh, ws[q:q + len(dh)]))
                                for q in range(len(ws) - len(dh) + 1))


def goes_on(e):
    """A comment with no dibbur of its own, going on from the one before it ("כתב הריטב"א")."""
    toks = e["tokens"][:e.get("dh_len", 0)]
    return not toks or not re.search(r"[.:]$", str(toks[-1][0]))


def comment_place(book, comm, rif, e, j):
    """Where in the commentary a comment moved to passage j goes: after those of the passages
    before it and those on words of j before its own."""
    words = [str(t[0]) for t in rif[j]["tokens"] if t[1] not in ("gem", "src", "label")]
    me = dibbur_in(e, words)
    k = next((q for q, x in enumerate(comm) if x["para"] >= j), len(comm))
    put = k
    while k < len(comm) and comm[k]["para"] == j:
        at = dibbur_in(comm[k], words) if comm[k].get("dh_len") else None
        if at and me and at[0] > me[0]:
            break
        put = k = k + 1
    return put


def build_masechet(root, m, first_day, ndays, page=(210, 297), sizes=None, fix=None):
    """The book of masechet m: (pages, report, info). sizes: the Book's sizes (margin,
    rosh_size, ...). fix(rosh, rif, comm, al, found), if given, checks the bold before the
    layout and corrects it, and returns what it found. Pages: the Rosh, then (from a
    left-hand page, after a blank one when needed) the Rif."""
    rosh, rif, comm, comm_name, report, issues, al = prepare_masechet(root, m, fix)
    # the days go by whole pages (after the layout): no marks in the text
    rosh_days, rif_days = {}, {}
    perek_at, perek_end = perek_breaks(rosh, rif, al, m)

    def new_book():
        b = Book(m, rosh, rif, comm, comm_name, page, **(sizes or {}))
        b.rif_perek, b.rif_end = perek_at, perek_end
        return b
    book = new_book()
    rosh_pages = book.layout_rosh(book.rosh_units(rosh_days)) if rosh else []
    rif_pages = book.layout_rif(book.rif_units(rif_days)) if rif else []
    # a comment the Ran gives pages before (or after) the passage of the Rif it explains,
    # in another opening of the book: moved to stand with its passage, and the Rif laid
    # out again
    far = {x["entry"] for x in check_layout(book, rosh_pages, rif_pages) if x["kind"] == "link"}
    if far:
        for e in [e for e in comm if id(e) in far]:
            comm.remove(e)
            e["para"] = e.pop("dh_at")
            k = next((q for q, x in enumerate(comm) if x["para"] > e["para"]), len(comm))
            comm.insert(k, e)
        report.append(f"ב{comm_name} {len(far)} דיבורים הועברו ליד הקטע שלהם ברי\"ף")
        book = new_book()
        rosh_pages = book.layout_rosh(book.rosh_units(rosh_days)) if rosh else []
        rif_pages = book.layout_rif(book.rif_units(rif_days)) if rif else []
    # a comment printed on another page than the words it explains, where the Rif has them a
    # little before or after ("יוצאין בשן ועין", the baraita of one page, among the comments of
    # the next): moved to its passage, and the Rif laid out again
    moved = {}
    for _ in range(4 if rif_pages and comm else 0):
        stray = [(q, j) for q, j in stray_comments(book, rif_pages) if moved.get(id(comm[q[0]]), 0) < 1]
        if not stray:
            break
        es = [([comm[k] for k in q], j) for q, j in stray]
        out_ = {id(e) for q, _j in es for e in q}
        comm[:] = [e for e in comm if id(e) not in out_]
        for q, j in es:
            k = comment_place(book, comm, rif, q[0], j)
            report.append(f"ב{comm_name} הועבר לעמוד של לשון הרי\"ף שהוא מפרש: " + " ".join(str(t[0]) for t in q[0]["tokens"][:6]) +
                          (f" (ועוד {len(q) - 1} שאחריו)" if len(q) > 1 else "") + f" [{q[0]['para']} -> {j}]")
            for e in q:
                e["para"] = j
                moved[id(e)] = moved.get(id(e), 0) + 1
            comm[k:k] = q
        book = new_book()
        rosh_pages = book.layout_rosh(book.rosh_units(rosh_days)) if rosh else []
        rif_pages = book.layout_rif(book.rif_units(rif_days)) if rif else []
    # the Rif from a left-hand page (an odd one): a blank page after the Rosh when it ends on one
    pad = [None] if rif_pages and len(rosh_pages) % 2 == 1 else []
    # where each siman and each passage begins (book page index)
    siman_page, para_page = {}, {}
    for n, pg in enumerate(rosh_pages):
        for col in pg["cols"]:
            for l in col:
                u = l.unit
                if u.kind == "p" and u.first and u.ref not in siman_page:
                    siman_page[u.ref] = n
    off = len(rosh_pages) + len(pad)
    for n, pg in enumerate(rif_pages):
        for l in pg["text"]:
            for ref in getattr(l, "refs", [l.unit.ref]):
                para_page.setdefault(ref, n)          # the Rif's own numbering, from א
    # the Rif's letters as printed, and where each page of it begins in them
    letters_of = lambda ws: re.sub("[^א-ת]", "", "".join(ws))
    rif_letters, page_from = "", []
    for pg in rif_pages:
        page_from.append(len(rif_letters))
        rif_letters += letters_of(w.text for l in pg["text"] for w in l.words)

    places = siman_places(m)
    last_head = [""]

    def words_page(i, t):
        """The page of the Rif where the siman's opening words begin, when they are not on the
        page where its passage begins but by it (a passage that goes on over a page or two;
        a siman that begins in the middle of one). By the letters: the place in the Rif by
        that page that has the most of the siman's first words one after another."""
        if t is None:
            return None
        h = letters_of(x[0] for p in rosh[i]["paras"] for x in p if x[1] not in ("gem", "src", "star", "label"))[:150]
        for first, rif_words in places:
            q = rif_letters.find(rif_words)
            if q >= 0 and first in h[:len(first) + 12]:
                last_head[0] = h
                return bisect.bisect_right(page_from, q) - 1
        lo = page_from[max(0, t - 3)]
        hi = page_from[t + 5] if t + 5 < len(rif_pages) else len(rif_letters)
        here = lambda q: bisect.bisect_right(page_from, q) - 1
        # a mishna: where the Rif opens that very mishna ("מתני' בנה בית חדש"), however little of
        # it the Rif and the Rosh have alike after its first words, and not its gemara
        if any(x[0].startswith("מתני") for x in rosh[i]["paras"][0][:3]):
            first = h[4:] if h.startswith("מתני") else h
            q = rif_letters.find("מתני" + first[:10], lo, hi)
            if q >= 0 and len(first) >= 10 and rif_letters.find("מתני" + first[:10], q + 1, hi) < 0:
                last_head[0] = h
                return here(q + 4)
        hits = {}
        for p_ in range(len(h) - 8):
            q = rif_letters.find(h[p_:p_ + 9], lo, hi)
            while q >= 0:
                hits.setdefault(q - p_, []).append(p_)
                q = rif_letters.find(h[p_:p_ + 9], q + 1, hi)
        near = {d: sum(len(v) for e, v in hits.items() if abs(e - d) <= 50) for d in hits}
        top = max(near.values(), default=0)
        # (words the Rif has not: by the passage, and never back to a page before)
        rest = t if last_target is None or t >= last_target else None
        # (of the places nearly as long as the longest, the one that begins soonest in the
        # siman; then the longest; then the nearest to the passage)
        follow = para_page.get(al[i + 1]) if i + 1 < len(al) else None
        found, heads, mishna = [], [], []
        is_mishna = any(x[0].startswith("מתני") for x in rosh[i]["paras"][0][:3])
        for d in near:
            if near[d] < max(9, .6 * top):
                continue
            a_, e_ = min((min(v), e) for e, v in hits.items() if abs(e - d) <= 50)
            pg_ = here(e_ + a_)
            # (the siman's very first words, at some length, and not back to a page before the
            # last mark: a place of its own, even past the page of the next siman)
            head = a_ <= 3 and near[d] >= 20 and (last_target is None or pg_ >= last_target)
            if head:
                heads.append((near[d], pg_))
                if is_mishna and rif_letters[:e_ + a_].endswith("מתני"):
                    mishna.append((-near[d], pg_))
            # (a few words that are not at the head of the siman; a short piece said again on
            # a page before the last mark, or on past the page of the next siman: not its place)
            if near[d] < 17 and a_ or not head and (near[d] < 45 and rest is not None and last_target is not None and pg_ < last_target \
                    or near[d] < 45 and follow is not None and t <= follow < pg_):
                continue
            found.append((a_ // 10, -near[d], abs(pg_ - t), pg_))
        prev_h, last_head[0] = last_head[0], h
        # a mishna: where the Rif has it as the mishna, not where its gemara says it again
        if mishna:
            return min(mishna)[1]
        if not found:
            return rest
        # said twice by the Rif about as long: where it is said first (when the siman before
        # does not open with the same words: "שלשה אחין שנים מהן נשואין", two mishnayot)
        _a, n_, _b, pg_ = min(found)
        if prev_h and prev_h[10:20] in h[:40]:
            return pg_
        return min([q for c, q in heads if q < pg_ and c >= .65 * -n_] + [pg_])

    if os.environ.get("DUMP_MARKS"):       # what the marks are decided by, to check them without a build
        import pickle
        order_ = list(dict.fromkeys(l.unit.ref for pg in rosh_pages for col in pg["cols"] for l in col
                                    if l.unit.kind == "p" and l.unit.first))
        pickle.dump((rosh, al, para_page, rif_letters, page_from, order_),
                    open(os.path.join(os.environ["DUMP_MARKS"], f"marks_{m}.pkl"), "wb"))
    # in the Rosh's margin, by the line where a siman begins: the page of the Rif where its
    # passage is (when it is not the page named before it)
    last_target = None
    for pg in rosh_pages:
        for col in pg["cols"]:
            for l in col:
                u = l.unit
                if u.kind != "p" or not u.first or getattr(u, "_noted", False) or not rif:
                    continue
                u._noted = True
                t = words_page(u.ref, para_page.get(al[u.ref]))
                if t is not None and t != last_target:
                    l.note = f"רי״ף עמ' {heb(t + 1)}"
                    last_target = t
    # the perakim: their names (from the Rosh's הדרן) and numbers
    order = []
    for x in rosh:
        if x["perek"] not in order:
            order.append(x["perek"])
    pname = {}
    for x in rosh:
        for p_ in x["paras"]:
            # (a "הדרן עלך" only: "סליק מסכת יבמות" names no perek)
            if p_ and p_[0][1] == "hadran" and p_[0][0].startswith("הדרן"):
                t = " ".join(w[0] for w in p_)
                t = re.sub(r"^\s*הדרן\s+עלך\s+(?:פרק\s+)?", "", t)
                t = re.split(r"\s+(?:וסליקא|וסליק)", t)[0].strip(" .:")
                pname.setdefault(x["perek"], t)

    table = perakim_of(m)

    def perek_title(k):
        if k is None or k >= len(order):
            return ""
        # (by the Rosh's הדרן, or as the perek is called, data/perakim.txt)
        nm = pname.get(order[k], "") or (table[k] if k < len(table) else "")
        return (nm + " " if nm else "") + "פרק " + ORDINALS[k] if k < len(ORDINALS) else nm

    def amudim(a, b, more=()):
        # from the first amud on the page to the last, in order ([עט: - פ:], not [פ: - עט:]
        # where a mark on the page goes back a little)
        labs = [x for x in (a, b, *more) if x and gem_daf(x) is not None]
        if labs:
            a = min(labs, key=gem_daf)
            b = max(labs, key=gem_daf)
        return f"[{a}]" if a == b else f"[{a} - {b}]"
    xref, amud = [], None
    for n, pg in enumerate(rosh_pages):
        refs = [l.unit.ref for col in pg["cols"] for l in col if l.unit.kind == "p"]
        # the perek and the masechet, as in Oz Vehadar: חמש עשרה נשים פרק ראשון יבמות
        perek = (perek_title(order.index(rosh[refs[0]]["perek"])) + " " + m) if refs else ""
        s = refs[0] if refs else None
        target = para_page.get(al[s]) if (s is not None and rif) else None
        # the amudim of the Gemara the page is on: the one it opens in, to the last marked
        ws = [w.text for col in pg["cols"] for l in col for w in l.words]
        seen = [w[1:-1] for w in ws if GEM_MARK.match(w)]
        opens = seen and any(GEM_MARK.match(w) for w in ws[:2])    # a mark at the head of the page
        first = seen[0] if (opens or not amud) and seen else amud
        if seen:
            amud = seen[-1]
        xref.append((perek, amudim(first, amud, seen) if first else ""))
    xref += [("", "")] * len(pad)
    starts_of_perek = sorted(perek_at)
    # the head of a page of the Rif: the dafim of the Gemara it is on (from the first passage
    # on it to the last; not the Rif's own pages)
    prev = None
    for n, pg in enumerate(rif_pages):
        refs = [r for l in pg["text"] for r in getattr(l, "refs", [l.unit.ref]) if l.unit.kind == "p"]
        # the amudim by the Rif's own marks of the Gemara's pages ([ב.]) on the page: from the
        # one it is in at its head to the last marked on it
        ws = [w.text for l in pg["text"] for w in l.words]
        seen = [w[1:-1] for w in ws if GEM_MARK.match(w)]
        opens = seen and any(GEM_MARK.match(w) for w in ws[:2])
        first = seen[0] if (opens or not prev) and seen else prev
        if n == 0:
            first = "ב."          # the masechet's first page is on its first amud
        last = seen[-1] if seen else prev
        prev = last
        sub = amudim(first, last, seen) if first else ""
        j0 = next((j for j in refs if j is not None), None)
        k = bisect.bisect_right(starts_of_perek, j0) if j0 is not None else None
        xref.append(((perek_title(k) + " " + m) if rosh else m, sub))
    title_rif = f"רי\"ף ו{comm_name}" if comm_name else "רי\"ף"
    # the days, by whole pages: the Rosh's pages shared out among the masechet's days, and
    # the Rif's (each day the same number, or one more: the extra pages go to the last days)
    rosh_start, rif_start = day_split(len(rosh_pages), ndays), day_split(len(rif_pages), ndays)
    day_at = {}
    for d in range(ndays):
        if rosh_start[d] is not None:
            day_at[rosh_start[d]] = first_day + d
        if rif_pages and rif_start[d] is not None:
            day_at[off + rif_start[d]] = first_day + d
    pages = book.render(rosh_pages, pad + rif_pages, xref, "פסקי הרא\"ש", title_rif, rif_off=off, day_at=day_at)
    report.append(f"{m}: {len(rosh_pages)} עמודי רא\"ש, {len(rif_pages)} עמודי רי\"ף, ימים {heb(first_day)}–{heb(first_day + ndays - 1)}")
    info_days = [(first_day + d, {"rosh": heb(rosh_start[d] + 1) if rosh_start[d] is not None else "",
                                  "rif": heb(rif_start[d] + 1) if rif_pages and rif_start[d] is not None else ""})
                 for d in range(ndays)]
    starts = range(ndays)
    info = {"name": m, "comm_name": comm_name, "rosh_pages": len(rosh_pages), "rif_pages": len(rif_pages),
            "day_pages": info_days,
            "first_day": first_day, "last_day": first_day + len(starts) - 1, "issues": issues,
            "layout": check_layout(book, rosh_pages, rif_pages) + getattr(book, "lost_notes", [])}
    return pages, report, info
