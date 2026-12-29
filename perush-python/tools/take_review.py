"""A reader's decisions into data/review: python3 tools/take_review.py <work> ברכות_comm_01 ...
Left out, and said: a "plain" on words of the dibbur hamatchil (it is printed in its own letters;
"plain" would spoil it), a context not found exactly once in the part, words not in the context."""
import os,re,sys
D=os.path.join(os.path.dirname(__file__),"..","data","review")
B=lambda w:re.sub(r"[.:,]+$","",w.lstrip("*#")) or w   # (a stop at a word's end does not count)
W=sys.argv[1]
for name in sys.argv[2:]:
    body=open(f"{W}/{name}.txt",encoding="utf-8").read().split("\n",2)[2]
    raw=body.split()
    bare=[B(w) for w in raw]
    out=[];n={"dibbur":0,"context":0,"words":0,"ok":0};skip=False
    for l in open(f"{W}/out/{name}.txt",encoding="utf-8"):
        l=l.rstrip("\n")
        if l.startswith("#") or not l.strip():
            if not (skip and not l.startswith("# סוף")): out.append(l)
            continue
        skip=False
        p=[x.strip() for x in l.lstrip("? ").split("|")]
        ty=len(p)>2 and p[2]=="typo"
        ctx=[B(x) for x in (p[5] if ty else p[4]).split()]; w=[B(x) for x in p[3].split()]
        at=[i for i in range(len(bare)-len(ctx)+1) if bare[i:i+len(ctx)]==ctx]
        q=next((i for i in range(len(ctx)-len(w)+1) if ctx[i:i+len(w)]==w),None)
        if len(at)!=1: n["context"]+=1;skip=True;print("הקשר",len(at),l[:160]);continue
        if q is None: n["words"]+=1;skip=True;print("מילים",l[:160]);continue
        if p[2]=="plain" and "_comm_" in name and any(x.startswith("#") for x in raw[at[0]+q:at[0]+q+len(w)]):
            n["dibbur"]+=1;skip=True;continue
        n["ok"]+=1;out.append(l)
    open(f"{D}/{name}.txt","w",encoding="utf-8").write("\n".join(out)+"\n")
    print(name,"נכנסו",n["ok"],"| בדיבור המתחיל, הושמטו",n["dibbur"],"| הקשר",n["context"],"| מילים",n["words"])
