"""Regenerate the four journal figures with ReportLab. Use the CSV shipped with this edition."""
from pathlib import Path
import csv,sys,json,math,re
from statistics import median
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
P=Path(__file__).resolve().parent
out=P/'paper'
out.mkdir(exist_ok=True)
for key,file in [('r','times.ttf'),('i','timesi.ttf'),('c','simsun.ttc')]:
    pdfmetrics.registerFont(TTFont(key,'C:/Windows/Fonts/'+file,subfontIndex=0))
def start(k,w,h):
    global c
    c=canvas.Canvas(str(out/(k+'.pdf')),pagesize=(w,h),invariant=1)
    c.setTitle('RASI · '+k)
    c.setLineJoin(1)
def finish():c.save()
def txt(x,y,s,sz=9,anchor='c',tone=.06,font='r'):
    runs=[(v,'c' if ord(v[0])>255 and v[0]!='−' else font) for v in re.findall(r'[^\x00-\xff−]+|[\x00-\xff−]+',str(s))]
    widths=[pdfmetrics.stringWidth(v,f,sz) for v,f in runs]
    x-=sum(widths)*{'l':0,'r':1,'c':.5}[anchor]
    c.setFillGray(tone)
    for (v,f),width in zip(runs,widths):
        c.setFont(f,sz);c.drawString(x,y+(sz*.033 if f=='c' else 0),v);x+=width
def line(x,y,u,v,lw=.55,g=.13,dash=()):
    c.setLineWidth(lw);c.setStrokeGray(g);c.setDash(dash);c.line(x,y,u,v);c.setDash([])
def arrow(x,y,u,v,lw=.7):
    line(x,y,u,v,lw)
    a=math.atan2(v-y,u-x)
    c.setFillGray(.1)
    p=c.beginPath();p.moveTo(u,v)
    for b in (a+.43,a-.43):
        p.lineTo(u-4.2*math.cos(b),v-4.2*math.sin(b))
    p.close();c.drawPath(p,fill=1,stroke=0)
def mark(x,y,shape='o',r=2.35,fill=1,stroke=.05,lw=.75):
    c.setFillGray(fill);c.setStrokeGray(stroke);c.setLineWidth(lw)
    if shape=='o':c.circle(x,y,r,stroke=1,fill=1)
    elif shape=='s':c.rect(x-r,y-r,2*r,2*r,stroke=1,fill=1)
    else:
        n=3 if shape=='t' else 4
        p=c.beginPath()
        for j in range(n):
            a=math.pi/2+j*2*math.pi/n
            (p.moveTo if j==0 else p.lineTo)(x+1.25*r*math.cos(a),y+1.25*r*math.sin(a))
        p.close();c.drawPath(p,fill=1,stroke=1)
def box(x,y,w,h,s,desc='',dashed=False,fill=1):
    c.setStrokeGray(.11);c.setFillGray(fill);c.setLineWidth(.65);c.setDash([3,2] if dashed else [])
    c.rect(x,y,w,h,fill=1,stroke=1);c.setDash([])
    txt(x+w/2,y+h/2+(2.8 if desc else -3),s,9.4)
    if desc:txt(x+w/2,y+h/2-9,desc,8.25,tone=.19)
def method():
    start('method',506,158)
    for x,u,label in [(2,134,'(a)  样本筛选'),(151,379,'(b)  全量校准'),(396,504,'(c)  独立测试')]:
        txt((x+u)/2,147,label,9.7)
        line(x,140,u,140,.65)
    for x in [142,388]:line(x,3,x,134,.4,.58,[1.2,2.2])
    box(7,95,122,34,'构建样本库','2 万笔订单，1.2 万名买家')
    arrow(68,95,68,77)
    box(7,42,122,35,'候选索引筛选','按执行计划与实测收益排序')
    txt(68,13,'样本配置 D（至多 4 项）',8.8)
    arrow(68,42,68,26)
    line(124,16,157,16)
    line(157,16,157,112)
    arrow(157,112,169,112)
    box(169,95,192,34,'主键基线 A 与样本配置 D','12 万笔订单，使用同一组校准参数',fill=.962)
    line(265,95,265,86);line(211,86,319,86);arrow(211,86,211,77);arrow(319,86,319,77)
    box(167,42,88,35,'实测时延比较','六个查询模板')
    box(275,42,88,35,'连接代价重估','仅限区域连接 Q4',True)
    arrow(211,42,211,29);arrow(319,42,319,29)
    box(167,3,196,26,'局部重选（保留、撤销、替换或回退）',fill=.962)
    line(363,16,408,16);line(408,16,408,112);arrow(408,112,418,112)
    box(418,95,84,34,'冻结配置','固定索引及列序')
    arrow(460,95,460,77)
    box(418,42,84,35,'独立回放','更换查询参数')
    arrow(460,42,460,26)
    txt(460,13,'时延与结果校验',8.8)
    finish()
