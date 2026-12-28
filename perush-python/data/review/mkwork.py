import pickle,re,sys
sys.path.insert(0,'/home/user/tzur900-droid.github.io/perush-python')
from perush import shas
S='/tmp/claude-0/s/185948178297/scratchpad'
def mark(toks,val):
    out=[]
    for t in toks:
        w=str(t[0])
        if t[1] in ('gem','src'): out.append(w); continue
        if t[1]=='dh' or t[1]=='copen' or t[1]=='clab': out.append('#'+w)
        elif t[1] in val: out.append('*'+w)
        else: out.append(w)
    return ' '.join(out)
for m in ['יבמות','כתובות']:
    rosh,rif,comm,cn,al=pickle.load(open(f'{S}/prep_{m}.pkl','rb'))
    R=shas.parse_rashi(shas.read(f'{S}/lib/אוצריא/תלמוד בבלי/ראשונים/רשי/סדר נשים/רשי על {m}.txt'))
    # commentary chunks
    chunks=[];cur=[];words=0
    for i,e in enumerate(comm):
        cur.append(i); words+=len(e['tokens'])
        if words>8000: chunks.append(cur);cur=[];words=0
    if cur: chunks.append(cur)
    for c,idx in enumerate(chunks):
        with open(f'{S}/work/{m}_comm_{c+1:02d}.txt','w') as f:
            f.write(f'# {m} - {cn} - חלק {c+1}. פירושים {idx[0]}-{idx[-1]}. סימון: *מילה = מודגש כלשון רש"י, #מילה = דיבור המתחיל\n\n## פירושי המפרש\n')
            for i in idx:
                e=comm[i]; a=rif[e['para']].get('amud_n') if e.get('para') is not None else None
                f.write(f'[{i}] (ע{a}) דף הרי"ף {e["daf"]}: {mark(e["tokens"],("rashi",))}\n')
    with open(f'{S}/work/{m}_rashi.txt','w') as f:
        J=lambda v: ' '.join(v) if isinstance(v,list) else str(v)
        for x in R: f.write(f'(ע{x["amud"]}) {J(x["dh_text"])} - {J(x["text"])}\n')
    # rosh chunks
    flat=[(si,pi) for si,x in enumerate(rosh) for pi,_ in enumerate(x['paras'])]
    chunks=[];cur=[];words=0
    for k,(si,pi) in enumerate(flat):
        cur.append(k); words+=len(rosh[si]['paras'][pi])
        if words>7000: chunks.append(cur);cur=[];words=0
    if cur: chunks.append(cur)
    for c,idx in enumerate(chunks):
        rp=[al[k] for k in idx if k<len(al) and al[k] is not None]
        lo,hi=(max(0,min(rp)-2),max(rp)+2) if rp else (0,-1)
        with open(f'{S}/work/{m}_rosh_{c+1:02d}.txt','w') as f:
            f.write(f'# {m} - רא"ש - חלק {c+1}. סימון: *מילה = מודגש כלשון הרי"ף\n\n## הרא"ש\n')
            for k in idx:
                si,pi=flat[k]; f.write(f'[{k}] (רי"ף {al[k] if k<len(al) else None}) פרק {rosh[si]["perek"]} סימן {rosh[si]["num"]}: {mark(rosh[si]["paras"][pi],(True,))}\n')
    with open(f'{S}/work/{m}_rif.txt','w') as f:
        for j,p in enumerate(rif): f.write(f'[{j}] דף {p["daf"]}: {" ".join(str(t[0]) for t in p["tokens"])}\n')
