"""
Extract the IEBC Form 34C for the 8 August 2017 presidential election (declared 11 August 2017)
into one row per constituency, by reading each number's position on the page.

    python pipeline/extract/iebc_2017_form34c.py [input.pdf] [output.csv]

Defaults: raw/iebc-2017-form34c-august.pdf to data/bronze/iebc_2017_form34c_president_constituency.csv

Blank cells ("-" or empty) are read as 0. The script prints every row it could not fully read,
and compares the column sums with the national total line printed on the form.
"""
import pdfplumber, re, json, collections, sys, csv
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=sys.argv[1] if len(sys.argv)>1 else ROOT/'raw'/'iebc-2017-form34c-august.pdf'
DST=sys.argv[2] if len(sys.argv)>2 else ROOT/'data'/'bronze'/'iebc_2017_form34c_president_constituency.csv'
pdf=pdfplumber.open(SRC)
cols=['reg','aukot','dida','jirongo','kaluyu','kenyatta','mwaura','nyagah','odinga','valid','rejected']
isnum=lambda s: re.fullmatch(r'[\d,]+|-',s) is not None
num=lambda x: 0 if x=='-' else int(x.replace(',',''))
E=[353,386,422,456,491,540,576,612,660,711,749]
out=[]; issues=[]; national=None
for pi,p in enumerate(pdf.pages):
    raw=p.extract_words(x_tolerance=2.5)
    words=[]
    for w in raw:  # the form splits some numbers, e.g. "4" + ",393"
        if words and w['text'].startswith(',') and abs(words[-1]['top']-w['top'])<1 and w['x0']-words[-1]['x1']<2:
            words[-1]=dict(words[-1], text=words[-1]['text']+w['text'], x1=w['x1'])
        else:
            words.append(w)
    anchors=[w for w in words if re.fullmatch(r'\d{3}',w['text']) and w['x0']<80]
    numw=[w for w in words if w['x1']>320 and isnum(w['text'])]
    owner={}
    for w in numw:
        best=min(anchors,key=lambda a:abs(a['top']-w['top']),default=None)
        if best is not None and abs(best['top']-w['top'])<7: owner.setdefault(id(best),[]).append(w)
    for a in anchors:
        line=sorted([w for w in words if abs(w['top']-a['top'])<3 and not (w['x1']>320 and isnum(w['text']))]+owner.get(id(a),[]),key=lambda w:w['x0'])
        codes=[w for w in line if re.fullmatch(r'\d{3}',w['text']) and 160<w['x0']<200]
        if not codes: issues.append(('nocode',[w['text'] for w in line])); continue
        cc=codes[0]
        cname=' '.join(w['text'] for w in line if a['x1']<w['x0']<cc['x0'])
        nums=owner.get(id(a),[])
        name=' '.join(w['text'] for w in line if cc['x1']<w['x0'] and w['x1']<=325 and not (isnum(w['text']) and w['x1']>320))
        vals={}
        for w in nums:
            i=min(range(11),key=lambda k:abs(E[k]-w['x1']))
            if abs(E[i]-w['x1'])>16 or i in vals: issues.append((cc['text'],'pos',w['text'],round(w['x1']))); continue
            vals[i]=num(w['text'])
        r={'county_code':int(a['text']),'county':cname,'const_code':int(cc['text']),'const':name}|{cols[i]:vals.get(i) for i in range(11)}
        if len(vals)!=11: issues.append((cc['text'],name,'missing cols',[cols[i] for i in range(11) if i not in vals]))
        out.append(r)
    for w in words:
        if w['text']=='NATIONAL' and w['x0']<120:
            line=sorted([x for x in words if abs(x['top']-w['top'])<3 and isnum(x['text']) and x['x1']>320],key=lambda x:x['x0'])
            if len(line)>=11: national=[num(x['text']) for x in line[:11]]
print(len(out)); print('missing', sorted(set(range(1,292))-set(r['const_code'] for r in out)))
for i in issues: print(i)
tot={c:sum((x[c] or 0) for x in out) for c in cols}
print('national', national); print('sum     ', [tot[c] for c in cols])
bad=[r for r in out if None not in [r[c] for c in cols] and sum(r[c] for c in cols[1:9])!=r['valid']]
print('cand!=valid',len(bad)); [print(b) for b in bad]
with open(DST,'w',newline='') as f:
    wr=csv.writer(f); wr.writerow(['county_code','county','const_code','constituency',*cols,'complete'])
    for r in sorted(out,key=lambda r:r['const_code']):
        complete=all(r[c] is not None for c in cols)
        wr.writerow([r['county_code'],r['county'],r['const_code'],r['const'],*[(r[c] or 0) for c in cols],complete])
print('national minus rows:', {c:n-tot[c] for c,n in zip(cols,national)})
