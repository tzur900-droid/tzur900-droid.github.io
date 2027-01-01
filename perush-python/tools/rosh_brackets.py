"""הסוגריים של וילנא שהקובץ הדיגיטלי של הרא"ש השמיט: python3 tools/rosh_brackets.py <מסכת> <נוסח ספריא.txt> [v]
(הרצה מתיקייה שיש בה lib). מפיק שורות ל-data/rosh_brackets.txt, ומדפיס גם הבדלי מילים בין שני הנוסחים."""
import sys,re,difflib; sys.path.insert(0,__import__('os').path.join(__import__('os').path.dirname(__file__),'..'))
from perush import shas
n=lambda w:re.sub('[^א-ת]','',w)
m,f=sys.argv[1:3]
R=shas.parse_rosh(shas.read(shas.sources('lib',m)['rosh']))
A=[(t,x['perek']) for x in R for p in x['paras'] for t in p if isinstance(t[0],str)]
a=[n(t[0]) for t,_ in A]
s=re.sub(r'<[^>]*>','',open(f,encoding='utf8').read()).replace('\n',' ')
s=re.sub(r'([(\[])\s+',r'\1',s); s=re.sub(r'\s+([)\]])',r'\1',s); s=re.sub(r'([)\]])(?=[\[(א-ת])',r'\1 ',s); s=re.sub(r'(?<=[א-ת])([(\[])',r' \1',s)
B=s.split(); b=[n(w) for w in B]
sm=difflib.SequenceMatcher(None,a,b,False); mp={}
diff=[]
for op,i,j,k,l in sm.get_opcodes():
    if op=='equal':
        for q in range(j-i): mp[k+q]=i+q
    else: diff.append((i,j,k,l))
out=[];un=[]
k=0
while k<len(B):
    w=B[k]
    if w[0] in '([':
        cl={'(':')','[':']'}[w[0]]; e=k
        while e<len(B) and e-k<60 and cl not in B[e]: e+=1
        if e<len(B) and cl in B[e]:
            I=[mp.get(q) for q in range(k,e+1) if b[q]]
            txt=' '.join(B[k:e+1])
            if I and all(x is not None for x in I) and I==list(range(I[0],I[0]+len(I))):
                T=[A[x][0] for x in I]
                if not any(ch in str(t[0]) for t in T for ch in '()[]') and not any(t[1] in('src','gem') for t in T):
                    out.append((I[0],len(I),w[0],txt))
            elif not re.search(r'דף|שם|סי\'|פ"|ע"א|ע"ב|:\)|\.\)|[א-ת]{1,3}[,)]',txt) or any(x is not None for x in I): un.append((txt,' '.join(B[max(0,k-4):e+4])))
            k=e+1; continue
    k+=1
print(m,'נמצאו',len(out),'לא הותאמו',len(un),'הבדלי מילים',len(diff))
if len(sys.argv)>3:
    for i,c,br,txt in out: print('+',txt,'|',' '.join(str(A[q][0][0]) for q in range(max(0,i-4),min(len(A),i+c+3))))
    for u in un: print('?',*u,sep=' | ')
    for i,j,k,l in diff: print('≠',' '.join(a[max(0,i-2):i]),'<<',' '.join(str(A[q][0][0]) for q in range(i,j)),'>>',' '.join(B[k:l]),'|',' '.join(a[j:j+2]))
with open(f'{m}.brk','w',encoding='utf8') as h:
    for i,c,br,txt in out:
        bf=' '.join(str(A[q][0][0]) for q in range(max(0,i-5),i)); af=' '.join(str(A[q][0][0]) for q in range(i+c,min(len(A),i+c+3)))
        h.write(f'{m} | {bf} | {txt} | {af}\n')
