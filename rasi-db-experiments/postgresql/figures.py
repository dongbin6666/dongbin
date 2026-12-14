"""Plots and the plan-pair diagram are derived from the archived PostgreSQL measurements."""
from drawing import *
import drawing as d
from summary import read,pmed,part
import json,gzip
base=P/'results'/'analysis'
def header(a,b,name,y):
    txt((a+b)/2,y,name,9.6);line(a,y-5,b,y-5,.58)
def method():
    start('protocol',504,145)
    for a,b,title in [(1,153,'(a)  采样与全量复核'),(174,328,'(b)  索引与算子对照'),(349,503,'(c)  更新后的维护选择')]:
        header(a,b,title,134)
    for x in (163.5,338.5):line(x,4,x,124,.36,.6,[1.7,2])
    for x,blocks in zip((3,176,351),[
         [('样本库筛选 D','2 万笔订单，7 项候选'),('全量校准 E / V','实测退化与连接风险消融'),('冻结索引配置','独立参数回放，按配置去重')],
         [('扩展候选 P / R','比较覆盖列、键列及列序'),('执行器动态追踪','连接、排序、缓冲区及堆访问'),('独立计时','9 个主场景与 25 个验证场景')],
         [('建立代价模型','15 个场景，更新前后及维护后'),('锁定读取次数阈值','以维护耗时和每次节省估计'),('配对测试','新种子，两条路径均实测')]]):
        for i,(name,desc) in enumerate(blocks):
            y=91-i*44
            box(x,y,150,30,name,desc,fill=.964 if i==2 else 1)
            if i<2:arrow(x+75,y,x+75,y-13)
    finish()
def plan():
    r=json.loads(gzip.decompress(next((P/'results/study').glob('w*/run_101_300.json.gz')).read_bytes()))
    q={g:r['rotating']['trace'][r['mapping'][g]]['Q4']['plan'] for g in 'UT'}
    start('join',506,145)
    for g,x,title in [('U',1,'(a)  U：买家与时间为键'),('T',259,'(b)  T：在同一索引附加金额列')]:
        header(x,x+246,title,134)
        root=q[g];j=root['Plans'][0];l,v=j['Plans']
        assert j['Node Type']==('Hash Join' if g=='U' else 'Nested Loop')
        box(x+54,90,138,30,j['Node Type'],f"输出 {j['Actual Rows']:,} 行",fill=.955)
        line(x+123,79,x+123,90)
        line(x+59,79,x+187,79)
        for a,node,label in [(x,l,'订单表顺序扫描' if g=='U' else '买家表顺序扫描'),(x+128,v,'买家筛选与哈希构建' if g=='U' else '订单表仅索引扫描')]:
            arrow(a+59,79,a+59,68)
            s=f"{node['Actual Rows']:,} 行，{node['Shared Hit Blocks']} 次命中" if node['Actual Loops']==1 else f"{node['Actual Loops']} 次探查，{node['Heap Fetches']} 次堆访问"
            box(a,36,118,32,label,s)
        line(x,26,x+246,26,.4,.6)
        txt(x+123,10,f"根节点累计 {root['Actual Total Time']:.3f} ms        共享缓冲命中 {root['Shared Hit Blocks']:,} 次",8.85)
    line(253,4,253,126,.37,.61,[2,2]);finish()