def axisx(left,right,b,top,scale,ticks,light=True):
    line(left,b,right,b,.63)
    for val,label in ticks:
        x=scale(val)
        if light:line(x,b+.35,x,top,.38,.81,[1.3,1.8])
        line(x,b,x,b-3,.55);txt(x,b-12,label,8.45)
def sqlfig():
    a=[json.loads(f.read_text('utf8')) for f in sorted((P/'results/holdout').glob('run_*.json'))]
    hot=sorted({float(v['hot']) for v in a}); assert len(a)==25 and len(hot)==5
    def extract(k,h,kind):
        cohort=[v['physical'][v['mapping'][k]] for v in a if float(v['hot'])==h]
        assert len(cohort)==5
        return median(row['med']['Q2'] if kind==0 else sum(row['trace']['Q2'][col] for col in ('hits','misses')) for row in cohort)
    start('sqlite',252,213)
    fields=[('A','仅主键','o',1,[3.6,2.2]),('D','商户单列索引','s',.06,[]),('F','商户覆盖索引','t',1,[4,1.7,1,1.7])]
    for (k,label,shape,fill,dash),x in zip(fields,[4,73,165]):
        line(x,205,x+17,205,.86,.11,dash)
        mark(x+8.5,205,shape,2.1,fill)
        txt(x+21,202,label,8.4,'l')
    X=lambda h:33+h/.75*207
    for panel,(b,t,ticks,name) in enumerate([(112,176,[0,3,6,9,12],'(a)  Q2 时延（ms）'),(27,91,[1,10,100,1000,10000,100000],'(b)  页缓存访问次数（次）')]):
        Y=lambda v:b+(t-b)*(math.log10(v)/5 if panel else v/12)
        txt(3,t+6,name,8.8,'l')
        line(30,b,30,t,.6);line(30,b,244,b,.6)
        for j,v in enumerate(ticks):
            y=Y(v)
            if j:line(30.3,y,244,y,.36,.78,[2,1.7])
            line(27.5,y,30,y);txt(25,y-2.55,f'{v:,}',7.55,'r')
        for h in hot:
            x=X(h);line(x,b,x,b-2.6)
            if panel:txt(x,b-11,f'{100*h:g}',8.1)
        for k,label,shape,fill,dash in fields:
            pts=[(X(h),Y(extract(k,h,panel))) for h in hot]
            for pt,pt2 in zip(pts,pts[1:]):line(*pt,*pt2,.88,.11,dash)
            for x,y in pts:mark(x,y,shape,2.12,fill)
    txt(137,2,'热点商户订单占比（%）',8.55)
    finish()
def byscene(data,stage,expected):
    scenes={}
    for row in data:
        if row['stage']!=stage:continue
        key=(int(row['seed']),float(row['hot']))
        x=scenes.setdefault(key,{})
        assert row['group'] not in x
        x[row['group']]=row
    assert len(scenes)==expected
    return [((seed,h),scenes[seed,h]) for seed,h in sorted(scenes)]
def val(s,k,name):return float(s[k][name])
def bad(s,k,q):
    a=val(s,'A',q);b=val(s,k,q)
    test=(b-a>.2 and b>1.1*a)
    assert test==(q in s[k]['bad'].split('|'))
    return test
