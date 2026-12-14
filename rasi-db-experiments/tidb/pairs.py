"""Recalculate the manuscript's paired comparisons from the audited CSVs, using only Python stdlib."""
from pathlib import Path
import sys,csv
from collections import Counter
from statistics import median
def table(src):
    with src.open(encoding='utf8',newline='') as f: return list(csv.DictReader(f))
def pairs(rows,target,ref,col):
    def get(k):return {(r['seed'],r['hot']):float(r[col]) for r in rows if r['group']==k}
    a,b=get(target),get(ref)
    if not a or set(a)!=set(b): raise ValueError('incomplete pairs')
    pct=[100*(1-a[k]/b[k]) for k in a]
    return tuple(round(x,3) for x in [median(a.values()),median(b.values()),median(pct),min(pct),max(pct)])+(sum(x>0 for x in pct),sum(x==0 for x in pct),len(a))
def show(folder):
    a=table(folder/'latency.csv')
    t=table(folder/'trace.csv')
    print('Columns: target median, reference median, paired reduction median/min/max (%), faster, equal, N')
    for stage in ['matrix','holdout','rotating']:
        group=[x for x in a if x['stage']==stage]
        if not group: continue
        print(stage)
        for k,b in (['PA','PC','PE','PT','TU','TW','WK'] if stage=='rotating' else ['EA','ED','EC']):
            print(k,b,pairs(group,k,b,'L'))
        if stage=='rotating':
            for q in ['Q3','Q4']: print('T vs U',q,pairs(group,'T','U',q))
            for q in ['Q4','Q6']: print('T vs W',q,pairs(group,'T','W',q))
        for label in ('ACTU' if stage=='rotating' else 'AC'):
            print(label,'Q1..Q6, all-hit count & Q4 median row ID rows / RPC span count')
            diag=[v for v in t if v['stage']==stage and label in v['labels']]
            print([sum(v['all_hit']=='1' for v in diag if v['q']=='Q'+str(j)) for j in range(1,7)],
                  *[median(int(v[f]) for v in diag if v['q']=='Q4') for f in ('row_id','rpc')])
    wr=table(folder/'variable/writes.csv')
    for h in [None,.001,.3,.75]:
        g=[r for r in wr if h is None or float(r['hot'])==h]
        for col in ['update','read','total']: print('W vs K',h,col,pairs(g,'W','K',col))
if __name__=='__main__':
    show(Path(sys.argv[1]))
