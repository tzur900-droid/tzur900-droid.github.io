import pickle,re,sys,collections
sys.path.insert(0,"/home/user/tzur900-droid.github.io/perush-python")
from perush import shas
_c={}
def sk(w):
    w=str(w)
    if w not in _c: _c[w]=re.sub("[וי]","",shas.loose(w))
    return _c[w]
D="new"
for m in sys.argv[1:]:
    rosh,rif,comm,cn,al=pickle.load(open(f"{D}/prep_{m}.pkl","rb"))
    F=[(sk(t[0]),j,t[0]) for j,p in enumerate(rif) for t in p["tokens"] if t[1] not in("src","gem","star") and sk(t[0])]
    ix=collections.defaultdict(list)
    for q in range(len(F)-2): ix[F[q][0],F[q+1][0],F[q+2][0]].append(q)
    out=[]
    for i,e in enumerate(comm):
        t=e["tokens"]; K=[k for k in range(e.get("dh_len",0),len(t)) if t[k][1] not in("src","gem","star","label") and sk(t[k][0])]
        W=[sk(t[k][0]) for k in K]; a=0
        while a<len(W)-2:
            best=None
            for q in ix.get((W[a],W[a+1],W[a+2]),()):
                x,y=a,q; hit=0; miss=0; last=(a,q)
                while x<len(W) and y<len(F):
                    if W[x]==F[y][0]: hit+=1; x+=1;y+=1; last=(x,y); continue
                    ok=False
                    for dx,dy in ((1,1),(1,0),(0,1),(1,2),(2,1),(2,2)):
                        if W[x+dx:x+dx+2]==[f[0] for f in F[y+dy:y+dy+2]] and len(W[x+dx:x+dx+2])==2:
                            miss+=max(dx,dy); x+=dx;y+=dy; ok=True; break
                    if not ok: break
                if best is None or (hit-miss)>best[0]: best=(hit-miss,last[0],F[q][1],miss,q,last[1])
            if best and best[0]>=8:
                out.append((best[0],i,e.get("para"),best[2],best[3],a,best[1],K,t,best[4],best[5])); a=best[1]
            else: a+=1
    print("=====",m,len(out),collections.Counter(min(o[0]//4*4,40) for o in out))
    for s,i,p,j,miss,a,b,K,t,q,q2 in sorted(out,key=lambda o:-o[0]):
        ty=collections.Counter(str(t[k][1]) for k in K[a:b])
        pre=" ".join(str(x[0]) for x in t[max(0,K[a]-7):K[a]]); post=" ".join(str(x[0]) for x in t[K[b-1]+1:K[b-1]+5])
        print(f"{s} [{i}] {p}->{j} m{miss} {'R' if ty.get('rashi',0)>(b-a)/2 else ''} | {pre} «{' '.join(str(t[k][0]) for k in K[a:b])}» {post}")
    if m=="יבמות":
        by=collections.defaultdict(list)
        for o in out: by[o[1]].append(o)
        f=open("rifq_ctx.txt","w")
        for i in sorted(by):
            L=sorted(by[i],key=lambda o:o[5])
            if max(o[0] for o in L)<14: continue
            K,t=L[0][7],L[0][8]; g=lambda a,b:" ".join(str(x[0]) for x in t[a:b])
            s=f"[{i}] "; prev=None
            for n_,o in enumerate(L):
                a,b=K[o[5]],K[o[6]-1]+1
                gap=g(max(0,a-14) if prev is None else prev,a)
                w=gap.split()
                if len(w)>30: gap=" ".join(w[:8])+" .... "+" ".join(w[-14:])
                r=g(a,b).split()
                s+=gap+f" «{o[0]}: "+(" ".join(r) if len(r)<=14 else " ".join(r[:6])+" … "+" ".join(r[-6:]))+"» "; prev=b
            s+=g(prev,prev+8)
            f.write(s+"\n")
        f.close()