def latency(data):
    rows=byscene(data,'holdout',25)
    assert all(s['A']['physical']==s['E']['physical'] for _,s in rows)
    start('templates',506,181)
    X=lambda v:84+181*math.log(v/.54,2)/math.log(11/.54,2)
    Z=lambda v:294+167*(v+10)/140
    txt(175,170,'(a)  查询时延（ms，对数刻度）',9.5)
    txt(377,170,'(b)  C 相对 A 的时延变化率（%）',9.5)
    for x,k,shape,fill in [(112,'A / E','o',1),(194,'C','s',.06)]:
        line(x-9,155,x+9,155,.9);mark(x,155,shape,2.25,fill)
        txt(x+14,152.2,k,8.8,'l')
    for x,k,shape,fill in [(310,'单个场景','o',1),(390,'中位数','d',.05)]:
        mark(x,155,shape,1.7 if shape=='o' else 2.6,fill,.38 if shape=='o' else .08)
        txt(x+7,152.2,k,8.3,'l')
    txt(34,152,'查询模板',8.7)
    txt(487,152,'退化场景',8.6)
    axisx(84,265,17,144,X,[(i,str(i)) for i in (.6,1,2,4,6,10)])
    axisx(294,461,17,144,Z,[(i,str(i)) for i in range(0,121,30)])
    line(Z(0),17,Z(0),144,.55,.35)
    names=['普通商户','热点商户','买家聚合','区域连接','状态统计','最近订单']
    for n,name in enumerate(names):
        q='Q'+str(n+1); y=133-n*21
        txt(3,y-3,q,9,'l');txt(24,y-3,name,8.7,'l')
        if n<5:
            line(2,y-10.5,265,y-10.5,.3,.87)
            line(294,y-10.5,503,y-10.5,.3,.87)
        for k,dy,shape,fill in [('A',3,'o',1),('C',-3,'s',.07)]:
            vv=[val(s,k,q) for _,s in rows]
            lo,md,hi=min(vv),median(vv),max(vv)
            yy=y+dy;line(X(lo),yy,X(hi),yy,1.0)
            for v in (lo,hi):line(X(v),yy-1.85,X(v),yy+1.85,.7)
            mark(X(md),yy,shape,2.15,fill)
        changes=[100*(val(s,'C',q)/val(s,'A',q)-1) for _,s in rows]
        count=sum(bad(s,'C',q) for _,s in rows)
        for j,v in enumerate(changes):
            mark(Z(v),y+((j*7)%5-2)*2.55,'o',1.48,1,.37,.5)
        mark(Z(median(changes)),y,'d',2.7,.03)
        txt(487,y-3,f'{count} / 25',9.1)
    finish()
def dotplot(data):
    rows=byscene(data,'rotating',9)
    assert all(s['P']['physical']==s['T']['physical'] and s['A']['physical']==s['E']['physical'] for _,s in rows)
    start('paired',506,195)
    X=lambda v:77+211*math.log(v/2)/math.log(80/2)
    Z=lambda v:320+180*v/18
    txt(182,184,'(a)  加权时延 L（ms，对数刻度）',9.5)
    txt(410,184,'(b)  P 相对 A 的区域连接时延变化率（%）',9.5)
    fields=[('A','A / E','o',1),('C','C','t',1),('W','W','s',1),('P','T / P','d',.04)]
    for (k,label,shape,fill),x in zip(fields,[91,147,190,235]):
        mark(x,168.5,shape,2.55,fill);txt(x+7,165.5,label,9,'l')
    for x,label,fill in [(345,'未达阈值',1),(437,'达到阈值',.04)]:
        mark(x,168.5,'o',2.5,fill);txt(x+7,165.5,label,8.6,'l')
    txt(13,165,'种子',8.6);txt(48,165,'热点占比',8.5)
    axisx(77,288,16,155,X,[(v,str(v)) for v in (2,3,5,10,20,40,80)])
    axisx(320,500,16,155,Z,[(v,str(v)) for v in (0,5,10,15)])
    line(Z(10),16,Z(10),155,.85,.12,[3,2])
    for j,((seed,h),s) in enumerate(rows):
        y=147-j*15.4
        if j%3==1:txt(13,y-3,seed,9.1)
        txt(48,y-3,f'{h*100:g}%',8.65)
        if j in (3,6):line(2,y+7.7,500,y+7.7,.42,.67)
        line(X(val(s,'P','L')),y,X(val(s,'A','L')),y,.62,.62)
        for k,label,shape,fill in fields:mark(X(val(s,k,'L')),y,shape,2.5,fill)
        diff=100*(val(s,'P','Q4')/val(s,'A','Q4')-1)
        assert .1*val(s,'A','Q4')>.2
        line(Z(0),y,Z(diff),y,.72,.4)
        mark(Z(diff),y,'o',2.55,.05 if bad(s,'P','Q4') else 1)
        txt(Z(diff)+6,y-2.6,f'{diff:.1f}',8.3,'l')
    finish()
if __name__=='__main__':
    path=Path(sys.argv[1]) if len(sys.argv)>1 else P/'results/analysis/latency.csv'
    with path.open(encoding='utf-8-sig') as f:data=list(csv.DictReader(f))
    method();sqlfig();latency(data);dotplot(data)
