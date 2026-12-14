"""Decision rules on calibration measurements only. Values are milliseconds."""
from statistics import median
from workload import WEIGHTS,regressed
CAT={
 'b':('orders','(buyer_id)'), 'bt':('orders','(buyer_id,tick)'),
 'bi':('orders','(buyer_id,tick) INCLUDE (amount)'), 's':('orders','(shop_id)'),
 'si':('orders','(shop_id) INCLUDE (amount)'), 'sk':('orders','(shop_id,amount)'),
 'f':('orders','(state_id)'), 'ft':('orders','(state_id,tick)'),
 'd':('orders','(tick)'), 't':('orders','(tick DESC,id DESC)'),
 'z':('buyers','(zone_id)')}
PRIMARY='b bt s f ft d z'.split()
STATIC={'A':'','B':'b s f z','N':'s bt ft t','M':'s bi ft t','K':'s bi ft z','W':'si bi ft z',
        'T':'si bi ft t','U':'si bt ft t','X':'sk bi ft t'}
POOL='AEKWTX'
def key(names):
    return '+'.join(sorted(set(names))) or 'pk'
def idx(k):return [] if k=='pk' else k.split('+')
def summary(ms):return {q:median(ms[q]) for q in WEIGHTS}
def L(m):return sum(m[q]*w for q,w in WEIGHTS.items())/sum(WEIGHTS.values())
def bad(b,m):return [q for q in WEIGHTS if regressed(b[q],m[q])]
def choose(cal,mp):
    base=cal[mp['A']]
    scores={}
    for g in POOL:
        x=cal[mp[g]]
        excess=max([0]+[x[q]-max(1.10*base[q],base[q]+.2) for q in WEIGHTS])
        scores[g]={'phi':L(x)+excess,'bad':bad(base,x),'L':L(x)}
    def win(label,eligible):
        best=min(eligible,key=lambda g:(scores[g][label],len(idx(mp[g]))))
        return best if scores[best][label]<.97*L(base) else 'A'
    return dict(scores=scores,P=win('phi',POOL),R=win('L',[g for g in POOL if not scores[g]['bad']]))
def nodes(p):
    yield p
    for a in p.get('Plans',[]):yield from nodes(a)
def used(p):
    return sorted({n['Index Name'][3:] for n in nodes(p) if n.get('Index Name','').startswith('ix_')})
def screen(keys,plans,ref=None,trial=None):
    uses={q:used(p) for q,p in plans.items()}
    active=set(keys); keep=active.intersection(set().union(*uses.values()))
    if keep!=active:return {'next':key(keep),'unused':sorted(active-keep)}
    if trial is None:return None
    gains={k:sum(w*(ref[q]-trial[q]) for q,w in WEIGHTS.items() if k in uses[q]) for k in sorted(active)}
    ok=[k for k in active if gains[k]>0 and any(k in uses[q] and trial[q]<=.9*ref[q] for q in WEIGHTS)]
    return {'next':key(sorted(ok,key=lambda k:(-gains[k],k))[:4]),'gains':gains}
def join(p):
    return next((n for n in nodes(p) if n['Node Type'] in ('Hash Join','Merge Join','Nested Loop')),None)
def qpr(p0,p1,b):
    """Two-table Q4 only. NLJ inner scans may be parameterized, so cardinalities come from the base plan."""
    a,d=join(p0),join(p1)
    def emit(state,flag=None,**extra):
        return dict(state=state,risk=flag,before=a['Node Type'] if a else None,
                    after=d['Node Type'] if d else None,**extra)
    if not a or not d:return emit('unknown')
    if d['Node Type']!='Nested Loop' or a['Node Type']=='Nested Loop':return emit('no_switch',False)
    if d['Total Cost']/p1['Total Cost']<=.1 or sum(x<=b['Q4'] for x in b.values())/len(b)<=.1:return emit('gate',False)
    def side(x):
        rel={n['Relation Name'] for n in nodes(x) if 'Relation Name' in n}
        return next(iter(rel)) if len(rel)==1 else None
    children={side(x):x for x in a['Plans']}
    if sorted(str(x) for x in children)!=['buyers','orders'] or set(map(side,d['Plans']))!=set(children):return emit('unknown')
    if any(x['Plan Rows']<=0 or x['Actual Loops']<=0 for x in children.values()):return emit('unknown')
    f={k:max(1,v['Actual Rows']/v['Plan Rows']) for k,v in children.items()}
    fac=f['buyers']*f['orders']-1
    base=a['Total Cost']-sum(v['Total Cost'] for v in a['Plans'])
    # NLJ inner total cost is per probe. Include it with the join residual as in the recosting rule.
    candidate=d['Total Cost']-d['Plans'][0]['Total Cost']
    if min(base,candidate)<-.01:return emit('unknown')
    x=p0['Total Cost']+max(0,base)*fac;y=p1['Total Cost']+max(0,candidate)*fac
    return emit('recosted',fac>0 and y>x,factors=f,adjusted=[x,y])
def alternatives(d,cal,plans,risk):
    alarms=bad(cal['pk'],cal[d]); groups={}
    for label in ('E','V'):
        watch=set(alarms)
        if label=='E' and risk['risk']:watch.add('Q4')
        opts=[d]+(['pk'] if alarms else [])
        for k in sorted(set().union(*(used(plans[q]) for q in watch)).intersection(idx(d))):
            drop=set(idx(d))-{k}
            opts.append(key(drop))
            if k=='s':opts.append(key(drop|{'si'}))
        groups[label]=list(dict.fromkeys(opts))
    return groups
def repair(d,cal,opts):
    def obj(k):return (len(bad(cal['pk'],cal[k])),L(cal[k]),len(idx(k)))
    best=min(opts,key=obj)
    if obj(best)[0]==obj(d)[0] and L(cal[best])>=.97*L(cal[d]):return d
    return best
