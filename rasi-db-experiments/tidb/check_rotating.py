"""Recalculate the follow-up from raw cases. Requires no database or external Python packages."""
import sys,csv,json,random,itertools,math,hashlib
from statistics import median
from collections import Counter
from pathlib import Path
from engine import WEIGHTS,canonical,data
from rotating import CASES,STATIC,N,N_CAL,N_TEST,configs,key,make_sql,decide,loss,bad
from profile_read import read

def check(x,why):
    if not x: raise ValueError(why)

def output(f,records):
    with f.open('x',encoding='utf8',newline='') as h:
        w=csv.DictWriter(h,list(records[0]))
        w.writeheader()
        w.writerows(records)

def check_replay(r,stage,ids,seed):
    label='test' if stage=='test' else 'cal'
    m=r[stage]
    sch=r[label+'_schedule']
    check([x['id'] for x in sch]==list(ids),'literal partitions')
    check(set(m)==set(r['mapping'].values()),'physical coverage')
    rng=random.Random(seed)
    for record in sch:
        order=[list(x) for x in itertools.product(sorted(m),WEIGHTS)]
        rng.shuffle(order)
        check([list(t) for t in record['order']]==order,'interleaving')
    for k,v in m.items():
        check(key(v['indexes'])==k and len(v['indexes'])<=4,'invalid indexes')
        check(v['checksums']==m['pk']['checksums'],'semantic mismatch')
        for q in WEIGHTS:
            vq=v['ms'][q]
            check(len(vq)==len(ids)==len(v['checksums'][q]),'repetitions')
            check(all(x>0 and math.isfinite(x) for x in vq) and median(vq)==v['med'][q],'timings')
            if stage=='test':
                d=v['diagnostics'][q]
                check(d['actual'] and d['trace'] and v['diagnostic_id']==31,'traces')
    return len(m)*len(ids)*6

def verify_writes(r):
    seed=r['seed']
    vals=[0]+[v[-1] for v in data(N,r['hot'],seed)[1]]
    batches=r['write']['batches']
    check(len(batches)==9,'batch count')
    rng=random.Random(721+seed)
    for b in batches:
        ids=rng.sample(range(1,N+1),1000)
        order=['K','W']
        rng.shuffle(order)
        qs=[q for q,w in WEIGHTS.items() for _ in range(w)]
        rng.shuffle(qs)
        check(b['ids']==ids and b['order']==order and b['requests']==qs,'batch design')
        for i in ids: vals[i]+=1
        expected=[sum(vals),sum(i*v for i,v in enumerate(vals))]
        for k,t in b['measurements'].items():
            check(t['changed']==1000 and t['check']==expected==b['expected'],'update state')
            check(len(t['answers'])==20 and t['answers']==b['measurements']['K']['answers'],'read digest')
            check(min(t['read'],t['update'])>0 and abs(t['total']-t['read']-t['update'])<1e-6,'timing')
    check(r['write']['final']==canonical(enumerate(vals[1:],1)),'final write digest')
    return [dict(seed=seed,hot=r['hot'],group=k,**{a:median(b['measurements'][k][a] for b in batches) for a in ('update','read','total')}) for k in 'KW']

def audit(folder,src,out):
    check((folder/'COMPLETE').exists(),'unfinished')
    d=json.loads((folder/'design.json').read_text())
    check(not d['smoke'] and d['cases']==[list(t) for t in CASES] and d['weights']==WEIGHTS,'cases')
    check(d['sql']=={str(i):make_sql(i) for i in range(80)},'SQL')
    check((d['cal'],d['reps'])==(N_CAL,N_TEST)==(9,21),'protocol')
    check(len(list(folder.glob('run_*.json')))==len(CASES),'extra or missing cases')
    out.mkdir(exist_ok=False,parents=True)
    rows=[];writes=[];traces=[];nc=nt=0
    for seed,h in CASES:
        name=f'run_{seed}_{h}.json'
        r=json.loads((folder/name).read_text(encoding='utf8'))
        raw=json.loads((src/name).read_text(encoding='utf8'))
        check((seed,h,N)==(r['seed'],r['hot'],r['orders']),'header')
        cfg=configs(raw)
        check(cfg==r['configs'],'changed candidate definitions')
        check(r['decision']==decide(r['calibration'],r['mapping']),'decision')
        mp={k:key(v) for k,v in cfg.items()}
        mp['P']=mp[r['decision']['choice']]
        check(mp==r['mapping'],'configuration correspondence')
        s=seed*10000+round(h*1000)
        order=sorted(set(mp.values()));random.Random(s).shuffle(order)
        check(order==r['load_order'],'setup order')
        nc+=check_replay(r,'calibration',range(1,10),s+2)
        nt+=check_replay(r,'test',range(10,31),s+3)
        writes+=verify_writes(r)
        for k,ix in sorted(mp.items()):
            m=r['test'][ix]
            times=sorted(v for q,w in WEIGHTS.items() for v in m['ms'][q] for _ in range(w))
            rows.append(dict(seed=seed,hot=h,group=k,physical=ix,choice=r['decision']['choice'],L=loss(m),
                mean=sum(times)/len(times),p95=times[math.ceil(.95*len(times))-1],
                bad='|'.join(bad(r['test']['pk'],m)),**m['med']))
        if 'profiles' in r:
            for k,item in r['profiles'].items():
                if 'failure' in item:
                    print('PROFILE WARNING',item);continue
                x=read(folder/item['profile'])
                for c in ('flat','inclusive'): output(out/f'cpu_{k}_{c}.csv',x[c])
                print('profile',k,'CPU ms',x['total_cpu_ms'],'duration',x['duration_s'],'runs',item['completed'])
    output(out/'rotating.csv',rows)
    output(out/'writes.csv',writes)
    print('PASS cases',len(CASES),'logical',len(rows),'cal',nc,'test',nt,'traces',nt//N_TEST,
          'updates',len(writes)*9000,'paired reads',len(writes)*180)
    for h in [.001,.3,.75,None]:
        g=[r for r in rows if r['hot']==h or h is None]
        print('hot',h,'choice',Counter(x['choice'] for x in g if x['group']=='P'))
        for k in sorted(set(x['group'] for x in g)):
            a=[r for r in g if r['group']==k]
            print(k,*[round(median(r[f] for r in a),3) for f in ('L','p95',*WEIGHTS)],'regressed',sum(bool(x['bad']) for x in a))
        for k in ['A','E','C','U','W','T']:
            a=[r['L'] for r in g if r['group']==k]; b=[r['L'] for r in g if r['group']=='P']
            print('P vs',k,round(median(100*(1-y/x) for x,y in zip(a,b)),2),'%')
        for k in 'KW':
            gg=[a for a in writes if (h is None or a['hot']==h) and a['group']==k]
            print('write',k,*[round(median(t[v] for t in gg),3) for v in ('update','read','total')])

if __name__=='__main__':
    audit(*map(Path,sys.argv[1:]))
