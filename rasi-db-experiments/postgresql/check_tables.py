"""Check the measured rows of Tables IV-IX against the shipped LaTeX source."""
import re, sys, math
from statistics import median
from pathlib import Path
from summary import read, pmed, part, combine, pairs
root=Path(__file__).resolve().parent

def check(base):
    s=(root/'paper/RASI_PostgreSQL.tex').read_text(encoding='utf-8')
    def rows(k):
        t=s.split(r'\label{tab:'+k+'}',1)[1].split(r'\end{tabular*}',1)[0]
        t=t.split(r'\midrule',1)[1].split(r'\bottomrule',1)[0]
        return [[e.strip() for e in row.replace(r'\,','').replace(r'\%','%').strip().split('&')]
                for row in t.strip().split('\\\\') if row.strip()]
    def ds(data,*names):
        return [format(pmed(data,k),'.3f') for k in names]
    a=read(base,'latency')
    def group(d,g):
        return [r for r in d if r['group']==g]
    def filt(d,**kw):
        return [r for r in d if all(r[k]==v for k,v in kw.items())]
    for g,*v in rows('main'):
        t=[x for co in ('fixed','main') for x in ds(group(part(a,co),g),'L','Q4','Q6')]
        assert t==v,(g,t,v)
    hold=part(a,'hold')
    for label,*v in rows('val'):
        for g in label.split('/'):
            sub=group(hold,g)
            t=ds(sub,'L','p95','Q2','Q4','Q6')+[format(pmed(sub,'size_bytes')/2**20,'.2f')]
            assert t==v,(g,t,v)
    wr=combine(read(base,'writes'))
    for g,*v in rows('write'):
        sub=group(wr,g)
        t=ds(sub,'update_commit','read20','total')+[format(pmed(sub,'wal_bytes'),'.0f')]
        assert t==v,(g,t,v)
    vis=filt(read(base,'visibility'),group='X',query='Q2')
    def q(h,phase):return sorted(filt(vis,hot=h,phase=phase),key=lambda r:r['seed'])
    hot={'0.1%':'0.001','30%':'0.3','75%':'0.75'}
    for p,*v in rows('heap'):
        h=hot[p]
        t=[ds(q(h,phase),'ms')[0] for phase in ['clean','dirty','vacuum']]+[format(pmed(q(h,'dirty'),'heap_fetches'),'.0f')]
        assert t==v,(p,t,v)
        assert all(float(r['heap_fetches'])==0 for phase in ['clean','vacuum'] for r in q(h,phase))
    for p,c,d,n,when in rows('rule'):
        h=hot[p]
        cost=pmed(q(h,'dirty'),'vacuum_ms')
        gap=median(float(x['ms'])-float(y['ms']) for x,y in zip(q(h,'dirty'),q(h,'vacuum')))
        assert [format(cost,'.3f'),format(gap,'.3f'),str(math.floor(cost/gap)+1)]==[c,d,n]
        assert list(map(int,re.findall(r'\d+',when)))==[b for b in [1,4,16] if b*gap>cost]
    bd=read(base,'boundary')
    for p,b,skip,maintain,action,agree in rows('border'):
        sub=filt(bd,hot=hot[p],b=b)
        assert ds(sub,'skip','maintain')==[skip,maintain]
        assert len(sub)==5 and all(r['choice']=={'跳过':'skip','维护':'maintain'}[action] for r in sub)
        assert str(sum(r['selected']==r['oracle'] for r in sub))+'/5'==agree
    for data,g,ref,k,expected in [(hold,'P','D','L',76.58),(hold,'P','X','L',0.0),(hold,'T','U','Q4',87.26),
         (hold,'X','T','Q2',20.12),(hold,'T','W','Q6',99.41),(filt(wr,hot='0.75'),'X','N','total',-11.86)]:
        assert round(median(pairs(data,g,ref,k)),2)==expected
        if expected: assert format(abs(expected),'.2f')+r'\%' in s
    for name,n,correct in [('maintenance',45,45),('boundary',20,14)]:
        d=read(base,name)
        assert len(d)==n and sum(r['selected']==r['oracle'] for r in d)==correct
        sums={k:sum(float(r[k]) for r in d) for k in ('skip','maintain','selected')}
        for k in ('skip','maintain'):
            percent=100*(1-sums['selected']/sums[k])
            assert format(percent,'.2f')+r'\%' in s
        assert all(format(v,'.3f') in s.replace(r'\,','') for v in sums.values())
    print('PASS Tables IV-IX, paired results, cohort sizes and cumulative times')

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Use Python without -O')
    check(Path(sys.argv[1]) if len(sys.argv)>1 else root/'results/analysis')
