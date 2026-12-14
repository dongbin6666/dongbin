"""TiDB follow-up, held-out literals with interleaved configurations and a paired write test.
Only run on our dedicated disposable loopback instance. Default: 3 seeds x 3 skews.
"""
from contextlib import closing,ExitStack
from pathlib import Path
from statistics import median
from concurrent.futures import ThreadPoolExecutor
import itertools,hashlib,json,random,time,os,argparse,urllib.request,math
from engine import CAT,DB,data,canonical,WEIGHTS,queries
from run import loss,bad

N=120000
N_CAL=9
N_TEST=21
CASES=list(itertools.product((41,42,43),(.001,.3,.75)))
random.Random(3401).shuffle(CASES)
CAT['i_bta']=('orders',('buyer_id','tick','amount'))
STATIC={
    'K':['i_shop','i_bta','i_state_time','i_zone'],
    'W':['i_cover','i_bta','i_state_time','i_zone'],
    'T':['i_cover','i_bta','i_state_time','i_t'],
    'U':['i_cover','i_buyer_time','i_state_time','i_t'],
}
POOL=['A','E','K','W','T']
def make_sql(j):
    assert 0<=j<90
    return {
        'Q1':f'SELECT SUM(amount) FROM orders WHERE shop_id={100+7*j}',
        'Q2':f'SELECT SUM(amount) FROM orders WHERE shop_id=1 AND amount>={400+67*j}',
        'Q3':f'SELECT SUM(amount) FROM orders WHERE buyer_id={200+113*j} AND tick>={N//4+97*j}',
        'Q4':f'SELECT SUM(o.amount) FROM buyers b JOIN orders o ON b.id=o.buyer_id WHERE b.zone_id={10+j}',
        'Q5':f'SELECT COUNT(*) FROM orders WHERE state_id={1+j%5} AND tick>={int(.94*N)+j*19}',
        'Q6':f'SELECT id,tick FROM orders WHERE tick<{N-200-73*j} ORDER BY tick DESC,id DESC LIMIT 30'
    }

def configs(raw):
    out={k:sorted(raw['test'][k]['indexes']) for k in 'ACDE'}
    out.update({k:sorted(v) for k,v in STATIC.items()})
    return out

def key(v):
    return '|'.join(sorted(v)) or 'pk'

def score(b,m):
    # Excess over the per-template no-regression envelope, in milliseconds.
    penalty=max([0.]+[m['med'][q]-max(1.1*x,x+.2) for q,x in b['med'].items()])
    return loss(m)+penalty

def decide(cal,mapping):
    base=cal[mapping['A']]
    values={k:score(base,cal[mapping[k]]) for k in POOL}
    win=min(POOL,key=lambda k:(values[k],len(cal[mapping[k]]['indexes'])))
    if values[win]>=.97*values['A']: win='A'
    return dict(choice=win,scores=values)

def replay(dbs,ids,seed,diagnostic_id=None):
    rng=random.Random(seed)
    result={k:dict(indexes=sorted(d.current),ms={q:[] for q in WEIGHTS},checksums={q:[] for q in WEIGHTS})
            for k,d in dbs.items()}
    schedule=[]
    for j in ids:
        sql=make_sql(j)
        tasks=list(itertools.product(sorted(dbs),WEIGHTS))
        rng.shuffle(tasks)
        schedule.append(dict(id=j,order=tasks))
        expected={}
        for k,q in tasks:
            start=time.perf_counter_ns()
            rows=dbs[k].rows(sql[q])
            ms=(time.perf_counter_ns()-start)/1e6
            digest=canonical(rows)
            if expected.setdefault(q,digest)!=digest: raise ValueError((j,k,q,'checksum mismatch'))
            result[k]['ms'][q].append(ms)
            result[k]['checksums'][q].append(digest)
    for k,m in result.items():
        m['med']={q:median(v) for q,v in m['ms'].items()}
        if diagnostic_id is not None:
            sql=make_sql(diagnostic_id)
            m['diagnostics']={q:dbs[k].diag(v) for q,v in sql.items()}
            m['diagnostic_id']=diagnostic_id
    return result,schedule

