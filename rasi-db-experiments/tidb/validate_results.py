"""Recompute the second-cohort statistics and check the decision trail & trace data."""
import csv,json,sys,random
from pathlib import Path
from statistics import median
from engine import WEIGHTS,queries,names,regressed
from run import bad,loss
from validation import records,get,SEEDS,HOT


def require(ok,msg):
    if not ok:
        raise ValueError(msg)


def check_measurement(m,stage,n,reps,expected):
    require(m['sql']==queries(stage,n),'parameter partition')
    require(set(m['ms'])==set(WEIGHTS) and set(m['plans'])==set(WEIGHTS),'missing template')
    require(m['checksums']==expected,'checksum mismatch')
    for q,vs in m['ms'].items():
        require(len(vs)==reps and min(vs)>0 and m['med'][q]==median(vs),'timings')


def audit(root):
    require((root/'COMPLETE').is_file(),'incomplete experiment')
    design=json.loads((root/'design.json').read_text('utf8'))
    if not design['smoke']:
        require(design['seeds']==SEEDS and design['hot']==HOT and
               (design['n'],design['cal'],design['reps'])==(120000,9,21),'unexpected design')
    pairs=[(s,p) for s in design['seeds'] for p in design['hot']]
    random.Random(8327).shuffle(pairs)
    require(len(list(root.glob('run_*.json')))==len(pairs),'case count')
    data=[]
    table=[]
    n=design['n']
    for s,p in pairs:
        r=json.loads((root/f'run_{s}_{p}.json').read_text('utf8'))
        require((r['seed'],r['hot'],r['n'],r['weights'],r['engine'])==
                (s,p,n,WEIGHTS,design['engine']),'unexpected case')
        sqlite=r['engine']=='sqlite'
        require(set(r['mapping'])==set('ADEFHJ' if sqlite else 'ACDEFHJV'),'missing groups')
        require(set(r['physical'])==set(r['mapping'].values()),'missing physical sets')
        require(r['physical_order']==list(r['physical']),'physical order')
        require(get(r,'A')['indexes']==[],'primary key baseline')
        for label in ['D','F']:
            step=r[label]
            require(get(r,label)['indexes']==step['indexes'],'incorrect sample mapping')
            for m in [step['baseline']]+[i['measurement'] for i in step['steps'] if 'measurement' in i]:
                check_measurement(m,0,n,design['cal'],step['baseline']['checksums'])
        a=r['D']['baseline']
        d=r['D']['steps'][-1]['measurement'] if r['D']['indexes'] else a
        h=r['sample_policy']
        require(h['sample_alarm']==bad(a,d),'sample alarm')
        alt=h['option']
        change=False
        if alt is not None:
            check_measurement(alt,0,n,design['cal'],a['checksums'])
            require('i_shop' in d['indexes'] and set(alt['indexes'])==set(d['indexes'])-{'i_shop'}|{'i_cover'},'invalid cover')
            flags=set(bad(a,alt))
            initial=set(bad(a,d))
            change=flags.issubset(initial) and (len(flags)<len(initial) or loss(alt)<=loss(d)*.90)
        require(change==h['H'],'H decision')
        require(h['J']==(change and any('i_shop' in names(d['plans'][q]) for q in bad(a,d))),'J decision')
        for label in ['H','J']:
            require(get(r,label)['indexes']==(alt if h[label] else d)['indexes'],'policy mapping')
        c=r['calibration']
        require(c['alarm']==bad(c['baseline'],c['options']['keep']),'calibration alarm')
        require(c['options']['keep']['indexes']==r['D']['indexes'],'wrong full calibration input')
        for m in [c['baseline'],*list(c['options'].values())]:
            check_measurement(m,1,n,design['cal'],c['baseline']['checksums'])
        for k in (['E'] if sqlite else ['E','V']):
            require(get(r,k)['indexes']==c['options'][c['chosen'][k]]['indexes'],'feedback mapping')
        for key,m in r['physical'].items():
            require(key==('|'.join(sorted(m['indexes'])) or 'pk') and len(m['indexes'])<=4,'wrong key')
            check_measurement(m,2,n,design['reps'],r['reference'])
            for q in WEIGHTS:
                if sqlite:
                    t=m['trace'][q]
                    require(t['checksum']==r['reference'][q] and t['runs']==1,'trace checksum or runs')
                    require(t['vm_steps']>0 and t['autoindex_rows']==0,'native stats')
                    require([e[0] for e in t['events']]==['stmt','profile_ns'],'missing profile')
                    require(t['events'][1][1]>=0 and min(t['hits'],t['misses'])>=0,'invalid trace')
                else:
                    require(m['diagnostics'][q]['actual'] and m['diagnostics'][q]['trace'],'TiDB trace')
        data.append(r)
        table.extend(records(r))
    with (root/'summary.csv').open(encoding='utf8') as f:
        require(list(csv.DictReader(f))==[{k:str(v) for k,v in row.items()} for row in table],'CSV mismatch')
    count=sum(len(r['physical']) for r in data)
    print('AUDIT PASS cases',len(data),'logical rows',len(table),'physical configurations',count,
          'timed queries',count*design['reps']*6,'traced templates',count*6)
    return data


