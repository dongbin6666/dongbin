"""Post-hoc sensitivity analysis. The rule uses calibration only. No new SQL timings."""
from pathlib import Path
from statistics import median,mean
from collections import Counter
from run import loss,bad
from rotating import POOL
from check_rotating import output,check
from pairs import pairs
import json,sys
def choose(cal,mp):
    b=cal[mp['A']]
    alarms={k:bad(b,cal[mp[k]]) for k in POOL}
    eligible=[k for k in POOL if not alarms[k]]
    best=min(eligible,key=lambda k:(loss(cal[mp[k]]),len(cal[mp[k]]['indexes'])))
    if loss(cal[mp[best]])>=.97*loss(b): best='A'
    return best,alarms

def evaluate(src,dest):
    check((src/'COMPLETE').exists() and len(list(src.glob('run_*.json')))==9,'need full study')
    chosen=[];vals=[]
    for f in sorted(src.glob('run_*.json')):
        r=json.loads(f.read_text('utf8'))
        mp=r['mapping']
        label,alarms=choose(r['calibration'],mp)
        test=r['test']
        for k in ['A','C','T','W','P','R']:
            group=label if k=='R' else k
            m=test[mp[group]]
            vals.append(dict(group=k,seed=r['seed'],hot=r['hot'],L=loss(m),Q4=m['med']['Q4'],Q6=m['med']['Q6'],
                             regressions='|'.join(bad(test['pk'],m))))
        chosen.append(dict(seed=r['seed'],hot=r['hot'],P=r['decision']['choice'],R=label,
                     cal_T='|'.join(alarms['T']),cal_W='|'.join(alarms['W']),
                     R_L=vals[-1]['L'],R_Q4=vals[-1]['Q4'],R_Q6=vals[-1]['Q6'],
                     R_regressions=vals[-1]['regressions'],P_regressions=vals[-2]['regressions']))
    output(dest,chosen)
    print('Post-hoc R choices:',Counter(x['R'] for x in chosen))
    print('group, median L, mean L, median Q4, median Q6, cases with regression')
    for k in ['A','C','T','W','P','R']:
        g=[x for x in vals if x['group']==k]
        print(k,*[round(fn(x[f] for x in g),4) for fn,f in [(median,'L'),(mean,'L'),(median,'Q4'),(median,'Q6')]],
              sum(bool(x['regressions']) for x in g))
    for k in 'ACPW':
        print('R vs',k,pairs(vals,'R',k,'L'))
if __name__=='__main__':
    evaluate(Path(sys.argv[1]),Path(sys.argv[2]))
