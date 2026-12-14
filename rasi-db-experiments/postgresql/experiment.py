"""Batch experiment in a new, disposable and socket-only PostgreSQL instance.
Usage: PGBIN=/path/to/pg/bin python3 -B experiment.py [smoke|study] [new-directory]
"""
from pathlib import Path
import json,time,io,os,random,sys,hashlib,gzip,contextlib
from itertools import product
from cluster import connect,listen,trace,private
from workload import data,sample,queries,rotation,WEIGHTS,canonical
from policy import *
N=120000
MAIN=list(product([41,42,43],[.001,.3,.75]))
HOLD=list(product(range(101,106),[.001,.1,.3,.5,.75]))
def ticks():return time.perf_counter_ns()
def elapsed(t):return (ticks()-t)/1e6
def one(c,sql,args=None):
    c.execute(sql,args)
    return c.fetchone()[0]
def load(c,ns,b,rows):
    c.execute(f'''CREATE SCHEMA {ns}; SET search_path={ns};
       CREATE TABLE buyers(id integer PRIMARY KEY,zone_id integer NOT NULL);
       CREATE TABLE orders(id integer PRIMARY KEY,shop_id integer NOT NULL,buyer_id integer NOT NULL,
       state_id integer NOT NULL,tick integer NOT NULL,amount integer NOT NULL) WITH (fillfactor=80)''')
    c.copy_expert('COPY buyers FROM STDIN',io.StringIO(b))
    c.copy_expert('COPY orders FROM STDIN',io.StringIO(rows))
    for table in ('orders','buyers'):c.execute('VACUUM (FREEZE,ANALYZE) '+table)
def build(c,cols):
    t=ticks()
    for k in cols:
        table,definition=CAT[k]
        c.execute(f'CREATE INDEX ix_{k} ON {table} {definition}')
    dur=elapsed(t)
    return {'ms':dur,'bytes':{k:one(c,"SELECT pg_relation_size(%s::regclass)",('ix_'+k,)) for k in cols}}
def textdata(rows):return ''.join('\t'.join(map(str,r))+'\n' for r in rows)
def qualify(ns,sql):return sql.replace('FROM orders ',f'FROM {ns}.orders ').replace('JOIN orders ',f'JOIN {ns}.orders ').replace('FROM buyers ',f'FROM {ns}.buyers ')
def run_query(c,sql):
    t=ticks();c.execute(sql);r=c.fetchall();dur=elapsed(t)
    return dur,canonical(r)
def measure(c,nss,qs,rng,ref=None):
    times={k:{q:[] for q in WEIGHTS} for k in nss}
    hashes={k:{q:[] for q in WEIGHTS} for k in nss}
    sched=[]
    for query in qs:
        jobs=list(product(sorted(nss),WEIGHTS));rng.shuffle(jobs)
        sched.append(jobs)
        digest={}
        for k,q in jobs:
            ms,checksum=run_query(c,qualify(nss[k],query[q]))
            assert digest.setdefault(q,checksum)==checksum
            if ref is not None:assert checksum==ref[q][0]
            times[k][q].append(ms);hashes[k][q].append(checksum)
    return dict(ms=times,hash=hashes,order=sched,med={k:summary(x) for k,x in times.items()})
def dynamic(c,nss,qs):
    res={}
    for key0,ns in nss.items():
        res[key0]={}
        for q,sql in qs.items():
            tr,rows=trace(c,qualify(ns,sql));tr['digest']=canonical(rows)
            res[key0][q]=tr
    for q in qs:assert len({v[q]['digest'] for v in res.values()})==1
    return res
def screening(c,b,orders,rng):
    qs=queries(0,N)
    load(c,'smp',b,textdata(orders))
    ns={'sample':'smp'}
    measure(c,ns,[qs],rng)
    ref=measure(c,ns,[qs]*9,rng)
    path=[];active=key(PRIMARY);last=[]
    while active!='pk':
        for k in last:c.execute('DROP INDEX ix_'+k)
        last=idx(active)
        row={'key':active,'build':build(c,last)}
        plans={q:one(c,'EXPLAIN (FORMAT JSON) '+sql)[0]['Plan'] for q,sql in qs.items()}
        row['plans']=plans
        choice=screen(last,plans)
        if choice is None:
            measure(c,ns,[qs],rng)
            m=measure(c,ns,[qs]*9,rng,ref['hash']['sample'])
            row['trial']=m
            choice=screen(last,plans,ref['med']['sample'],m['med']['sample'])
        row['choice']=choice;path.append(row)
        if choice['next']==active:break
        active=choice['next']
    return dict(D=active,baseline=ref,steps=path)
