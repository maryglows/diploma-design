from pathlib import Path
import json
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).resolve().parents[1]
p=json.loads((root/"parameters.json").read_text())
d=p["manufacturer"]
L,W,H=(d[k] for k in ("length","width","height"))
out=root/"renders"
bg="#f6f5f1"
fg="#202b2e"
line="#52676a"
im=Image.new("RGB",(1760,780),bg)
draw=ImageDraw.Draw(im)
font_dir=Path("/System/Library/Fonts/Supplemental")
def font(n,bold=False): return ImageFont.truetype(str(font_dir/("Arial Bold.ttf" if bold else "Arial.ttf")),n)
def text(pt,t,n=26,c=fg,anchor="la",bold=False):draw.text(pt,t,font=font(n,bold),fill=c,anchor=anchor)
def stroke(points,fill=line,width=2):draw.line(points,fill=fill,width=width)
def projection(name,left,width,height):
    raw=Image.open(out/name).convert("RGBA")
    if raw.width<1000: raise ValueError("Full resolution render required")
    mask=raw.getchannel("A").point(lambda x:255 if x>85 else 0)
    pic=raw.crop(mask.getbbox()).resize((width,height),Image.Resampling.LANCZOS)
    im.paste(pic,(left,208),pic)
def horizontal(x1,x2,y,t):
    stroke([(x1,y),(x2,y)])
    for x,s in [(x1,1),(x2,-1)]:
        stroke([(x,y),(x+12*s,y-4)])
        stroke([(x,y),(x+12*s,y+4)])
        stroke([(x,y-8),(x,y+11)],width=1)
    text(((x1+x2)/2,y-13),t,27,anchor="mb")
text((76,48),"Technogym Bench",52,bold=True)
text((78,114),"Габариты серийной модели DGY100  /  мм",26,c=line)
scale=.895;w1,h,w2=round(L*scale),round(H*scale),round(W*scale)
x1,x2=115,1300
projection("side.png",x1,w1,h)
projection("end.png",x2,w2,h)
ybottom=208+h
for a,b,val in [(x1,x1+w1,L),(x2,x2+w2,W)]:
    for x in (a,b):stroke([(x,ybottom+3),(x,664)],width=1)
    horizontal(a,b,652,str(val))
mid=1208
stroke([(mid,208),(mid,ybottom)])
for y,sgn in [(208,1),(ybottom,-1)]:
    stroke([(mid,y),(mid-4,y+sgn*12)])
    stroke([(mid,y),(mid+4,y+sgn*12)])
    stroke([(mid-15,y),(mid+19,y)],width=1)
draw.rectangle((mid-27,(208+ybottom)//2-22,mid+28,(208+ybottom)//2+20),fill=bg)
text((mid,(208+ybottom)//2),str(H),27,anchor="mm")
text((x1,711),"Со стороны гантелей",23,c=line)
text((x2,711),"Торец с карманом лент",23,c=line)
im.save(out/"dimensions.png")