def analyze(data):
    def med(group,fn):
        return median(fn(x) for x in group)
    def flag(r):
        return 'Q2' in bad(get(r,'A'),get(r,'D'))
    for p in sorted(set(r['hot'] for r in data)):
        g=sorted([r for r in data if r['hot']==p],key=lambda x:x['seed'])
        print('\nHOT',p,'n',len(g),'D Q2 test alarms',sum(map(flag,g)))
        print('sample Q2 alerts',sum('Q2' in r['sample_policy']['sample_alarm'] for r in g),
              'calibration Q2 alerts',sum('Q2' in r['calibration']['alarm'] for r in g))
        print('group   L_ms   Q2_ms   flags(Q2/any)   cover_count   same_as_F   median_MiB   median_tuning_s')
        for k in sorted(g[0]['mapping']):
            ms=[get(r,k) for r in g]
            alarms=[bad(get(r,'A'),get(r,k)) for r in g]
            cost=[x['tuning_s'] for r in g for x in records(r) if x['group']==k and x['tuning_s']!='']
            print(k,round(med(ms,loss),4),round(med(ms,lambda x:x['med']['Q2']),4),
                str(sum('Q2' in f for f in alarms))+'/'+str(sum(bool(f) for f in alarms)),
                sum('i_cover' in m['indexes'] for m in ms),
                sum(r['mapping'][k]==r['mapping']['F'] for r in g),
                round(med(ms,lambda x:x['actual_index_bytes'])/2**20,3) if 'actual_index_bytes' in ms[0] else 'NA',
                round(median(cost),4) if cost else 'NA')
        if g[0]['engine']=='sqlite':
            print('trace    q    scan   VM   hits  misses  touches  PROFILE_ms')
            for k in 'ADFH':
                for q in ['Q2','Q4']:
                    t=[get(r,k)['trace'][q] for r in g]
                    print(k,q,*[median(x[v] for x in t) for v in ['fullscan_steps','vm_steps','hits','misses']],
                          median(x['hits']+x['misses'] for x in t),median(x['events'][1][1] for x in t)/1e6)
        for k in 'EH':
            print(k,'paired L vs D reduction %',[round(100*(1-loss(get(r,k))/loss(get(r,'D'))),2) for r in g])
    for source in ['sample','full']:
        pred=[('Q2' in (r['sample_policy']['sample_alarm'] if source=='sample' else r['calibration']['alarm'])) for r in data]
        truth=list(map(flag,data))
        print(source,'D Q2 TP FP FN TN',*[sum((a,b)==pair for a,b in zip(pred,truth))
              for pair in [(1,1),(1,0),(0,1),(0,0)]])
    for k in sorted(data[0]['mapping']):
        print(k,'same as F',sum(r['mapping'][k]==r['mapping']['F'] for r in data),
              'same as D',sum(r['mapping'][k]==r['mapping']['D'] for r in data),
              'Q2 slower',sum('Q2' in bad(get(r,'A'),get(r,k)) for r in data),
              'any slower',sum(bool(bad(get(r,'A'),get(r,k))) for r in data))
    costs={k:[x['tuning_s'] for r in data for x in records(r) if x['group']==k] for k in 'DEFH'}
    print('median tuning seconds',[(k,round(median(v),4)) for k,v in costs.items()])
    print('paired H vs E tuning reduction %',round(median(100*(1-a/b) for a,b in zip(costs['H'],costs['E'])),2))
    if data[0]['engine']=='tidb':
        print('E vs V different',sum(r['mapping']['E']!=r['mapping']['V'] for r in data))
        for r in data:
            print(r['seed'],r['hot'],r['calibration']['qpr'])


if __name__=='__main__':
    analyze(audit(Path(sys.argv[1])))