def snapshot(c,ns):
    return [int(one(c,f"SELECT {v} FROM {ns}.orders")) for v in ['count(*)','sum(amount)','sum(id::bigint*amount)']]
def writers(c,dc,nss,rng,orders):
    labels=['N','T','X']
    wns={g:nss[key(STATIC[g].split())] for g in labels}
    initial=[N,sum(t[5] for t in orders),sum(t[0]*t[5] for t in orders)]
    state=initial.copy()
    amounts=[t[5] for t in orders]
    def verify():
        x={g:snapshot(c,v) for g,v in wns.items()}
        assert all(t==state for t in x.values())
        return x
    def size():
        return {g:[one(c,'SELECT pg_relation_size(%s::regclass)',(v+'.orders',)),one(c,'SELECT pg_indexes_size(%s::regclass)',(v+'.orders',))] for g,v in wns.items()}
    def phase():
        q={k:rotation(61)[k] for k in ('Q2','Q3','Q4')}
        t=dynamic(dc,wns,q)
        return {'plans':t,'bytes':size()}
    w={'initial':verify(),'clean':phase(),'batches':[]}
    # Establish a common checkpoint boundary. All writes are confined to this temporary instance.
    c.execute('CHECKPOINT')
    for j in range(9):
        ids=sorted(rng.sample(range(1,N+1),1000))
        for i in ids:amounts[i-1]+=1
        state[1]+=len(ids);state[2]+=sum(ids)
        sql='UPDATE orders SET amount=amount+1 WHERE id IN ('+','.join(map(str,ids))+')'
        schedule=[q for q,n in WEIGHTS.items() for _ in range(n)];rng.shuffle(schedule)
        gl=labels.copy();rng.shuffle(gl);batch={'ids':ids,'groups':gl,'queries':schedule,'results':{}}
        for g in gl:
            ns=wns[g]
            statement=sql.replace('UPDATE orders ',f'UPDATE {ns}.orders ')
            lsn=one(c,'SELECT pg_current_wal_insert_lsn()')
            c.execute('BEGIN')
            t=ticks();c.execute(statement);dur=elapsed(t);changed=c.rowcount
            assert changed==len(ids)
            hot=one(c,"SELECT pg_stat_get_xact_tuples_hot_updated(%s::regclass)",(ns+'.orders',))
            t=ticks();c.execute('COMMIT');commit=elapsed(t)
            wal=int(one(c,"SELECT pg_wal_lsn_diff(pg_current_wal_insert_lsn(),%s)",(lsn,)))
            hits=[run_query(c,qualify(ns,rotation(40+j)[q])) for q in schedule]
            batch['results'][g]=dict(update=dur,commit=commit,wal=wal,hot=hot,changed=changed,reads=hits)
        assert len({tuple(x[1] for x in v['reads']) for v in batch['results'].values()})==1
        batch['check']=verify();w['batches'].append(batch)
    w['dirty']=phase()
    for ns in wns.values():c.execute(f'VACUUM {ns}.orders')
    w['vacuum']=phase()
    for ns in wns.values():
        c.execute(f'SELECT amount FROM {ns}.orders ORDER BY id')
        assert [x[0] for x in c.fetchall()]==amounts
    w['final']=canonical([(x,) for x in amounts])
    return w
