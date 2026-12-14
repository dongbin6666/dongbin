"""Independent cohort. Freeze all proposals before testing, share data for identical index sets."""
import argparse,csv,json,random,time,sys,platform,math
from statistics import median
from contextlib import closing
from pathlib import Path
from engine import DB,WEIGHTS,CAT,queries,sample,data,names
from run import trek,calibrate,bad,loss,propose
from native_trace import trace

SEEDS=[101,102,103,104,105]
HOT=[0.001,0.1,0.3,0.5,0.75]


def choose_sample(base,start,other):
    if other is None:
        return False
    old=set(bad(base,start))
    new=set(bad(base,other))
    # Do not shift the loss to another template. Require a material benefit.
    return new < old or (new==old and loss(other)<=.90*loss(start))


def sample_decision(db,d,qs,seed,rounds):
    begin=time.perf_counter()
    ref=d['baseline']
    start=d['steps'][-1]['measurement'] if d['indexes'] else ref
    assert start['indexes']==d['indexes']
    covers=dict(propose(d['indexes'],{'i_shop'})).get('cover_shop')
    other=None
    if covers is not None:
        db.set_indexes(covers)
        other=db.measure(qs,rounds,seed,ref['checksums'])
    switch=choose_sample(ref,start,other)
    alarm=bad(ref,start)
    eligible=any('i_shop' in names(start['plans'][k]) for k in alarm)
    return dict(sample_alarm=alarm,option=other,H=switch,J=bool(eligible and switch),
                seconds=time.perf_counter()-begin)


def one(engine,n,hot,seed,reps,cal):
    buyers,orders=data(n,hot,seed)
    sub=sample(orders,seed)
    r=dict(engine=engine,n=n,seed=seed,hot=hot,n_hot=sum(o[1]==1 for o in orders),
           sample=len(sub),n_hot_sample=sum(o[1]==1 for o in sub),reps=reps,cal=cal,
           weights=WEIGHTS,platform=platform.platform(),python=sys.version)
    # D and F start on separate sample databases, in deterministic shuffled order.
    order=['D','F']
    random.Random(seed+round(hot*1000)+331).shuffle(order)
    r['sample_order']=order
    for label in order:
        with closing(DB(engine)) as db:
            db.load(buyers,sub)
            q=queries(0,n)
            r[label]=trek(db,q,seed,cal,expanded=label=='F')
            if label=='D':
                r['sample_policy']=sample_decision(db,r['D'],q,seed,cal)
            r[label]['ddl']=db.history
    configs={k:list(r[k]['indexes']) for k in ['D','F']}
    configs['A']=[]
    for label in ['H','J']:
        configs[label]=r['sample_policy']['option']['indexes'] if r['sample_policy'][label] else configs['D']
    with closing(DB(engine)) as db:
        db.load(buyers,orders)
        r['version']=db.version
        if db.ti:
            r['tidb_version']=db.rows('SELECT tidb_version()')[0][0]
            configs['C'],r['native']=db.advisor(queries(0,n),4)
        else:
            r['source_id']=db.rows('SELECT sqlite_source_id()')[0][0]
        c=calibrate(db,queries(1,n),configs['D'],seed+37,cal)
        r['calibration']=c
        for label in (['E','V'] if db.ti else ['E']):
            configs[label]=c['options'][c['chosen'][label]]['indexes']
        r['catalog']=CAT.copy()
        mapping={}
        for label,idx in sorted(configs.items()):
            mapping[label]='|'.join(sorted(idx)) or 'pk'
        r['mapping']=mapping
        db.set_indexes([])
        qs=queries(2,n)
        answers=db.measure(qs,1,seed)['checksums']
        r['reference']=answers
        order=sorted(set(mapping.values()))
        random.Random(seed+round(hot*1000)+112).shuffle(order)
        r['physical_order']=order
        r['physical']={}
        for key in order:
            db.set_indexes(key.split('|') if key!='pk' else [])
            m=db.measure(qs,reps,seed+94,answers,diagnose=db.ti)
            if not db.ti:
                m['trace']=trace(db,qs,answers)
            r['physical'][key]=m
        r['ddl']=db.history
    return r


def get(r,k):
    return r['physical'][r['mapping'][k]]


def records(r):
    policy=r['sample_policy']
    for label,key in sorted(r['mapping'].items()):
        m=get(r,label)
        cost={'D':r['D']['seconds'],'E':r['D']['seconds']+r['calibration']['seconds'],
              'F':r['F']['seconds'],'H':r['D']['seconds']+policy['seconds']}.get(label,'')
        yield dict(seed=r['seed'],hot=r['hot'],group=label,physical=key,
                   ms=loss(m),Q2_ms=m['med']['Q2'],bad='|'.join(bad(get(r,'A'),m)),
                   sample_Q2=int('Q2' in policy['sample_alarm']),
                   full_Q2=int('Q2' in r['calibration']['alarm']),
                   tuning_s=cost,index_bytes=m.get('actual_index_bytes',''))


def run(root,engine,smoke):
    root.mkdir(parents=True,exist_ok=False)
    args=dict(n=24000 if smoke else 120000,seeds=[101] if smoke else SEEDS,
              hot=[.75] if smoke else HOT,reps=3 if smoke else 21,cal=3 if smoke else 9,
              engine=engine,smoke=smoke)
    (root/'design.json').write_text(json.dumps(args,indent=2),encoding='utf8')
    pairs=[(s,p) for s in args['seeds'] for p in args['hot']]
    random.Random(8327).shuffle(pairs)
    with (root/'summary.csv').open('x',encoding='utf8',newline='') as f:
        writer=None
        for i,(seed,hot) in enumerate(pairs,1):
            r=one(engine,args['n'],hot,seed,args['reps'],args['cal'])
            (root/f'run_{seed}_{hot}.json').write_text(json.dumps(r,ensure_ascii=False,default=str,indent=1),encoding='utf8')
            for row in records(r):
                if writer is None:
                    writer=csv.DictWriter(f,list(row))
                    writer.writeheader()
                writer.writerow(row)
            f.flush()
            print(i,len(pairs),seed,hot,len(r['physical']),r['sample_policy']['sample_alarm'],
                  r['calibration']['alarm'],r['sample_policy']['H'],flush=True)
    (root/'COMPLETE').write_text('OK\n',encoding='utf8')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--engine',choices=['sqlite','tidb'],required=True)
    p.add_argument('--smoke',action='store_true')
    args=p.parse_args()
    run(args.out,args.engine,args.smoke)
