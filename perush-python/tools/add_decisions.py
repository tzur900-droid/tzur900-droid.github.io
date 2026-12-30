# שימוש: שורות "מספר | bold/plain | מילים [| הופעה]" -> כותב לקובץ ההכרעות עם הקשר, ובודק שהמילים קיימות
import pickle,sys,re
m=sys.argv[1]; src=sys.argv[2]; out=sys.argv[3]
c=pickle.load(open(f"{sys.argv[4]}/prep_{m}.pkl","rb"))[2]
n=0;L=[]
for l in open(src,encoding="utf-8"):
    l=l.strip()
    if not l or l[0]=="#": continue
    p=[x.strip() for x in l.split("|")]; i=int(p[0]); w=p[2].split(); occ=int(p[3]) if len(p)>3 else 1
    t=[str(x[0]).strip() for x in c[i]["tokens"]]
    t=[(k,x) for k,x in enumerate(t) if not re.fullmatch(r"\(.*\)[.:]?",x)]
    z=lambda s:re.sub(r"[.,:\[\]]","",s)
    h=[k for k in range(len(t)-len(w)+1) if [z(x[1]) for x in t[k:k+len(w)]]==[z(x) for x in w]]
    if len(h)<occ: print("!! לא נמצא",i,p[2][:60]); continue
    if len(h)>1 and len(p)<4: print("?? כמה הופעות",len(h),i,p[2][:60])
    k=h[occ-1]; cx=" ".join(x[1] for x in t[max(0,k-5):k+len(w)+5])
    ww=" ".join(x[1] for x in t[k:k+len(w)])
    L.append(f"{m} | comm | {p[1]} | {ww} | {cx}"); n+=1
open(out,"a",encoding="utf-8").write("\n".join(L)+"\n"); print(n)
