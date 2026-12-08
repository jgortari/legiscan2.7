"""Conservative section alignment. Never infer strikeout semantics from plain text."""
import re
from difflib import SequenceMatcher
from collections import Counter

SECTION=re.compile(r'(?im)^\s*(?:Section\s+1|Sec\.\s+\d+(?:\.\d+)?)\s*\.')
NRS=re.compile(r'\bNRS\s+(\d+[A-Z]?\.\d+)\s+is\s+hereby\s+amended',re.I)

def normalize(text):
    lines=text.splitlines(); kept=[]; omitted=[]
    for line in lines:
        s=line.strip()
        # Only unmistakable standalone page furniture. Do not strip numeric statutory lines.
        if re.fullmatch(r'[-–—]\s*\d+\s*[-–—]',s) or re.fullmatch(r'\*\s*(?:AB|SB)\d+\s*\*',s,re.I):
            omitted.append(line);continue
        kept.append(line)
    return '\n'.join(kept),omitted

def sections(text):
    matches=list(SECTION.finditer(text)); out=[]
    if not matches:return [('Unsectioned document',text,None)]
    if text[:matches[0].start()].strip():out.append(('Preamble',text[:matches[0].start()],None))
    for i,m in enumerate(matches):
        body=text[m.end():matches[i+1].start() if i+1<len(matches) else len(text)]
        n=NRS.search(body)
        out.append((m.group().strip(),body,n.group(1) if n else None))
    return out

def compare(a,b):
    a,oa=normalize(a);b,ob=normalize(b); aa,bb=sections(a),sections(b)
    ca=Counter(x[2] for x in aa);cb=Counter(x[2] for x in bb)
    used=set(); pairs=[]
    for x in aa:
        candidates=[i for i,y in enumerate(bb) if i not in used and x[2] and x[2]==y[2] and ca[x[2]]==cb[x[2]]==1]
        if not candidates:
            candidates=[i for i,y in enumerate(bb) if i not in used and x[0]==y[0] and x[2]==y[2] and (x[0]=='Preamble' or ' '.join(x[1].split())==' '.join(y[1].split()))]
        if not candidates and x[0]!='Preamble':
            scores=sorted([(SequenceMatcher(None,x[1].split(),y[1].split()).ratio(),i) for i,y in enumerate(bb) if i not in used and y[0]!='Preamble' and x[2]==y[2]],reverse=True)
            if scores and scores[0][0]>=.65 and (len(scores)==1 or scores[0][0]-scores[1][0]>=.12):candidates=[scores[0][1]]
        j=candidates[0] if candidates else None
        if j is not None:used.add(j)
        pairs.append((x,bb[j] if j is not None else None))
    pairs.extend((None,y) for i,y in enumerate(bb) if i not in used)
    changes=[]
    for x,y in pairs:
        old=' '.join(x[1].split()) if x else '';new=' '.join(y[1].split()) if y else ''
        if old==new and x and y and x[0]==y[0]:continue
        pre=bool(x and y and x[0]==y[0]=='Preamble')
        changes.append(dict(id=len(changes)+1,operation='replace' if x and y else ('delete' if x else 'insert'),section=(x[0] if x else '—')+' → '+(y[0] if y else '—'),nrs=(x[2] if x else y[2]),category='preamble_review' if pre else 'statutory_candidate',earlier=old,later=new,removed=old,added=new))
    return changes,{'earlier_sections':len(aa),'later_sections':len(bb),'omitted_earlier':oa,'omitted_later':ob}
