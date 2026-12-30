"""Words in Rashi's letters that Rashi has nothing for. A word standing for another of Rashi's in the same place
(כגון for כמו) is his opinion and stays; a word with nothing opposite it is the commentator's, and is plain.
python3 tools/check_bold_added.py rashi.txt prep_X.pkl"""
import collections, difflib, pickle, re, sys
L = lambda s: re.sub("[^א-ת]", "", str(s))
AB = {"אעפ": "אף על פי", "אעג": "אף על גב", "בד": "בית דין", "אפי": "אפילו", "נמי": "נמי", "ר": "רבי", "אא": "אי אפשר", "אח": "אחר כך"}
FIN = str.maketrans("םןץףך", "מנצפכ")
def N(w):
    w = re.sub("[וי]", "", L(w).translate(FIN)); return re.sub(r"^ד(?=...)", "", w) or L(w)
AM = [(re.match(r"\(ע(\d+)\)", l) or [0, 0])[1] for l in open(sys.argv[1], encoding="utf-8")]
R = [re.sub(r"^\(ע\d+\)\s*", "", l.strip()) for l in open(sys.argv[1], encoding="utf-8")]
W = [[N(x) for x in l.split() if L(x)] for l in R]
RW = [[x for x in l.split() if L(x)] for l in R]
ix = collections.defaultdict(set)
for j, w in enumerate(W):
    for x in w: ix[x].add(j)
comm = pickle.load(open(sys.argv[2], "rb"))[2]
like = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio() >= .6
for i, c in enumerate(comm):
    tk = [t for t in c["tokens"] if t[1] not in ("gem", "src", "star") and L(t[0])]
    k = 0
    while k < len(tk):
        if tk[k][1] != "rashi": k += 1; continue
        e = k
        while e < len(tk) and tk[e][1] == "rashi": e += 1
        run = [N(t[0]) for t in tk[k:e]]
        score = collections.Counter()
        for x in set(run):
            if len(ix[x]) < 400:
                for j in ix[x]: score[j] += 1 / (1 + len(ix[x])) ** .4
        opp = {}; cover, near = [0] * len(run), [None] * len(run); amud = None
        for j, _ in score.most_common(6):
            amud = amud or AM[j]
            sm = difflib.SequenceMatcher(None, run, W[j], autojunk=False)
            if sum(b.size for b in sm.get_matching_blocks()) < min(3, len(run)): continue
            for op, a, b, x, y in sm.get_opcodes():
                for z in range(a, b):
                    if op == "equal": cover[z] = 2
                    elif any(like(run[z], q) for q in W[j][max(0, x - 3):y + 3]): cover[z] = max(cover[z], 1)
                    elif op == "replace" and z not in opp: opp[z] = " ".join(RW[j][x:y])
                    if near[z] is None: near[z] = " ".join(RW[j][max(0, x - 5):y + 5])
        z = 0
        while z < len(run):
            if cover[z] == 0 and near[z] is not None:
                q = z
                while q < len(run) and cover[q] == 0: q += 1
                lo = max(0, k + z - 6)
                print(i, "|", " ".join(str(t[0]) for t in tk[lo:k + z]), "«" + " ".join(str(t[0]) for t in tk[k + z:k + q]) + "»",
                      " ".join(str(t[0]) for t in tk[k + q:k + q + 5]), "| כנגדו:", opp.get(z, "—"), "| ר:", near[z],
                      "| ברש\"י סמוך: " + near_by if (near_by := " / ".join(R[j][:90] for j in range(len(R)) if AM[j] and amud and abs(int(AM[j]) - int(amud)) <= 1
                                                                             and all(x in W[j] for x in run[z:q]) and (q - z > 1 or len(run[z]) > 3))[:200]) else "")
                z = q
            else: z += 1
        k = e
