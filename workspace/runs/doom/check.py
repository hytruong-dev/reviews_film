from cut import *
from PIL import Image,ImageDraw
import sys
a,b=map(int,sys.argv[1:])
w=136
out=Image.new('RGB',(w*6+55,78*((b-a+2)//2)))
for j,l in enumerate(lines()[a-1:b]):
 f=Path('audit/'+key(l)+'.jpg')
 if not f.exists():print(l.split()[0],'missing');continue
 x=j%2*(3*w+27);y=(j//2)*78
 out.paste(Image.open(f).resize((3*w,76)),(x+26,y))
 ImageDraw.Draw(out).text((x,y+30),str(j+a))
out.save(f'ck{a}.jpg',quality=91)
