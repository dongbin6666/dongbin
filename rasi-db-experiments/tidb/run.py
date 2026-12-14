"""RASI research prototype. TiDB is the target. SQLite tests only the measurement path."""
import argparse, csv, json, math, platform, random, sys, time
from contextlib import closing
from pathlib import Path
from engine import DB,CAT,PRIMARY,HAND,WEIGHTS,data,sample,queries,regressed,names
from plans import qpr


def loss(m):
    return sum(WEIGHTS[q]*v for q,v in m['med'].items())/sum(WEIGHTS.values())


def bad(base,m):
    return sorted(q for q,v in m['med'].items() if regressed(base['med'][q],v))


def objective(base,m):
    # Fewer regressions first, then weighted workload latency, then index count.
    return (len(bad(base,m)),loss(m),len(m['indexes']))


def trek(db,qs,seed,reps,expanded=False,limit=4):
    """SQL:Trek-style sampled screening with fixed SQL-derived candidates and a count cap."""
    t=time.perf_counter()
    db.set_indexes([])
    ref=db.measure(qs,reps,seed)
    active=set(PRIMARY+(['i_cover'] if expanded else []))
    history=[]
    while active:
        db.set_indexes(active)
        plans={k:db.plan(sql) for k,sql in qs.items()}
        used=set().union(*(names(p) for p in plans.values()))
        if active-used:
            history.append(dict(unused=sorted(active-used),plans=plans))
            active &= used
            continue
        trial=db.measure(qs,reps,seed,ref['checksums'])
        gain={name:sum(WEIGHTS[q]*(ref['med'][q]-trial['med'][q])
                     for q in qs if name in names(trial['plans'][q])) for name in sorted(active)}
        helpful={i for q in qs if trial['med'][q]<=.90*ref['med'][q]
                 for i in names(trial['plans'][q])}
        ranked=sorted((i for i in active & helpful if gain[i]>0),key=lambda i:(-gain[i],i))
        history.append(dict(measurement=trial,gain=gain))
        keep=set(ranked[:limit])
        if keep==active:
            break
        active=keep
    return dict(indexes=sorted(active),baseline=ref,steps=history,seconds=time.perf_counter()-t)


def propose(start,culprits):
    for name in sorted(culprits & set(start)):
        removed=set(start)-{name}
        yield 'remove_'+name, sorted(removed)
        if name=='i_shop':
            yield 'cover_shop',sorted(removed|{'i_cover'})


def calibrate(db,qs,selected,seed,reps):
    t=time.perf_counter()
    db.set_indexes([])
    ref=db.measure(qs,reps,seed,diagnose=True)
    db.set_indexes(selected)
    risk=dict(risk=None,reason='SQLite does not evaluate TiDB QPR')
    after_plan=db.plan(qs['Q4'])
    if db.ti:
        percentile=sum(v<=ref['med']['Q4'] for v in ref['med'].values())/len(qs)
        risk=qpr(ref['plans']['Q4'],ref['diagnostics']['Q4']['actual'],after_plan,percentile)
    trial=db.measure(qs,reps,seed,ref['checksums'])
    alarm=bad(ref,trial)
    pool={'keep':trial}
    # Only confirmed latency increases are actionable. QPR additionally requests a
    # counterfactual for the JOIN before a slowdown has crossed the measured threshold.
    flags=set(alarm)
    if risk['risk'] is True:
        flags.add('Q4')
    suspects=set().union(*(names(trial['plans'][q]) for q in flags))
    if alarm:
        pool['fallback']=ref
    for label,idx in propose(selected,suspects):
        db.set_indexes(idx)
        pool[label]=db.measure(qs,reps,seed,ref['checksums'])
    def choose(options):
        best=min(options,key=lambda k:objective(ref,pool[k]))
        if len(bad(ref,pool[best]))==len(alarm) and loss(pool[best])>=.97*loss(trial):
            return 'keep'
        return best
    # A no-QPR ablation uses exactly the same observations from the same counterfactuals.
    observed=set().union(*(names(trial['plans'][q]) for q in alarm))
    measured={'keep','fallback'} | {k for k,_ in propose(selected,observed)}
    choices={'G':choose([k for k in pool if k!='cover_shop']),
             'V':choose([k for k in pool if k in measured]),'E':choose(list(pool))}
    return dict(baseline=ref,alarm=alarm,qpr=risk,after_plan=after_plan,
        suspects=sorted(suspects),options=pool,chosen=choices,seconds=time.perf_counter()-t)


