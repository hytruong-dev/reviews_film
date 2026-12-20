from cut import *
import sys
seq=lines()
while True:
 missing=[i for i,l in enumerate(seq,1) if not Path('cuts/'+key(l)+'.mp4').exists()]
 if not missing:break
 print(len(seq)-len(missing),missing[0],flush=True)
 time.sleep(45)
print('join',flush=True)
subprocess.run([sys.executable,'join.py'],check=True)
root=Path.cwd().parents[2]
cli=Path(sys.executable).with_name('reviews-phim.exe')
for step in [['validate-script','doom'],['qa','doom','--no-auto-learn']]:
 print(step,flush=True)
 subprocess.run([str(cli),*step],cwd=root,check=True)
