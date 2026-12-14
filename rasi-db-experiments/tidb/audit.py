"""Recompute all rows from raw JSON. Print median across independent data seeds."""
import csv, hashlib, json, math, statistics, sys
from pathlib import Path
from run import summary
from engine import data,sample,queries,canonical,WEIGHTS,regressed

def require(b,why):
    if not b:
        raise ValueError(why)

def audit(folder):
    require((folder/'COMPLETE').is_file(),'Incomplete run')
    a=json.loads((folder/'settings.json').read_text('utf8'))
    allrows=[]
    for seed in a['seeds']:
        for h in a['hot']:
            r=json.loads((folder/f"run_{seed}_{h}.json").read_text('utf8'))
            require((r['seed'],r['hot'],r['engine'])==(seed,h,a['engine']),'metadata mismatch')
            require(r['orders']==a['n'] and r['weights']==WEIGHTS,'unexpected workload')
            exp=set('ABCDEFGV') if a['engine']=='tidb' else set('ABDEFG')
            require(set(r['test'])==exp,'unexpected groups')
            for label,m in r['test'].items():
                require(len(m['indexes'])<=4,'index cap')
                require(m['sql']==queries(2,a['n']),'test leakage')
                require(all(len(v)==a['reps'] and min(v)>0 for v in m['ms'].values()),'count/time error')
                require(m['med']=={q:statistics.median(vs) for q,vs in m['ms'].items()},'median mismatch')
                require(set(m['diagnostics'])==set(WEIGHTS),'missing diagnosis')
                if a['engine']=='tidb':
                    require(all(d.get('trace') and d.get('actual') for d in m['diagnostics'].values()),'missing TiDB trace')
            c=r['validation']
            for label in ['G','E']+(['V'] if a['engine']=='tidb' else []):
                require(r['test'][label]['indexes']==c['options'][c['chosen'][label]]['indexes'],'choice mismatch')
            for label in ['D','F']:
                require(r['test'][label]['indexes']==r[label]['indexes'],'sample choice mismatch')
                require(r[label]['baseline']['sql']==queries(0,a['n']),'sample query mismatch')
            require(c['baseline']['sql']==queries(1,a['n']),'calibration mismatch')
            require(all(v['checksums']==c['baseline']['checksums'] for v in c['options'].values()),'validation mismatch')
            allrows.extend(list(summary(r)))
            print(seed,h, 'risk:',c['qpr']['risk'], 'measured:',c['alarm'],'choice:',c['chosen']['E'])
    with (folder/'summary.csv').open(encoding='utf8') as f:
        raw=list(csv.DictReader(f))
    require(raw==[{k:str(v) for k,v in row.items()} for row in allrows],'summary mismatch')
    def med(rows,k):
        return statistics.median(v[k] for v in rows)
    print('hot group median(wmed_ms) Q1 Q2 mean_ms P95_ms index_MiB bad_templates')
    for h in a['hot']:
        for label in sorted(exp):
            rows=[r for r in allrows if r['group']==label and r['hot']==h]
            size=round(med(rows,'index_bytes')/1048576,3) if rows[0]['index_bytes']!='' else 'NA'
            print(h,label,*[round(med(rows,k),4) for k in ['wmed_ms','Q1','Q2','mean_ms','p95_ms']],
                  size,[r['regressions'] or '-' for r in rows])
    print('PASS:',len(allrows),'groups,',len(allrows)*a['reps']*len(WEIGHTS),'timed test queries')
    return allrows

if __name__=='__main__':
    audit(Path(sys.argv[1]))
