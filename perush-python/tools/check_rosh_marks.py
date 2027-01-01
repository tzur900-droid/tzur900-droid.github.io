# Checks that every "רי״ף עמ׳" in the margin of the Rosh points to the page of the Rif that has its words: python3 check_rosh_marks.py book.pdf
# ranges: <first>-<last>:<pages before the Rif's page 1>:<last page of the Rif> of every masechet,
# e.g. 127-183:4:124 355-435:186:351 (volume ד, the default)
import re,subprocess,sys,collections
sys.stdout.reconfigure(encoding='utf-8')
x=subprocess.run(['pdftotext','-bbox',sys.argv[1],'-'],capture_output=True,text=True).stdout
P=[[(float(a),float(b),float(c),t) for a,b,c,t in re.findall(r'xMin="([-\d.]+)" yMin="([-\d.]+)" xMax="([-\d.]+)" yMax="[-\d.]+">([^<]*)<',p)] for p in x.split('<page ')[1:]]
heb=lambda s:re.sub('[^א-ת]','',s)
val=dict(zip('אבגדהוזחטיכלמנסעפצקרשת',list(range(1,10))+list(range(10,100,10))+[100,200,300,400]))
def lines(ws):
    d=collections.defaultdict(list)
    for w in ws: d[round(w[1])].append(w)
    return [(y,''.join(heb(w[3][::-1]) for w in sorted(d[y],key=lambda w:-w[0]))) for y in sorted(d)]
def body(p): return ''.join(s for _,s in lines(P[p-1]))
B={}
tot=bad=0
R_=[tuple(map(int,re.split('[-:]',a))) for a in sys.argv[2:]] or [(127,183,4,124),(355,435,186,351)]
for (a,b,off,top) in R_:
    for p in range(a,b+1):
        L,R=(43,436) if p%2 else (62,456)
        mid=(L+R)/2
        for side in(0,1):
            m=[w for w in P[p-1] if (w[0]>R if side==0 else w[2]<L) and 60<w[1]<690]
            ls=lines(m)
            i=0
            while i<len(ls):
                s=ls[i][1]
                if s.startswith('ריפ') or s.startswith('ריף'):
                    y=ls[i][0]; t=s[3:]
                    if not t and i+1<len(ls): t=ls[i+1][1]
                    n=sum(val[c] for c in t.replace('עמ','',1))
                    col=[w for w in P[p-1] if (mid<w[0]<R+3 if side==0 else L-3<w[0]<mid) and y-6<w[1]<y+75]
                    q=''.join(s for _,s in lines(col))
                    sc={}
                    g=[q[k:k+9] for k in range(len(q)-9)]
                    lo=off+1; hi=top
                    for t_ in range(max(lo,n+off-5),min(hi,n+off+5)+1):
                        B.setdefault(t_,body(t_)); sc[t_-off]=sum(h in B[t_] for h in g)/max(1,len(g))
                    best=max(sc,key=sc.get); tot+=1
                    if sc.get(n,0)<.1 or best!=n and sc[best]>2*sc.get(n,0): bad+=1; print('עמ',p,'ציון',n,round(sc.get(n,0),2),'הטוב',best,round(sc[best],2))
                i+=1
print('נבדקו',tot,'חשודים',bad)
