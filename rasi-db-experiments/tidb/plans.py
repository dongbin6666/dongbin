"""A deliberately narrow TiDB adapter for Wu et al., PACMMOD 3(6), Algorithms 1-5.
Only two-table joins with identifiable access paths. Missing evidence -> unknown.
No server calls or SQL construction in this module.
"""
import math
import re


def _float(v):
    try:
        x = float(v)
        return x if math.isfinite(x) and x >= 0 else None
    except (TypeError, ValueError):
        return None


def tree(rows):
    # EXPLAIN and EXPLAIN ANALYZE differ in columns and node numbers.
    roots, stack = [], []
    for raw in rows:
        d = {k.lower().replace(' ', ''): v for k, v in raw.items()}
        label = str(d.get('id',''))
        m = re.search(r'([a-zA-Z]+)(?:_\d+)?(?:\((Build|Probe)\))?',label)
        if not m:
            continue
        depth = (m.start()+1)//2
        tab = re.search(r'\btable:\s*([\w.]+)',str(d.get('accessobject','')),re.I)
        n = dict(op=m.group(1), est=_float(d.get('estrows')),
                 cost=_float(d.get('estcost')), act=_float(d.get('actrows')),
                 table=tab.group(1).split('.')[-1].lower() if tab else None,
                 role=m.group(2), children=[])
        while stack and stack[-1][0] >= depth:
            stack.pop()
        if not stack:
            roots.append(n)
        else:
            stack[-1][1]['children'].append(n)
        stack.append((depth,n))
    return roots[0] if len(roots)==1 else None


def walk(root):
    if root:
        yield root
        for c in root['children']:
            yield from walk(c)


NLJ={'IndexJoin','IndexHashJoin','IndexMergeJoin'}
JOINS=NLJ | {'HashJoin','MergeJoin'}


def join_profile(rows):
    root=tree(rows)
    joins=[n for n in walk(root) if n['op'] in JOINS]
    if not root or len(joins)!=1 or len(joins[0]['children'])!=2:
        return None
    join=joins[0]
    sides={}
    for child in join['children']:
        names={n['table'] for n in walk(child) if n['table']}
        if len(names)!=1:
            return None
        sides[names.pop()]=child
    if len(sides)!=2:
        return None
    return root,join,sides


def qpr(before, runtime, after, percentile, local=.1, global_=.1):
    """Conservative project adaptation. Cost units are estimates, never measured time."""
    def out(flag,reason,**kw):
        return dict(risk=flag, reason=reason, **kw)
    a=join_profile(after)
    if not a:
        return out(None,'no_supported_join')
    if a[1]['op'] not in NLJ:
        return out(False,'no_new_index_join')
    b,r=join_profile(before),join_profile(runtime)
    if not b or not r or not (a[2].keys()==b[2].keys()==r[2].keys()):
        return out(None,'unmatched_tables')
    if b[1]['op']!=r[1]['op']:
        return out(None,'baseline_plan_changed')
    if b[1]['op'] in NLJ:
        return out(None,'already_index_join')
    if not a[0]['cost'] or a[1]['cost'] is None:
        return out(None,'missing_cost')
    if a[1]['cost']/a[0]['cost']<=local or percentile<=global_:
        return out(False,'below_expense_gate')
    # Only Q4 (same single-table predicates, join key and output) is eligible.
    def recost(x):
        root,j,s=x
        f={}
        for t,c in s.items():
            # Match to baseline sides using table identity for the fixed Q4 template.
            # A probe's estimated rows are not a comparable baseline cardinality.
            if not b[2][t]['est'] or r[2][t]['act'] is None or c['cost'] is None:
                return None
            f[t]=max(1.,r[2][t]['act']/b[2][t]['est'])
        if j['cost'] is None or not root['cost']:
            return None
        residual=j['cost']-sum(c['cost'] for c in s.values())
        if residual < -1e-5 or root['cost']+1e-5<j['cost']:
            return None
        inner=0.
        if j['op'] in NLJ:
            probes=[c for c in s.values() if c['role']=='Probe']
            if len(probes)!=1:
                return None
            inner=probes[0]['cost']
        new=root['cost']+(math.prod(f.values())-1)*(max(0.,residual)+inner)
        return new,f
    x,y=recost(b),recost(a)
    if x is None or y is None:
        return out(None,'missing_or_nonadditive_cost')
    flag=max(y[1].values())>1 and y[0]>x[0]
    return out(flag,'recosted',before=x[0],after=y[0],factors=y[1],base_factors=x[1])
