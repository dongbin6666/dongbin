"""Offline checks, raw -> CSV. Only Python 3.12 standard library needed."""
import bisect,csv,gzip,hashlib,json,math,re,sys
from pathlib import Path
from collections import Counter,defaultdict
from itertools import product
from policy import *
from workload import data,canonical,queries,rotation
P=Path(__file__).resolve().parent
def read(path):
    return json.loads(gzip.decompress(path.read_bytes()))
def dumpcsv(path,rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]),lineterminator='\n')
        w.writeheader();w.writerows(rows)
def quant(values):
    expanded=sorted(t for q,w in WEIGHTS.items() for t in values[q] for _ in range(w))
    return expanded[math.ceil(.95*len(expanded))-1]
def aggregate(b,o):
    byshop=defaultdict(int);byzone=defaultdict(int);bybuyer=defaultdict(list);byflag=defaultdict(list);hot=[]
    for i,s,u,f,t,a in o:
        byshop[s]+=a;byzone[b[u-1][1]]+=a;bybuyer[u].append((t,a));byflag[f].append(t)
        if s==1:hot.append(a)
    hot.sort()
    sums=[0]
    for a in hot:sums.append(sums[-1]+a)
    def expected(qs):
        def nums(k):return list(map(int,re.findall(r'\d+',qs[k])))
        h=nums('Q2')[-1];buyer,low=nums('Q3');flag,bound=nums('Q5')
        u=nums('Q6')[0]
        amounts=[a for t,a in bybuyer.get(buyer,[]) if t>=low]
        vals=[byshop.get(nums('Q1')[0]),sums[-1]-sums[bisect.bisect_left(hot,h)] or None,
              sum(amounts) if amounts else None,byzone.get(nums('Q4')[0]),len(byflag[flag])-bisect.bisect_left(byflag[flag],bound)]
        return {**{f'Q{i}':canonical([(v,)]) for i,v in enumerate(vals,1)},'Q6':canonical([(t,t) for t in range(u-1,u-31,-1)])}
    return expected
def confirm(m,n,oracle=None):
    assert len(m['order'])==n
    todo=set(product(m['ms'],WEIGHTS))
    assert all(len(row)==len(todo) and set(map(tuple,row))==todo for row in m['order'])
    for k,v in m['ms'].items():
        assert summary(v)==m['med'][k] and set(v)==set(WEIGHTS)
        for q in WEIGHTS:
            h=m['hash'][k][q]
            assert len(v[q])==len(h)==n and all(math.isfinite(x) and x>0 for x in v[q])
            assert h==next(iter(m['hash'].values()))[q]
            if oracle is not None: assert h==[x[q] for x in oracle],(k,q)
def details(d):
    p=d['plan'];nl=list(nodes(p))
    assert d['duration_ms']>=0 and 'Actual Rows' in p and 'Shared Hit Blocks' in p
    def desc(n):return n['Node Type']+(':'+n['Index Name'] if n.get('Index Name') else '')
    h=[n['Heap Fetches'] for n in nl if 'Heap Fetches' in n]
    return dict(path=' > '.join(map(desc,nl)),duration=d['duration_ms'],shared_hit=p['Shared Hit Blocks'],
            shared_read=p['Shared Read Blocks'],heap_fetches=sum(h) if h else '',scans='|'.join(desc(n) for n in nl if 'Scan' in n['Node Type']),
            sorts='|'.join(n.get('Sort Method',n['Node Type']) for n in nl if 'Sort' in n['Node Type']),
            join=join(p)['Node Type'] if join(p) else '',rows_out=p['Actual Rows'],indices='|'.join(used(p)))
def traceok(d,expected):
    assert d['digest']==expected
    return details(d)
