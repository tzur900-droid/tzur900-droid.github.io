"""בודק בקובץ PDF ששום שורה אינה חתוכה, מכוסה או חורגת מהעמוד. שימוש: python3 tools/check_cut_lines.py <pdf> <מעמוד> <עד עמוד> (מ-0)."""
import sys,re,io,warnings; warnings.filterwarnings('ignore')
import fitz
from collections import Counter
f=sys.argv[1]; a,b=int(sys.argv[2]),int(sys.argv[3]); d=fitz.open(f); C=Counter(); ex=[]
for n in range(a,min(b,len(d))):
    p=d[n]; H=p.rect
    raw=p.read_contents().decode('latin1')
    clips=re.findall(r'\bW\*?\s+n\b',raw); C['pages']+=1; C['clip ops']+=len(clips); C['Do']+=len(re.findall(r'\bDo\b',raw))
    white=[g for g in p.get_drawings() if g.get('fill') and min(g['fill'])>0.9]
    C['white fills']+=len(white)
    lines=[]
    for t in p.get_texttrace():
        for ch in t['chars']:
            pass
    # תיבת הדיו בפועל מול שורות שכנות ושולי העמוד
    for bl in p.get_text('dict',flags=0)['blocks']:
        for l in bl.get('lines',[]):
            r=fitz.Rect(l['bbox']); C['lines']+=1
            if r.y0<0 or r.y1>H.y1 or r.x0<0 or r.x1>H.x1: C['outside']+=1; ex.append((n,'outside',r))
            for g in white:
                q=fitz.Rect(g['rect'])
                if q.get_area()<0.9*H.get_area() and q.intersects(r): C['white over']+=1; ex.append((n,'white',r))
    # הסרת כל החיתוכים והשוואת התמונה
    if clips:
        A=p.get_pixmap(dpi=110,colorspace='gray').samples
        e=fitz.open(); e.insert_pdf(d,from_page=n,to_page=n); q=e[0]
        x=q.get_contents()
        for c in x: e.update_stream(c,re.sub(rb'\bW\*?(\s+n\b)',rb'\1',e.xref_stream(c)))
        B=q.get_pixmap(dpi=110,colorspace='gray').samples
        k=sum(1 for u,v in zip(A,B) if abs(u-v)>40)
        if k: C['pages cut by clip']+=1; ex.append((n,'clip',k))
print(f.split('/')[-1],a,b,dict(C),ex[:8])
