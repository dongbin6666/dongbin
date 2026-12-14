"""Descriptive statistics used by the paper. python -B summary.py [analysis-directory]"""
from pathlib import Path
import sys,csv,math
from statistics import median as med
from collections import Counter
def read(folder,k):
    with (folder/(k+'.csv')).open(encoding='utf8') as f:return list(csv.DictReader(f))
def pmed(data,field):return med(float(v[field]) for v in data)
def rnd(x,n=3):return f'{x:.{n}f}'
def groupby(data,g):return {(r['seed'],r['hot']):r for r in data if r['group']==g}
def pairs(data,k,ref,col='L'):
    x=groupby(data,k);r=groupby(data,ref)
    assert set(x)==set(r)
    return [100*(1-float(x[key][col])/float(r[key][col])) for key in sorted(x)]
def part(data,cohort):
    return [x for x in data if x['stage']==('fixed' if cohort=='fixed' else 'rotating') and (cohort in ['fixed','all'] or (int(x['seed'])<100)==(cohort=='main'))]
def combine(rows):
    out=[]
    for (g,seed,hot) in sorted(set((r['group'],r['seed'],r['hot']) for r in rows)):
        a=[r for r in rows if r['group']==g and r['seed']==seed and r['hot']==hot]
        out.append({'seed':seed,'hot':hot,'group':g,**{k:pmed(a,k) for k in ['update_commit','read20','total','wal_bytes']}})
    return out
def report(folder):
    latency=read(folder,'latency');dec=read(folder,'decisions');pl=read(folder,'plans')
    for k in ['D','E','reason','alarms','P','R']:print(k,Counter(r[k] for r in dec))
    for co in ['fixed','main','hold','all']:
        b=part(latency,co)
        print(co,'group N L p95 Q1 Q2 Q3 Q4 Q5 Q6 MiB build_ms reg P_faster/equal median_paired_P_gain%')
        for g in 'ABDEVNMKWTUXPR':
            a=list(groupby(b,g).values());ps=pairs(b,'P',g)
            print(g,len(a),*[rnd(pmed(a,k)) for k in ['L','p95','Q1','Q2','Q3','Q4','Q5','Q6']],rnd(pmed(a,'size_bytes')/2**20,2),rnd(pmed(a,'build_ms'),1),
                sum(bool(x['bad']) for x in a),sum(i>0 for i in ps),sum(i==0 for i in ps),rnd(med(ps),2))
        for target,ref,col in [('E','D','L'),('T','U','Q4'),('M','N','Q4'),('X','T','Q2'),('T','W','Q6'),('T','W','Q4'),('T','W','L'),('P','X','L'),('X','A','L'),('X','B','L'),('X','D','L')]:
            v=pairs(b,target,ref,col)
            print(target,ref,col,*[rnd(f(v),2) for f in [med,min,max]],sum(i>0 for i in v),sum(i==0 for i in v))
    b=part(latency,'hold')
    print('holdout by hot: L by group, Q2 by group, P choices')
    for h in sorted(set(x['hot'] for x in b),key=float):
        a=[x for x in b if x['hot']==h]
        print(h,*[(g,rnd(pmed(groupby(a,g).values(),'L')),rnd(pmed(groupby(a,g).values(),'Q2'))) for g in 'ADMTXP'],Counter(x['P'] for x in dec if x['hot']==h and int(x['seed'])>=100))
    print('Plan traces (holdout, rotating j31):')
    for q,groups in [('Q2','ANMTX'),('Q3','AUT'),('Q4','ADNUMTWX'),('Q6','ADWTX')]:
        for g in groups:
            a=[x for x in part(pl,'hold') if x['query']==q and g in x['groups'].split('|')]
            print(g,q,Counter((x['scans'],x['join'],x['sorts']) for x in a),rnd(pmed(a,'duration')),pmed(a,'shared_hit'),pmed(a,'shared_read'))
    print('Write test, 9 batches per seed and skew, medians first within then across cases')
    wr=combine(read(folder,'writes'))
    for h in ['all','0.001','0.3','0.75']:
        z=[x for x in wr if h=='all' or x['hot']==h]
        for g in 'NTX':
            a=list(groupby(z,g).values());keys=['update_commit','read20','total','wal_bytes']
            print(h,g,*[rnd(pmed(a,k)) for k in keys],'vs N',[rnd(med(pairs(z,g,'N',k)),2) for k in keys])
    vis=read(folder,'visibility')
    print('HOT',Counter((x['group'],x['hot_updates']) for x in vis if x['phase']=='clean' and x['query']=='Q2'))
    for q in ['Q2','Q4']:
        print('visibility: query / skew / config / ms, heap fetches, scan paths [before,dirty,vacuum], vacuum ms, dirty->vacuum paired reduction, sequential payback')
        for h in ['0.001','0.3','0.75']:
            for g in 'NTX':
                d=[x for x in vis if x['query']==q and x['hot']==h and x['group']==g]
                a,b,c=[[x for x in d if x['phase']==s] for s in ['clean','dirty','vacuum']]
                assert [x['seed'] for x in b]==[x['seed'] for x in c]
                speed=[100*(1-float(y['ms'])/float(x['ms'])) for x,y in zip(b,c)]
                pay=[math.ceil(float(x['vacuum_ms'])/(float(x['ms'])-float(y['ms']))) if float(x['ms'])>float(y['ms']) else math.inf for x,y in zip(b,c)]
                print(q,h,g,*[rnd(pmed(v,'ms')) for v in [a,b,c]],'heap',[pmed(v,'heap_fetches') if all(x['heap_fetches'] for x in v) else '-' for v in [a,b,c]],'vac_ms',rnd(pmed(c,'vacuum_ms')),'drop',rnd(med(speed),2),'pay',pay,'plans',dict(Counter(x['scans'] for x in d)))
if __name__=='__main__':report(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent/'results'/'analysis')
