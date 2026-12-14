"""Independent visibility/maintenance experiment, using new seeds selected after the pilot."""
from experiment import *
SCENES=list(product([201,202,203,204,205],[.001,.3,.75]))
GROUPS='NTX'
def scene(c,dc,seed,p):
    begin=ticks();rnd=random.Random(seed*10000+int(p*1000)+921)
    b,o=data(N,p,seed)
    bs=textdata(b);od=textdata(o)
    keys=list(GROUPS);rnd.shuffle(keys)
    nss={g:'rel'+g.lower() for g in keys}
    record={'seed':seed,'hot':p,'dataset':hashlib.sha256((bs+od).encode()).hexdigest(),'schemas':nss}
    for g,ns in nss.items():
        load(c,ns,bs,od);build(c,idx(key(STATIC[g].split())))
    q=rotation(61)
    sql={k:q[k] for k in ['Q2','Q4']}
    def stage():
        times={g:{k:[] for k in sql} for g in keys}
        checks={g:{k:[] for k in sql} for g in keys};orders=[]
        for i in range(16):
            jobs=list(product(keys,sql));rnd.shuffle(jobs)
            if i:orders.append(jobs)
            for g,k in jobs:
                dur,h=run_query(c,qualify(nss[g],sql[k]))
                if i:times[g][k].append(dur);checks[g][k].append(h)
        plans=dynamic(dc,nss,sql)
        for g in keys:
            for k in sql:assert set(checks[g][k])=={plans[g][k]['digest']}
        metadata={g:list(one(c,"SELECT ARRAY[relpages,relallvisible] FROM pg_class WHERE oid=%s::regclass",(ns+'.orders',))) for g,ns in nss.items()}
        return {'ms':times,'hash':checks,'trace':plans,'schedule':orders,'catalog':metadata}
    record['clean']=stage()
    record['batches']=[]
    amounts=[row[-1] for row in o]
    for j in range(9):
        ids=sorted(rnd.sample(range(1,N+1),1000));rnd.shuffle(keys)
        for i in ids:amounts[i-1]+=1
        batches={'ids':ids,'updates':{}}
        for g in keys:
            upd=f'UPDATE {nss[g]}.orders SET amount=amount+1 WHERE id IN ('+','.join(map(str,ids))+')'
            t=ticks();c.execute(upd);dur=elapsed(t)
            assert c.rowcount==1000
            batches['updates'][g]=dur
        record['batches'].append(batches)
    # Flush the writer's per-backend statistics, then read cumulative counters from new transactions.
    c.execute('SELECT pg_stat_force_next_flush()')
    record['counters']={}
    for g,ns in nss.items():
        c.execute('SELECT n_tup_upd,n_tup_hot_upd FROM pg_stat_user_tables WHERE schemaname=%s AND relname=%s',(ns,'orders'))
        upd,hot=c.fetchone()
        assert upd==9000 and 0<=hot<=upd,(ns,upd,hot)
        record['counters'][g]=[upd,hot]
    record['dirty']=stage()
    record['vacuum_ms']={}
    rnd.shuffle(keys)
    for g in keys:
        t=ticks();c.execute('VACUUM '+nss[g]+'.orders')
        record['vacuum_ms'][g]=elapsed(t)
    record['vacuum']=stage()
    for g,ns in nss.items():
        for k in sql:assert record['dirty']['hash'][g][k]==record['vacuum']['hash'][g][k]
        c.execute(f'SELECT amount FROM {ns}.orders ORDER BY id')
        assert [r[0] for r in c.fetchall()]==amounts
    record['final']=canonical([(a,) for a in amounts])
    c.execute('SET search_path=public')
    for ns in nss.values():c.execute(f'DROP SCHEMA {ns} CASCADE')
    record['seconds']=elapsed(begin)/1000
    return record
def study(out,smoke=False):
    seq=SCENES.copy();random.Random(122014).shuffle(seq)
    if smoke:seq=[(200,.75)]
    with private(out):
        src=Path(__file__).parent
        hashes={f:hashlib.sha256((src/f).read_bytes()).hexdigest() for f in ('policy.py','cluster.py','workload.py','experiment.py','visibility.py')}
        (out/'protocol.json').write_text(json.dumps({'cases':seq,'mode':'visibility','code':hashes,'groups':GROUPS,'query':rotation(61)},indent=1))
        with contextlib.closing(connect()) as conn,contextlib.closing(connect()) as tr:
            c=conn.cursor();dc=tr.cursor()
            c.execute('SET client_min_messages=warning; SET default_statistics_target=500')
            dc.execute('SET default_statistics_target=500');listen(dc)
            for j,(seed,p) in enumerate(seq):
                r=scene(c,dc,seed,p)
                (out/('run_%03d_%03d.json.gz'%(seed,p*1000))).write_bytes(gzip.compress(json.dumps(r,separators=(',',':')).encode(),mtime=0))
                print('done',j+1,seed,p,round(r['seconds'],2),r['counters'],
                    [round(median(r[s]['ms']['X']['Q2']),3) for s in ('clean','dirty','vacuum')],flush=True)
    (out/'COMPLETE').write_text(str(len(seq))+'\n')
if __name__=='__main__':
    if not __debug__: raise RuntimeError('assertions required')
    study(Path(sys.argv[1]),'--smoke' in sys.argv)