def summary(run):
    ref=run['test']['A']
    for label,m in sorted(run['test'].items()):
        if m['checksums']!=ref['checksums']:
            raise ValueError('output mismatch')
        ms=[v for q,vs in m['ms'].items() for v in vs for _ in range(WEIGHTS[q])]
        ms.sort()
        yield dict(engine=run['engine'],seed=run['seed'],hot=run['hot'],group=label,
            indexes='|'.join(m['indexes']),wmed_ms=loss(m),speedup=loss(ref)/loss(m),
            mean_ms=sum(ms)/len(ms),p95_ms=ms[math.ceil(.95*len(ms))-1],
            regressions='|'.join(bad(ref,m)),index_bytes=m.get('actual_index_bytes',''),
            **m['med'])


def experiment(args,seed,hot):
    buyers,orders=data(args.n,hot,seed)
    subs=sample(orders,seed)
    result=dict(engine=args.engine,seed=seed,hot=hot,actual_hot=sum(o[1]==1 for o in orders),
        orders=args.n,buyers=len(buyers),sample=len(subs),weights=WEIGHTS,
        reps=args.reps,cal_reps=args.cal,python=sys.version,platform=platform.platform(),
        version=None,smoke=args.smoke)
    with closing(DB(args.engine)) as sub:
        sub.load(buyers,subs)
        for label,expanded in [('D',False),('F',True)]:
            result[label]=trek(sub,queries(0,args.n),seed,args.cal,expanded)
        result['sample_ddl']=sub.history
    configs={'A':[],'B':HAND,'D':result['D']['indexes'],'F':result['F']['indexes']}
    with closing(DB(args.engine)) as db:
        db.load(buyers,orders)
        result['version']=db.version
        if db.ti:
            configs['C'],result['native']=db.advisor(queries(0,args.n),4)
        c=calibrate(db,queries(1,args.n),configs['D'],seed+37,args.cal)
        result['validation']=c
        if db.ti:
            configs['V']=c['options'][c['chosen']['V']]['indexes']
        for label in ['G','E']:
            configs[label]=c['options'][c['chosen'][label]]['indexes']
        result['catalog']=CAT.copy()
        db.set_indexes([])
        test=queries(2,args.n)
        check=db.measure(test,1,seed)['checksums']
        ordering=sorted(configs)
        random.Random(seed+112).shuffle(ordering)
        result['test']={}
        for k in ordering:
            db.set_indexes(configs[k])
            result['test'][k]=db.measure(test,args.reps,seed+94,check,True)
        result['ddl']=db.history
    return result


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--engine',choices=['sqlite','tidb'],required=True)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--n',type=int,default=120000)
    p.add_argument('--seeds',type=int,nargs='+',default=[41,42,43])
    p.add_argument('--hot',type=float,nargs='+',default=[.001,.3,.75])
    p.add_argument('--reps',type=int,default=21)
    p.add_argument('--cal',type=int,default=9)
    p.add_argument('--smoke',action='store_true')
    args=p.parse_args()
    if args.smoke:
        args.n,args.seeds,args.hot,args.reps,args.cal=24000,[41],[.75],3,3
    if not (20000<=args.n<=10000000 and min(args.reps,args.cal)>0 and
            all(0<=v<1 for v in args.hot) and len(set(args.hot))==len(args.hot)
            and len(set(args.seeds))==len(args.seeds)):
        p.error('invalid benchmark settings')
    args.out.mkdir(parents=True,exist_ok=False)
    (args.out/'settings.json').write_text(json.dumps(vars(args),default=str,indent=2),encoding='utf8')
    with (args.out/'summary.csv').open('x',newline='',encoding='utf8') as handle:
        writer=None
        for seed in args.seeds:
            for hot in args.hot:
                r=experiment(args,seed,hot)
                with (args.out/f'run_{seed}_{hot}.json').open('x',encoding='utf8') as f:
                    json.dump(r,f,ensure_ascii=False,default=str,indent=1)
                for row in summary(r):
                    if writer is None:
                        writer=csv.DictWriter(handle,list(row))
                        writer.writeheader()
                    writer.writerow(row)
                handle.flush()
                print(seed,hot,r['validation']['alarm'],r['validation']['chosen'],flush=True)
    (args.out/'COMPLETE').write_text('All planned runs passed result checks.\n',encoding='utf8')


if __name__=='__main__':
    main()
