"""Regenerate the PostgreSQL journal figures with ReportLab. Use the CSV shipped with this edition."""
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
    c.setTitle('RASI PostgreSQL · '+k)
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
