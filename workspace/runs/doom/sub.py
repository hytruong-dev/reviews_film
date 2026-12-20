from PIL import Image,ImageDraw
import sys,numpy as np
a,b=map(int,sys.argv[1:])
rows=[]
last=None
for i in range(a//2,b//2):
 try:im=Image.open(f'sub/{i:04}.jpg').convert('L')
 except:break
 m=np.array(im)[2:16]>176
 if m.sum()<70:continue
 if last is not None and (last&m).sum()>.68*max(last.sum(),m.sum()):continue
 last=m
 rows.append((i*2+1,im))
h=(len(rows)+1)//2
out=Image.new('L',(772,h*17))
for j,(t,im) in enumerate(rows):
 x=j//h*386;y=j%h*17
 out.paste(im.resize((352,16)),(x+34,y))
 ImageDraw.Draw(out).text((x,y+4),str(t),255)
if rows:out.save(f's{a}.jpg',quality=92)


