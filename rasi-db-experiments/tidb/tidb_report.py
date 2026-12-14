"""Recompute all measurements and decisions. Inputs: extracted study, rotating, destination (fresh)."""
import csv,collections,hashlib,sys,io,json,math,re
from pathlib import Path
from statistics import median as med
from collections import Counter
from contextlib import redirect_stdout
from engine import WEIGHTS,names
from run import loss,bad,propose,objective
from plans import qpr,join_profile
from rotating import key
from check_rotating import output,check,audit as rotating_audit
from audit import audit
from validate_results import audit as audit2

def load(f): return json.loads(f.read_text(encoding='utf8'))
def files(root): return [load(f) for f in sorted(root.glob('run_*.json'))]

def rstats(ms):
    ts=sorted(v for q,w in WEIGHTS.items() for v in ms['ms'][q] for _ in range(w))
    return dict(L=loss(ms),mean=sum(ts)/len(ts),p95=ts[math.ceil(.95*len(ts))-1],**ms['med'])

def diagnostics(d):
    a=d['actual'];t=d['trace']
    ops=[re.search(r'[a-zA-Z]+',v['id'])[0] for v in a]
    lookup=sum(int(x['actRows']) for x,k in zip(a,ops) if k=='TableRowIDScan')
    scan=sum(int(x['actRows']) for x,k in zip(a,ops) if k=='TableFullScan')
    irange=sum(int(x['actRows']) for x,k in zip(a,ops) if k=='IndexRangeScan')
    hits=[float(v) for x in a for v in re.findall(r'copr_cache_hit_ratio:\s*([0-9.]+)',x['execution info'])]
    process=[int(v) for x in a for v in re.findall(r'\bproc_keys:\s*(\d+)',x['execution info'])]
    rpc=sum('tikv.RPC' in x['operation'] for x in t)
    check(t[0]['operation'].strip()=='trace' and t[0]['duration'],'TRACE root')
    return dict(operators='|'.join(ops),table_scan=scan,index_range=irange,row_id=lookup,
        join=next((k for k in ops if 'Join' in k),''),cop_hits='|'.join(map(str,hits)),all_hit=int(min(hits)==1) if hits else '',
        proc_keys=sum(process) if process else '',rpc=rpc,spans=len(t),duration=t[0]['duration'])

def recheck(c):
    base=c['baseline'];trial=c['options']['keep'];a=c['alarm'];pool=c['options']
    p=sum(x<=base['med']['Q4'] for x in base['med'].values())/6
    r=qpr(base['plans']['Q4'],base['diagnostics']['Q4']['actual'],c['after_plan'],p)
    check(c['qpr']==r and a==bad(base,trial),'alarm or QPR mismatch')
    observed=set().union(*(names(trial['plans'][q]) for q in a))
    suspects=observed|(names(trial['plans']['Q4']) if r['risk'] is True else set())
    check(set(c['suspects'])==suspects,'suspect set')
    available={'keep'}|({'fallback'} if a else set())
    expected=dict(propose(trial['indexes'],suspects))
    check(set(pool)==set(expected)|available,'counterfactuals')
    for k,idx in expected.items(): check(pool[k]['indexes']==idx,'option')
    measured=available|set(dict(propose(trial['indexes'],observed)))
    for label in 'EVG':
        options=[k for k in pool if (label=='E' or (label=='V' and k in measured) or (label=='G' and k!='cover_shop'))]
        opt=min(options,key=lambda i:objective(base,pool[i]))
        if len(bad(base,pool[opt]))==len(a) and loss(pool[opt])>=.97*loss(trial): opt='keep'
        check(c['chosen'][label]==opt,'feedback decision')
    def join(m):
        j=join_profile(m)
        return j[1]['op'] if j else 'unknown'
    return dict(reason=r['reason'],risk=str(r['risk']),before=join(base['plans']['Q4']),after=join(c['after_plan']),
        alarm='|'.join(a),q4_alarm=int('Q4' in a),selected=c['chosen']['E'],no_qpr=c['chosen']['V'],
        extra_s=c['seconds'],**{q+'_base':base['med'][q] for q in WEIGHTS},**{q+'_trial':trial['med'][q] for q in WEIGHTS})

def recompute(study,rotating,out):
    check((study/'FINISHED').read_text().strip()=='full','incomplete')
    for ln in (study/'SHA256SUMS.txt').read_text().splitlines():
        h,f=ln.split('  ',1)
        check(hashlib.sha256((study/f).read_bytes()).hexdigest()==h,'digest '+f)
    out.mkdir(exist_ok=False,parents=True)
    with (out/'original_audits.txt').open('x',encoding='utf8') as log, redirect_stdout(log):
        audit(study/'smoke');audit2(study/'cohort_smoke')
        audit(study/'matrix');audit2(study/'holdout')
    print('Primary records & checksums PASS')
    metrics=[];diag=[];risk=[]
    for stage in ['matrix','holdout','rotating']:
        raw=files(study/stage if stage!='rotating' else rotating)
        if not raw: continue
        for r in raw:
            ident=dict(stage=stage,seed=r['seed'],hot=r['hot'])
            if stage!='rotating':
                c=r['validation' if stage=='matrix' else 'calibration']
                risk.append(dict(**ident,**recheck(c)))
            if stage=='matrix':
                mapping={k:k for k in r['test']};phys=r['test']
            else:
                mapping=r['mapping'];phys=r['physical'] if stage=='holdout' else r['test']
            for k,m in phys.items():
                labels=''.join(sorted(q for q,v in mapping.items() if v==k))
                for q in WEIGHTS:
                    diag.append(dict(**ident,labels=labels,group_key=k,q=q,**diagnostics(m['diagnostics'][q])))
            for label,k in sorted(mapping.items()):
                m=phys[k]
                metrics.append(dict(**ident,group=label,physical=key(m['indexes']),indexes=len(m['indexes']),
                    bad='|'.join(bad(phys[mapping['A']],m)),**rstats(m)))
        z=[x for x in metrics if x['stage']==stage]
        t=[x for x in diag if x['stage']==stage]
        print(stage,len(raw),'cases',len(z),'logical',len(t)//6,'physical executions',len(t)*21,'timed queries',len(t),'trace pairs')
        for k in sorted(set(x['group'] for x in z)):
            g=[x for x in z if x['group']==k]
            print(k,*[round(med(x[f] for x in g),3) for f in ['L','mean','p95',*WEIGHTS]],'with regression',sum(bool(x['bad']) for x in g),'pk',sum(x['physical']=='pk' for x in g))
        v=[x for x in risk if x['stage']==stage]
        if v:
            print('QPR',Counter(r['reason'] for r in v),'flags',Counter(r['risk'] for r in v),'E vs V',sum(r['selected']!=r['no_qpr'] for r in v),'feedback',Counter(r['selected'] for r in v))
    output(out/'latency.csv',metrics)
    output(out/'trace.csv',diag)
    output(out/'qpr.csv',risk)
    if rotating.exists(): rotating_audit(rotating,study/'matrix',out/'variable')
    return metrics,diag,risk

if __name__=='__main__':
    recompute(*map(Path,sys.argv[1:]))
