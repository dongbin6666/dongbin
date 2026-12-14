"""Check and summarize the last cohort, including measured maintenance in endpoint costs."""
from audit import *
from decision import fit,decide,cases
def stress_cases():
    from random import Random
    keys=[(seed,h,b) for seed in range(401,406) for h,bs in [(.3,[5,6]),(.75,[2,3])] for b in bs]
    Random(10214).shuffle(keys)
    return keys
def evaluate(root,out,stress=False):
    h=root/('boundary' if stress else 'holdback')
    sequence=stress_cases() if stress else cases()
    lock=json.loads((h/'locked.json').read_text())
    assert lock==fit(root/'visibility')
    assert int((h/'COMPLETE').read_text())==len(sequence) and (h/'STOPPED').is_file()
    cfg=json.loads((h/'protocol.json').read_text())
    for name,sha in cfg['code'].items():assert hashlib.sha256((P/name).read_bytes()).hexdigest()==sha
    assert list(map(tuple,cfg['cases']))==sequence
    results=[];seen=[];unique={};arms_count=0;reads=0
    for f in sorted(h.glob('run*.json.gz')):
        r=read(f);seed,hot,b=r['seed'],r['hot'],r['reads'];seen.append((seed,hot,b))
        assert r['choice']==decide(lock,hot,b) and sorted(r['order'])==['maintain','skip']
        assert len(r['ids'])==9 and all(len(x)==len(set(x))==1000 for x in r['ids'])
        if (seed,hot) not in unique:
            _,o=data(120000,hot,seed)
            increments=Counter(i for batch in r['ids'] for i in batch)
            amount=sum(a+increments[i] for i,s,u,l,t,a in o if s==1 and a+increments[i]>=400+67*61)
            unique[(seed,hot)]=(r['ids'],canonical([(amount or None,)]))
        ids,checksum=unique[seed,hot]
        assert ids==r['ids']
        result=dict(seed=seed,hot=hot,b=b,choice=r['choice'],first=r['order'][0])
        for name in ['maintain','skip']:
            a=r['arms'][name]
            assert a['hashes']==[checksum]*b and b==len(a['ms']) and min(a['ms'])>0
            assert (a['vacuum']>0)==(name=='maintain') and a['cost']==a['vacuum']+sum(a['ms'])
            result[name]=a['cost'];arms_count+=1;reads+=b
        result['vacuum']=r['arms']['maintain']['vacuum']
        result['selected']=result[r['choice']]
        result['oracle']=min(result['skip'],result['maintain'])
        results.append(result)
    assert sorted(seen)==sorted(sequence)
    dumpcsv(out/('boundary.csv' if stress else 'maintenance.csv'),results)
    print('PASS',arms_count,'arms',reads,'timed reads',len(results),'matched choices')
    print('Thresholds',lock['rules'])
    print('p reads | median skip, maintain, selected, vacuum | choice | agreement | paired saving vs skip, maintain (%)')
    for hot in sorted(set(x[1] for x in sequence)):
        for b in sorted(set(x[2] for x in sequence if x[1]==hot)):
            a=[x for x in results if x['hot']==hot and x['b']==b]
            print(hot,b,*[round(median(x[k] for x in a),3) for k in ['skip','maintain','selected','vacuum']],a[0]['choice'],
                  sum(x['selected']==x['oracle'] for x in a),
                  *[round(median(100*(1-x['selected']/x[k]) for x in a),2) for k in ('skip','maintain')])
    for k in ('skip','maintain','selected','oracle'):
        print(k,'sum',round(sum(x[k] for x in results),3),'mean',round(sum(x[k] for x in results)/len(results),3),
          'selected reduction over sum', round(100*(1-sum(x['selected'] for x in results)/sum(x[k] for x in results)),3),
          'win tie loss', [sum(fn(x['selected'],x[k]) for x in results) for fn in (float.__lt__,float.__eq__,float.__gt__)])
    print('agreement',sum(x['selected']==x['oracle'] for x in results))
    for seed in sorted(set(x[0] for x in sequence)):
        print(seed, [round(sum(x[k] for x in results if x['seed']==seed),3) for k in ['skip','maintain','selected']])
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    evaluate(Path(sys.argv[1]),Path(sys.argv[2]))
    evaluate(Path(sys.argv[1]),Path(sys.argv[2]),True)
