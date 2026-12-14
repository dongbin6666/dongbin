"""Independent paired test of the rule locked before these measurements, run as a script."""
from experiment import *
from decision import fit,decide,cases
def trial(c,model,seed,h,b):
    choice=decide(model,h,b)
    params={'seed':seed,'hot':h,'reads':b,'choice':choice}
    buyers,o=data(N,h,seed);bs=textdata(buyers);od=textdata(o)
    labels=['skip','maintain']
    gen=random.Random(seed*100000+int(h*1000)+913)
    draws=[sorted(gen.sample(range(1,N+1),1000)) for _ in range(9)]
    order=random.Random(seed*100000+int(h*1000)+7*b+139)
    order.shuffle(labels)
    for g in labels:
        load(c,g,bs,od);build(c,idx(key(STATIC['X'].split())))
        run_query(c,qualify(g,rotation(61)['Q2']))
    for ids in draws:
        order.shuffle(labels)
        for g in labels:
            c.execute('UPDATE '+g+'.orders SET amount=amount+1 WHERE id IN ('+','.join(map(str,ids))+')')
            assert c.rowcount==1000
    order.shuffle(labels)
    params['order']=list(labels);params['ids']=draws;params['arms']={}
    for g in labels:
        vac=0.
        if g=='maintain':
            t=ticks();c.execute('VACUUM '+g+'.orders');vac=elapsed(t)
        trials=[run_query(c,qualify(g,rotation(61)['Q2'])) for _ in range(b)]
        params['arms'][g]=dict(vacuum=vac,ms=[x[0] for x in trials],hashes=[x[1] for x in trials],cost=vac+sum(x[0] for x in trials))
    assert len({x for a in params['arms'].values() for x in a['hashes']})==1
    c.execute('SET search_path=public')
    for g in labels:c.execute('DROP SCHEMA '+g+' CASCADE')
    return params
def main(vis,out):
    model=fit(vis)
    with private(out):
        (out/'locked.json').write_text(json.dumps(model,indent=2))
        src=Path(__file__).parent
        hashes={f:hashlib.sha256((src/f).read_bytes()).hexdigest() for f in ('policy.py','cluster.py','workload.py','experiment.py','decision.py','test_policy.py')}
        (out/'protocol.json').write_text(json.dumps({'cases':cases(),'mode':'test_policy','code':hashes,'query':rotation(61)['Q2']},indent=1))
        with contextlib.closing(connect()) as conn:
            c=conn.cursor();c.execute('SET client_min_messages=warning; SET default_statistics_target=500')
            for j,(seed,h,b) in enumerate(cases()):
                r=trial(c,model,seed,h,b)
                (out/('run_%03d_%03d_%02d.json.gz'%(seed,h*1000,b))).write_bytes(gzip.compress(json.dumps(r,separators=(',',':')).encode(),mtime=0))
                print('done',j+1,seed,h,b,r['choice'],[round(r['arms'][g]['cost'],3) for g in ['skip','maintain']],flush=True)
    (out/'COMPLETE').write_text('45\n')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    main(Path(sys.argv[1]),Path(sys.argv[2]))
