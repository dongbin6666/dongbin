"""Recompute the calibration table, weighted safety check and crossover in the draft.
The conditional threshold uses the sample stage only. It does not retrain or time queries.
"""
from pathlib import Path
import json
import sys
from statistics import median
from engine import names, WEIGHTS
from run import loss, bad, summary


def report(root):
    if not (root/'COMPLETE').is_file():
        raise RuntimeError('unfinished experiment')
    cases=[json.loads(f.read_text(encoding='utf8')) for f in sorted(root.glob('run_*.json'))]
    if not cases:
        raise RuntimeError('no trials')
    for r in cases:
        print('seed',r['seed'],'hot',r['hot'],'n',r['orders'],'actual',r['actual_hot'],
              'D',r['test']['D']['indexes'],'F',r['test']['F']['indexes'])
    for r in cases:
        if r['hot']!=.75:
            continue
        print('75% seed',r['seed'])
        d=r['D']
        last=d['steps'][-1].get('measurement',{}) if d['steps'] else {}
        users={q for q,p in last.get('plans',{}).items() if 'i_shop' in names(p)}
        if last and set(last['indexes'])==set(d['indexes']) and users=={'Q1','Q2'}:
            before=d['baseline']['med']
            after=last['med']
            save=before['Q1']-after['Q1']
            penalty=after['Q2']-before['Q2']
            net=WEIGHTS['Q1']*save-WEIGHTS['Q2']*penalty
            print('  sample (base, D)',[(q,before[q],after[q]) for q in sorted(users)])
            print('  weighted gain',round(net,5),'critical Q1/Q2 ratio',
                  round(penalty/save,4) if min(save,penalty)>0 else 'NA')
        else:
            print('  crossover not applicable')
        c=r['validation']
        print('  calibration: option   n    Q1    Q2    R    L')
        for k,m in c['options'].items():
            print('  ',k,len(m['indexes']),m['med']['Q1'],m['med']['Q2'],
                  len(bad(c['baseline'],m)),round(loss(m),4))
        for label in 'ADE':
            m=r['test'][label]
            print('  Q2 plan',label,m['plans']['Q2'])
    for hot in sorted({r['hot'] for r in cases}):
        rows=[s for r in cases if r['hot']==hot for s in summary(r)]
        def med(label,metric):
            return median(s[metric] for s in rows if s['group']==label)
        print('hot',hot,'D p95',round(med('D','p95_ms'),4),'Q2',round(med('D','Q2'),4),
              'F vs E reduction percent',round(100*(1-med('F','wmed_ms')/med('E','wmed_ms')),2),
              'D to E Q2 reduction percent',round(100*(1-med('E','Q2')/med('D','Q2')),2))


if __name__=='__main__':
    report(Path(sys.argv[1]))