def case(c,dc,seed,p,main,quick=False):
    t=ticks()
    rndseed=seed*10000+int(p*1000)
    rng=random.Random(rndseed)
    b,orders=data(N,p,seed);bs=textdata(b);od=textdata(orders)
    record=dict(seed=seed,hot=p,n=N,n_hot=sum(x[1]==1 for x in orders),main=main,
             dataset=hashlib.sha256((bs+od).encode()).hexdigest(),load0=os.getloadavg())
    sc=screening(c,bs,sample(orders,seed),rng)
    record['sample']=sc
    ns={};builds={}
    def ensure(k):
        if k in ns:return
        name='v'+str(len(ns));ns[k]=name
        load(c,name,bs,od)
        builds[k]=build(c,idx(k))
    mp={g:key(names.split()) for g,names in STATIC.items()}
    d=mp['D']=sc['D']
    for k in dict.fromkeys(['pk',d]):ensure(k)
    q=queries(1,N)
    di=dynamic(dc,ns,q)
    cal=measure(c,ns,[q]*9,rng)
    risk=qpr(di['pk']['Q4']['plan'],di[d]['Q4']['plan'],cal['med']['pk'])
    opts=alternatives(d,cal['med'],{k:x['plan'] for k,x in di[d].items()},risk)
    extra=sorted(set(opts['E']+opts['V'])-set(ns))
    cal2=None
    if extra:
        for k in extra:ensure(k)
        more={k:ns[k] for k in extra}
        measure(c,more,[q],rng)
        cal2=measure(c,more,[q]*9,rng,cal['hash']['pk'])
    data0={**cal['med'],**(cal2['med'] if cal2 else {})}
    for g,op in opts.items():mp[g]=repair(d,data0,op)
    record['repair']=dict(diagnostic=di,cal=cal,extra=cal2,risk=risk,choices=opts)
    keys=sorted(set(mp.values()));rng.shuffle(keys)
    for k in keys:ensure(k)
    live={k:ns[k] for k in keys}
    record.update(builds=builds,schemas=ns)
    measure(c,live,[rotation(0)],rng)
    rc=measure(c,live,[rotation(j) for j in range(1,10)],rng)
    decision=choose(rc['med'],mp)
    mp.update({g:mp[decision[g]] for g in ['P','R']})
    record.update(mapping=mp,select=decision,calibration=rc)
    record['setup_seconds']=elapsed(t)/1000
    for test in (['fixed','rotating'] if main else ['rotating']):
        if test=='fixed':
            measure(c,live,[queries(2,N)],rng)
            seq=[queries(2,N)]*21;diag=queries(2,N)
        else:
            measure(c,live,[rotation(0)],rng)
            seq=[rotation(j) for j in range(10,31)];diag=rotation(31)
        block=measure(c,live,seq,rng)
        block['trace']=dynamic(dc,live,diag)
        if test=='fixed':
            for k,traceq in block['trace'].items():
                assert all(x['digest']==block['hash'][k][q][0] for q,x in traceq.items())
        record[test]=block
    if main:record['write']=writers(c,dc,ns,random.Random(rndseed+190),orders)
    c.execute('SET search_path=public')
    for name in ['smp',*ns.values()]:c.execute(f'DROP SCHEMA {name} CASCADE')
    record['load1']=os.getloadavg();record['seconds']=elapsed(t)/1000
    return record
def start(out,mode,rank=0,workers=1):
    cases=MAIN+HOLD if mode=='study' else [(41,.75)]
    cases=cases.copy();random.Random(20261214).shuffle(cases)
    cases=cases[rank::workers]
    with private(out):
        source={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py') if p.name in ['experiment.py','policy.py','cluster.py','workload.py']}
        (out/'protocol.json').write_text(json.dumps(dict(cases=cases,mode=mode,code=source,static=STATIC,pool=POOL,weights=WEIGHTS),indent=1))
        with contextlib.closing(connect()) as conn,contextlib.closing(connect()) as trconn:
            c=conn.cursor();dc=trconn.cursor()
            c.execute('SET client_min_messages=warning; SET default_statistics_target=500')
            dc.execute('SET default_statistics_target=500')
            listen(dc)
            for j,(seed,p) in enumerate(cases):
                print('begin',j+1,seed,p,flush=True)
                r=case(c,dc,seed,p,(seed,p) in MAIN)
                file=out/('run_%03d_%03d.json.gz'%(seed,p*1000))
                file.write_bytes(gzip.compress(json.dumps(r,separators=(',',':')).encode(),compresslevel=4,mtime=0))
                print('done',j+1,seed,p,round(r['seconds'],1),r['mapping']['D'],r['mapping']['E'],r['select']['P'],r['select']['R'],
                    [round(L(r['rotating']['med'][r['mapping'][g]]),3) for g in 'ABDETPR'],flush=True)
    (out/'COMPLETE').write_text(str(len(cases))+'\n')
if __name__=='__main__':
    mode=sys.argv[1]
    if mode not in ['smoke','study']:raise ValueError(mode)
    if not __debug__:raise RuntimeError('assertions required')
    start(Path(sys.argv[2]),mode,*map(int,sys.argv[3:]))
