"""Exploratory, paired write-heavy replay of the narrow and covering configurations.
No further training, selection or tuning. Only touches newly created SQLite memory databases.
"""
from contextlib import ExitStack,closing
from pathlib import Path
import argparse,json,csv,random,time,hashlib
from statistics import median
from engine import DB,data,queries,canonical,WEIGHTS

N_UPDATES=1000
BATCHES=9


def scenario(r):
    n,seed,hot=r['n'],r['seed'],r['hot']
    if r['engine']!='sqlite':
        raise ValueError('SQLite cohort required')
    configs={k:r['physical'][r['mapping'][k]]['indexes'] for k in ['D','F']}
    if set(configs['D'])-set(configs['F'])!={'i_shop'} or set(configs['F'])-set(configs['D'])!={'i_cover'}:
        raise ValueError('D/F must differ only in the shop index for this paired comparison')
    b,o=data(n,hot,seed)
    values=[0]+[row[-1] for row in o]
    rng=random.Random(731+seed)
    qs=queries(2,n)
    out=dict(n=n,seed=seed,hot=hot,configs=configs,H=r['mapping']['H'],batches=[])
    with ExitStack() as stack:
        dbs={}
        for k in ('D','F'):
            dbs[k]=stack.enter_context(closing(DB('sqlite')))
            dbs[k].load(b,o)
            dbs[k].set_indexes(configs[k])
            if {q:canonical(dbs[k].rows(sql)) for q,sql in qs.items()}!=r['reference']:
                raise ValueError('initial data mismatch')
        for t in range(BATCHES):
            ids=rng.sample(range(1,n+1),N_UPDATES)
            params=[(j,) for j in ids]
            for j in ids:
                values[j]+=1
            expected=(sum(values),sum(i*v for i,v in enumerate(values)))
            order=['D','F']
            rng.shuffle(order)
            requests=[q for q,w in WEIGHTS.items() for _ in range(w)]
            rng.shuffle(requests)
            sqls=[qs[q] for q in requests]
            batch=dict(batch=t,first=order[0],id_sha256=canonical(params),requests=requests,
                       check=list(expected),time_ms={})
            answers={}
            for k in order:
                db=dbs[k]
                c=db.conn
                start=time.perf_counter_ns()
                c.execute('BEGIN')
                c.executemany('UPDATE orders SET amount=amount+1 WHERE id=?',params)
                c.commit()
                mid=time.perf_counter_ns()
                raw=[db.rows(sql) for sql in sqls]
                end=time.perf_counter_ns()
                answers[k]=[canonical(rows) for rows in raw]
                batch['time_ms'][k]=dict(update=(mid-start)/1e6,reads=(end-mid)/1e6,total=(end-start)/1e6)
                if db.rows('SELECT SUM(amount),SUM(id*amount) FROM orders')[0]!=expected:
                    raise ValueError('unexpected post-update state')
            if answers['D']!=answers['F']:
                raise ValueError('post-update read mismatch')
            batch['answer_sha256']=hashlib.sha256(json.dumps(answers['D']).encode()).hexdigest()
            out['batches'].append(batch)
        expected=canonical(list(enumerate(values[1:],1)))
        for db in dbs.values():
            if canonical(db.rows('SELECT id,amount FROM orders ORDER BY id'))!=expected:
                raise ValueError('end state mismatch')
        out['final_sha256']=expected
    return out


def rows(r):
    for k in ['D','F']:
        yield dict(hot=r['hot'],seed=r['seed'],group=k,
                   **{key:median(t['time_ms'][k][key] for t in r['batches']) for key in ('update','reads','total')})


def run(src,out):
    if not (src/'COMPLETE').exists():
        raise ValueError('incomplete input')
    out.mkdir(exist_ok=False,parents=True)
    with (out/'summary.csv').open('x',encoding='utf8',newline='') as f:
        writer=None
        for path in sorted(src.glob('run_*.json')):
            r=scenario(json.loads(path.read_text('utf8')))
            (out/path.name).write_text(json.dumps(r,indent=1),encoding='utf8')
            for row in rows(r):
                if writer is None:
                    writer=csv.DictWriter(f,list(row))
                    writer.writeheader()
                writer.writerow(row)
            f.flush()
            print('OK',r['seed'],r['hot'],flush=True)
    (out/'COMPLETE').write_text('OK\n',encoding='utf8')


def audit(src,out):
    if not (out/'COMPLETE').exists():
        raise ValueError('incomplete output')
    cases=[]
    table=[]
    for path in sorted(src.glob('run_*.json')):
        r=json.loads((out/path.name).read_text('utf8'))
        base=json.loads(path.read_text('utf8'))
        if (r['seed'],r['hot'],r['n'],len(r['batches']))!=(base['seed'],base['hot'],base['n'],BATCHES):
            raise ValueError('design')
        if not all(r['configs'][k]==base['physical'][base['mapping'][k]]['indexes'] for k in ['D','F']):
            raise ValueError('configs')
        if r['H']!=base['mapping']['H']:
            raise ValueError('mapping H')
        rng=random.Random(731+r['seed'])
        values=[0]+[x[-1] for x in data(r['n'],r['hot'],r['seed'])[1]]
        expected=[sum(values),sum(i*v for i,v in enumerate(values))]
        for t in r['batches']:
            ids=rng.sample(range(1,r['n']+1),N_UPDATES)
            for j in ids:
                values[j]+=1
            expected[0]+=N_UPDATES
            expected[1]+=sum(ids)
            order=['D','F']
            rng.shuffle(order)
            requests=[q for q,w in WEIGHTS.items() for _ in range(w)]
            rng.shuffle(requests)
            if (t['id_sha256']!=canonical([(j,) for j in ids]) or t['first']!=order[0]
                    or t['check']!=expected or requests!=t['requests'] or len(t['answer_sha256'])!=64):
                raise ValueError('transaction input or state')
            for v in t['time_ms'].values():
                if min(v.values())<=0 or abs(v['total']-v['update']-v['reads'])>1e-6:
                    raise ValueError('time accounting')
        if r['final_sha256']!=canonical(list(enumerate(values[1:],1))):
            raise ValueError('final state')
        table.extend(rows(r))
        cases.append(r)
    with (out/'summary.csv').open(encoding='utf8') as f:
        if list(csv.DictReader(f))!=[{k:str(v) for k,v in row.items()} for row in table]:
            raise ValueError('CSV')
    print('AUDIT PASS',len(cases),'cases,',len(cases)*BATCHES*2,'transactions,',
          len(cases)*BATCHES*2*N_UPDATES,'updates,',len(cases)*BATCHES*2*sum(WEIGHTS.values()),'reads')
    for p in sorted({r['hot'] for r in cases}):
        print('hot',p)
        g=[x for x in table if x['hot']==p]
        for k in ('D','F'):
            print(k,'update reads total ms',*[round(median(x[m] for x in g if x['group']==k),4)
                                              for m in ('update','reads','total')])
        for metric in ('update','total'):
            ds=[x[metric] for x in g if x['group']=='D']
            fs=[x[metric] for x in g if x['group']=='F']
            delta=[100*(1-d/f) for d,f in zip(ds,fs)]
            print(metric,'paired D vs F reduction %',*[round(x,2) for x in delta],'median',round(median(delta),2))


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('cohort',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--audit',action='store_true')
    args=p.parse_args()
    (audit if args.audit else run)(args.cohort,args.out)
