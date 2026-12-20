import cut,inspect
from cut import *
exec(inspect.getsource(cut.make).replace("temp.mp4","retake.mp4"),cut.__dict__)
for l in Path("names.txt").read_text(encoding='utf8').splitlines():
 while not cut.make(l):time.sleep(3)
