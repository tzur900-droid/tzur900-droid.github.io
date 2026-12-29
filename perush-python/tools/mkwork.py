"""The parts for the reading by eye of a masechet: python3 mkwork.py ברכות שבת
From $S/new/prep_<m>.pkl to $S/work/<m>_rosh_NN.txt, <m>_comm_NN.txt, <m>_rif_NN.txt (the Rif
to be read for errors of print too), and <m>_rashi.txt, <m>_rif.txt to look things up in."""
import os,pickle,re,sys
sys.path.insert(0,'/home/user/tzur900-droid.github.io/perush-python')
from perush import shas
S='/tmp/claude-0/s/185948178297/scratchpad'
W=os.environ.get('WORK',f'{S}/work')
def mark(toks,val,dh=0):
    # (dh: the first words are the dibbur, and are printed as one also where they are Rashi's)
    out=[]
    for q,t in enumerate(toks):
        w=str(t[0])
        if t[1] in ('gem','src'): out.append(w); continue
        if (q<dh and t[1] in (True,'rashi','dh')) or t[1]=='dh' or t[1]=='copen' or t[1]=='clab': out.append('#'+w)
        elif t[1] in val: out.append('*'+w)
        else: out.append(w)
    return ' '.join(out)
os.makedirs(f'{W}',exist_ok=True)
for m in sys.argv[1:]:
    rosh,rif,comm,cn,al=pickle.load(open(f'{S}/new/prep_{m}.pkl','rb'))
    R=shas.parse_rashi(shas.read(next(x for x in shas.sources(f'{S}/lib',m)['rashi'] if x) if isinstance(shas.sources(f'{S}/lib',m)['rashi'],(list,tuple)) else shas.sources(f'{S}/lib',m)['rashi']))
    # commentary chunks
    chunks=[];cur=[];words=0
    for i,e in enumerate(comm):
        cur.append(i); words+=len(e['tokens'])
        if words>8000: chunks.append(cur);cur=[];words=0
    if cur: chunks.append(cur)
    for c,idx in enumerate(chunks):
        with open(f'{W}/{m}_comm_{c+1:02d}.txt','w') as f:
            f.write(f'# {m} - {cn} - חלק {c+1}. פירושים {idx[0]}-{idx[-1]}. סימון: *מילה = מודגש כלשון רש"י, #מילה = דיבור המתחיל\n\n## פירושי המפרש\n')
            for i in idx:
                e=comm[i]; a=rif[e['para']].get('amud_n') if e.get('para') is not None else None
                f.write(f'[{i}] (ע{a}) דף הרי"ף {e["daf"]}: {mark(e["tokens"],("rashi",),e.get("dh_len",0))}\n')
    with open(f'{W}/{m}_rashi.txt','w') as f:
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
        with open(f'{W}/{m}_rosh_{c+1:02d}.txt','w') as f:
            f.write(f'# {m} - רא"ש - חלק {c+1}. סימון: *מילה = מודגש כלשון הרי"ף\n\n## הרא"ש\n')
            for k in idx:
                si,pi=flat[k]; f.write(f'[{k}] (רי"ף {al[k] if k<len(al) else None}) פרק {rosh[si]["perek"]} סימן {rosh[si]["num"]}: {mark(rosh[si]["paras"][pi],(True,))}\n')
    with open(f'{W}/{m}_rif.txt','w') as f:
        for j,p in enumerate(rif): f.write(f'[{j}] דף {p["daf"]}: {" ".join(str(t[0]) for t in p["tokens"])}\n')
    # the Rif in parts, to be read for errors of print
    chunks=[];cur=[];words=0
    for j,p in enumerate(rif):
        cur.append(j); words+=len(p['tokens'])
        if words>9000: chunks.append(cur);cur=[];words=0
    if cur: chunks.append(cur)
    for c,idx in enumerate(chunks):
        with open(f'{W}/{m}_rif_{c+1:02d}.txt','w') as f:
            f.write(f'# {m} - רי"ף - חלק {c+1}. לקריאת טעויות דפוס\n\n')
            for j in idx: f.write(f'[{j}] דף {rif[j]["daf"]}: {" ".join(str(t[0]) for t in rif[j]["tokens"])}\n')
    n=lambda k: len([x for x in os.listdir(f'{W}') if x.startswith(f'{m}_{k}_')])
    print(m,'רא"ש',n('rosh'),'פירוש',n('comm'),'רי"ף',n('rif'))
