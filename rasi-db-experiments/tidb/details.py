"""Supplementary tables, medians across independent seeds. Use after audit.py."""
from pathlib import Path
import json,sys
from statistics import median
from run import loss, bad
from engine import WEIGHTS

root=Path(sys.argv[1])
if not (root/'COMPLETE').exists():
    raise RuntimeError("unfinished")
cases=[json.loads(f.read_text('utf8')) for f in sorted(root.glob('run_*.json'))]
for hot in sorted(set(r['hot'] for r in cases)):
    group=[r for r in cases if r['hot']==hot]
    print('hot =',hot)
    for r in group:
        u=r['test']
        print(r['seed'],'n1',r['actual_hot'],'valid',r['validation']['alarm'],
              'D / E =>',r['validation']['chosen']['E'],
              'F=E',u['F']['indexes']==u['E']['indexes'],
              'D=E',u['D']['indexes']==u['E']['indexes'],
              'Q2 ms',[(k,round(u[k]['med']['Q2'],4)) for k in sorted(u)])
    for k in sorted(group[0]['test']):
        print(k,'L(ms), Q1..Q6(ms)',*[round(median(f(r['test'][k]) for r in group),4)
            for f in [loss]+[lambda v,k=q:v['med'][k] for q in WEIGHTS]],
            'Q2 op approx',median(r['test'][k]['diagnostics']['Q2'].get('vm_steps_rounded_down',0) for r in group) if group[0]['engine']=='sqlite' else 'NA')
    print('med D,F,cal seconds',*[round(median(r[k]['seconds'] for r in group),4) for k in ['D','F','validation']])
    for k in 'DEFG':
        print(k,'Q2 vs A %',*[round((r['test'][k]['med']['Q2']/r['test']['A']['med']['Q2']-1)*100,1) for r in group])
    print('E vs D workload reduction %',*[round((1-loss(r['test']['E'])/loss(r['test']['D']))*100,1) for r in group])