def audit_case(r,rows,plans,decs,writes,counts):
    mp=r['mapping'];seed=r['seed'];h=r['hot'];case={'seed':seed,'hot':h}
    b,o=data(120000,h,seed);oracle=aggregate(b,o)
    assert r['n_hot']==sum(x[1]==1 for x in o)
    sc=r['sample'];d=key(PRIMARY);confirm(sc['baseline'],9)
    for st in sc['steps']:
        assert st['key']==d
        if 'trial' in st:
            confirm(st['trial'],9)
            assert st['trial']['hash']==sc['baseline']['hash']
        x=screen(idx(d),st['plans'],sc['baseline']['med']['sample'],st['trial']['med']['sample'] if 'trial' in st else None)
        assert x==st['choice'];d=x['next']
    assert d==mp['D']==sc['D']
    rep=r['repair'];cal=rep['cal'];q1=oracle(queries(1,120000))
    confirm(cal,9,[q1]*9)
    for tab in rep['diagnostic'].values():
        counts['repair_traces']+=len(tab)
        for q,tr in tab.items():traceok(tr,q1[q])
    dd=rep['diagnostic'][d];risk=qpr(rep['diagnostic']['pk']['Q4']['plan'],dd['Q4']['plan'],cal['med']['pk'])
    assert risk==rep['risk']
    opts=alternatives(d,cal['med'],{q:t['plan'] for q,t in dd.items()},risk)
    assert opts==rep['choices']
    base=dict(cal['med'])
    if rep['extra']:
        confirm(rep['extra'],9,[q1]*9);base.update(rep['extra']['med'])
    for g in opts:assert mp[g]==repair(d,base,opts[g])
    for g,s in STATIC.items():assert mp[g]==key(s.split())
    rc=r['calibration'];confirm(rc,9,[oracle(rotation(j)) for j in range(1,10)])
    assert choose(rc['med'],mp)==r['select']
    for g in 'PR':assert mp[g]==mp[r['select'][g]]
    decs.append(dict(**case,D=d,E=mp['E'],V=mp['V'],risk=risk['risk'],reason=risk['state'],before=risk['before'],after=risk['after'],
                     alarms='|'.join(bad(base['pk'],base[d])),P=r['select']['P'],R=r['select']['R']))
    for stage in ['fixed','rotating']:
        if stage not in r:continue
        test=r[stage]
        expect=[oracle(queries(2,120000))]*21 if stage=='fixed' else [oracle(rotation(j)) for j in range(10,31)]
        confirm(test,21,expect)
        assert set(test['ms'])==set(mp.values())==set(test['trace'])
        tr_exp=expect[0] if stage=='fixed' else oracle(rotation(31))
        counts[stage+'_replays']+=len(test['ms'])
        counts[stage+'_reads']+=len(test['ms'])*126
        for k,tr in test['trace'].items():
            assert set(tr)==set(WEIGHTS)
            for q,dia in tr.items():
                counts[stage+'_traces']+=1
                plans.append(dict(**case,stage=stage,physical=k,groups='|'.join(g for g,x in mp.items() if x==k),query=q,**traceok(dia,tr_exp[q])))
        for label,k in mp.items():
            med=test['med'][k];bu=r['builds'][k]
            rows.append(dict(**case,stage=stage,group=label,physical=k,index_count=len(idx(k)),size_bytes=sum(bu['bytes'].values()),build_ms=bu['ms'],
                          L=L(med),p95=quant(test['ms'][k]),bad='|'.join(bad(test['med']['pk'],med)),**med))
    if 'write' not in r:return
    w=r['write'];assert len(w['batches'])==9
    m=[x[-1] for x in o]
    def sums():return [len(m),sum(m),sum(i*a for i,a in enumerate(m,1))]
    def verify_all(a):
        expected=sums()
        assert set(a)==set('NTX') and all(v==expected for v in a.values())
    verify_all(w['initial'])
    for j,ba in enumerate(w['batches']):
        assert len(ba['ids'])==len(set(ba['ids']))==1000 and Counter(ba['queries'])==WEIGHTS
        for i in ba['ids']:m[i-1]+=1
        verify_all(ba['check'])
        assert len({tuple(v[1] for v in a['reads']) for a in ba['results'].values()})==1
        for g,x in ba['results'].items():
            assert x['changed']==1000 and len(x['reads'])==20 and x['wal']>0
            counts['update_batches']+=1;counts['post_reads']+=20
            u=x['update']+x['commit'];v=sum(y[0] for y in x['reads'])
            writes.append(dict(**case,group=g,batch=j+1,update_commit=u,read20=v,total=u+v,wal_bytes=x['wal']))
    assert w['final']==canonical([(x,) for x in m])
    for s in ['clean','dirty','vacuum']:
        for g,tr in w[s]['plans'].items():
            assert set(tr)=={'Q2','Q3','Q4'}
            for q,dia in tr.items():
                counts['write_traces']+=1
                if s!='clean':assert dia['digest']==w['dirty']['plans'][g][q]['digest']
                details(dia)
