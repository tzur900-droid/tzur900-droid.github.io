"""The page layout engine (the Mikraot Gedolot method).

Fonts never change size. On every page:
  * the text runs on word by word (a verse may continue on the next page);
  * the translation sits in a column beside the text and never runs ahead of it: a
    verse's translation is set on the page where the verse's text is complete. If the
    translation is shorter than the text, the text runs on under it at full width; if
    it is longer, it runs on under the text at full width (an L);
  * every commentary is a full-width block of columns under the text;
  * a page takes the most text for which the translation and the commentary of every
    verse completed on it fit on that page in full. The verse that continues on the
    next page uses the room left, and the rest of its commentary follows it;
  * only a commentary longer than a whole page (beyond the minimum lines of text)
    runs on to the next page;
  * the text ends on a full line and the last block is stretched to the bottom, so a
    page has no hole;
  * a haftara ('## …', no commentary) starts under the end of the parasha, and the
    next parasha starts under the end of the haftara.

Everything is measured in points and laid out line by line, so heights are exact.
"""
import math
import re
import time
from dataclasses import dataclass, field, replace

from .model import dh_only, entry_tokens, heb, page_mm, para_break, parse_comm, parse_main
from .textlayout import (PT_PER_MM, Line, Style, Word, break_lines, even_lines, full_width, justify_spacing, letter_h, space, split_maqaf, width,
                         words_of)

EPS = 0.01
# an automatic-width translation column: its share of the line stays within these (%)
AUTO_MIN, AUTO_MAX = 20.0, 40.0
# a little more room between the words of the text (not seen), so that it reaches further
# down beside a long translation
LOOSE = 1.12
# fixedLeading: the most a commentary's lines open (times their normal spacing)
LEAD_CAP = 1.25
# ... and the most any line opens on a page that would keep a hole otherwise (checks: 1.3)
LEAD_MAX = 1.29
# how many rules a page breaks when its text goes on but ends on a short line (plan_pages)
SHORT_END_BREAKS = 3
# looking ahead: a page and the next with a cost under GOOD are taken as they are; another
# way to end a page is taken only if it does better by MARGIN
GOOD, MARGIN = 60.0, 25.0
LOOK_AHEAD = 2      # how many pages ahead each page looks
# the fewest pages for a parasha: how many ways of setting it are kept at each page, and how
# many pages beyond the shortest way are still looked at (for a way that keeps more rules)
BEAM, BEAM_EXTRA = 6, 1
GM_STRETCH = 0.2    # a Talmud page: how much more room each line may take to fill the page
MIN_START_ROWS = 3  # a commentary under another doesn't begin at the foot of a page with fewer rows
# a haftara whose end takes no more than this share of its last page: the next parasha begins
# under it on that page, instead of on a new one
HAFTARA_TAIL = 0.0
# the most the lines of a haftara's last page may come closer, to take its last few lines
TAIL_SQUEEZE = 0.1
# a haftara's last page holds at least this many lines (when its lines can't all come up)
TAIL_LINES = 6
# a haftara whose last page would hold no more than this share of it: its letters and lines
# become a little smaller (one of PLAIN_SCALES, the least that saves the page)
PLAIN_FEW = 0.3
PLAIN_SCALES = (0.97, 0.94, 0.91)
# a verse's number in the text, and what is in parentheses inside a commentary (a source): their size
LABEL_K = 0.72
PAREN_K = 0.78
# the letter (פ / ס) at the end of an open / a closed section
SECTION_FONT = "David Libre"


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------- output pages

@dataclass
class Frame:
    """Lines placed on the page: x_right is the frame's right edge, top its top (absolute pt)."""
    lines: list
    x_right: float
    top: float
    src: object = None   # where the lines come from: ("main", items) or ("comm", c), for clicks on the page
    margin: bool = False  # a note in the outer margin (the parasha, the aliyah), outside the text area


@dataclass
class Page:
    width: float
    height: float
    frames: list = field(default_factory=list)
    rules: list = field(default_factory=list)   # (x1, y, x2)
    head: tuple = None                           # (right text, center text, left text, style, baseline y)
    overfull: bool = False


# ---------------------------------------------------------------- helpers

@dataclass
class Spec:
    """A paragraph of the main text (or a heading)."""
    words: list
    base: Style
    lh: float
    align: str = "justify"
    mt: float = 0.0
    mb: float = 0.0
    cut: bool = False
    kind: str = "p"


def layout_specs(specs, width_at, tight=1.0):
    lines = []
    y = 0.0
    for sp in specs:
        y += sp.mt
        ls = break_lines(sp.words, sp.base, sp.lh, width_at, y, sp.align, tight)
        if sp.cut and len(ls) > 1 and ls[-1].natural < 0.9 * ls[-1].width:
            # the text runs on to the next page and its last line is short: the words move
            # down a little (more room between them on every line of the paragraph, the same
            # number of lines), so that the last line fills and no line has wide gaps
            lo, hi, best = 1.0, 1.6, None
            for _ in range(8):
                mid = (lo + hi) / 2
                l2 = break_lines(sp.words, sp.base, sp.lh, width_at, y, sp.align, tight * mid)
                if len(l2) == len(ls):
                    best, lo = l2, mid
                else:
                    hi = mid
            if best is not None and best[-1].natural > ls[-1].natural:
                ls = best
        if (not sp.cut and len(ls) > 1 and sp.align == "justify" and len(ls[-1].words) == 1
                and ls[-1].natural < 0.35 * ls[-1].width):
            # a paragraph that ends with one word alone on its last line: the spaces between
            # the words close up a little (never the letters) to take it into the line before
            for k in (0.92, 0.85, 0.8):
                l2 = break_lines(sp.words, sp.base, sp.lh, width_at, y, sp.align, tight * k)
                if len(l2) < len(ls):
                    ls = l2
                    break
            else:
                # it doesn't fit: a word of the line before comes down to it (never one word alone)
                prev, last = ls[-2], ls[-1]
                if len(prev.words) >= 3 and not prev.words[-2].glue:
                    w = prev.words.pop()
                    last.words.insert(0, w)
                    sp_w = space(sp.base)
                    prev.natural = sum(x.w for x in prev.words) + sp_w * sum(1 for x in prev.words[:-1] if not x.join)
                    last.natural = sum(x.w for x in last.words) + sp_w * sum(1 for x in last.words[:-1] if not x.join)
        for k, l in enumerate(ls):
            l.mt = sp.mt if k == 0 else 0.0
            l.mb = sp.mb if k == len(ls) - 1 else 0.0
            l.kind = sp.kind
        if ls and sp.cut and ls[-1].natural >= 0.6 * ls[-1].width:
            # the text runs on to the next page: its last line is justified, unless it is
            # short (its words would stand far apart)
            ls[-1].last = False
            ls[-1].force = getattr(sp, "force", False)
        if ls:
            y = ls[-1].y + ls[-1].h
        y += sp.mb
        lines += ls
    return lines, y


def even_paragraphs(lines):
    """even_lines on each paragraph of lines (a run of justified text lines, ending where a
    paragraph ends)."""
    run = []
    for l in list(lines) + [None]:
        if l is not None and getattr(l, "kind", "p") in ("p", "u") and l.align == "justify":
            if run and getattr(run[-1], "kind", "p") != getattr(l, "kind", "p"):
                even_lines(run)
                run = []
            run.append(l)
            if l.last:
                even_lines(run)
                run = []
        else:
            if run:
                even_lines(run)
            run = []


def pull_lone(lines):
    """The last line of a paragraph that holds one short word alone: the word before it comes
    down to it (never one word alone, RULES.md rule 8)."""
    for k in range(1, len(lines)):
        prev, last = lines[k - 1], lines[k]
        if (getattr(last, "kind", "p") != "p" or getattr(prev, "kind", "p") != "p" or not last.last or prev.last
                or len(last.words) != 1 or last.natural >= 0.35 * last.width or len(prev.words) < 3
                or prev.words[-2].glue):
            continue
        w = prev.words.pop()
        last.words.insert(0, w)
        for l in (prev, last):
            l.natural = sum(x.w for x in l.words) + space(l.base) * sum(1 for x in l.words[:-1] if not x.join)


def flush_end(lines, fold=False):
    """A paragraph whose last line is short ends flush instead: its words are spread over its
    lines (the last one justified too), as long as no space opens wider than it was or than
    3.5 normal spaces. fold: if that can't be done and the last line holds a word or two, they
    go up into the lines above (one line less). Returns True if the number of lines changed."""
    cut = max((k for k, l in enumerate(lines[:-1]) if l.align == "center"), default=None)
    if cut is not None:
        # the paragraphs before end in a centered line (see Word.brk): only the last one ends flush
        tail = lines[cut + 1:]
        changed = flush_end(tail, fold)
        lines[cut + 1:] = tail
        return changed
    if len(lines) < 2 or not lines[-1].last or lines[-1].align != "justify":
        return False
    if sum(w.w for w in lines[-1].words) >= lines[-1].width * 0.9:
        return False

    def attempt(ls):
        keep = [list(l.words) for l in ls]
        widest = max([space_ratio(l) for l in ls[:-1]] + [1.0])
        ls[-1].last = False
        for slack in (8, 30):         # a narrow search first (most columns need no more)
            even_lines(ls, slack=slack)
            if sum(w.w for w in ls[-1].words) >= ls[-1].width * 0.5:
                break
        ls[-1].force = True
        fits = all(sum(w.w for w in l.words) + sum(1 for w in l.words[:-1] if not w.join) * space(l.base) * 0.8
                   <= l.width + 0.01 for l in ls)
        lone = any(len(l.words) == 1 for l in ls[:-1])          # a word alone on a line (rule 8)
        if (fits and not lone and sum(w.w for w in ls[-1].words) >= ls[-1].width * 0.5
                and max(map(space_ratio, ls)) <= max(3.5, widest)):
            return True
        for l, ws in zip(ls, keep):
            l.words = ws
        ls[-1].last, ls[-1].force = True, False
        return False

    if attempt(lines):
        return False
    if fold and sum(w.w for w in lines[-1].words) < lines[-1].width * 0.35:
        last = lines.pop()
        lines[-1].words = lines[-1].words + last.words      # one line over-full, for now
        lines[-1].last = True
        if attempt(lines):
            return True
        lines[-1].words = lines[-1].words[:len(lines[-1].words) - len(last.words)]
        lines[-1].last = False
        lines.append(last)
    return False


def line_start(line):
    """Where the text of a line begins: (item, word)."""
    if not line.words:
        return None
    ref = line.words[0].ref
    if isinstance(ref, tuple) and ref and ref[0] in ("l", "h"):
        return (ref[1], 0)
    return next((w.ref for w in line.words if isinstance(w.ref, tuple) and isinstance(w.ref[0], int)), None)


def space_ratio(l):
    """How many normal spaces wide the spaces of a line come out when drawn (render.draw_line)."""
    ws = l.words
    gaps = sum(1 for w in ws[:-1] if not w.join)
    if gaps < 1 or l.align != "justify" or l.last:
        return 1.0
    total = sum(w.w for w in ws)
    fill = 0.2 if getattr(l, "force", False) else 0.35       # (as render.draw_line)
    if total < l.width * fill:
        return 1.0
    return justify_spacing(l, gaps, total)[0] / space(l.base)


def restack(lines):
    """Recompute the y of lines after their heights changed."""
    y = 0.0
    for l in lines:
        y += getattr(l, "mt", 0.0)
        l.y = y
        y += l.h + getattr(l, "mb", 0.0)
    return y


# ---------------------------------------------------------------- the engine

