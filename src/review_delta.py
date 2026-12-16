import sys,json,re,csv,unicodedata,difflib,collections
from pathlib import Path
from score_study import ROOT,load,read
p=ROOT/'runs/full_v120_02/test/scores'
def norm(s):return ''.join(c for c in unicodedata.normalize('NFKC',s) if not c.isspace() and c not in '「」“”*#')
def sentences(s):return [norm(v) for v in re.split(r'[。！？\n]',s) if norm(v)]
gs={g['case_id']:g for g in load(ROOT/'dataset/gold/labels.jsonl')}
key={r['blind']:r['case'] for r in csv.DictReader((p/'review_key.csv').open(encoding='utf-8-sig'))}
rows=load(p/'blinded_evidence.jsonl')
groups=collections.defaultdict(list)
for row in rows:
 g=gs[key[row['blind']]]
 ref=sentences(g['reference_answer']); actual=sentences(row['final'])
 grades=list(row['gold_claims'].values())
 miss=[i for i,a in enumerate(grades) if not a['exact_match']]
 if not actual: tag='MISSING'
 else:
  a=[s for s in ref if s not in actual]; b=[s for s in actual if s not in ref]
  tag='\n'.join(b) if b else '(无新增)'
  tag+='\n缺:'+ ' '.join(a)
 groups[key[row['blind']],tag,tuple(miss)].append(row['blind'])
if sys.argv[1]=='stats':
 print(len(groups),'groups',sum(len(k[1]) for k in groups),'chars',sum(len(v) for k,v in groups.items() if k[1]=='MISSING'))
else:
 for case in sys.argv[1:]:
  g=gs[case];print(case, ' '.join(f"{i}{q['label']}={q['after_text']}" for i,q in enumerate(g['propositions'])))
  for (c,t,ms),ids in groups.items():
   if c==case:print('/'.join(ids), list(ms),t)

