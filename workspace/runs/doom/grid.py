from PIL import Image,ImageDraw
from pathlib import Path
import sys
a,b,step,w=map(int,sys.argv[1:])
h=int(w*.43)
out=Image.new("RGB",(w*5,(h+14)*((len(range(a,b,step))+4)//5)))
for j,i in enumerate(range(a,b,step)):
 f=Path(f'keyframes/scene_{i:03}.jpg')
 if not f.exists():break
 x=j%5*w;y=j//5*(h+14)
 out.paste(Image.open(f).resize((w,h)),(x,y))
 ImageDraw.Draw(out).text((x,y+h),str(i*25-13))
out.save(f'g{a}.jpg',quality=88)