def writes(dbs,mapping,orders,seed):
    vals=[0]+[x[-1] for x in orders]
    out=[]
    rng=random.Random(721+seed)
    for j in range(9):
        ids=rng.sample(range(1,N+1),1000)
        for i in ids: vals[i]+=1
        expected=[sum(vals),sum(i*v for i,v in enumerate(vals))]
        order=['K','W']
        rng.shuffle(order)
        requests=[q for q,w in WEIGHTS.items() for _ in range(w)]
        rng.shuffle(requests)
        sqls=[make_sql(40+j)[q] for q in requests]
        update='UPDATE orders SET amount=amount+1 WHERE id IN ('+','.join(map(str,ids))+')'
        batch=dict(order=order,ids=ids,requests=requests,expected=expected,measurements={})
        for k in order:
            db=dbs[mapping[k]]
            t=time.perf_counter_ns()
            count=db.conn.query(update)
            mid=time.perf_counter_ns()
            rows=[db.rows(sql) for sql in sqls]
            end=time.perf_counter_ns()
            c=list(map(int,db.rows('SELECT SUM(amount),SUM(id*amount) FROM orders')[0]))
            if count!=1000 or c!=expected: raise ValueError(('update failed',count,c,expected))
            batch['measurements'][k]=dict(update=(mid-t)/1e6,read=(end-mid)/1e6,total=(end-t)/1e6,
               changed=count,check=c,answers=[canonical(a) for a in rows])
        if batch['measurements']['K']['answers']!=batch['measurements']['W']['answers']: raise ValueError('paired read')
        out.append(batch)
    digest=canonical(enumerate(vals[1:],1))
    for k in ['K','W']:
        if canonical(dbs[mapping[k]].rows('SELECT id,amount FROM orders ORDER BY id'))!=digest:
            raise ValueError('final checksum')
    return dict(batches=out,final=digest)

def profile(db,path,seconds=10):
    # CPU sample of *our own isolated TiDB* while running Q4. Not part of the latency test.
    url='http://127.0.0.1:15414/debug/pprof/profile?seconds='+str(seconds)
    def collect():
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url,timeout=seconds+20) as resp:
            b=resp.read()
            if not b.startswith(b'\x1f\x8b'): raise ValueError('unexpected profile')
            path.write_bytes(b)
    start=time.perf_counter()
    runs=0
    with ThreadPoolExecutor(max_workers=1) as e:
        task=e.submit(collect)
        while not task.done():
            db.rows(make_sql(50+runs%30)['Q4'])
            runs+=1
        task.result()
    return dict(completed=runs,elapsed_s=time.perf_counter()-start,profile=path.name)

def scenario(raw,root,want_cpu):
    seed,hot=raw['seed'],raw['hot']
    assert raw['orders']==N and raw['engine']=='tidb'
    s=seed*10000+round(hot*1000)
    buyers,orders=data(N,hot,seed)
    cfg=configs(raw)
    for k,v in raw['catalog'].items():
        if k.startswith('i_native_'):
            assert v[0] in ('buyers','orders') and all(x in ('id','shop_id','buyer_id','state_id','tick','amount','zone_id') for x in v[1])
            CAT[k]=(v[0],tuple(v[1]))
    mp={k:key(v) for k,v in cfg.items()}
    physical={key(v):v for v in cfg.values()}
    order=sorted(physical)
    random.Random(s).shuffle(order)
    r=dict(seed=seed,hot=hot,orders=N,mapping=mp,configs=cfg,load_order=order,
           setup_s={},catalog={k:CAT[k] for k in sorted(set(itertools.chain(*cfg.values())))})
    with ExitStack() as stack:
        dbs={}
        for k in order:
            t=time.perf_counter()
            db=stack.enter_context(closing(DB('tidb')))
            dbs[k]=db
            db.load(buyers,orders)
            db.set_indexes(physical[k])
            r['setup_s'][k]=time.perf_counter()-t
            r['version']=db.version
        replay(dbs,[0],s+1)
        r['calibration'],r['cal_schedule']=replay(dbs,range(1,N_CAL+1),s+2)
        r['decision']=decide(r['calibration'],mp)
        mp['P']=mp[r['decision']['choice']]
        r['test'],r['test_schedule']=replay(dbs,range(10,10+N_TEST),s+3,31)
        if want_cpu:
            r['profiles']={}
            for k in ['A','T']:
                try: r['profiles'][k]=profile(dbs[mp[k]],root/('cpu_'+k+'.pb.gz'))
                except Exception as e: r['profiles'][k]={'failure':str(e)}
        r['write']=writes(dbs,mp,orders,seed)
    return r

def run(src,out,smoke=False):
    if os.environ.get('RASI_PORT')!='15413' or not (src/'COMPLETE').exists(): raise ValueError('check private instance and matrix')
    out.mkdir(exist_ok=False,parents=True)
    pairs=CASES if not smoke else CASES[:1]
    design=dict(cases=pairs,weights=WEIGHTS,cal=N_CAL,reps=N_TEST,sql={j:make_sql(j) for j in range(80)},smoke=smoke)
    (out/'design.json').write_text(json.dumps(design,indent=1))
    for i,(seed,h) in enumerate(pairs):
        name=f'run_{seed}_{h}.json'
        raw=json.loads((src/name).read_text('utf8'))
        print(i+1,'start',seed,h,time.time(),flush=True)
        r=scenario(raw,out,seed==41 and h==.75)
        (out/name).write_text(json.dumps(r,ensure_ascii=False,default=str),encoding='utf8')
        print('finish',r['decision'],time.time(),flush=True)
    (out/'COMPLETE').write_text('ok\n')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('matrix',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--smoke',action='store_true')
    a=p.parse_args()
    run(a.matrix,a.out,a.smoke)
