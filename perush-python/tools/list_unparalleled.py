import re,pickle,glob,sys
sys.path.insert(0,'/home/user/tzur900-droid.github.io/perush-python');sys.path.insert(0,'/home/user/tzur900-droid.github.io/perush-python/tools')
from check_letters import core
m=sys.argv[1];B='lib/אוצריא/תלמוד בבלי/'
T=set()
fs=glob.glob(B+'סדר*/**/*.txt',recursive=True)+[f for f in glob.glob(B+'ראשונים/**/*.txt',recursive=True) if '/ריף ' not in f and (m in f or '/רש' in f or '/ראש/' in f)]
for f in fs:
    ws=re.findall(r"[א-ת]+",re.sub(r'<[^>]+>|\[[^\]]*\]|["\'׳״]','',open(f,encoding='utf-8',errors='ignore').read()))
    T.update(zip(ws,ws[1:],ws[2:]))
p=pickle.load(open(f'new/prep_{m}.pkl','rb'))
n=tot=0;out=open(f'uns_{m}.txt','w')
for j,x in enumerate(p[1]):
    ws=[t for t in x['tokens'] if t[1] not in('gem','src','star') and core(t[0])]
    c=[core(t[0]) for t in ws];N=len(c);bad=[]
    for k in range(N):
        ok=any(0<=a and a+3<=N and tuple(c[a:a+3]) in T for a in(k-2,k-1,k))
        if not ok: bad.append(k)
    tot+=N;n+=len(bad)
    show=sorted({q for k in bad for q in range(max(0,k-2),min(N,k+3))})
    if not show: continue
    s=[];pr=None;B_=set(bad)
    for q in show:
        if pr is not None and q!=pr+1: s.append('…')
        s.append(str(ws[q][0]));pr=q
    out.write(f'{j}: '+' '.join(s)+'\n')
print(m,tot,n)
