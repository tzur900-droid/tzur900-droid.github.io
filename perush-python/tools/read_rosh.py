"""The Rosh against the Rif, siman by siman, for reading the bold on its own.
python3 tools/read_rosh.py <prep.pkl> > out.txt
«..» bold. ^w a bold word the Rif has not there; _w a plain word the Rif has in a row there.
Under each place of these, the Rif's words (R:). Long stretches with nothing to ask are cut (…)."""
import os, pickle, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from perush.shas import lseq, stem2, norm, same_word, near_word

def main(path, head=4, tail=4):
    rosh, rif, comm, cn, al = pickle.load(open(path, "rb"))[:5]
    old = []
    for i, s in enumerate(rosh):
        said = set().union(*old[-2:]) if old else set()
        mine = set()
        lo = max(0, al[i] - 2)
        hi = (al[i + 1] if i + 1 < len(rosh) and al[i + 1] > al[i] else al[i]) + 2
        F, FT = [], []
        for p in rif[lo:hi + 1]:
            W, src = lseq(p["tokens"])
            F += [stem2(w) for w in W]; FT += [p["tokens"][k][0] if not (q and src[q - 1] == k) else "" for q, k in enumerate(src)]
            F.append(None); FT.append("¶")
        at = {}
        for j, w in enumerate(F):
            if w: at.setdefault(w, []).append(j)
        print(f"\n### {i} {s['perek']} סי' {s['num']} [רי\"ף {al[i]}]")
        for pi, p in enumerate(s["paras"]):
            W, src = lseq(p); st = [stem2(w) for w in W]
            # the longest run (one word skipped on either side) each word stands in
            run, pos = [0] * len(st), [None] * len(st)
            for a in range(len(st)):
                for j in at.get(st[a], []):
                    if a and j and st[a - 1] == F[j - 1]: continue
                    x, y, got = a, j, []
                    while x < len(st) and y < len(F):
                        if st[x] == F[y]: got.append((x, y)); x += 1; y += 1
                        elif x + 1 < len(st) and y + 1 < len(F) and st[x + 1] == F[y + 1]: x += 1; y += 1
                        elif y + 1 < len(F) and F[y] and st[x] == F[y + 1]: y += 1
                        elif x + 1 < len(st) and F[y] and st[x + 1] == F[y]: x += 1
                        else: break
                    for x, y in got:
                        if len(got) > run[x]: run[x], pos[x] = len(got), y
            sup, where = {}, {}
            for q, k in enumerate(src):
                if run[q] > sup.get(k, 0): sup[k], where[k] = run[q], pos[q]
            words = set(src)
            # (what was already brought bold: brought again it is plain)
            bd = [p[k][1] is True for k in src]
            again = set()
            for q in range(len(st) - 2):
                g = tuple(st[q:q + 3])
                if all(bd[q:q + 3]): mine.add(g)
                elif g in said or g in mine: again |= set(src[q:q + 3])
            # (in the same run of the Rif's words as a bold word by it)
            by = set()
            for q in range(len(src)):
                if not bd[q] and pos[q] is not None:
                    for r in (*range(q - 1, max(-1, q - 4), -1), *range(q + 1, min(len(src), q + 4))):
                        if bd[r] and pos[r] is not None and 0 < (pos[q] - pos[r]) * (1 if q > r else -1) <= abs(q - r) + 1: by.add(src[q])
            out, notes, k = [], [], 0
            while k < len(p):
                b = p[k][1] is True; e = k
                while e < len(p) and (p[e][1] is True) == b: e += 1
                # words, flags
                ws = []
                for z in range(k, e):
                    t, n = p[z][0], sup.get(z, 0)
                    f = ""
                    if p[z][1] in (True, False) and z in words:
                        if b and n < 2:
                            c = [where[v] for v in range(max(0, z - 4), min(len(p), z + 5)) if where.get(v) is not None and sup[v] >= 2]
                            near = [FT[v] for c_ in c for v in range(max(0, c_ - 5), min(len(FT), c_ + 6)) if FT[v]]
                            if not any(near_word(x, y) for x in lseq([p[z]])[0] for y_ in near for y in lseq([[y_, True]])[0]): f = "^"
                        if not b and (n >= 5 and z not in again or z in by): f = "_"
                    ws.append((f, t, z))
                keep = [False] * len(ws)
                for q, (f, t, z) in enumerate(ws):
                    if q < (head if k else 4) or q >= len(ws) - tail: keep[q] = True
                    if f:
                        for r in range(max(0, q - 3), min(len(ws), q + 4)): keep[r] = True
                txt, cut = [], False
                for q, (f, t, z) in enumerate(ws):
                    if keep[q]: txt.append(f + t); cut = False
                    elif not cut: txt.append("…"); cut = True
                # where the bold ends or begins: the Rif's words on from there, when the plain
                # words have something of them
                pre = post = ""
                def seam(zs, js, lab):
                    hit = {stem2(x) for z in zs for x in lseq([p[z]])[0] if len(norm(x)) >= 3}
                    th = [x for j in js if 0 <= j < len(FT) for x in [FT[j]] if x]
                    n_ = sum(any(near_word(h_, y) for y in lseq([[x, True]])[0]) for x in th if len(norm(x)) >= 3 for h_ in hit)
                    return f" {{{lab} {' '.join(th)}}} " if n_ else ""
                if not b and e - k >= 2:
                    zz = [z for z in range(k, e) if z in words]
                    left = next((z for z in range(k - 1, max(-1, k - 5), -1) if p[z][1] is True and sup.get(z, 0) >= 3), None)
                    right = next((z for z in range(e, min(len(p), e + 4)) if p[z][1] is True and sup.get(z, 0) >= 3), None)
                    if left is not None:
                        pre = seam(zz[:9], range(where[left] + 1, where[left] + 11), "המשך:")
                        if pre:
                            for q in range(min(len(ws), 10)): keep[q] = True
                    if right is not None:
                        post = seam(zz[-9:], range(where[right] - 10, where[right]), "לפני:")
                        if post:
                            for q in range(max(0, len(ws) - 10), len(ws)): keep[q] = True
                    if pre or post:
                        txt, cut = [], False
                        for q, (f, t, z) in enumerate(ws):
                            if keep[q]: txt.append(f + t); cut = False
                            elif not cut: txt.append("…"); cut = True
                        txt = [pre.strip()] * bool(pre) + txt + [post.strip()] * bool(post)
                out.append(("«" + " ".join(txt) + "»") if b else " ".join(txt))
                # the Rif there
                q = 0
                while q < len(ws):
                    if not ws[q][0]: q += 1; continue
                    r = q
                    while r + 1 < len(ws) and any(ws[v][0] for v in range(r + 1, min(len(ws), r + 5))): r += 1
                    zs = [z for z in range(ws[q][2] - 3, ws[r][2] + 4) if where.get(z) is not None and sup[z] >= 2]
                    if zs:
                        best = max(zs, key=lambda z: sup[z]); c = where[best]
                        near = [where[z] for z in zs if abs(where[z] - c) <= 6 + ws[r][2] - ws[q][2]]
                        notes.append("R: " + " ".join(x for x in FT[max(0, min(near) - 2):max(near) + 4] if x))
                    q = r + 1
                k = e
            print((f"§{pi} " if pi else "") + " ".join(out))
            last = None
            for n in notes:
                if n != last: print("   " + n)
                last = n
        old.append(mine)
main(sys.argv[1])
