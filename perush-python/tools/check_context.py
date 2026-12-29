import sys,os,re,pickle,glob
from collections import defaultdict
sys.path.insert(0,'/home/user/tzur900-droid.github.io/perush-python');sys.path.insert(0,'/home/user/tzur900-droid.github.io/perush-python/tools')
from check_letters import SWAP,core,parts
from perush.shas import shas_counts
one,two=shas_counts('lib')
B='lib/אוצריא/תלמוד בבלי/'
tri=defaultdict(dict)
for f in glob.glob(B+'סדר*/**/*.txt',recursive=True)+glob.glob(B+'ראשונים/ראש/**/*.txt',recursive=True)+glob.glob(B+'ראשונים/רש*/**/*.txt',recursive=True):
    if not('ראש/' in f or 'רש' in f or 'סדר נשים' in f): continue
    ws=re.findall(r"[א-ת]+",re.sub(r'<[^>]+>|["\'׳״]','',open(f,encoding='utf-8',errors='ignore').read()))
    for a,b,c in zip(ws,ws[1:],ws[2:]): tri[(a,c)][b]=tri[(a,c)].get(b,0)+1
def var(w):
    for i,ch in enumerate(w):
        for s in SWAP.get(ch,()):
            if ch in 'יו' and s in 'יו': continue
            yield w[:i]+s+w[i+1:]
part_=sys.argv[1]
seen=set(l.split(' | ')[7].strip() for l in open('letters.txt'))
for m in sys.argv[2:]:
    p=pickle.load(open(f'new/prep_{m}.pkl','rb'))
    for part,toks in parts(p):
        if part!=part_: continue
        ws=[t for t in toks if t[1] not in('gem','src','star') and core(t[0])]
        c=[core(t[0]) for t in ws]
        for k,w in enumerate(c):
            if len(w)<2: continue
            ctx=' '.join(str(t[0]) for t in ws[max(0,k-5):k+6])
            if ctx in seen: continue
            l,r=(c[k-1] if k else ''),(c[k+1] if k+1<len(c) else '')
            hit=None
            d=tri.get((l,r),{})
            if w not in d:
                for v in var(w):
                    if v in d: hit=('הקשר',v,d[v])
            q=re.search(r"['\"׳״]",str(ws[k][0]))
            if not hit and one[w]<=(2 if part=='rif' else 1) and not q:
                vs=sorted(((one[v],v) for v in var(w) if one[v]>=8),reverse=True)
                hit=('נדיר',vs[0][1] if vs else '?',vs[0][0] if vs else 0)
            if hit: print(m,*hit,w,one[w],ctx,sep=' | ')
