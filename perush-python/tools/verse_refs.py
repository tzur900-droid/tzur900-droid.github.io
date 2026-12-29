import json,glob,os,re,pickle,collections,sys
sys.path.insert(0,"/home/user/tzur900-droid.github.io/perush-python")
H=lambda s:re.sub(r"[^א-ת ]","",re.sub(r"[־׀]"," ",re.sub(r"<[^>]*>|&\w+;|\{.\}|\([^)]*\)"," ",s)))
sk=lambda w: re.sub("[וי]","",w)
V={}
for f in glob.glob("tanakh/*.json"):
    b=os.path.basename(f)[:-5]
    for c,ch in enumerate(json.load(open(f)),1):
        for v,t in enumerate(ch,1): V[b,c,v]=[sk(w) for w in H(t).split() if sk(w)]
IDX=collections.defaultdict(set)
for k,ws in V.items():
    for a,b in zip(ws,ws[1:]): IDX[a,b].add(k)
num=lambda s:sum({"א":1,"ב":2,"ג":3,"ד":4,"ה":5,"ו":6,"ז":7,"ח":8,"ט":9,"י":10,"כ":20,"ל":30,"מ":40,"נ":50,"ס":60,"ע":70,"פ":80,"צ":90,"ק":100}.get(c,0) for c in s)
def heb(n):
    r=""
    for v,c in ((100,"ק"),(90,"צ"),(80,"פ"),(70,"ע"),(60,"ס"),(50,"נ"),(40,"מ"),(30,"ל"),(20,"כ"),(10,"י"),(9,"ט"),(8,"ח"),(7,"ז"),(6,"ו"),(5,"ה"),(4,"ד"),(3,"ג"),(2,"ב"),(1,"א")):
        while n>=v: r+=c;n-=v
    return r.replace("יה","טו").replace("יו","טז")
AL={"תלים":"תהלים","קהלת":"קהלת","מלאכי":"מלאכי","ירמיהו":"ירמיה","ישעיהו":"ישעיה","שה\"ש":"שיר השירים"}
out=[];tot=0;form=collections.Counter()
D="new"
for m in sys.argv[1:]:
    rosh,rif,comm,cn,al=pickle.load(open(f"{D}/prep_{m}.pkl","rb"))
    for nm,Q in (("רי",[p["tokens"] for p in rif]),("רא",[p for x in rosh for p in x["paras"]]),("פי",[e["tokens"] for e in comm])):
        for i,t in enumerate(Q):
            for k,x in enumerate(t):
                if x[1]!="src": continue
                q=re.match(r"\((.+?) ([א-ת]{1,4})(?:[,] ?([א-ת]{1,3})(?:-[א-ת]+)?)?\)",str(x[0]))
                if not q: continue
                b=AL.get(q[1],q[1]); bs=[z for z in {v[0] for v in V} if z==b or z in (b+" א",b+" ב")]
                if not bs and b!="שם": 
                    continue
                tot+=1; form["עם פסוק" if q[3] else "בלי"]+=1
                c,v=num(q[2]),num(q[3]) if q[3] else None
                ctx=[sk(H(str(a[0]))) for a in t[max(0,k-12):k] if a[1] not in("src","gem","star")]+["|"]+[sk(H(str(a[0]))) for a in t[k+1:k+16] if a[1] not in("src","gem","star")]
                sc=collections.Counter()
                for a,b2 in zip(ctx,ctx[1:]):
                    hh=IDX.get((a,b2),())
                    for z in hh: sc[z]+=min(1.5,3/len(hh)+.1) if len(hh)<150 else 0
                part={"רי":"rif","רא":"rosh","פי":"comm"}[nm]
                FIX={}
                here=max((s2 for z_,s2 in sc.items() if z_[0] in bs and z_[1]==c and (v is None or abs(z_[2]-v)<=1)),default=0)
                if sc:
                    bz,bs_=max(sc.items(),key=lambda z:z[1])
                    if here<bs_*.55 and bs_>=.8:
                        print("!!",m[0],nm,i,str(x[0]),"->",bz[0],heb(bz[1])+",",heb(bz[2]),round(here,1),round(bs_,1),"|"," ".join(str(a[0]) for a in t[max(0,k-5):k+9])); continue
                new=None; raw=str(x[0]); cx=" ".join(str(a[0]) for a in t[max(0,k-4):k+6])
                key=(m[0],nm,i)
                if key in FIX and not(q[3] and key!=("י","פי",680)): new=FIX[key]
                elif not q[3]:
                    z=max(((s2,z) for z,s2 in sc.items() if z[0] in bs and z[1]==c),default=(0,None))
                    ties=[z2 for z2,s2 in sc.items() if z2[0] in bs and z2[1]==c and s2>=z[0]*.8]
                    if z[1] and z[0]>=.25 and len(ties)==1: new=f"{q[1]} {q[2]}, {heb(z[1][2])}"
                    else: print("ללא",m[0],nm,i,cx,[(heb(a[2]),round(sc[a],1)) for a in ties][:4])
                if new: 
                    if new.startswith(q[1]) and isinstance(z[1],tuple) and not key in FIX: print("השלמה",new,"|",cx," || "," ".join(V[z[1]]) if not q[3] and z[1] else "")
                    out.append((m,part,raw.rstrip(".:,"),"("+new+")",cx))
for m in sys.argv[1:]:
    f="/home/user/tzur900-droid.github.io/perush-python/data/review/%s_ידני_02.txt"%m
    open(f,"w",encoding="utf-8").write('# מראי פסוקים: תוקנו והושלמו לפי התנ"ך\n'+"".join(f"{a} | {b} | typo | {c} | {d} | {e}\n" for a,b,c,d,e in out if a==m))
print(len(out))
