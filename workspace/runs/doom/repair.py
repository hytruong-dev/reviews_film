import cut
from pathlib import Path
orig=cut.make
for l in cut.lines():
 if int(l.split()[0]) in [180,195]:
  h=cut.key(l)
  p=Path('cuts/'+h+'.mp4')
  import inspect
  code=inspect.getsource(orig).replace("if out.exists():return True","").replace("1248 if j%2==0 else 1184","1040 if j%2==0 else 1008").replace(")/2:8,scale",")/2:112,scale").replace("temp.mp4","repair.mp4")
  exec(code,cut.__dict__)
  cut.make(l)