def dotlines():
    a=part(read(base,'latency'),'hold')
    start('skew',506,171)
    for x,field,groups,cap,title in [(29,'Q2','MTX',12,'(a)  热点商户查询 Q2（ms）'),(283,'L','WTX',2,'(b)  加权时延 L（ms）')]:
        width=211;b=32;t=131
        txt(x+width/2,159,title,9.6)
        ys=lambda n:b+n/cap*(t-b)
        for i in range(5):
            n=i*cap/4;y=ys(n)
            line(x,y,x+width,y,.42,.73 if i else .1,[2,2] if i else [])
            txt(x-6,y-2.8,f'{n:g}',8.6,'r')
        line(x,b,x,t)
        hs=[.001,.1,.3,.5,.75]
        x_at=lambda h: x+9+192*(h-hs[0])/(hs[-1]-hs[0])
        for i,h in enumerate(hs):
            xx=x_at(h);line(xx,b,xx,b-3);txt(xx,b-12,f'{h*100:g}',8.7)
        txt(x+width/2,4,'热点商户订单占比（%）',8.7)
        for i,g in enumerate(groups):
            shape,fill,dash=[('t',1,(3,2)),('o',1,()),('s',.05,(5,1.65,1,1.65))][i]
            pos=x+40+50*i
            line(pos-11,145,pos+11,145,.85,.05,dash);mark(pos,145,shape,2.1,fill);txt(pos+16,142,g,9,'l')
            pts=[(x_at(h),ys(pmed([r for r in a if float(r['hot'])==h and r['group']==g],field))) for h in hs]
            for p1,p2 in zip(pts,pts[1:]):line(*p1,*p2,.8,.09,dash)
            for j,(u,v) in enumerate(pts):
                if i==2 and j==0:mark(u,v,shape,1.25,fill)
                else:mark(u,v,shape,2.45,fill)
    finish()
def visible():
    v=read(base,'visibility')
    start('visibility',505,161)
    for i,(h,maxy) in enumerate([('0.001',.20),('0.3',16),('0.75',40)]):
        l=26+i*169;b=27;t=118;right=l+132
        txt(l+66,149,'('+chr(97+i)+')  热点占比 '+f'{float(h)*100:g}%（ms）',9.5)
        for j in range(5):
            y=b+(t-b)*j/4;val=maxy*j/4
            line(l,y,right,y,.46,.78 if j else .09,[2,2] if j else [])
            txt(l-4,y-2.8,f'{val:g}',8.2,'r')
        line(l,b,l,t)
        for k,phase in enumerate(['clean','dirty','vacuum']):
            x=l+24+k*42
            txt(x,12,['更新前','更新后','维护后'][k],8.2)
            for j,g in enumerate(['T','X']):
                sub=[r for r in v if r['group']==g and r['query']=='Q2' and r['phase']==phase and r['hot']==h]
                a=pmed(sub,'ms');height=(t-b)*a/maxy
                d.c.setStrokeGray(.03);d.c.setLineWidth(.53);d.c.setFillGray([.92,.22][j])
                d.c.rect(x-11+j*12,b,10,height,stroke=1,fill=1)
        for j,g in enumerate(['T','X']):
            x=l+30+52*j;d.c.setFillGray([.92,.22][j]);d.c.rect(x,130,9,6,fill=1,stroke=1)
            txt(x+14,130,g,8.6,'l')
    finish()
def maintenance():
    a=read(base,'maintenance')
    start('decision',505,185)
    x=100;y0=146;gap=14.3
    def xx(v):return x+(math.log10(v)+1)/4*326
    txt(18,170,'热点占比',8.5);txt(66,170,'读取次数',8.5)
    for u,label,shape,fill in [(146,'跳过维护','o',1),(247,'执行维护','s',.04)]:
        mark(u,173,shape,2.6,fill);txt(u+8,170,label,8.7,'l')
    txt(463,170,'规则选择',8.7)
    for v in [0.1,1,10,100,1000]:
        z=xx(v);line(z,23,z,155,.36,.75,[2,2]);txt(z,13,str(v),8.5)
    line(x,23,xx(1000),23)
    txt(262,2,'更新后查询批次耗时（ms，对数刻度）',8.6)
    for i,h in enumerate(['0.001','0.3','0.75']):
        txt(18,y0-(3*i+1)*gap-2.8,f'{float(h)*100:g}%',9)
        for j,b in enumerate(['1','4','16']):
            data=[r for r in a if r['hot']==h and r['b']==b]
            assert len(data)==5
            y=y0-(3*i+j)*gap
            txt(66,y-3,b,9)
            z1,z2=[xx(pmed(data,k)) for k in ('skip','maintain')]
            line(z1,y,z2,y,.9,.37);mark(z1,y,'o',2.6,1);mark(z2,y,'s',2.28,.02)
            txt(463,y-3,'执行' if data[0]['choice']=='maintain' else '跳过',8.5)
        if i<2:line(1,y-gap/2,503,y-gap/2,.4,.68)
    finish()
if __name__=='__main__':
    method();plan();dotlines();visible();maintenance()
