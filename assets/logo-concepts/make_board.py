from PIL import Image, ImageDraw, ImageFont
import os
W,H=1800,1240
img=Image.new('RGB',(W,H),(248,250,252)); d=ImageDraw.Draw(img)
ROYAL=(29,78,216); BLUE=(59,130,246); DARK=(15,23,42); WHITE=(255,255,255); BLACK=(0,0,0); PANEL=(241,245,252)
def font(sz,bold=True):
    return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',sz)
def P(pts,x,y,s): return [(x+px*s/512,y+py*s/512) for px,py in pts]
def spark(d,cx,cy,r,color):
    d.polygon([(cx,cy-r),(cx+r*.28,cy-r*.28),(cx+r,cy),(cx+r*.28,cy+r*.28),(cx,cy+r),(cx-r*.28,cy+r*.28),(cx-r,cy),(cx-r*.28,cy-r*.28)],fill=color)
def concept(d,n,x,y,s,main=ROYAL,accent=BLUE,bg=WHITE):
    if n==1:
        d.polygon(P([(92,92),(196,92),(256,196),(316,92),(420,92),(306,268),(306,420),(206,420),(206,268)],x,y,s),fill=main)
        d.polygon(P([(64,318),(448,196),(448,248),(64,370)],x,y,s),fill=bg)
        spark(d,x+414*s/512,y+108*s/512,56*s/512,accent)
    elif n==2:
        d.rounded_rectangle([x+76*s/512,y+76*s/512,x+436*s/512,y+436*s/512],radius=88*s/512,outline=main,width=max(2,int(44*s/512)))
        d.polygon(P([(198,146),(198,310),(340,228)],x,y,s),fill=main)
        d.rectangle([x+260*s/512,y+132*s/512,x+284*s/512,y+324*s/512],fill=bg)
        d.rounded_rectangle([x+156*s/512,y+356*s/512,x+356*s/512,y+386*s/512],radius=15*s/512,fill=accent)
        r=24*s/512; cx,cy=x+256*s/512,y+371*s/512; d.ellipse([cx-r,cy-r,cx+r,cy+r],fill=main)
    else:
        w=max(2,int(52*s/512)); cx,cy,r=x+240*s/512,y+240*s/512,148*s/512
        d.ellipse([cx-r,cy-r,cx+r,cy+r],outline=main,width=w)
        d.polygon(P([(172,164),(224,164),(256,220),(288,164),(340,164),(284,260),(284,328),(228,328),(228,260)],x,y,s),fill=main)
        d.polygon(P([(300,356),(432,452),(398,496),(266,400)],x,y,s),fill=bg)
        d.polygon(P([(332,348),(436,426),(400,474),(296,396)],x,y,s),fill=main)
        spark(d,x+420*s/512,y+100*s/512,52*s/512,accent)
d.text((70,48),'YourCut AI by Quantum — 3 concepts logo',font=font(52),fill=DARK)
d.text((70,116),'Bleu royal Quantum · formes géométriques · tests noir / blanc / petit format',font=font(28,False),fill=(71,85,105))
names=['1 · Y Nova Cut','2 · Timeline Cut','3 · Q Cut Orbit']
descs=['Y tranché + étincelle Nova','Lecture + timeline coupée','Q Quantum + Y central']
for i in range(3):
    x=70+i*575
    d.rounded_rectangle([x,180,x+525,1130],radius=36,fill=WHITE,outline=(219,234,254),width=3)
    d.text((x+36,214),names[i],font=font(38),fill=DARK)
    d.text((x+36,264),descs[i],font=font(25,False),fill=(71,85,105))
    d.rounded_rectangle([x+36,320,x+489,690],radius=28,fill=PANEL)
    concept(d,i+1,x+87,330,350,bg=PANEL)
    d.rounded_rectangle([x+36,724,x+252,940],radius=24,fill=WHITE,outline=(226,232,240),width=2)
    concept(d,i+1,x+64,742,180,main=BLACK,accent=BLACK,bg=WHITE)
    d.rounded_rectangle([x+273,724,x+489,940],radius=24,fill=BLACK)
    concept(d,i+1,x+301,742,180,main=WHITE,accent=WHITE,bg=BLACK)
    d.text((x+36,972),'16 · 32 · 64 px',font=font(24),fill=DARK)
    xx=x+250
    for s in [64,32,16]:
        concept(d,i+1,xx,1046-s,s)
        xx+=s+28
out=os.path.join(os.path.dirname(os.path.abspath(__file__)),'planche-3-concepts.png')
img.save(out); print(out,img.size,os.path.getsize(out))