class Engine:
    def __init__(self, project, progress=None):
        self.P = project
        self.progress = progress
        self.warnings = []
        P = project
        wmm, hmm = page_mm(P)
        self.page_w = wmm * PT_PER_MM
        self.page_h = hmm * PT_PER_MM
        self.m = P["margin"] * PT_PER_MM
        # a book is bound on its inner side: extra margin there (the pages alternate)
        self.gutter = float(P.get("gutter") or 0) * PT_PER_MM if P.get("bookMode") else 0.0
        # in a volume of several books: whether the book's first page of text is a right-hand page
        self.parity = int(P.get("pageParity") or 0) % 2
        self.W = self.page_w - 2 * self.m - self.gutter
        self.body_h = self.page_h - 2 * self.m
        # the dedication at the foot of the first page
        self.ded_style = Style(P["mainFont"], 8.5)
        self.ded_lines = [l.strip() for l in str(P.get("dedication") or "").split("\n") if l.strip()]
        self.ded_lh = 8.5 * 1.45
        self.ded_h = (len(self.ded_lines) * self.ded_lh + 4 * PT_PER_MM) if self.ded_lines else 0.0
        self.gap = P["colGap"] * PT_PER_MM
        self.sgap = P["sectionGap"] * PT_PER_MM
        self.lh_k = P["lineHeight"]
        self.note_k = float(P.get("noteLineHeight") or 0) or max(1.2, P["lineHeight"] - 0.12)
        self.main = Style(P["mainFont"], P["mainSize"])
        self.main_lh = P["mainSize"] * self.lh_k
        # a verse's number: a little smaller than the text, bold, in the middle of the letters' height
        self.label_st = self.main.scaled(LABEL_K, bold=True)
        self.label_dy = (letter_h(self.main) - letter_h(self.label_st)) / 2
        self.head_style = Style(P["mainFont"], 9.0)
        self.head_h = (9.0 * 1.3 + 1 * PT_PER_MM + 2 * PT_PER_MM) if P["header"] else 0.0
        self.min_text_h = P["minLines"] * self.main_lh - 1

        self.all_items, self.count = parse_main(P["main"])
        if P.get("parashaInline"):
            # the parashot run on without a page of their own: the name is marked in the margin
            # by the parasha's first verse (marginMarks), and still heads the pages
            items, mark = [], None
            for it in self.all_items:
                if it["type"] == "h" and not it["noComm"] and re.match(r"^פרש(ת|ה)\s", it["text"]):
                    mark = it["text"]
                    continue
                if mark and it["type"] == "v":
                    it["mark"], mark = mark, None
                items.append(it)
            self.all_items = items
        self.comms = P["comms"]
        self.parsed = {}
        for i, c in enumerate(self.comms):
            entries, problem, _ = parse_comm(c, self.count)
            self.parsed[i] = entries
            if problem:
                self.warnings.append(f"{c['name']}: {problem}")
        # the shape of a Talmud page (RULES.md): the text in the middle, one commentary on the
        # inner side and one on the outer side, both above it too
        self.gm_mode = P.get("layout") == "gemara"
        self.gm_inner = next((i for i, c in enumerate(self.comms) if c["place"] == "inner"), None) if self.gm_mode else None
        self.gm_outer = next((i for i, c in enumerate(self.comms) if c["place"] == "outer"), None) if self.gm_mode else None
        self.gm = [c for c in (self.gm_inner, self.gm_outer) if c is not None]
        if self.gm_mode and not self.gm:
            self.warnings.append("בצורת דף גמרא: בחרו לפירוש אחד מיקום \"צד פנימי\" ולאחר \"צד חיצוני\".")
        # a place the shape has no room for goes under the text: a column beside the text on
        # a Talmud page, the sides of a Talmud page in a Mikraot Gedolot book, a second
        # commentary on the same side
        self.sides = [i for i, c in enumerate(self.comms) if c["place"] == "side" and not self.gm_mode]
        self.unders = [i for i, c in enumerate(self.comms) if c["place"] == "under"]
        self.bottoms = [i for i, c in enumerate(self.comms) if i not in self.sides + self.unders + self.gm]
        # two commentaries "half" one after the other: side by side under the text (pair_take)
        self.pair_of, self.pair_second = {}, set()
        halves = [i for i in self.bottoms if self.comms[i]["place"] == "half"]
        for a, b in zip(halves[::2], halves[1::2]):
            self.pair_of[a] = b
            self.pair_second.add(b)
        self.style = {i: Style(c["font"], float(c["size"])) for i, c in enumerate(self.comms)}
        self.dh_only = {i: dh_only(c) for i, c in enumerate(self.comms)}
        self.para_break = {i: para_break(c) for i, c in enumerate(self.comms)}
        self.side_lh = {i: self.comms[i]["size"] * self.lh_k for i in self.sides}
        self.fixed_lead = bool(P.get("fixedLeading"))
        if self.fixed_lead:
            # the same spacing on every page: the text's lines as set, a translation's lines an
            # exact part of them (two of its lines to a line of the text), so that its column
            # always ends with the text beside it
            for i in self.sides:
                j = max(1, int(self.main_lh // (self.comms[i]["size"] * 1.1)))
                self.side_lh[i] = self.main_lh / j
        self.note_lh = {i: self.comms[i]["size"] * self.note_k for i in self.bottoms + self.gm}

        labels = [it["label"] for it in self.all_items if it["type"] == "v" and not it["noComm"]]
        # each translation / commentary is one stream of entries in verse order
        self.streams, self.first_idx = {}, {}
        for i in self.sides + self.bottoms + self.gm:
            st, first = [], {}
            for v, raws in enumerate(self.parsed[i]):
                if not raws:
                    continue
                first[v] = len(st)
                if i in self.sides:
                    st.append({"v": v, "label": labels[v], "tokens": [t for r in raws for t in entry_tokens(r, self.dh_only[i])], "note": False})
                else:
                    for k, r in enumerate(raws):
                        # the verse's letter only before its first passage, not before each one
                        st.append({"v": v, "label": f"({labels[v]})" if k == 0 else "", "tokens": entry_tokens(r, self.dh_only[i]), "note": True,
                                   "p": k})
            self.streams[i], self.first_idx[i] = st, first
        self.ptrs = {i: (0, 0) for i in self.streams}
        self.sec_end = {}
        self.items = [it for it in self.all_items if not it["noComm"]]
        self.col_w = {}
        self.memo = {}
        self.ew_cache = {}
        self.iw_cache = {}
        self.br_cache = {}
        self.last_breath = 0.0
        # set while a page is chosen: the translation may go on under the text (band), the
        # text's words a little further apart
        self.allow_band = False
        self.text_tight = 1.0
        self.decided = {}
        self._auto_widths()

    # ------------------------------------------------------------ text of the page

    def segments(self, a, b, lst=None):
        lst = self.items if lst is None else lst
        segs = []
        last_i = b[0] if b[1] > 0 else b[0] - 1
        for i in range(a[0], min(last_i, len(lst) - 1) + 1):
            it = lst[i]
            n = len(it["words"]) if it["type"] == "v" else 0
            segs.append((i, it, a[1] if i == a[0] else 0, b[1] if i == b[0] else n))
        return segs

    def text_specs(self, segs, cut_at_end):
        P = self.P
        specs, para = [], []
        bold = self.main.with_bold(True)

        def flush():
            if para:
                specs.append(Spec(list(para), self.main, self.main_lh))
                para.clear()

        for i, it, frm, to in segs:
            if self.is_inline(it):
                # the chapter is marked inside the running text: its letter, larger and bold,
                # followed by verse 1 with its own letter
                letter = it["text"].split()[-1]
                st = self.main.scaled(1.4, bold=True)
                para.append(Word(letter, st, width(st, letter), ("h", i)))
                continue
            if it["type"] == "h":
                flush()
                st = self.main.scaled(1.2, bold=True)
                hw = words_of([(w, True) for w in it["text"].split()], st, lambda k, i=i: ("h", i))
                mt = 1 * PT_PER_MM if it["noComm"] else 0.0
                specs.append(Spec(hw, st, st.size * self.lh_k, "center", mt, 0.6 * PT_PER_MM if it["noComm"] else 0.0, kind="h"))
                continue
            if it.get("aliyah") and frm == 0 and not P.get("marginMarks"):
                # the aliyah, small and bold, inside the text before its first verse
                ast = self.main.scaled(0.68, bold=True)
                t = f"({it['aliyah']})"
                para.append(Word(t, ast, width(ast, t), ("l", i), glue=True))
            if P["numbers"] and frm == 0:
                # the verse's number goes with its first word, never alone at the end of a line
                lst_ = self.label_st
                para.append(Word(it["label"], lst_, width(lst_, it["label"]), ("l", i), glue=True, dy=self.label_dy))
            para.extend(self.item_words(i, it)[frm:to])
            und = []
            if to == len(it["words"]) and it["idx"] >= 0:
                for u in self.unders:
                    ent = self.parsed[u][it["idx"]]
                    if ent:
                        st = self.style[u]
                        toks = [t for r in ent for t in entry_tokens(r, self.dh_only[u])]
                        und.append(Spec(words_of(toks, st), st, st.size * self.note_k, mt=0.3 * PT_PER_MM, kind="u"))
            if to == len(it["words"]) and it.get("sec"):
                # the end of an open / a closed section: its letter, bold, in another font, the
                # text running on (the letter is never alone at the start of a line)
                sst = Style(SECTION_FONT, self.main.size, True)
                if para:
                    para[-1].glue = True
                para.append(Word(it["sec"], sst, width(sst, it["sec"]), ("l", i)))
            if P["verseNewLine"] or und:
                flush()
                specs.extend(und)
        flush()
        if cut_at_end and specs:
            specs[-1].cut = True
            specs[-1].force = True
        return specs

    def item_words(self, i, it):
        """The words of a verse of the text (made once: they are measured with the text's style)."""
        key = (id(it), i, self.main.size)   # its words know its place in the list (a haftara's verses, and the
                            # whole book when the translation column is measured, are other lists)
        ws = self.iw_cache.get(key)
        if ws is None:
            ws = words_of(it["words"], self.main, lambda k: (i, k))
            self.iw_cache[key] = ws
        return ws

    def is_inline(self, it):
        return (it["type"] == "h" and self.P.get("inlineChapters")
                and re.match(r"^פרק\s+\S+$", it["text"]) is not None)

    def is_break(self, it):
        """Whether an item breaks the running text (a heading on its own line)."""
        return it["type"] == "h" and not self.is_inline(it)

    # ------------------------------------------------------------ streams

    def list_from(self, c, ptr, max_v):
        st, out = self.streams[c], []
        for j in range(ptr[0], len(st)):
            e = st[j]
            if max_v is not None and e["v"] > max_v:
                break
            if j == ptr[0] and ptr[1]:
                out.append(dict(e, start=ptr[1], cont=True, j=j))
            else:
                out.append(dict(e, start=0, cont=False, j=j))
        return out

    def lst_key(self, c, lst):
        """What a list of a commentary's passages is: which passages, from which word."""
        if not lst:
            return (c,)
        return (c, lst[0]["j"], lst[0]["start"] if lst[0]["cont"] else 0, lst[-1]["j"])

    def entry_words(self, c, lst):
        """The words of the entries in lst: each entry's label (bold), then its words. A
        word's ref is (entry index, word index), the label's ('L', entry index)."""
        words = []
        for e in lst:
            key = (c, e["j"])
            ws = self.ew_cache.get(key)
            if ws is None:
                base = self.style[c]
                bold = base.with_bold(True)
                j = e["j"]
                # (the verse's number never ends a line: it goes with the first word of its passage)
                # what is in parentheses inside the passage (a source) is a little smaller; the
                # number of the verse it is on, "(יא)", is not
                small, sbold = base.scaled(PAREN_K), bold.scaled(PAREN_K)
                lab = bold
                ws = [Word(e["label"], lab, width(lab, e["label"]), ("L", j), glue=True)] if e["label"] else []
                depth = 0
                for k, (t, b) in enumerate(e["tokens"]):
                    inside = depth > 0 or t.startswith("(")
                    depth = max(0, depth + t.count("(") - t.count(")"))
                    st = (sbold if b else small) if inside else (bold if b else base)
                    ws.append(Word(t, st, width(st, t), (j, k)))
                if self.para_break[c] and len(ws) > (1 if e["label"] else 0):
                    ws[-1] = replace(ws[-1], brk=True)     # each passage a paragraph of its own
                self.ew_cache[key] = ws
            skip = 1 if e["label"] else 0
            words.extend(ws[skip + e["start"]:] if e["cont"] else ws)
        return words

    def advance(self, ptr, words, n_taken, n_entries):
        if n_taken >= len(words):
            return (ptr[0] + n_entries, 0)
        ref = words[n_taken].ref
        if ref[0] == "L":
            return (ref[1], 0)
        return (ref[0], ref[1])

    def started(self, c, v, ptr):
        idx = self.first_idx[c].get(v)
        if idx is None:
            return True
        return ptr[0] > idx or (ptr[0] == idx and ptr[1] >= 3)

    def done(self, c, ptr):
        return ptr[0] >= self.sec_end.get(c, len(self.streams[c]))

    def broken(self, key, words, base, lh, w, tight=1.0):
        """break_lines of words at the fixed width w, kept by key (the commentary and the
        passages the words are made of), since a page is tried many times with the same."""
        k = (key, round(w, 3), lh, tight)
        hit = self.br_cache.get(k)
        if hit is None:
            lines = break_lines(words, base, lh, full_width(w), tight=tight)
            pos, hit = 0, []
            for l in lines:
                hit.append((pos, pos + len(l.words), l.right, l.width, l.natural, l.last, l.align))
                pos += len(l.words)
            if len(self.br_cache) > 20000:
                self.br_cache.clear()
            self.br_cache[k] = hit
        return [Line(words[a:b], right, width_, nat, lh, base, align, last, n * lh)
                for n, (a, b, right, width_, nat, last, align) in enumerate(hit)]

    def take(self, words, base, lh, w, max_lines, tight=1.0, width_at=None, key=None):
        """The first max_lines lines of words at width w (or in the shape width_at; a new
        entry is not started with fewer than three of its words). Returns (lines, number of
        words taken). key: what the words are (see broken)."""
        shape = width_at or full_width(w)
        if key is not None and width_at is None:
            lines = self.broken(key, words, base, lh, w, tight)
        else:
            lines = break_lines(words, base, lh, shape, tight=tight)
        if len(lines) <= max_lines:
            return lines, len(words)
        lines = lines[:max(0, max_lines)]
        n = sum(len(l.words) for l in lines)
        # find where the entry that is cut began
        k = n - 1
        while k >= 0 and words[k].ref[0] != "L" and words[k].ref[1] != 0:
            k -= 1
        if k > 0 and words[k].ref[0] != "L" and words[k - 1].ref == ("L", words[k].ref[0]):
            k -= 1      # the entry's letter goes with it
        taken = n - k - (1 if k >= 0 and words[k].ref[0] == "L" else 0)
        if k >= 0 and 0 < taken < 3:
            lines = break_lines(words[:k], base, lh, shape, tight=tight)
            n = k
        if lines:
            lines[-1].last = False
        return lines, n

    # ------------------------------------------------------------ geometry

    def side_of(self, c):
        """Which side of the text a translation column stands on. In book form it is
        always the inner side: the book opens on a left-hand page, whose inner side is
        the right, and the pages alternate from there."""
        if self.P.get("bookMode"):
            return "right" if (len(self.pages) + self.parity) % 2 == 0 else "left"
        return "right" if self.comms[c]["side"] == "right" else "left"

    def side_width(self, c):
        return self.W * self.col_w[c] / 100 - self.gap / 2

    def width_at(self, heights):
        cols = [(heights.get(c, 0), self.side_of(c) == "right", self.side_width(c) + self.gap) for c in self.sides]
        W = self.W

        def f(y):
            right = left = 0.0
            for h, on_right, w in cols:
                if h > y + EPS:
                    if on_right:
                        right += w
                    else:
                        left += w
            return right, W - right - left
        return f

    def title_h(self, c):
        if not self.P["names"]:
            return 0.0
        h = self.style[c].size * 1.05 * self.lh_k + 0.5 * PT_PER_MM
        if self.fixed_lead and c in self.side_lh:
            h = math.ceil(h / self.side_lh[c] - 0.01) * self.side_lh[c]     # (whole lines of the column)
        return h

    def note_title_h(self, c):
        if not self.P["names"]:
            return 0.0
        return self.style[c].size * 1.1 * self.note_k + 0.5 * PT_PER_MM

    def note_col_w(self, c):
        n = self.comms[c]["cols"]
        return (self.W - (n - 1) * self.gap) / n

    def note_pad(self):
        return self.sgap * 0.6

    def section_h(self, c, n_lines, nlh=None):
        rows = math.ceil(n_lines / self.comms[c]["cols"])
        return self.note_pad() + self.note_title_h(c) + rows * (nlh or self.note_lh[c])

    def sec_rows(self, s):
        """The rows a section of the page takes (a pair of commentaries side by side: its own)."""
        if s.get("pair"):
            return s["rows"]
        return len(s["lines"]) if s.get("wide") else math.ceil(len(s["lines"]) / self.comms[s["c"]]["cols"])

    def widen_short(self, r):
        """A commentary in columns that takes only a row or two of the page (and ends there)
        is set in one column the width of the page, its last line in the middle."""
        for s in r["sections"]:
            c = s["c"]
            if s.get("pair") or s.get("wide") or s["cut"] or self.comms[c]["cols"] < 2 or self.sec_rows(s) > 2:
                continue
            # (an entry's number goes with the word after it)
            words = [replace(w, glue=True) if w.ref and w.ref[0] == "L" else w for l in s["lines"] for w in l.words]
            lines = break_lines(words, self.style[c], s["nlh"], full_width(self.W))
            if len(lines) > self.sec_rows(s):
                continue
            if len(lines) > 1 and len(lines[-1].words) == 1:
                # not one word alone on the last line: the one before it goes down with it (and
                # an entry's number before that one, with them)
                prev, last = lines[-2], lines[-1]
                n = 2 if len(prev.words) > 1 and prev.words[-2].glue else 1
                if len(prev.words) >= n + 2:
                    for _ in range(n):
                        last.words.insert(0, prev.words.pop())
                    for l in (prev, last):
                        l.natural = sum(x.w for x in l.words) + space(l.base) * sum(1 for x in l.words[:-1] if not x.join)
            for j, l in enumerate(lines):
                l.last = j == len(lines) - 1
                l.y = j * s["nlh"]
            lines[-1].align = "center"
            s["lines"], s["wide"] = lines, True
            s["h"] = self.sec_h(s)

    def sec_h(self, s, nlh=None):
        return self.note_pad() + self.note_title_h(s["c"]) + self.sec_rows(s) * (nlh or s["nlh"])

    def half_w(self):
        return (self.W - self.gap) / 2

    def pair_take(self, a, b, lst_a, lst_b, rows, tight=1.0):
        """Two commentaries side by side under the text, each in half the width; when one of
        them ends, the other goes on under both (the shape of an L). Returns (lines of a,
        words of a taken, lines of b, words of b taken, rows)."""
        if rows < 1:
            return [], 0, [], 0, 0
        half, W = self.half_w(), self.W
        nlh = max(self.note_lh[a], self.note_lh[b])
        wa = self.entry_words(a, lst_a) if lst_a else []
        wb = self.entry_words(b, lst_b) if lst_b else []
        right_a, right_b = (lambda y: (0.0, half)), (lambda y: (half + self.gap, half))
        if not wa or not wb:
            c, ws = (a, wa) if wa else (b, wb)
            lines, n = self.take(ws, self.style[c], nlh, W, rows, tight, key=self.lst_key(c, lst_a or lst_b))
            return (lines, n, [], 0, len(lines)) if wa else ([], 0, lines, n, len(lines))
        na = len(self.broken(self.lst_key(a, lst_a), wa, self.style[a], nlh, half, tight))
        nb = len(self.broken(self.lst_key(b, lst_b), wb, self.style[b], nlh, half, tight))
        if min(na, nb) >= rows:
            la, ta = self.take(wa, self.style[a], nlh, half, rows, tight, width_at=right_a)
            lb, tb = self.take(wb, self.style[b], nlh, half, rows, tight, width_at=right_b)
            return la, ta, lb, tb, max(len(la), len(lb))
        # the longer one goes on in its half for one more row, under which the shorter one has
        # ended: an empty row there shows where the one ends and the other spreads under both
        split = (min(na, nb) + 1) * nlh - EPS
        if na <= nb:
            la, ta = self.take(wa, self.style[a], nlh, half, na, tight, width_at=right_a)
            lb, tb = self.take(wb, self.style[b], nlh, W, rows, tight,
                               width_at=lambda y: right_b(y) if y < split else (0.0, W))
        else:
            lb, tb = self.take(wb, self.style[b], nlh, half, nb, tight, width_at=right_b)
            la, ta = self.take(wa, self.style[a], nlh, W, rows, tight,
                               width_at=lambda y: right_a(y) if y < split else (0.0, W))
        return la, ta, lb, tb, max(len(la), len(lb))

    def _auto_widths(self):
        """Give an automatic-width translation column the share of the line at which the
        text and the translation come out the same height, so they run out together."""
        for c in self.sides:
            self.col_w[c] = min(60, max(10, float(self.comms[c]["width"] or 30)))
        sample = self.items[:600]
        segs = [(i, it, 0, len(it["words"]) if it["type"] == "v" else 0) for i, it in enumerate(sample)]
        specs = self.text_specs(segs, False)
        verses = {it["idx"] for it in sample if it["type"] == "v"}
        for c in self.sides:
            if not self.comms[c]["autoW"]:
                continue
            toks = [t for v, raws in enumerate(self.parsed[c]) if v in verses for r in raws for t in entry_tokens(r, self.dh_only[c])]
            if not toks:
                continue
            sw = words_of(toks, self.style[c])
            others = sum(self.col_w[o] for o in self.sides if o != c)
            lo, hi = AUTO_MIN, min(AUTO_MAX, 90.0 - others)
            for _ in range(9):
                w = (lo + hi) / 2
                _, h_main = layout_specs(specs, full_width(self.W * (100 - others - w) / 100))
                n_side = len(break_lines(sw, self.style[c], self.side_lh[c], full_width(self.W * w / 100)))
                if n_side * self.side_lh[c] > h_main * 0.89:
                    lo = w
                else:
                    hi = w
            self.col_w[c] = round(hi, 1)
        total = sum(self.col_w[c] for c in self.sides)
        if total > 75:
            self.warnings.append("סכום רוחב הטורים הצמודים גדול מדי — הוקטן כך שלטקסט העיקרי יישאר 25%.")
            for c in self.sides:
                self.col_w[c] *= 75 / total

    # ------------------------------------------------------------ one page

    def compose(self, a, b, force=False, pre=None, comm_only=False, tight=1.0):
        """Lay out the page that holds the text from a to b. pre: lines of a haftara's
        end set above it. comm_only: a page of the commentaries under the text only.
        The same page is tried many times while a page is chosen: it is laid out once."""
        key = (a, b, force, id(pre), comm_only, tight, tuple(sorted(self.ptrs.items())),
               tuple(sorted(self.col_w.items())), (len(self.pages) + self.parity) % 2, self.allow_band, self.text_tight)
        hit = self.memo.get(key)
        if hit is not None:
            return hit
        self.breathe()
        r = self._compose(a, b, force, pre, comm_only, tight)
        self.memo[key] = r
        return r

    def breathe(self):
        """Let the window answer now and then during a long layout."""
        if self.progress:
            now = time.monotonic()
            if now - self.last_breath > 0.1:
                self.last_breath = now
                self.progress(len(self.pages))

    def _compose(self, a, b, force=False, pre=None, comm_only=False, tight=1.0):
        if self.gm_mode:
            return self._compose_gm(a, b, force, pre, comm_only)
        items = self.items
        segs = self.segments(a, b)
        at_end = b[0] >= len(items)
        # the text on the page ends on a full line unless the section or a paragraph ends here
        cut = b[1] > 0 or (not at_end and not self.is_break(items[b[0]]) and not self.P["verseNewLine"])
        r = {"a": a, "b": b, "at_end": at_end, "pre": pre, "ptrs": dict(self.ptrs), "side": {}, "sections": [],
             "state": (dict(self.col_w), self.allow_band, self.text_tight, comm_only),
             "side_dir": {c: self.side_of(c) for c in self.sides},
             "post": None, "req_fit": True, "side_short": False}
        max_v = last_full = -1
        for i in range(min(b[0] if b[1] > 0 else b[0] - 1, len(items) - 1), -1, -1):
            if items[i]["type"] == "v":
                max_v = items[i]["idx"]
                break
        for i in range(min(b[0] - 1, len(items) - 1), -1, -1):
            if items[i]["type"] == "v":
                last_full = items[i]["idx"]
                break
        used = self.head_h + (pre["h"] + self.sgap + 3 * PT_PER_MM if pre else 0.0)
        avail = self.contentH - used

        # Translation columns beside the text. A column runs the full height of the text and
        # ends with it on the same line; the translation of the last verse may continue at
        # the top of the column on the next page, but never comes before its verse. Only
        # when the translation runs out (at the end of a section) does the text continue
        # under the column.
        specs = self.text_specs(segs, cut)
        heights, info = {}, {}
        for c in self.sides:
            ptr = self.ptrs[c]
            lst = self.list_from(c, ptr, max_v)
            words = self.entry_words(c, lst)
            lines = self.broken(self.lst_key(c, lst), words, self.style[c], self.side_lh[c], self.side_width(c))
            th = self.title_h(c) if lines else 0.0
            info[c] = {"lst": lst, "words": words, "nat": lines, "th": th, "ptr": ptr}
            heights[c] = 1e9 if lines and segs else 0.0
        text_lines, text_h = layout_specs(specs, self.width_at(heights), self.text_tight)
        r["col_full"] = True
        if segs:
            short = False
            for c in self.sides:
                inf = info[c]
                if not inf["nat"]:
                    continue
                # as many lines as are closest to the height of the text (their spacing is
                # then opened or closed by at most half a line over the column)
                cap = max(1, int(round((text_h - inf["th"]) / self.side_lh[c])))
                nat = inf["nat"]
                if 1 < len(nat) <= cap and sum(w.w for w in nat[-1].words) < nat[-1].width * 0.5:
                    # the translation ends on the page with a word or two on its last line: they
                    # go up into the lines above (a little closer), so the column ends flush
                    tighter = break_lines(inf["words"], self.style[c], self.side_lh[c], full_width(self.side_width(c)), tight=0.8)
                    if len(tighter) < len(nat):
                        inf["nat"] = tighter
                if len(inf["nat"]) >= cap:
                    inf["k"], inf["mode"] = cap, "full"
                else:
                    inf["k"], inf["mode"] = len(inf["nat"]), "wrap"
                    heights[c] = inf["th"] + len(inf["nat"]) * self.side_lh[c]
                    short = True
            if short:
                r["col_full"] = False
                text_lines, text_h = layout_specs(specs, self.width_at(heights), self.text_tight)
        top_h = text_h
        for c in self.sides:
            inf = info[c]
            slh = self.side_lh[c]
            if not inf["nat"] or comm_only:
                r["side"][c] = {"col": [], "band": [], "th": 0.0, "mode": "wrap", "slh": slh, "h": 0.0}
                r["ptrs"][c] = inf["ptr"]
                continue
            band, n_band, col_lines = [], 0, []
            if segs:
                col_lines = inf["nat"][:inf["k"]]
                if inf["mode"] == "full" and col_lines and inf["k"] < len(inf["nat"]):
                    col_lines[-1].last = False
                mode = inf["mode"]
                n_c = sum(len(l.words) for l in col_lines)
                if inf["k"] < len(inf["nat"]) and (at_end or (self.allow_band and self.leaves_unstarted(inf, n_c))):
                    # the end of the parasha, or the column can't reach the translation of every
                    # verse on the page: the rest of the translation goes under the text
                    room = avail - max(top_h, inf["th"] + len(col_lines) * slh) - 1 * PT_PER_MM
                    max_lines = int((room + EPS) // slh) if room > 0 else 0
                    band, n_band = self.take(inf["words"][n_c:], self.style[c], slh, self.W, max_lines)
                    if band:
                        top_h = max(top_h, inf["th"] + len(col_lines) * slh) + 1 * PT_PER_MM + len(band) * slh
            else:
                # no text left on the page: what remains of the translation goes across the page
                room = avail - top_h - 1 * PT_PER_MM
                max_lines = int((room + EPS) // slh) if room > 0 else 0
                if force and max_lines < 1:
                    max_lines = 1
                band, n_band = self.take(inf["words"], self.style[c], slh, self.W, max_lines)
                if band:
                    top_h += 1 * PT_PER_MM + len(band) * slh
                mode = "band"
            n_col = sum(len(l.words) for l in col_lines)
            r["ptrs"][c] = self.advance(inf["ptr"], inf["words"], n_col + n_band, len(inf["lst"]))
            h = (inf["th"] + len(col_lines) * slh) if col_lines else 0.0
            top_h = max(top_h, h) if mode != "band" and not band else top_h
            r["side"][c] = {"col": col_lines, "band": band, "th": inf["th"] if col_lines else 0.0, "mode": mode,
                            "slh": slh, "h": h}
        r["text"] = text_lines
        r["text_h"] = text_h
        r["top_h"] = top_h
        top_fits = used + top_h <= self.contentH + EPS
        r["top_fits"] = top_fits

        # commentaries under the text
        room = self.contentH - used - top_h - self.sgap
        self.place_bottoms(r, room, last_full, max_v, force, tight, top_fits)
        r["max_v"] = max_v
        r["min_v"] = next((it["idx"] for _, it, _, _ in segs if it["type"] == "v"), None)
        r["req_fit"] = r["req_fit"] and r["start_ok"]
        if not r["req_fit"] and tight == 1.0 and segs and not force:
            # a little less room between the words of the commentaries (over all their lines)
            r2 = self._compose(a, b, force, pre, comm_only, 0.88)
            if r2["req_fit"]:
                return r2
        return r

    def even_page(self, r):
        """The page is chosen: the words of each paragraph on it are spread over its lines
        again, so that the spaces come out even (RULES.md, rule 8). The number of lines stays,
        so nothing else on the page moves."""
        # in the text a line may end after a maqaf (only now: the page itself was laid out with
        # whole words, so allowing it changes nothing but the spaces)
        for l in r["text"]:
            if getattr(l, "kind", "p") == "p":
                l.words = split_maqaf(l.words)
        text = [l for l in r["text"] if getattr(l, "kind", "p") == "p"]
        if text and not r["at_end"] and "gm" not in r and text[-1].last:
            # the text goes on on the next page but its last line here is short: it ends flush
            # (the words spread over the paragraph's lines, or a word or two left alone go up)
            k = len(r["text"])
            while k > 0 and getattr(r["text"][k - 1], "kind", "p") == "p" and (k == len(r["text"]) or not r["text"][k - 1].last):
                k -= 1
            run = r["text"][k:]
            before = list(run)
            if flush_end(run, fold=True):
                gone = [l for l in before if l not in run]
                r["text"] = [l for l in r["text"] if l not in gone]
                r["text_h"] = restack(r["text"])
                self.recompute_top(r)
        even_paragraphs(r["text"])
        pull_lone(r["text"])
        ends_here = lambda c: r["at_end"] and self.done(c, r["ptrs"][c]) and not r.get("more")
        for c, s in r["side"].items():
            # the column may lose a line only where nothing is laid out under it (the text
            # beside it ends higher); otherwise it keeps its lines
            if not ends_here(c):
                lowest = s["col"] and not s["band"] and s["h"] >= r["text_h"] - EPS
                saved = [(l, list(l.words), l.last, getattr(l, "force", False)) for l in s["col"]]
                h0, top0 = s["h"], r["top_h"]
                if flush_end(s["col"], fold=bool(lowest)):
                    s["h"] = s["th"] + len(s["col"]) * s["slh"]
                    self.recompute_top(r)
                    if not self.fills(r):
                        s["col"][:] = [l for l, _, _, _ in saved]
                        for l, ws, last, force in saved:
                            l.words, l.last, l.force = ws, last, force
                        s["h"], r["top_h"] = h0, top0
                        flush_end(s["col"])
                flush_end(s["band"])
            even_paragraphs(s["col"])
            even_paragraphs(s["band"])
        for s in r["sections"]:
            if s.get("pair"):
                # side by side: each column ends on a full line, keeping its rows (the L stays)
                for c, lines in ((s["c"], s["lines"]), (s["c2"], s["lines2"])):
                    if lines and not ends_here(c):
                        flush_end(lines)
                    even_paragraphs(lines)
                continue
            if not ends_here(s["c"]):
                saved = [(l, list(l.words), l.last, getattr(l, "force", False)) for l in s["lines"]]
                h0 = s["h"]
                if flush_end(s["lines"], fold=True):
                    s["h"] = self.sec_h(s)
                    if s["h"] < h0 - EPS and not self.fills(r):
                        # one row less would leave room the page can't spread: as it was
                        s["lines"][:] = [l for l, _, _, _ in saved]
                        for l, ws, last, force in saved:
                            l.words, l.last, l.force = ws, last, force
                        s["h"] = h0
                        flush_end(s["lines"])
            even_paragraphs(s["lines"])
        for c, lines in r.get("gm", {}).items():
            # a Talmud page: a column ends flush with a full line
            if not (r["at_end"] and self.done(c, r["ptrs"][c]) and not r.get("more")):
                flush_end(lines)
            even_paragraphs(lines)
        if r.get("post"):
            for l in r["post"]["lines"]:
                if getattr(l, "kind", "p") == "p":
                    l.words = split_maqaf(l.words)
            even_paragraphs(r["post"]["lines"])

    def side_end_fill(self, r):
        """How full the last line of a translation column that ends on the page is (1 when it
        doesn't end on the page, or ends with a full line)."""
        fill = 1.0
        for c, s in r["side"].items():
            col = s["col"]
            if len(col) > 1 and col[-1].last:
                fill = min(fill, sum(w.w for w in col[-1].words) / col[-1].width)
        return fill

    def thin_text(self, r):
        """Whether the page has only one line of text (no heading) over its commentaries."""
        if not (r["sections"] or r.get("gm") or r["at_end"]) or any(l.kind == "h" for l in r["text"]):
            return False
        return len([l for l in r["text"] if l.kind == "p"]) == 1

    def text_opens(self, r):
        """fixedLeading: whether the room left on the page is more than its commentaries'
        lines can take, so that the text's lines must open too."""
        if r["at_end"] and not r.get("more"):
            return False
        spare = self.contentH - self.total_h(r)
        rows = sum(self.sec_rows(s) * s["nlh"] for s in r["sections"])
        return spare > 0.5 + self.comm_headroom(r["sections"]) * rows

    def comm_headroom(self, secs, cap=None):
        """fixedLeading: by how much (a share of their spacing) the commentaries' lines may
        still open together, so that none opens past LEAD_CAP times its normal spacing."""
        return max(0.0, min([(cap or LEAD_CAP) * self.note_lh[s["c"]] / s["nlh"] - 1 for s in secs] or [0.0]))

    def fills(self, r):
        """Whether the page comes out without a hole: the room left can be spread over its
        lines (with no commentary, only the text's lines open, as justify does)."""
        spare = self.contentH - self.total_h(r)
        if r["sections"] or r["at_end"] or "gm" in r:
            return self.can_close(r, spare)
        text = [l for l in r["text"] if l.kind == "p"]
        return spare < self.main_lh * 1.5 or bool(text) and spare / len(text) <= self.main_lh * 0.16

    def leaves_unstarted(self, inf, n):
        """Whether, after its first n words, a translation's entries on the page leave a verse
        whose translation hasn't begun."""
        e, w = self.advance(inf["ptr"], inf["words"], n, len(inf["lst"]))
        return any(x["j"] > e or (x["j"] == e and w == 0) for x in inf["lst"])

    def page_unstarted(self, r):
        """How many verses with text on the page have no translation begun on it (or before)."""
        lo, hi = r.get("min_v"), r.get("max_v")
        if lo is None or hi is None or hi < 0:
            return 0
        n = 0
        for c in self.sides:
            e, w = r["ptrs"].get(c, self.ptrs[c])
            for v in range(lo, hi + 1):
                idx = self.first_idx[c].get(v)
                if idx is not None and not (e > idx or (e == idx and w > 0)):
                    n += 1
        return n

    # ------------------------------------------------------------ a Talmud page

    def gm_geometry(self):
        """(inner on the right?, the text column's width, a side column's width, half the
        width) of a Talmud page."""
        W, gap = self.W, self.gap
        wm = W * float(self.P.get("gmMain") or 40) / 100
        ws = (W - wm - 2 * gap) / 2
        inner_right = not self.P.get("bookMode") or (len(self.pages) + self.parity) % 2 == 0
        return inner_right, wm, ws, (W - gap) / 2

    def gm_band(self):
        """The height of the band of the commentaries above the text on a Talmud page."""
        if not self.gm_mode:
            return 0.0
        return int(self.P.get("gmBand", 4) or 0) * max([self.note_lh[c] for c in self.gm] or [self.main_lh])

    def justify_gm(self, r):
        """A Talmud page: the room left at its foot is spread evenly over all its lines under
        the band — the text and both commentaries alike, every place moved down in the same
        proportion, so nothing comes to overlap (at most GM_STRETCH more per line)."""
        if r["at_end"] and not r.get("more"):
            return
        used = self.head_h + (r["pre"]["h"] + self.sgap + 3 * PT_PER_MM if r["pre"] else 0.0)
        avail = self.contentH - used - (self.notes_h(r) if r["sections"] else 0.0)
        if r.get("post"):
            avail -= r["post"]["mt"] + r["post"]["h"]     # a haftara beginning under it
        band = self.gm_band()
        lines = list(r["text"]) + [l for ls in r["gm"].values() for l in ls]
        bottom = max([band] + [l.y + l.h for l in lines])
        if bottom <= band + EPS or avail <= bottom + 0.3:
            return
        k = (avail - band) / (bottom - band)
        if k > 1 + GM_STRETCH:
            return
        for l in lines:
            if l.y >= band - EPS:
                l.y = band + (l.y - band) * k
                l.h *= k
        r["top_h"] = avail if r["text"] or r["gm"] else r["top_h"]

    def _compose_gm(self, a, b, force, pre, comm_only):
        """A Talmud page: the band of both commentaries at the top (gmBand lines), then the
        text in the middle with a commentary on each side. Below the end of the text the
        commentaries widen, each to half the page (or the whole of it when the other has
        ended); below the end of a commentary the text widens into its side."""
        items = self.items
        segs = [] if comm_only else self.segments(a, b)
        at_end = b[0] >= len(items) and not comm_only
        cut = b[1] > 0 or (not at_end and b[0] < len(items) and not self.is_break(items[b[0]]) and not self.P["verseNewLine"])
        r = {"a": a, "b": b, "at_end": at_end, "pre": pre, "ptrs": dict(self.ptrs), "side": {}, "sections": [],
             "state": (dict(self.col_w), self.allow_band, self.text_tight, comm_only),
             "post": None, "req_fit": True, "side_short": False, "col_full": True, "gm": {}}
        max_v = last_full = -1
        for i in range(min(b[0] if b[1] > 0 else b[0] - 1, len(items) - 1), -1, -1):
            if items[i]["type"] == "v":
                max_v = items[i]["idx"]
                break
        for i in range(min(b[0] - 1, len(items) - 1), -1, -1):
            if items[i]["type"] == "v":
                last_full = items[i]["idx"]
                break
        used = self.head_h + (pre["h"] + self.sgap + 3 * PT_PER_MM if pre else 0.0)
        avail = self.contentH - used
        inner_right, wm, ws, half = self.gm_geometry()
        W, gap = self.W, self.gap
        band = self.gm_band()
        # where each column stands, as (right offset, width): the inner side first
        side_col = {"I": (0.0, ws), "O": (ws + gap + wm + gap, ws)}
        side_half = {"I": (0.0, half), "O": (half + gap, half)}
        if not inner_right:
            side_col = {"I": side_col["O"], "O": side_col["I"]}
            side_half = {"I": side_half["O"], "O": side_half["I"]}
        mid = (ws + gap, wm)
        role = {"I": self.gm_inner, "O": self.gm_outer}
        INF = 1e9
        ends = {"I": INF if self.gm_inner is not None else 0.0, "O": INF if self.gm_outer is not None else 0.0,
                "M": INF if segs else 0.0}

        def main_at(y):
            lo, hi = mid[0], mid[0] + mid[1]           # from the right
            for k in ("I", "O"):
                if ends[k] <= y + EPS:
                    off, w = side_col[k]
                    lo, hi = min(lo, off), max(hi, off + w)
            return lo, hi - lo

        def side_at(k, lh):
            other = "O" if k == "I" else "I"

            def f(y):
                # the band above the text: a line that fits in it whole; below the text: once
                # the text has ended
                if y + lh <= band + EPS or ends["M"] <= y + EPS:
                    return (0.0, W) if ends[other] <= y + EPS else side_half[k]
                return side_col[k]
            return f

        specs = self.text_specs(segs, cut)
        lists = {}
        for k, c in role.items():
            if c is None:
                continue
            ptr = self.ptrs[c]
            alll = self.list_from(c, ptr, max_v)
            lists[k] = (c, ptr, self.list_from(c, ptr, last_full), alll, self.entry_words(c, alll))
        text_lines, text_h = [], 0.0
        side_lines = {}
        for _ in range(8):
            before = dict(ends)
            if segs:
                text_lines, text_h = layout_specs(specs, lambda y: main_at(y + band), self.text_tight)
                ends["M"] = band + text_h
            for k, (c, ptr, req, alll, words) in lists.items():
                lh = self.note_lh[c]
                lines = break_lines(words, self.style[c], lh, side_at(k, lh))
                if len(lines) > 1 and sum(w.w for w in lines[-1].words) < lines[-1].width * 0.5:
                    # a short last line: rather its words in the lines above, a little closer
                    # (the column then ends flush, see even_page)
                    tighter = break_lines(words, self.style[c], lh, side_at(k, lh), tight=0.8)
                    if len(tighter) < len(lines):
                        lines = tighter
                fit = [l for l in lines if l.y + lh <= avail + EPS]
                if len(fit) == len(lines):
                    side_lines[k] = (lines, len(words))
                    ends[k] = lines[-1].y + lh if lines else 0.0
                else:
                    taken, n = self.take(words, self.style[c], lh, None, len(fit), width_at=side_at(k, lh))
                    side_lines[k] = (taken, n)
                    ends[k] = INF
            if ends == before:
                break
        for l in text_lines:
            l.y += band
        top_h = max([ends["M"] if segs else 0.0] + [l.y + l.h for k in side_lines for l in side_lines[k][0]])
        r["text"], r["text_h"], r["top_h"] = text_lines, text_h, top_h
        r["top_fits"] = top_fits = (not segs) or ends["M"] <= avail + EPS
        extra = []
        for k, (c, ptr, req, alll, words) in lists.items():
            lines, n = side_lines.get(k, ([], 0))
            r["gm"][c] = lines
            r["ptrs"][c] = self.advance(ptr, words, n, len(alll))
            e, w = r["ptrs"][c]
            if req and not (e > req[-1]["j"] or (e == req[-1]["j"] and n >= len(words))):
                r["req_fit"] = False
            extra.append((c, ptr, alll))
        room = self.contentH - used - top_h - self.sgap
        self.place_bottoms(r, room, last_full, max_v, force, 1.0, top_fits, extra)
        r["max_v"] = max_v
        r["min_v"] = next((it["idx"] for _, it, _, _ in segs if it["type"] == "v"), None)
        r["req_fit"] = r["req_fit"] and r["start_ok"]
        return r

    def place_bottoms(self, r, room, last_full, max_v, force, tight, top_fits, extra=()):
        """The commentaries under the text, in room: what the page owes them (the verses
        completed on it) in full if it can (req_fit), and as much more as fits. Sets the
        pointers, start_ok and late_v (extra: more (c, ptr, alll) to check the start of)."""
        plans = []
        for c in self.bottoms:
            ptr = self.ptrs[c]
            req = self.list_from(c, ptr, last_full)
            alll = self.list_from(c, ptr, max_v)
            req_h = 0.0
            if c in self.pair_of:
                d = self.pair_of[c]
                req_d = self.list_from(d, self.ptrs[d], last_full)
                if req or req_d:
                    rows = self.pair_take(c, d, req, req_d, 10 ** 6)[4]
                    req_h = self.note_pad() + self.note_title_h(c) + rows * max(self.note_lh[c], self.note_lh[d])
            elif c in self.pair_second:
                pass                 # (its room is counted with the one beside it)
            elif req:
                rw = self.entry_words(c, req)
                req_h = self.section_h(c, len(self.broken(self.lst_key(c, req), rw, self.style[c], self.note_lh[c], self.note_col_w(c))))
            plans.append((c, ptr, req, alll, req_h))
        req_total = sum(p[4] for p in plans if p[2]) + 1.2 * PT_PER_MM * max(0, sum(1 for p in plans if p[2]) - 1)
        r["req_fit"] = r.get("req_fit", True) and top_fits and req_total <= room + EPS
        placed_any = False
        placed = []            # (c, ptr, words, alll, room before it, gap) of each one placed
        deferred = set()       # commentaries that begin on the next page: one before them fills this one
        for n, (c, ptr, req, alll, req_h) in enumerate(plans):
            if c in self.pair_second:
                if deferred:
                    deferred.add(c)
                continue             # placed with the one beside it (which sets its pointer)
            r["ptrs"][c] = ptr
            if deferred:
                deferred.add(c)
                if c in self.pair_of:
                    d = self.pair_of[c]
                    r["ptrs"][d] = self.ptrs[d]
                    deferred.add(d)
                continue
            if c in self.pair_of:
                d = self.pair_of[c]
                pd = next(p for p in plans if p[0] == d)
                r["ptrs"][d] = pd[1]
                if deferred:
                    deferred.add(d)
                    continue
                alll_d = pd[3]
                if not alll and not alll_d:
                    continue
                nlh = max(self.note_lh[c], self.note_lh[d])
                gap_ = 1.2 * PT_PER_MM if placed_any else 0.0
                later = sum(self.reserve(p, r["req_fit"]) for p in plans[n + 1:] if p[0] != d)
                rows = int((room - later - gap_ - self.note_pad() - self.note_title_h(c) + EPS) // nlh)
                if force and not placed_any and rows < 1:
                    rows = 1
                la, ta, lb, tb, used = self.pair_take(c, d, alll, alll_d, rows, tight)
                wa = self.entry_words(c, alll) if alll else []
                wb = self.entry_words(d, alll_d) if alll_d else []
                cut = ta < len(wa) or tb < len(wb)
                if not used:
                    continue
                if placed_any and cut and used < MIN_START_ROWS:
                    deferred.update((c, d))     # they begin on the next page (RULES.md, rule 5)
                    continue
                h = self.note_pad() + self.note_title_h(c) + used * nlh
                r["sections"].append({"c": c, "c2": d, "pair": True, "lines": la, "lines2": lb, "rows": used,
                                      "nlh": nlh, "cut": cut, "h": h})
                placed.append(None)
                room -= h + gap_
                placed_any = True
                if alll:
                    r["ptrs"][c] = self.advance(ptr, wa, ta, len(alll))
                if alll_d:
                    r["ptrs"][d] = self.advance(pd[1], wb, tb, len(alll_d))
                continue
            if not alll:
                continue
            nlh = self.note_lh[c]
            gap_ = 1.2 * PT_PER_MM if placed_any else 0.0
            words = self.entry_words(c, alll)
            later = sum(self.reserve(p, r["req_fit"]) for p in plans[n + 1:])
            rows = int((room - later - gap_ - self.note_pad() - self.note_title_h(c) + EPS) // nlh)
            if force and not placed_any and rows < 1:
                rows = 1
            lines, ntake = ([], 0)
            if rows >= 1:
                lines, ntake = self.take(words, self.style[c], nlh, self.note_col_w(c), rows * self.comms[c]["cols"], tight,
                                         key=self.lst_key(c, alll))
            # (only when it would have fewer than MIN_START_ROWS rows: else the ones after it
            # begin here, in the room kept for them, and it goes on on the next page)
            if later and (not lines or ntake < len(words)) and math.ceil(len(lines) / self.comms[c]["cols"]) < MIN_START_ROWS:
                # too long for the room left after the first lines of the ones after it: if it
                # is too long for all the room, it takes all of it, and the ones after it begin
                # on the next page (RULES.md, rule 5)
                full = int((room - gap_ - self.note_pad() - self.note_title_h(c) + EPS) // nlh)
                if full >= 1:
                    l2, n2 = self.take(words, self.style[c], nlh, self.note_col_w(c), full * self.comms[c]["cols"], tight,
                                       key=self.lst_key(c, alll))
                    if l2 and n2 < len(words):
                        lines, ntake = l2, n2
                        deferred.add(None)
            if not lines:
                continue
            if (placed_any and ntake < len(words) and ptr[1] == 0
                    and math.ceil(len(lines) / self.comms[c]["cols"]) < MIN_START_ROWS):
                # a commentary that would begin with a line or two at the foot of the page and go
                # on to the next: it begins on the next page instead (RULES.md, rule 5) — and the
                # one before it, if it goes on too, takes the room that was kept for it
                deferred.add(c)
                prev = placed[-1]
                if prev is not None and r["sections"][-1]["cut"]:
                    pc, pptr, pwords, palll, proom, pgap = prev
                    full = int((proom - pgap - self.note_pad() - self.note_title_h(pc) + EPS) // self.note_lh[pc])
                    l2, n2 = self.take(pwords, self.style[pc], self.note_lh[pc], self.note_col_w(pc), full * self.comms[pc]["cols"],
                                       tight, key=self.lst_key(pc, palll))
                    if l2 and n2 > 0:
                        old_h = r["sections"][-1]["h"]
                        h2 = self.section_h(pc, len(l2))
                        r["sections"][-1] = {"c": pc, "lines": l2, "nlh": self.note_lh[pc], "cut": n2 < len(pwords), "h": h2}
                        room -= h2 - old_h
                        r["ptrs"][pc] = self.advance(pptr, pwords, n2, len(palll))
                continue
            h = self.section_h(c, len(lines))
            r["sections"].append({"c": c, "lines": lines, "nlh": nlh, "cut": ntake < len(words), "h": h})
            placed.append((c, ptr, words, alll, room, gap_))
            room -= h + (1.2 * PT_PER_MM if placed_any else 0.0)
            placed_any = True
            r["ptrs"][c] = self.advance(ptr, words, ntake, len(alll))
        # every commentary of a verse whose text is on the page begins on the page (but one
        # after a commentary that fills the page begins on the next)
        r["start_ok"] = True
        r["late_v"] = set()
        r["deferred"] = {c for c in deferred if c is not None}
        for c, ptr, alll in [(p[0], p[1], p[3]) for p in plans if p[0] not in deferred] + list(extra):
            e, w = r["ptrs"][c]
            for v in {x["v"] for x in alll}:
                idx = self.first_idx[c].get(v)
                if idx is not None and not (e > idx or (e == idx and w > 0)):
                    r["start_ok"] = False
                    r["late_v"].add(v)

    def reserve(self, p, req_fit):
        """Room kept for a commentary placed after another: all of what the page owes it,
        and the first lines of what it begins on the page."""
        c, ptr, req, alll, req_h = p
        if c in self.pair_second:
            return 0.0           # (the one beside it keeps the room of both)
        if c in self.pair_of:
            d = self.pair_of[c]
            alll = alll or self.list_from(d, self.ptrs[d], 10 ** 6)
        if not alll:
            return 0.0
        start = self.section_h(c, self.comms[c]["cols"] * MIN_START_ROWS)
        if c not in self.pair_of:
            # (no more than all of it takes)
            n_all = len(self.broken(self.lst_key(c, alll), self.entry_words(c, alll), self.style[c],
                                    self.note_lh[c], self.note_col_w(c)))
            start = min(start, self.section_h(c, n_all))
        if req_fit and req:
            h = req_h + (self.note_lh[c] if len(alll) > len(req) else 0.0)
        else:
            h = start
        return h + 1.2 * PT_PER_MM

    def can_close(self, r, hole):
        """Whether a hole of this height can be spread over the page's lines."""
        if "gm" in r:
            # a Talmud page: what justify_gm can spread over the lines under the band
            return hole <= 0.3 or hole <= (r["top_h"] - self.gm_band()) * GM_STRETCH
        if hole <= self.main_lh * 1.5:
            return True
        units = len([l for l in r["text"] if l.kind == "p"])
        units += sum(self.sec_rows(s) for s in r["sections"])
        lhs = [self.main_lh] + [s["nlh"] for s in r["sections"]]
        return units > 0 and hole / units <= 0.3 * min(lhs)

    def notes_h(self, r):
        if not r["sections"]:
            return 0.0
        return self.sgap + sum(s["h"] for s in r["sections"]) + 1.2 * PT_PER_MM * (len(r["sections"]) - 1)

    def total_h(self, r):
        h = self.head_h
        if r["pre"]:
            h += r["pre"]["h"] + self.sgap + 3 * PT_PER_MM
        h += r["top_h"] + self.notes_h(r)
        if r["post"]:
            h += r["post"]["mt"] + r["post"]["h"]
        return h

    def recompute_top(self, r):
        if "gm" in r:
            return          # a Talmud page keeps the heights it was laid out with
        text_h = restack(r["text"])
        r["text_h"] = text_h
        top_h = max([text_h] + [s["h"] for s in r["side"].values()])
        for s in r["side"].values():
            if s["band"]:
                top_h += 1 * PT_PER_MM + len(s["band"]) * s["slh"]
        r["top_h"] = top_h

    # ------------------------------------------------------------ closing the gaps

    def align_columns(self, r):
        # the translation column ends exactly where the text beside it ends (band), or
        # exactly where the next line of the text under it begins (wrap)
        for c, s in r["side"].items():
            if not s["col"]:
                continue
            n = len(s["col"])
            if s["mode"] == "full":
                target = r["text_h"]
            elif s["mode"] == "wrap":
                tops = [l.y for l in r["text"] if l.y >= s["h"] - EPS]
                target = min(tops) if tops else r["text_h"]
            else:
                continue
            if self.fixed_lead and abs(target - s["h"]) > 1.5:
                continue        # (the spacing stays: the column ends a little off the text)
            if n >= 1 and (0.3 < target - s["h"] or (s["mode"] == "full" and abs(target - s["h"]) > 0.3)) and (s["mode"] == "full" or target - s["h"] <= s["slh"] * 1.5):
                for l in s["col"]:
                    l.h = (target - s["th"]) / n
                s["h"] = target
        self.recompute_top(r)

    def justify(self, r):
        if "gm" in r:
            self.justify_gm(r)
            return
        self.align_columns(r)
        spare = self.contentH - self.total_h(r)
        # no commentary on the page: open the text's line spacing to the bottom
        if not r["sections"] and not r["post"] and (not r["at_end"] or r.get("more")) and r["text"] and spare > 0:
            text = [l for l in r["text"] if l.kind == "p"]
            if text and (spare < self.main_lh * 1.5 or spare / len(text) <= self.main_lh * 0.16):
                for l in text:
                    l.h += spare / len(text)
                self.recompute_top(r)
        self.align_columns(r)
        self.recompute_top(r)
        spare = self.contentH - self.total_h(r)
        if spare < 0.5 or not r["sections"] or r["post"]:
            return
        secs = r["sections"]
        last = secs[-1]
        if not last["cut"]:
            rows = sum(self.sec_rows(s) for s in secs)
            if rows and spare / rows < secs[0]["nlh"] * 0.12:
                for s in secs:
                    s["nlh"] += spare / rows
                    s["h"] = self.sec_h(s)
        else:
            # the last one goes on on the next page: its rows take the room, a little each (the
            # rest goes to all the lines of the page, below)
            rows = self.sec_rows(last)
            if rows:
                last["nlh"] += min(spare / rows, 0.15 * last["nlh"])
                last["h"] = self.sec_h(last)
        # still a little room: share it out between the lines of the text and of the commentaries
        spare = self.contentH - self.total_h(r)
        text = [l for l in r["text"] if l.kind == "p"]
        if self.fixed_lead:
            # the commentaries' lines open first; the text's only if room is still left (a page
            # whose spacing then differs a little: page_cost weighs it)
            rows = sum(self.sec_rows(s) * s["nlh"] for s in secs)
            if spare > 0.5 and rows:
                k = min(spare / rows, self.comm_headroom(secs))
                for s in secs:
                    s["nlh"] *= 1 + k
                    s["h"] = self.sec_h(s)
                self.recompute_top(r)
                spare = self.contentH - self.total_h(r)
            if spare <= 0.5:
                return
            r["lead_open"] = True
            # the commentaries are as open as they may be: only the text's lines take the rest
            if pre := (r["pre"] if r["pre"] and "lines" in r["pre"] else None):
                text += [l for l in pre["lines"] if l.kind == "p"]
            total = sum(l.h for l in text)
            if total:
                k = max(0.0, min([spare / total] + [LEAD_MAX * self.main_lh / l.h - 1 for l in text]))
                for l in text:
                    l.h *= 1 + k
                if pre:
                    pre["h"] = restack(pre["lines"])
                self.recompute_top(r)
                self.align_columns(r)
                spare = self.contentH - self.total_h(r)
            # a page that would still keep a hole: its commentaries open a little more
            rows = sum(self.sec_rows(s) * s["nlh"] for s in secs)
            if spare > 0.5 and rows:
                k = min(spare / rows, self.comm_headroom(secs, LEAD_MAX))
                for s in secs:
                    s["nlh"] *= 1 + k
                    s["h"] = self.sec_h(s)
                self.recompute_top(r)
            return
        # the end of a haftara above the text shares in it too
        pre = r["pre"] if r["pre"] and "lines" in r["pre"] else None
        if pre:
            text += [l for l in pre["lines"] if l.kind == "p"]
        # each line opens by the same share of its own height (a small commentary line as much
        # as a line of the text, to the eye)
        rows = {id(s): self.sec_rows(s) for s in secs}
        total = sum(l.h for l in text) + sum(rows[id(s)] * s["nlh"] for s in secs)
        if spare > 0.5 and total and spare / total <= 0.3:
            k = spare / total
            for l in text:
                l.h *= 1 + k
            if pre:
                pre["h"] = restack(pre["lines"])
            for s in secs:
                s["nlh"] *= 1 + k
                s["h"] = self.sec_h(s)
            self.recompute_top(r)
            self.align_columns(r)

    # ------------------------------------------------------------ text without commentary

    def fill_plain(self, lst, a, budget):
        """Set as much plain text (a haftara) from position a as fits in budget, ending on
        a full line, in its letters' size (see plain_scale). Returns (lines, height, end
        position, done)."""
        k = getattr(self, "plain_scale", 1.0)
        if k == 1.0:
            return self.fill_plain_at(lst, a, budget)
        saved = self.main, self.main_lh
        self.main, self.main_lh = self.main.scaled(k), self.main_lh * k
        try:
            return self.fill_plain_at(lst, a, budget)
        finally:
            self.main, self.main_lh = saved

    def plain_pages(self, lst, a, first):
        """How many pages the rest of a haftara takes from position a (the first of them with
        first of room), and the height of its last page."""
        full, n, budget, h = self.contentH - self.head_h, 0, first, 0.0
        while n < 200:
            lines, h, end, done = self.fill_plain(lst, a, budget)
            if lines or budget < full:
                n += 1
            if done:
                break
            if lines:
                a = end
            budget = full
        return n, h

    def choose_plain_scale(self, lst, a, first):
        """A haftara whose last page would hold only a few lines: its letters and lines a
        little smaller (by up to PLAIN_SHRINK), if that saves the page. Sets plain_scale."""
        self.plain_scale = 1.0
        n, h = self.plain_pages(lst, a, first)
        if n < 2 or h > PLAIN_FEW * (self.contentH - self.head_h):
            return
        for k in PLAIN_SCALES:
            self.plain_scale = k
            if self.plain_pages(lst, a, first)[0] < n:
                return
        self.plain_scale = 1.0

    def fill_plain_at(self, lst, a, budget):
        n = len(lst)
        segs = self.segments(a, (n, 0), lst)
        specs = self.text_specs(segs, False)
        lines, h = layout_specs(specs, full_width(self.W))
        if h <= budget + EPS:
            return lines, h, (n, 0), True
        k = 0
        while k < len(lines) and lines[k].y + lines[k].h <= budget + EPS:
            k += 1
        while k > 0 and lines[k - 1].kind == "h":
            k -= 1
        # nor a heading with only a line of its text under it at the foot of the page: it goes
        # to the next page with its text
        hk = max((i for i in range(k) if lines[i].kind == "h"), default=None)
        if hk is not None and k - hk - 1 < 2:
            k = hk
            while k > 0 and lines[k - 1].kind == "h":
                k -= 1
        if k == 0:
            return [], 0.0, a, False
        nxt = lines[k].words[0].ref
        end = (nxt[1], 0) if nxt[0] in ("h", "l") else nxt
        taken = lines[:k]
        taken[-1].last = False
        taken[-1].mb = 0.0
        h = restack(taken)
        return taken, h, end, False

    def spread_page(self, r):
        if "gm" in r:
            return
        spare = self.contentH - self.total_h(r)
        text = [l for l in r["text"] if l.kind == "p"]
        post = [l for l in (r.get("post") or {}).get("lines", []) if l.kind == "p"]
        # each line opens by the same share of its height (as in justify), up to 25%
        total = sum(l.h for l in text + post) + sum(self.sec_rows(s) * s["nlh"] for s in r["sections"])
        if spare < 0.5 or not total or spare / total > 0.25:
            return
        k = spare / total
        for l in text + post:
            l.h *= 1 + k
        for s in r["sections"]:
            s["nlh"] *= 1 + k
            s["h"] = self.sec_h(s)
        self.recompute_top(r)
        self.align_columns(r)
        if r.get("post"):
            r["post"]["h"] = restack(r["post"]["lines"])

    def stretch_lines(self, lines, spare, cap):
        n = len([l for l in lines if l.kind == "p"])
        if n and 0.5 < spare <= cap:
            for l in lines:
                if l.kind == "p":
                    l.h += spare / n
        return restack(lines)

    # ------------------------------------------------------------ the whole book

    def units(self, lst):
        off, t = [], 0
        for it in lst:
            off.append(t)
            t += len(it["words"]) if it["type"] == "v" else 1
        return off, t

    def to_pos(self, off, total, n, g):
        if g >= total:
            return (n, 0)
        lo, hi = 0, n - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if off[mid] <= g:
                lo = mid
            else:
                hi = mid - 1
        return (lo, g - off[lo])

    def set_items(self, lst):
        self.items = lst
        self.off, self.total = self.units(lst)
        vs = [it["idx"] for it in lst if it["type"] == "v"]
        last_v = vs[-1] if vs else None
        self.sec_end = {}
        for c, st in self.streams.items():
            k = 0
            while k < len(st) and last_v is not None and st[k]["v"] <= last_v:
                k += 1
            self.sec_end[c] = k

    def pos(self, g):
        return self.to_pos(self.off, self.total, len(self.items), g)

    def g_of(self, p):
        return self.total if p[0] >= len(self.items) else self.off[p[0]] + p[1]

    def text_height(self, a, g):
        b = self.pos(g)
        _, h = layout_specs(self.text_specs(self.segments(a, b), b[1] > 0), full_width(self.W))
        return h

    def full_line_end(self, r, g0, g):
        """If the text ends in the middle of a line, end it at the end of the line before."""
        if g >= self.total or not r["text"]:
            return g
        b = self.pos(g)
        nxt = self.items[b[0]]
        if b[1] == 0 and (self.P["verseNewLine"] or (b[0] > 0 and self.items[b[0] - 1]["type"] == "h")):
            return g
        if self.is_break(nxt):
            # the page ends with the end of a chapter: fine if its last line is well filled
            last = r["text"][-1]
            if last.kind != "p" or last.natural >= last.width * 0.6:
                return g
        last = r["text"][-1]
        if last.kind != "p":
            return g
        if nxt["type"] == "v":
            t, bold = nxt["words"][b[1]]
            st = self.main.with_bold(bold)
            nw = Word(t, st, width(st, t))
            if b[1] == 0 and self.P["numbers"]:
                nw.w += width(self.label_st, nxt["label"]) + space(self.main)
            if not last.fits_more(nw):
                return g
        # a line that is nearly full is simply justified to the full width
        if last.natural >= last.width * 0.9:
            return g
        first = next((w.ref for w in last.words if isinstance(w.ref, tuple) and isinstance(w.ref[0], int)), None)
        if first is None:
            return g
        if last.words[0].ref and last.words[0].ref[0] in ("l", "h"):
            first = (last.words[0].ref[1], 0)
        g2 = self.g_of(first)
        return g2 if g2 > g0 else g

    def run(self):
        # a section of text with commentary or without (a haftara); a new parasha, and the
        # haftarot of the festivals, begin a section of their own, on a new page
        # a haftara begins a page of its own, as a parasha does (never under the end of the
        # parasha or of another haftara) — but right under '# הפטרות …', which heads it
        self.haftara_opens = set()
        prev = None
        for it in self.all_items:
            if (it["type"] == "h" and it["text"].startswith("הפטרת ")
                    and not (prev and prev["type"] == "h" and prev["text"].startswith("הפטרות "))):
                self.haftara_opens.add(id(it))
            prev = it
        sections = []
        for it in self.all_items:
            if sections and sections[-1]["noComm"] == it["noComm"] and not self.opens_page(it):
                sections[-1]["items"].append(it)
            else:
                sections.append({"noComm": it["noComm"], "items": [it]})
        self.pages = []
        self.plain_start = (0, 0)
        self.pre = None
        for si, sec in enumerate(sections):
            nxt = sections[si + 1] if si + 1 < len(sections) else None
            if sec["noComm"]:
                self.run_plain(sec["items"], nxt)
                self.plain_start = (0, 0)
            else:
                after = sections[si + 2] if si + 2 < len(sections) else None
                self.after_plain = after
                self.comm_after_plain = bool(after and not after["noComm"] and not self.opens_page(after["items"][0]))
                self.run_comm(sec["items"], nxt["items"] if nxt and nxt["noComm"] and not self.opens_page(nxt["items"][0]) else None)
        pages = []
        first = int(self.P.get("firstPage") or 1)
        for n, (r, chapter, parasha) in enumerate(self.pages):
            pages.append(self.finalize(r, chapter, parasha, heb(first + n), n))
        if self.P.get("titlePage"):
            pages = self.title_pages(self.contents(pages, first)) + pages
        return pages

    def opens_page(self, it):
        """A heading that begins a new page: a parasha, a haftara, or the haftarot of the festivals."""
        if it["type"] != "h":
            return False
        if id(it) in getattr(self, "haftara_opens", ()):
            return True
        if it["text"].startswith("הפטרות ") or it["text"].startswith("מגילת "):
            return True
        if it["noComm"]:
            return False
        return re.match(r"^פרש(ת|ה)\s", it["text"]) is not None

    def contents(self, pages, first):
        """(heading, page number, level) of the parashot and haftarot, for the table of
        contents — when the book has more than one parasha."""
        out = []
        for n, pg in enumerate(pages):
            for fr in pg.frames:
                for l in fr.lines:
                    if getattr(l, "kind", "") != "h":
                        continue
                    t = " ".join(w.text for w in l.words)
                    if t.startswith("פרשת") or t.startswith("הפטרות") or t.startswith("מגילת "):
                        out.append((t, heb(first + n), 0))
                    elif t.startswith("הפטרת"):
                        out.append((t, heb(first + n), 1))
        if sum(1 for e in out if e[2] == 0) < 2 or not self.P.get("toc", True):
            return []
        return out

    def title_lines(self):
        """The lines under the name of the book on the title page (and on the cover): the
        parasha of a one-parasha book, and what is in it ("עם תרגום אונקלוס ורש"י")."""
        from .titlepage import with_list
        P = self.P
        lines = []
        parashot = [it["text"] for it in self.all_items if it["type"] == "h" and not it["noComm"]
                    and re.match(r"^פרש(ת|ה)\s", it["text"])]
        if len(parashot) == 1 and parashot[0] != P["title"]:
            lines.append(parashot[0])
        sub = (P.get("titleSub") or "").strip()
        if not sub:
            names = []
            for c in self.comms:
                n = c["name"]
                names.append("תרגום " + n if n == "אונקלוס" else n)
            if any(it["noComm"] for it in self.all_items):
                names.append("הפטרות")
            sub = ("עם " + with_list(names)) if names else ""
        if sub:
            lines.append(sub)
        return lines

    def title_pages(self, contents=()):
        """The title page, and behind it the table of contents (or, in book form without one,
        a blank page, so that the text still begins on a left-hand page)."""
        from .titlepage import blank_page, title_page, toc_page
        P = self.P
        lines = self.title_lines()
        out = [title_page(self.page_w, self.page_h, self.m, P["mainFont"], P["title"] or "", lines, self.ded_lines)]
        if contents:
            # the back of the title page is a right-hand page: the binding is on its left
            out.append(toc_page(self.page_w, self.page_h, self.m, P["mainFont"], contents, self.gutter))
        elif P.get("bookMode") and P.get("titleBlank", True):
            out.append(blank_page(self.page_w, self.page_h))
        return out

    def tick(self):
        # a new page. What was tried while looking ahead is used again; the rest is dropped
        # now and then (a page's key holds the pointers of its start, so old entries never
        # come back wrong)
        if len(self.memo) > 6000:
            self.memo.clear()
        if self.progress:
            self.progress(len(self.pages))

    def run_comm(self, lst, next_plain):
        self.set_items(lst)
        pre = self.pre
        self.pre = None
        pos = (0, 0)
        guard = 0
        plan, replans = None, 0
        self.plan_follows = bool(next_plain) or bool(getattr(self, "comm_after_plain", False))

        def pending():
            return pos[0] < len(self.items) or any(not self.done(c, p) for c, p in self.ptrs.items())

        while pending() and guard < 5000:
            guard += 1
            self.tick()
            base = dict(self.col_w)
            best = None
            if self.P.get("minPages", True):
                key = self.plan_key(pos)
                if (not plan or plan[0][0] != key) and replans < 4:
                    replans += 1
                    plan = self.plan_pages(pos, pre, base)
                if plan and plan[0][0] == key:
                    best = plan.pop(0)[1]
                    if best.get("late_v"):
                        best["late_ok"] = True
                    if self.thin_text(best):
                        best["thin_ok"] = True
            if best is None:
                best = self.choose(pos, pre, base)
            if pre and pre.get("tail") and (best.get("late_v") or best.get("deferred") or not best["sections"]):
                # the new parasha under the end of the haftara can't have its commentaries begin
                # with it there: the end of the haftara keeps its page, the parasha opens the next
                h = pre["h"]
                self.pages.append(({"a": pre["frm"], "b": pre["end"], "at_end": True, "pre": None, "ptrs": {}, "side": {},
                                    "sections": [], "post": {"lines": pre["lines"], "h": h, "mt": 0.0, "items": pre["items"]},
                                    "text": [], "text_h": 0.0, "top_h": 0.0}, pre["chapter"], pre["parasha"]))
                pre = None
                self.memo.clear()
                best = self.choose(pos, pre, base)
            if self.short_text_end(best):
                # however the page was chosen, its text doesn't end on a short line when it goes
                # on on the next page (rule 8)
                best = self.fix_short_end(pos, pre, base, best)
            if not next_plain and not getattr(self, "comm_after_plain", False):
                best = self.absorb_book_tail(pos, pre, base, best)
            self.col_w = dict(best["state"][0])
            last = best["b"][0] >= len(self.items) and all(self.done(c, p) for c, p in best["ptrs"].items())
            if last and next_plain:
                budget = self.contentH - self.total_h(best) - self.sgap - 3 * PT_PER_MM
                self.choose_plain_scale(next_plain, self.plain_start, budget)
                lines, h, end, done = self.fill_plain(next_plain, self.plain_start, budget)
                if lines and not done:
                    # its last few lines would be left alone on the next page: they come here
                    lines, h, end, done = self.absorb_tail(next_plain, self.plain_start, budget,
                                                           getattr(self, "after_plain", None), (lines, h, end, done))
                if lines:
                    best["post"] = {"lines": lines, "h": h, "mt": self.sgap + 3 * PT_PER_MM, "items": next_plain}
                    self.plain_start = end
                    best["post"]["done"] = done
            # something follows on the next page (a haftara, the next parasha): no reason to
            # leave room at the bottom of this one
            best["more"] = not last or bool(next_plain)
            self.even_page(best)
            self.widen_short(best)
            self.justify(best)
            if best.get("post") and not best["post"].get("done", True):
                # the haftara starts under the parasha and continues: fill the page to the bottom
                spare = self.contentH - self.total_h(best)
                if spare <= self.main_lh * 3:
                    best["post"]["h"] = self.stretch_lines(best["post"]["lines"], spare, self.main_lh * 3)
                else:
                    # the haftara stops before headings that don't fit (the next haftara's):
                    # spread the room over the lines of the whole page
                    self.spread_page(best)
            best["col_w"] = dict(self.col_w)
            self.col_w = base
            first = self.items[min(pos[0], len(self.items) - 1)]
            chapter, parasha = first["chapter"], first["parasha"]
            if pre and pre.get("chapter") is not None:
                chapter, parasha = pre["chapter"], pre["parasha"]
            post = best.get("post")
            spare = self.contentH - self.total_h(best)
            if (last and post and post.get("done") and getattr(self, "comm_after_plain", False)
                    and spare > self.room_for_section()):
                # the haftara ends on this page too: the next parasha starts under it
                best["items"] = self.items
                self.pre = {"r": best, "h": self.total_h(best) - self.head_h, "chapter": chapter, "parasha": parasha}
                self.ptrs.update(best["ptrs"])
                break
            if last and post and post.get("done") and getattr(self, "comm_after_plain", False):
                # the next parasha doesn't fit under the haftara: spread the room over the
                # lines of the whole page (text, commentaries and haftara)
                self.spread_page(best)
            best["items"] = self.items
            self.pages.append((best, chapter, parasha))
            pre = None
            stuck = best["b"] == pos and all(best["ptrs"].get(c) == p for c, p in self.ptrs.items())
            self.ptrs.update(best["ptrs"])
            pos = best["b"]
            if stuck:
                self.warnings.append("חלק מהטקסט לא נכנס לעמוד (פסוק או פירוש ארוך מעמוד שלם). הקטינו את הגופן.")
                break

    # ------------------------------------------------------------ the fewest pages

    def plan_key(self, pos):
        """What the page that begins at pos depends on: where the text and each commentary
        go on from, the side of the page, and (on the right of a spread) the widths it keeps."""
        pin = self.spread_pinned()
        pin = (tuple(sorted(pin[0].items())), pin[1]) if pin else None
        return (pos, tuple(sorted(self.ptrs.items())), (len(self.pages) + self.parity) % 2, pin)

    def page_breaks(self, q):
        """How badly a page breaks the rules, by their weight in page_cost (a translation not
        begun weighs more than a commentary put off, which weighs more than a left page with
        columns of its own); a short line at the end of the text counts SHORT_END_BREAKS (more
        than a left page with columns of its own: a word or two alone shows more)."""
        return int(self.page_cost(q) // 1e5) + SHORT_END_BREAKS * int(bool(self.short_text_end(q)))

    def progress_of(self, pos, ptrs):
        """How much of the parasha is set by the time the text is at pos and the commentaries
        at ptrs (as area: the words, by the size of their letters)."""
        if getattr(self, "_cum_items", None) is not self.items:
            self._cum_items = self.items
            self._cum = {}
            for c, st in self.streams.items():
                acc, t = [], 0
                for e in st:
                    acc.append(t)
                    t += len(e["tokens"]) + 1
                acc.append(t)
                self._cum[c] = acc
        n = self.g_of(pos) * self.main.size ** 2
        for c, p in ptrs.items():
            acc = self._cum[c]
            n += (acc[min(p[0], len(acc) - 1)] + p[1]) * self.style[c].size ** 2
        return n

    def plan_pages(self, pos, pre, base):
        """Set the rest of the parasha from pos in the fewest pages: each page may end as the
        rules give it or in any other way (variants) that breaks no more rules; the ways are
        followed together, page by page, keeping the BEAM best at each page. Of the ways
        that finish, the one that breaks the fewest rules, then has the fewest pages, then
        the least cost. Returns [(plan_key, page)] of the pages."""
        saved_ptrs, saved_w, n0 = dict(self.ptrs), dict(self.col_w), len(self.pages)
        end_all = lambda ptrs: all(self.done(c, p) for c, p in ptrs.items())
        # a way: (breaks, cost, pos, ptrs, last page, link to the way before, key of the page)
        # the way the pages are chosen one by one (choose) is always kept: the way found
        # never breaks more rules than it
        layer = [(0, 0.0, pos, dict(self.ptrs), None, None, None, True)]
        finished, first_done, depth = [], None, 0
        try:
            while layer and depth < 600:
                depth += 1
                if first_done is not None and depth > first_done + BEAM_EXTRA:
                    break
                children = {}
                for way in layer:
                    brk, cost, p0, ptrs, last, _, _, greedy = way
                    del self.pages[n0:]
                    if depth > 1:
                        self.pages.extend([None] * (depth - 2))
                        self.pages.append(({"col_w": dict(last["state"][0]), "state": last["state"]}, None, None))
                    self.ptrs = dict(ptrs)
                    self.col_w = dict(base)
                    key = self.plan_key(p0)
                    if len(self.memo) > 6000:
                        self.memo.clear()
                    pr = pre if depth == 1 else None
                    g = self.decide(p0, pr, base)
                    gb = self.page_breaks(g)
                    cands = [g] + [q for q in self.variants(p0, pr, g) if self.page_breaks(q) <= gb]
                    free = self.free_alt(p0, pr, base, g)
                    if free is not None:
                        cands.append(free)
                    chosen = None
                    if greedy:
                        chosen = self.choose(p0, pr, base)
                        self.col_w = dict(base)
                        cands = [chosen] + [q for q in cands if q is not chosen]
                    for q in cands:
                        is_greedy = chosen is not None and q is chosen
                        self.ptrs = dict(ptrs)
                        self.col_w = dict(base)
                        if self.short_text_end(q):
                            q = self.fix_short_end(p0, pr, base, q)
                            self.col_w = dict(base)
                        nptrs = dict(ptrs)
                        nptrs.update(q["ptrs"])
                        if q["b"] == p0 and nptrs == ptrs:
                            continue
                        child = (brk + self.page_breaks(q), cost + self.page_cost(q), q["b"], nptrs, q, way, key, is_greedy)
                        ck = (q["b"], tuple(sorted(nptrs.items())), tuple(sorted(q["state"][0].items())), q["state"][2])
                        if q["b"][0] >= len(self.items) and end_all(nptrs):
                            ck += (id(q),)      # (each way to end the parasha is kept: its last page differs)
                        old = children.get(ck)
                        if old is None or (child[0], child[1]) < (old[0], old[1]):
                            if old is not None and old[7]:
                                child = child[:7] + (True,)
                            children[ck] = child
                        elif child[7]:
                            children[ck] = old[:7] + (True,)
                nxt = []
                for child in children.values():
                    if child[2][0] >= len(self.items) and end_all(child[3]):
                        # (a haftara that follows begins under the last page: the more room
                        # left on it, the better)
                        room = -(self.contentH - self.total_h(child[4])) if self.plan_follows else 0.0
                        finished.append((child[0], depth, room, child[1], child))
                        if first_done is None:
                            first_done = depth
                    else:
                        nxt.append(child)
                nxt.sort(key=lambda w: (w[0], -self.progress_of(w[2], w[3]), w[1]))
                layer = nxt[:BEAM]
                layer += [w for w in nxt[BEAM:] if w[7]]
        finally:
            del self.pages[n0:]
            self.ptrs, self.col_w = saved_ptrs, saved_w
        if not finished:
            return None
        way = min(finished, key=lambda f: f[:4])[4]
        out = []
        while way is not None and way[4] is not None:
            out.append((way[6], way[4]))
            way = way[5]
        out.reverse()
        return out

    def decide(self, pos, pre, base):
        """The page the rules give directly, starting at pos with the column widths base.
        Kept: the page looked at ahead is the page decided when its turn comes."""
        pin = self.spread_pinned()
        pin = (tuple(sorted(pin[0].items())), pin[1]) if pin else None
        key = (pos, id(pre), tuple(sorted(self.ptrs.items())), tuple(sorted(base.items())), (len(self.pages) + self.parity) % 2, pin)
        hit = self.decided.get(key)
        if hit is None:
            hit = self._decide(pos, pre, base)
            if len(self.decided) > 400:
                self.decided.clear()
            self.decided[key] = hit
        return hit

    def spread_pinned(self):
        """With spreadSame: the second page of a spread (the left one) has the columns of
        the page beside it, so that the two pages that open together look the same. Returns
        those widths, or None."""
        if (not self.P.get("spreadSame") or not self.sides or (len(self.pages) + self.parity) % 2 != 1
                or getattr(self, "spread_free", False)):
            return None
        prev = self.pages[-1] if self.pages else None
        if not prev or not prev[0].get("col_w"):
            return None
        st = prev[0].get("state")
        return dict(prev[0]["col_w"]), (st[2] if st else 1.0)

    def _decide(self, pos, pre, base):
        pinned = self.spread_pinned()
        if self.P.get("fixedCols") and self.sides:
            pinned = (dict(base), 1.0)      # every page the same columns and the same spaces
        if pinned is not None:
            # (and the spaces between the words of the text as set on the page beside it)
            base, self.text_tight = pinned
            self.col_w = dict(base)
            best = self.search_page(pos, pre)
            self.col_w = dict(base)
            self.text_tight = 1.0
            best["col_w"] = dict(base)
            return best
        self.col_w = dict(base)
        best = self.search_page(pos, pre)
        # the translation of every verse on the page begins on the page. In this order:
        # a wider column (within its limit), a little more room between the words of the
        # text, the rest of the translation under the text, and last less text
        if self.sides and not best["at_end"]:
            miss = self.page_unstarted(best)
            short = not best["col_full"]
            ok = lambda q: (q["col_full"] or q["at_end"]) and (q["start_ok"] or not best["start_ok"])
            if miss:
                prev = None
                for step in (1.5, 3, 5, 8, 12, 20):
                    for c in self.sides:
                        top = AUTO_MAX if self.comms[c]["autoW"] else base[c]
                        self.col_w[c] = min(top, max(12.0, base[c] + step))
                    if self.col_w == prev:
                        break
                    prev = dict(self.col_w)
                    cand = self.search_page(pos, pre)
                    m2 = self.page_unstarted(cand)
                    if ok(cand) and m2 < miss:
                        best, miss = cand, m2
                        best["col_w"] = dict(self.col_w)
                        if not miss:
                            break
                self.col_w = dict(best.get("col_w", base))
                for tries in (("tight",), ("band",)):
                    if not miss:
                        break
                    if tries[0] == "tight":
                        self.text_tight = LOOSE
                    else:
                        self.allow_band = True
                    cand = self.search_page(pos, pre)
                    m2 = self.page_unstarted(cand)
                    if ok(cand) and m2 < miss:
                        best, miss = cand, m2
                        best["col_w"] = dict(self.col_w)
                    else:
                        self.text_tight = 1.0 if tries[0] == "tight" else self.text_tight
                        self.allow_band = False
                if miss:
                    best = self.shorten_for_lag(pos, pre, best)
                self.allow_band, self.text_tight = False, 1.0
            elif short:
                # the translation runs out: a narrower column
                for step in (1.5, 3):
                    for c in self.sides:
                        top = AUTO_MAX if self.comms[c]["autoW"] else 60.0
                        self.col_w[c] = min(top, max(12.0, base[c] - step))
                    cand = self.search_page(pos, pre)
                    if ok(cand) and not self.page_unstarted(cand):
                        best = cand
                        best["col_w"] = dict(self.col_w)
                        break
                self.col_w = dict(best.get("col_w", base))
        if self.sides and not best["at_end"] and self.side_end_fill(best) < 0.85:
            # the translation ends on the page with a short last line: a slightly narrower (or
            # wider) column, so that it fills its lines and ends flush — the nearest width that
            # does, else the one whose last line comes out fullest
            found, fill0 = None, self.side_end_fill(best)
            for step in (-1, 1, -2, 2, -3, -4, -5, -6):
                for c in self.sides:
                    top = AUTO_MAX if self.comms[c]["autoW"] else base[c] + 3
                    low = AUTO_MIN if self.comms[c]["autoW"] else base[c] - 6
                    self.col_w[c] = min(top, max(low, best["state"][0].get(c, base[c]) + step))
                cand = self.search_page(pos, pre)
                if not ((cand["col_full"] or cand["at_end"]) and (cand["start_ok"] or not best["start_ok"])
                        and not self.page_unstarted(cand) and self.fills(cand)):
                    continue
                f = self.side_end_fill(cand)
                if f > fill0 + 0.1:
                    found, fill0 = cand, f
                    if f >= 0.85:
                        break
            if found is not None:
                best = found
            self.col_w = dict(base)
        if self.thin_text(best) and not best["at_end"]:
            # a line of text alone over a page of commentary: rather a page of commentary only
            only = self.compose(pos, pos, False, pre, comm_only=True)
            if only["sections"] and self.can_close(only, self.contentH - self.total_h(only)):
                best = only
        self.allow_band, self.text_tight = False, 1.0
        self.col_w = dict(base)
        return best

    # ------------------------------------------------------------ looking ahead

    def choose(self, pos, pre, base):
        """The page to set: the one the rules give directly, unless it or the page after it
        breaks a rule (RULES.md) and another way to end this page does better over both
        pages together. Each page is scored by page_cost."""
        g = self.decide(pos, pre, base)
        cost = self.page_cost(g) + self.look(g, base)
        if cost >= GOOD:
            free = self.free_alt(pos, pre, base, g)
            for q in self.variants(pos, pre, g) + ([free] if free is not None else []):
                c1 = self.page_cost(q)
                if c1 + 0.0 >= cost - MARGIN:
                    continue
                c = c1 + self.look(q, base)
                if c < cost - MARGIN:
                    g, cost = q, c
        # what the chosen page still breaks, it breaks because nothing better was found:
        # a known exception (the check shows it as such)
        if g.get("late_v"):
            g["late_ok"] = True
        if self.thin_text(g):
            g["thin_ok"] = True
        return g

    def free_alt(self, pos, pre, base, g):
        """A left page with the columns of the page beside it whose translation of a verse
        would not begin on it: the same page with columns of its own (a known exception to
        spreadSame, scored by page_cost; taken only when nothing better is found)."""
        if self.spread_pinned() is None or self.P.get("fixedCols") or not self.page_unstarted(g):
            return None
        self.spread_free = True
        try:
            q = self.decide(pos, pre, base)
        finally:
            self.spread_free = False
            self.col_w = dict(base)
        if q is g or self.page_unstarted(q):
            return None
        q["spread_free"] = True
        return q

    def look(self, r, base, depth=LOOK_AHEAD):
        """The cost of the pages that would follow r (as the rules give them directly)."""
        if depth < 1 or r["b"][0] >= len(self.items) and all(self.done(c, p) for c, p in r["ptrs"].items()):
            return 0.0
        saved = dict(self.ptrs)
        self.ptrs.update(r["ptrs"])
        # (the side of the next page, and the widths it keeps on the left of a spread)
        self.pages.append(({"col_w": dict(r["state"][0]), "state": r["state"]}, None, None))
        try:
            nxt = self.decide(r["b"], None, base)
            return self.page_cost(nxt) + self.look(nxt, base, depth - 1)
        finally:
            self.pages.pop()
            self.ptrs = saved

    def with_state(self, state, f):
        keep = (dict(self.col_w), self.allow_band, self.text_tight)
        self.col_w, self.allow_band, self.text_tight = dict(state[0]), state[1], state[2]
        try:
            return f()
        finally:
            self.col_w, self.allow_band, self.text_tight = keep

    def variants(self, pos, pre, g):
        """Other ways to end the page that begins at pos: a line or a few less text, the text
        run on to the end of its verse (or the next), a page of commentary only."""
        out, seen = [], {(g["b"], g["state"][3])}
        g0 = self.g_of(pos)

        def add(q):
            key = (q["b"], q["state"][3])
            if key not in seen and q["top_fits"]:
                seen.add(key)
                out.append(q)

        def make():
            if g["state"][3]:
                return
            text = [l for l in g["text"] if l.kind == "p"]
            for k in range(1, min(4, len(text)) + 1):
                ref = line_start(text[-k])
                if ref is not None:
                    x = self.g_of(ref)
                    if x > g0:
                        add(self.compose(pos, self.pos(x), False, pre))
            b = g["b"]
            # or end at the end of a verse a little before (the verse after it begins the next
            # page with its commentaries)
            for e in ((b[0], 0), (b[0] - 1, 0), (b[0] - 2, 0)):
                if self.g_of(e) > g0 and e != b:
                    add(self.compose(pos, e, False, pre))
            for e in ((b[0] + 1, 0), (b[0] + 2, 0)):
                if e[0] <= len(self.items):
                    add(self.compose(pos, e if e[0] < len(self.items) else (len(self.items), 0), False, pre))
        self.with_state(g["state"], make)
        if not g["at_end"]:
            add(self.compose(pos, pos, False, pre, comm_only=True))
        return out

    def page_cost(self, r):
        """How badly a page breaks the rules (RULES.md): 0 for a page that keeps them all."""
        if not r["top_fits"]:
            return 1e9
        c = 1e6 * self.page_unstarted(r) + 4e5 * (len(r.get("late_v", ())) + self.deferred_owed(r))
        if self.thin_text(r):
            # one full line of the text over the commentaries is allowed (with its translation
            # beside it); a word or two alone is not
            line = next((l for l in r["text"] if l.kind == "p"), None)
            c += 3.5e5 if line is not None and line.natural < line.width * 0.6 else 5e3
        if r["state"][3] and not r["sections"]:
            c += 1e5                   # an empty page
        if r.get("spread_free"):
            c += 2e5                   # a left page whose columns are not those of the page beside it
        if self.fixed_lead and self.text_opens(r):
            c += 2e4                   # its text's lines would open a little (not the same spacing)
        spare = self.contentH - self.total_h(r)
        if not r["at_end"]:
            # a hole in the middle of a parasha is the worst of all (RULES.md, rule 7)
            c += (9e5 + spare * 20) if not self.fills(r) else spare * 0.3
        for l in r["text"]:
            q = space_ratio(l)
            if q > 3:
                c += (q - 3) ** 2 * 40
        if r["state"][1] and any(s.get("band") for s in r["side"].values()):
            c += 30
        if r["state"][2] != 1.0:
            c += 20
        return c

    def deferred_owed(self, r):
        """How many verses on the page have a commentary that was put off to the next page
        (rule 5's exception): the page keeps it only if no other way to end it does better."""
        n = 0
        lo, hi = r.get("min_v"), r.get("max_v")
        if lo is None or hi is None:
            return 0
        for c in r.get("deferred", ()):
            e = r["ptrs"][c][0]
            n += sum(1 for v in range(lo, hi + 1) if self.first_idx[c].get(v) is not None and e <= self.first_idx[c][v])
        return n

    def search_page(self, pos, pre):
        """The best page starting at pos, with the current column widths."""
        if pos[0] >= len(self.items):
            return self.compose(pos, pos, True, pre)
        g0 = self.g_of(pos)
        hi = min(self.total, g0 + 64)
        while hi < self.total and self.text_height(pos, hi) < self.contentH - self.head_h:
            hi = min(self.total, g0 + (hi - g0) * 2)
        lo, g = g0 + 1, 0
        while lo <= hi:
            mid = (lo + hi) // 2
            if self.compose(pos, self.pos(mid), False, pre)["req_fit"]:
                g, lo = mid, mid + 1
            else:
                hi = mid - 1
        # wrapping the translation makes the fit only roughly monotone: look a little further
        if g:
            x, misses = g + 1, 0
            while x <= min(self.total, g + 60) and misses < 10:
                if self.compose(pos, self.pos(x), False, pre)["req_fit"]:
                    g, misses = x, 0
                else:
                    misses += 1
                x += 1
        if g:
            cur = self.compose(pos, self.pos(g), False, pre)
            if not cur["at_end"] and not self.can_close(cur, self.contentH - self.total_h(cur)):
                # the commentary of the next verse doesn't fit in full and the page would
                # have a hole: the text runs on, every commentary of its verses begins on
                # the page and what doesn't fit continues on the next one
                fill = self.start_fill(pos, g0, g, pre)
                if fill is not None:
                    g = fill
                elif self.text_height(pos, g) < self.min_text_h:
                    g = 0
        if not g:
            # the commentaries of the verses already set fill more than a page: a page of
            # commentary only, so they don't fall further behind their verses
            only = None
            if self.backlog(pos):
                only = self.compose(pos, pos, False, pre, comm_only=True)
                if only["sections"] and self.can_close(only, self.contentH - self.total_h(only)):
                    return only
            # a commentary longer than a page: the text runs to the end of its verse (so that
            # no later verse waits for its commentary), the commentaries begin under it
            k = pos[0]
            while k < len(self.items) - 1 and self.items[k]["type"] == "h":
                k += 1
            g = min(self.total, self.g_of((k + 1, 0)) if k + 1 < len(self.items) else self.total)
            g = max(g, g0 + 1)
            cand = self.compose(pos, self.pos(g), False, pre)
            if only is not None and only["sections"] and not cand["start_ok"]:
                return only
        best = self.compose(pos, self.pos(g), False, pre)
        # the translation runs out before the text ends: add text until it fills its column
        if self.sides and not best["col_full"] and not best["at_end"]:
            x = g + 1
            while x <= min(self.total, g + 400):
                r2 = self.compose(pos, self.pos(x), False, pre)
                if not r2["top_fits"] or not r2["start_ok"]:
                    break
                if r2["col_full"] or r2["at_end"]:
                    g, best = x, r2
                    break
                x += 1
            if not best["col_full"]:
                # it can't run on (a commentary would not begin on the page): a little less
                # text, so that the translation ends with it, if the page stays full
                for x in range(g - 1, max(g0, g - 80), -1):
                    r2 = self.compose(pos, self.pos(x), False, pre)
                    if r2["col_full"] and r2["start_ok"] and self.can_close(r2, self.contentH - self.total_h(r2)):
                        g, best = x, r2
                        break
        best, g = self.end_on_full_line(pos, g0, g, best, pre)
        hole = self.contentH - self.total_h(best)
        if not best["at_end"] and best["sections"] and not self.can_close(best, hole):
            best = self.fill_hole(pos, g0, g, pre) or best
        text = [l for l in best["text"] if l.kind == "p"]
        hole = self.contentH - self.total_h(best)
        if (not best["at_end"] and not best["sections"] and text and hole > 1.5 * self.main_lh
                and hole / len(text) > 0.16 * self.main_lh):
            # no commentary to fill the page and the translation can't go on: rather the
            # text running on under the translation column than a hole
            near = None
            for x in range(min(self.total, g + 80), g, -1):
                q = self.compose(pos, self.pos(x), False, pre)
                if not (q["req_fit"] and q["top_fits"] and self.fills(q)):
                    continue
                if self.full_line_end(q, g0, x) == x:
                    best = q
                    break
                if near is None and self.pos(x)[1] == 0:
                    near = q        # failing a full line: the end of a verse
            else:
                if near is not None:
                    best = near
        return best

    def fill_hole(self, pos, g0, g, pre):
        """The commentary of the next verse is too long for the room left under the text,
        which would leave a hole: run the text on to a full line and let the commentaries
        fill the page and continue on the next one."""
        for x in range(g + 1, min(self.total, g + 80) + 1):
            r = self.compose(pos, self.pos(x), False, pre)
            if not r["top_fits"]:
                break
            if r["at_end"] or not r["start_ok"] or (self.sides and not r["col_full"]) or self.full_line_end(r, g0, x) != x:
                continue
            spare = self.contentH - self.total_h(r)
            if -EPS <= spare and self.can_close(r, spare):
                return r
        return None

    def backlog(self, pos):
        """Whether commentary is still owed to verses that end before pos."""
        last = -1
        for i in range(min(pos[0], len(self.items)) - 1, -1, -1):
            if self.items[i]["type"] == "v":
                last = self.items[i]["idx"]
                break
        return last >= 0 and any(self.list_from(c, self.ptrs[c], last) for c in self.bottoms + self.gm)

    def start_fill(self, pos, g0, g, pre):
        """The least text after g with which every commentary of the page's verses begins
        on it and the page is full, preferring an end on a full line."""
        first = None
        for x in range(g + 1, min(self.total, g + 80) + 1):
            q = self.compose(pos, self.pos(x), False, pre)
            if not q["top_fits"] or not q["start_ok"]:
                break
            if not self.can_close(q, self.contentH - self.total_h(q)):
                continue
            if first is None:
                first = x
            if self.full_line_end(q, g0, x) == x:
                return x
        return first

    def shorten_for_lag(self, pos, pre, best):
        g0, g = self.g_of(pos), self.g_of(best["b"])
        x = g - 1
        while x > g0 and g - x <= 250:
            r = self.compose(pos, self.pos(x), False, pre)
            closes = self.fills
            if (r["col_full"] or r["at_end"]) and not self.page_unstarted(r):
                if self.text_h_ok(r) and closes(r):
                    r2, x2 = self.end_on_full_line(pos, g0, x, r, pre)
                    if not self.page_unstarted(r2) and (r2["col_full"] or r2["at_end"]) and closes(r2):
                        r2["col_w"] = best.get("col_w")
                        return r2
                    r["col_w"] = best.get("col_w")
                    return r
            x -= 1
        return best

    def text_h_ok(self, r):
        return r["text_h"] >= self.min_text_h or r["at_end"]

    def end_on_full_line(self, pos, g0, g, best, pre):
        """End the text on a full line: run on to the end of the line if the page allows it,
        otherwise end at the end of the line before."""
        if best["at_end"] or not best["text"] or best["text"][-1].kind != "p":
            return best, g
        g2 = self.full_line_end(best, g0, g)
        end = self.pos(g2)
        heading_alone = end[1] == 0 and end[0] - 1 > pos[0] and self.items[end[0] - 1]["type"] == "h"
        if heading_alone:
            g2 = self.off[end[0] - 1]
            while g2 > g0 + 1 and self.items[self.pos(g2 - 1)[0]]["type"] == "h":
                g2 -= 1
        if g2 == g:
            return best, g
        # try finishing the line instead
        n_lines = len(best["text"])
        ext, gx = None, g
        x = g + 1
        while x <= min(self.total, g + 40):
            r2 = self.compose(pos, self.pos(x), False, pre)
            if not r2["top_fits"] or not r2["start_ok"] or len(r2["text"]) != n_lines or (
                    self.sides and not r2["col_full"] and not r2["at_end"]):
                break
            if self.total_h(r2) > self.contentH + EPS and not r2["sections"]:
                break
            ext, gx = r2, x
            if r2["at_end"]:
                break
            x += 1
        if ext is not None and not heading_alone and self.full_line_end(ext, g0, gx) == gx:
            return ext, gx
        alt = self.compose(pos, self.pos(g2), False, pre)
        if ((not self.sides or alt["col_full"]) and (not best["req_fit"] or self.can_close(alt, self.total_h(best) - self.total_h(alt)))
                and ("gm" not in alt or self.fills(alt) or not self.fills(best))):
            return alt, g2
        return best, g

    def run_plain(self, lst, next_sec):
        if self.plain_start == (0, 0):
            self.choose_plain_scale(lst, (0, 0), self.contentH - self.head_h)
        try:
            self.run_plain_at(lst, next_sec)
        finally:
            self.plain_scale = 1.0

    def run_plain_at(self, lst, next_sec):
        off, total = self.units(lst)
        guard = 0
        while (total if self.plain_start[0] >= len(lst) else off[self.plain_start[0]] + self.plain_start[1]) < total and guard < 5000:
            guard += 1
            self.tick()
            budget = self.contentH - self.head_h
            frm = self.plain_start
            lines, h, end, done = self.fill_plain(lst, frm, budget)
            if not lines:
                break
            if not done:
                lines, h, end, done = self.absorb_tail(lst, frm, budget, next_sec, (lines, h, end, done))
            self.plain_start = end
            for l in lines:
                if getattr(l, "kind", "p") == "p":
                    l.words = split_maqaf(l.words)
            even_paragraphs(lines)
            it = lst[min(frm[0], len(lst) - 1)]
            spare = budget - h
            if (done and next_sec and not next_sec["noComm"] and spare > self.room_for_section()
                    and (not self.opens_page(next_sec["items"][0]) or self.parasha_under_haftara(next_sec, lst, frm, h))):
                # the commented text continues under the end of the haftara on this page (a new
                # parasha too, when the end of the haftara takes only a little of the page)
                self.pre = {"lines": lines, "h": h, "chapter": it["chapter"], "parasha": it["parasha"], "items": lst,
                            "tail": self.opens_page(next_sec["items"][0]), "frm": frm, "end": end}
                break
            if not done:
                n_lines = len([l for l in lines if l.kind == "p"])
                h = self.stretch_lines(lines, spare, max(self.main_lh * 3, n_lines * self.main_lh * 0.3))
            r = {"a": frm, "b": end, "at_end": True, "pre": None, "ptrs": {}, "side": {}, "sections": [],
                 "post": {"lines": lines, "h": h, "mt": 0.0, "items": lst}, "text": [], "text_h": 0.0, "top_h": 0.0}
            self.pages.append((r, it["chapter"], it["parasha"]))

    def absorb_book_tail(self, pos, pre, base, best):
        """The page before the last one of a book. If the last page would hold only a few rows,
        all of it comes onto this page; if it would hold only a line or two of the text over
        its commentaries, those lines come onto this page and the last page holds only the
        commentaries that go on (RULES.md, rule 6). Either way the lines of this page may come a
        little closer (by up to TAIL_SQUEEZE)."""
        end = (len(self.items), 0)
        if best["b"] >= end and all(self.done(c, p) for c, p in best["ptrs"].items()):
            return best
        saved, saved_w = dict(self.ptrs), dict(self.col_w)
        self.col_w = dict(best["state"][0])
        self.ptrs = dict(best["ptrs"])
        rest = self.compose(best["b"], end, False, None)
        self.ptrs = saved
        all_done = lambda q: all(self.done(c, p) for c, p in q["ptrs"].items())
        rest_text = [l for l in rest["text"] if l.kind == "p"]
        everything = lambda q: q["at_end"] and all_done(q) and q["start_ok"]          # all of it here
        text_here = lambda q: q["b"] >= end and q["start_ok"] and q["top_fits"]      # the text here
        if rest["at_end"] and all_done(rest) and self.total_h(rest) - self.head_h <= TAIL_LINES * self.main_lh:
            needs = [everything]
        elif rest_text and len(rest_text) <= 2 and rest["at_end"]:
            # rather all of it, if it comes to that; else the text, the commentaries going on
            needs = [everything, text_here]
        else:
            self.col_w = saved_w
            return best
        try:
            plain = self.compose(pos, end, False, pre)
            body = self.body_h
            self.body_h = body / (1 - TAIL_SQUEEZE)
            self.memo.clear()
            try:
                close = self.compose(pos, end, False, pre)
            finally:
                self.body_h = body
                self.memo.clear()
        finally:
            self.col_w = saved_w
        owed = lambda q: len(q.get("late_v", ())) + self.deferred_owed(q)
        for need in needs:
            if owed(plain) > owed(best) and owed(close) > owed(best):
                break           # (not at the cost of a commentary that begins on another page)
            if need(plain) and owed(plain) <= owed(best) and self.total_h(plain) <= self.contentH + EPS and self.fills(plain):
                plain.setdefault("state", best["state"])
                return plain
            if need(close) and owed(close) <= owed(best) and self.squeeze(close):
                close.setdefault("state", best["state"])
                return close
        return best

    def squeeze(self, r):
        """Bring the lines of a page a little closer (by up to TAIL_SQUEEZE) so that it fits
        the page. Returns whether it does."""
        # what closes up is the lines' height (not the gaps, the names, the running head)
        if self.fixed_lead:
            return False
        scal = r["top_h"] + sum(self.sec_rows(sec) * sec["nlh"] for sec in r["sections"])
        fixed = self.total_h(r) - scal
        k = (self.contentH - fixed) / max(1.0, scal)
        if k >= 1:
            return True
        if k < 1 - TAIL_SQUEEZE:
            return False
        for l in r["text"]:
            l.h *= k
        for sd in r["side"].values():
            sd["slh"] *= k
            sd["h"] = sd["th"] + len(sd["col"]) * sd["slh"]
        for sec in r["sections"]:
            sec["nlh"] *= k
            sec["h"] = self.sec_h(sec)
        self.recompute_top(r)
        r["squeezed"] = True
        return self.total_h(r) <= self.contentH + 0.5

    def fix_short_end(self, pos, pre, base, best):
        """A page whose text goes on on the next page but ends here on a short line: finish the
        line, or end at the end of the line before (or the one before it); failing that, the
        same with the translation column a little narrower or wider. The page stays as it was
        if nothing keeps the other rules."""
        g0 = self.g_of(pos)
        ok = lambda q: (q.get("start_ok") and not self.page_unstarted(q) and not self.short_text_end(q)
                        and (q["col_full"] or q["at_end"] or not self.sides) and self.fills(q)
                        and not (self.thin_text(q) and not self.thin_text(best))
                        and self.deferred_owed(q) <= self.deferred_owed(best))

        def mend(r):
            g = self.g_of(r["b"])
            alt, _ = self.end_on_full_line(pos, g0, g, r, pre)
            if alt is not r and ok(alt):
                return alt
            # run on along the same line until it is no longer short (a short verse that ends
            # there), though the line does not come out full
            n_lines, run = len(r["text"]), None
            for x in range(g + 1, min(self.total, g + 40) + 1):
                q = self.compose(pos, self.pos(x), False, pre)
                if not q["top_fits"] or len(q["text"]) != n_lines:
                    break
                if ok(q):
                    run = q
                if q["at_end"]:
                    break
            if run is not None:
                return run
            x, cur = g, r
            for _ in range(3):
                x2 = self.full_line_end(cur, g0, x)
                if not g0 < x2 < x:
                    break
                q = self.compose(pos, self.pos(x2), False, pre)
                if ok(q):
                    return q
                cur, x = q, x2
            return None

        start = dict(best["state"][0])
        self.col_w = dict(start)
        found = mend(best)
        pinned = self.spread_pinned() is not None
        if found is None and self.sides and not self.P.get("fixedCols"):
            # a page held to its spread's widths gives them up only for this (a word or two
            # alone on the text's last line is worse than a spread that differs a little)
            self.spread_free = pinned
            try:
                found = self.short_end_widths(pos, pre, base, start, ok, mend)
            finally:
                self.spread_free = False
            if found is not None:
                found["col_w"] = dict(found["state"][0])
                if pinned:
                    found["spread_free"] = True
        self.col_w = dict(base)
        if found is None:
            best["short_ok"] = True       # no other way keeps the stronger rules: a known exception
            return best
        found.setdefault("state", best["state"])
        return found

    def short_end_widths(self, pos, pre, base, start, ok, mend):
        """fix_short_end with the translation column a little narrower or wider."""
        for step in (-1, 1, -2, 2, -3, 3, -4, 4):
            for c in self.sides:
                top = AUTO_MAX if self.comms[c]["autoW"] else base[c] + 3
                low = AUTO_MIN if self.comms[c]["autoW"] else base[c] - 6
                self.col_w[c] = min(top, max(low, start.get(c, base[c]) + step))
            cand = self.search_page(pos, pre)
            found = cand if ok(cand) else mend(cand)
            if found is not None:
                return found
        return None

    def absorb_tail(self, lst, frm, budget, next_sec, page):
        """A haftara whose last few lines would be left alone on the next page (at the end of
        the book, or before a page that opens a section): up to three of them come to this page,
        its lines a little closer (by up to TAIL_SQUEEZE); failing that, this page gives up a few
        lines, so that the next one holds at least TAIL_LINES. Returns the page as fill_plain does."""
        lines, h, end, done = page
        rest, rh, _, rdone = self.fill_plain(lst, end, self.contentH - self.head_h)
        alone = len([l for l in rest if l.kind == "p"])
        if not rdone or alone >= TAIL_LINES:
            return page
        if (next_sec and not next_sec["noComm"] and self.contentH - self.head_h - rh > self.room_for_section()
                and (not self.opens_page(next_sec["items"][0]) or self.parasha_under_haftara(next_sec, lst, end, rh))):
            return page             # the next section begins under them on that page anyway
        if alone <= 3:
            all_lines, ah, aend, adone = self.fill_plain(lst, frm, budget / (1 - TAIL_SQUEEZE))
            if adone and ah > 0 and budget / ah >= 1 - TAIL_SQUEEZE:
                k = budget / ah
                for l in all_lines:
                    l.h *= k
                return all_lines, restack(all_lines), aend, True
        fewer = self.fill_plain(lst, frm, budget - (TAIL_LINES - alone) * self.main_lh)
        if fewer[0] and len([l for l in fewer[0] if l.kind == "p"]) >= 2:
            return fewer
        return page

    def short_text_end(self, r):
        """Whether the page's text goes on on the next page and its last line here is short."""
        text = [l for l in r.get("text", []) if l.kind == "p"]
        b = r.get("b")
        if not text or r["text"][-1].kind != "p" or r.get("at_end") or "gm" in r or not b or b[0] >= len(self.items):
            return False
        goes_on = b[1] > 0 or (self.items[b[0]]["type"] == "v" and not self.P["verseNewLine"])
        return goes_on and text[-1].natural < text[-1].width * 0.6

    def parasha_under_haftara(self, next_sec, lst, frm, h):
        """Whether the next parasha begins on this page, under the end of the haftara: when the
        haftara ran on to this page and its end takes no more than HAFTARA_TAIL of it, rather
        than leaving the page almost empty (the festival haftarot always open a page)."""
        if not HAFTARA_TAIL:
            return False
        it = next_sec["items"][0]
        return (it["type"] == "h" and re.match(r"^פרש(ת|ה)\s", it["text"]) is not None
                and frm != (0, 0) and h <= HAFTARA_TAIL * (self.contentH - self.head_h))

    # ------------------------------------------------------------ to absolute coordinates

    def room_for_section(self):
        """The least room under a haftara for the next parasha to start on the same page:
        the gap, its heading and the minimum lines of text."""
        return self.sgap + 3 * PT_PER_MM + self.main_lh * 1.5 + self.min_text_h

    def place_body(self, r, page, y):
        """Put a page's content (everything under the running head) on page from y down."""
        if r.get("col_w"):
            self.col_w = dict(r["col_w"])
        L, R = self.m + self.gutter, self.page_w - self.m     # the text area (the binding margin on the left)
        pre = r.get("pre")
        if pre and "r" in pre:
            y = self.place_body(pre["r"], page, y) + self.sgap + 3 * PT_PER_MM
            if r.get("col_w"):
                self.col_w = dict(r["col_w"])
            pre = None
        if pre:
            restack(pre["lines"])
            page.frames.append(Frame(pre["lines"], R, y, ("main", pre.get("items"))))
            y += pre["h"] + self.sgap + 3 * PT_PER_MM
        if "gm" in r:
            # a Talmud page: every line already knows its place in the text area
            page.frames.append(Frame(r["text"], R, y, ("main", r.get("items"))))
            for c, lines in r["gm"].items():
                if lines:
                    page.frames.append(Frame(lines, R, y, ("comm", c)))
            y += r["top_h"]
        elif r["text"] or r["side"]:
            page.frames.append(Frame(r["text"], R, y, ("main", r.get("items"))))
            off_r = off_l = 0.0
            for c in self.sides:
                s = r["side"].get(c)
                if not s:
                    continue
                cw = self.side_width(c)
                if s["col"]:
                    lines = []
                    if s["th"]:
                        tst = self.style[c].scaled(1.05, bold=True)
                        t = break_lines(words_of([(w, True) for w in self.comms[c]["name"].split()], tst), tst, s["th"], full_width(cw), 0.0, "center")
                        lines += t[:1]
                    yy = s["th"]
                    for l in s["col"]:
                        l.y = yy
                        yy += l.h
                        l.right, l.width = 0.0, cw
                    lines += s["col"]
                    if r.get("side_dir", {}).get(c, self.comms[c]["side"]) == "right":
                        x = R - off_r
                        off_r += cw + self.gap
                    else:
                        x = L + off_l + cw
                        off_l += cw + self.gap
                    page.frames.append(Frame(lines, x, y, ("comm", c)))
            band_y = y + max([r["text_h"]] + [s["h"] for s in r["side"].values()])
            for c in self.sides:
                s = r["side"].get(c)
                if s and s["band"]:
                    band_y += 1 * PT_PER_MM
                    yy = 0.0
                    for l in s["band"]:
                        l.y = yy
                        yy += l.h
                    page.frames.append(Frame(s["band"], R, band_y, ("comm", c)))
                    band_y += yy
            y += r["top_h"]
        if r["sections"]:
            y += self.sgap
            for n, s in enumerate(r["sections"]):
                if n:
                    y += 1.2 * PT_PER_MM
                c = s["c"]
                y0 = y + self.note_pad()
                th = self.note_title_h(c)
                if s.get("pair"):
                    # two commentaries side by side: each name over its half (or the whole width,
                    # when only one of them is on the page); each line knows its place
                    half = self.half_w()
                    for cc, lines, right, w in ((c, s["lines"], 0.0, half), (s["c2"], s["lines2"], half + self.gap, half)):
                        if not lines:
                            continue
                        if th:
                            alone = not (s["lines"] and s["lines2"])
                            tst = self.style[cc].scaled(1.1, bold=True)
                            t = break_lines(words_of([(w_, True) for w_ in self.comms[cc]["name"].split()], tst), tst, th,
                                            full_width(self.W if alone else w), 0.0, "center")
                            page.frames.append(Frame(t[:1], R - (0.0 if alone else right), y0))
                        for j, l in enumerate(lines):
                            l.y = j * s["nlh"]
                            l.h = s["nlh"]
                        page.frames.append(Frame(lines, R, y0 + th, ("comm", cc)))
                    y += s["h"]
                    continue
                if th:
                    tst = self.style[c].scaled(1.1, bold=True)
                    t = break_lines(words_of([(w, True) for w in self.comms[c]["name"].split()], tst), tst, th, full_width(self.W), 0.0, "center")
                    page.frames.append(Frame(t[:1], R, y0))
                cols = 1 if s.get("wide") else self.comms[c]["cols"]
                cw = self.W if s.get("wide") else self.note_col_w(c)
                rows = math.ceil(len(s["lines"]) / cols)
                for k in range(cols):
                    chunk = s["lines"][k * rows:(k + 1) * rows]
                    for j, l in enumerate(chunk):
                        l.y = j * s["nlh"]
                        l.h = s["nlh"]
                    if chunk:
                        page.frames.append(Frame(chunk, R - k * (cw + self.gap), y0 + th, ("comm", c)))
                y += s["h"]
        if r.get("post"):
            y += r["post"]["mt"]
            restack(r["post"]["lines"])
            page.frames.append(Frame(r["post"]["lines"], R, y, ("main", r["post"].get("items"))))
            y += r["post"]["h"]
        return y

    @property
    def contentH(self):
        """The height of the page's body; the first page leaves room for the dedication."""
        index = getattr(self, "finalizing", None)
        if index is None:
            index = len(getattr(self, "pages", []))
        return self.body_h - (self.ded_h if index == 0 and not self.P.get("titlePage") else 0.0)

    def page_book(self, r):
        """In a volume of more than one book ('# ספר …'): the book the page is in."""
        items = r.get("items") or (r.get("post") or {}).get("items")
        if not items:
            return None
        a = r.get("a") or (0, 0)
        return items[min(a[0], len(items) - 1)].get("book") or None

    def finalize(self, r, chapter, parasha, number, index=0):
        if r.get("col_w"):
            self.col_w = dict(r["col_w"])
        P = self.P
        L, R, T = self.m + self.gutter, self.page_w - self.m, self.m
        page = Page(self.page_w, self.page_h)
        y = T
        if P["header"]:
            title = self.page_book(r) or P["title"]
            right = f"{title} · {parasha}" if parasha and title else (parasha or title)
            center = chapter if chapter and chapter != parasha else ""
            hs = self.head_style
            if P.get("bookMode") and (index + self.parity) % 2 == 1:
                # a right-hand page: the page number goes on its outer side, the right
                right, number = number, right
            page.head = (right, center, number, hs, y + 9.0 * 1.3 * 0.8)
            ry = y + 9.0 * 1.3 + 1 * PT_PER_MM
            page.rules.append((L, ry, R))
            y += self.head_h
        self.finalizing = index
        y = self.place_body(r, page, y)
        page.overfull = y - T > self.contentH + 1
        if index == 0 and self.ded_lines and not P.get("titlePage"):
            st = self.ded_style
            lines = []
            for k, text in enumerate(self.ded_lines):
                ws = words_of([(w, False) for w in text.split()], st)
                ln = break_lines(ws, st, self.ded_lh, full_width(self.W), k * self.ded_lh, "center")
                for l in ln:
                    l.last = True
                lines.extend(ln)
            page.frames.append(Frame(lines, R, T + self.body_h - len(self.ded_lines) * self.ded_lh))
        self.finalizing = None
        if P.get("marginMarks"):
            self.margin_marks(page, index)
        page.links = self.links(page)
        if self.gutter and (index + self.parity) % 2 == 0:
            # a left-hand page: its inner side, the binding, is on the right
            for fr in page.frames:
                fr.x_right -= self.gutter
            page.rules = [(x1 - self.gutter, y, x2 - self.gutter) for x1, y, x2 in page.rules]
            page.links = [(x1 - self.gutter, y1, x2 - self.gutter, y2, to) for x1, y1, x2, y2, to in page.links]
        return page

    def margin_marks(self, page, index):
        """The parasha and the aliyah, small, in the outer margin by the line of text where they
        begin (before the page is moved for its binding: see finalize)."""
        st = Style(self.P["mainFont"], max(6.5, self.P["mainSize"] * 0.5), True)
        lh = st.size * 1.15
        outer_right = (index + self.parity) % 2 == 1 or not self.gutter
        L, R = self.m + self.gutter, self.page_w - self.m
        w = self.m - 3 * PT_PER_MM
        x_right = self.page_w - 2 * PT_PER_MM if outer_right else L - 1 * PT_PER_MM
        seen = set()
        for fr in list(page.frames):
            if not (fr.src and fr.src[0] == "main") or fr.margin:
                continue
            items = fr.src[1] or []
            for l in fr.lines:
                for wd in l.words:
                    ref = wd.ref
                    if not (isinstance(ref, tuple) and ref[0] == "l" and ref[1] < len(items)) or ref[1] in seen:
                        continue
                    it = items[ref[1]]
                    seen.add(ref[1])
                    text = it.get("mark") or it.get("aliyah")
                    if not text or it.get("type") != "v":
                        continue
                    lines = []
                    for k, t in enumerate(text.split()):
                        ws = [Word(t, st, width(st, t))]
                        ln = Line(ws, 0.0, w, ws[0].w, lh, st, "center", True, k * lh)
                        lines.append(ln)
                    top = fr.top + l.y + max(0.0, (l.h - len(lines) * lh) / 2) if len(lines) == 1 else fr.top + l.y
                    page.frames.append(Frame(lines, x_right, top, None, True))

    def links(self, page):
        """Where a click on each line of the page leads: (x1, y1, x2, y2, target), target
        ('main', line number) or ('comm', commentary, verse, passage)."""
        out = []
        for fr in page.frames:
            if not fr.src:
                continue
            for l in fr.lines:
                to = None
                for w in l.words:
                    ref = w.ref
                    if not isinstance(ref, tuple) or len(ref) != 2:
                        continue
                    if fr.src[0] == "main":
                        items = fr.src[1]
                        i = ref[1] if ref[0] in ("l", "h") else ref[0]
                        if items and isinstance(i, int) and 0 <= i < len(items) and "line" in items[i]:
                            to = ("main", items[i]["line"])
                            break
                    else:
                        c = fr.src[1]
                        j = ref[1] if ref[0] == "L" else ref[0]
                        st = self.streams.get(c, [])
                        if isinstance(j, int) and 0 <= j < len(st):
                            e = st[j]
                            to = ("comm", c, e["v"], e.get("p", 0))
                            break
                if to:
                    right = fr.x_right - l.right
                    top = fr.top + l.y
                    out.append((right - l.width, top, right, top + l.h, to))
        return out


def layout_project(project, progress=None):
    """Lay out a whole project. Returns (pages, warnings)."""
    eng = Engine(project, progress)
    pages = eng.run()
    return pages, eng.warnings