def audit_visibility(r,rows,counts):
    seed=r['seed'];h=r['hot']
    b,o=data(120000,h,seed);expected=aggregate(b,o)(rotation(61));ids=Counter()
    assert len(r['batches'])==9
    for x in r['batches']:
        assert len(x['ids'])==len(set(x['ids']))==1000
        ids.update(x['ids'])
        assert set(x['updates'])==set('NTX') and min(x['updates'].values())>0
    revised=[(*a[:5],a[5]+ids[a[0]]) for a in o]
    assert r['final']==canonical([(a[5],) for a in revised])
    expected2=aggregate(b,revised)(rotation(61))
    for s in ('clean','dirty','vacuum'):
        block=r[s];ex=expected if s=='clean' else expected2
        assert len(block['schedule'])==15 and all(sorted(map(tuple,t))==sorted(product('NTX',['Q2','Q4'])) for t in block['schedule'])
        for g in 'NTX':
            upd,hot=r['counters'][g];assert upd==9000 and 0<=hot<=9000
            for q in ('Q2','Q4'):
                ms=block['ms'][g][q]
                assert len(ms)==15 and min(ms)>0 and block['hash'][g][q]==[ex[q]]*15
                counts['visibility_reads']+=15;counts['visibility_traces']+=1
                rows.append(dict(seed=seed,hot=h,phase=s,group=g,query=q,ms=median(ms),hot_updates=hot,updates=upd,
                     vacuum_ms=r['vacuum_ms'][g],catalog_pages=block['catalog'][g][0],catalog_visible=block['catalog'][g][1],
                     **traceok(block['trace'][g][q],ex[q])))
    counts['visibility_updates']+=27
def directory(folder):
    conf=json.loads((folder/'protocol.json').read_text())
    assert (folder/'STOPPED').is_file() and int((folder/'COMPLETE').read_text())==len(conf['cases'])
    for fname,sha in conf['code'].items():
        assert hashlib.sha256((P/fname).read_bytes()).hexdigest()==sha,'source differs: '+fname
    items=sorted(folder.glob('run_*.json.gz'));assert len(items)==len(conf['cases'])
    got=[]
    for f in items:
        r=read(f);got.append([r['seed'],r['hot']]);yield r
    assert sorted(got)==sorted(conf['cases'])
def process(root,out):
    root=Path(root);out=Path(out);out.mkdir(parents=True,exist_ok=False)
    rows=[];plans=[];decisions=[];writes=[];vis=[];counts=Counter()
    assert (root/'study'/'FINISHED').exists()
    for folder in sorted(x for x in (root/'study').glob('w*') if x.is_dir()):
        for r in directory(folder):audit_case(r,rows,plans,decisions,writes,counts)
    for r in directory(root/'visibility'):audit_visibility(r,vis,counts)
    main=list(product(range(41,44),[.001,.3,.75]))
    hold=list(product(range(101,106),[.001,.1,.3,.5,.75]))
    assert sorted((x['seed'],x['hot']) for x in decisions)==sorted(main+hold)
    assert sorted((x['seed'],x['hot']) for x in rows if x['stage']=='fixed' and x['group']=='A')==main
    assert len(vis)==270 and len(writes)==243 and len(rows)==43*14
    assert len(set((x['seed'],x['hot']) for x in vis))==15
    for file,items in [('latency',rows),('plans',plans),('decisions',decisions),('writes',writes),('visibility',vis)]:
        dumpcsv(out/(file+'.csv'),sorted(items,key=lambda a:(a['seed'],a['hot'])))
    print('PASS',json.dumps(counts,sort_keys=True))
    (out/'counts.json').write_text(json.dumps(counts,indent=2,sort_keys=True))
if __name__=='__main__':
    if not __debug__:raise RuntimeError('use Python without -O')
    process(*sys.argv[1:])
