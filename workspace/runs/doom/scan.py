from cut import *
import re
Path('audit').mkdir(exist_ok=True)
for j,l in enumerate(lines(),1):
 h=key(l)
 f=Path('cuts/'+h+'.mp4')
 o=Path('audit/'+h+'.jpg')
 while not f.exists():time.sleep(5)
 if o.exists():continue
 n=sum(c[2] for c in json.loads(f.with_suffix('.json').read_text()))
 r=subprocess.run(['ffmpeg','-hide_banner','-nostats','-y','-threads','2','-i',str(f),'-filter_threads','1','-vf',f'blackdetect=d=0.25:pix_th=0.1,freezedetect=n=0.003:d=1.2,fps=90/{n},scale=240:136,tile=3x1','-frames:v','1','-q:v','2',str(o)],capture_output=True,check=True)
 s=r.stderr.decode(errors='ignore')
 print(j,l.split()[0],re.findall(r'(?:black_start:|freeze_start: |freeze_duration: |black_duration:)\S+',s),flush=True)
 Path('audit/'+h+'.txt').write_text(s,encoding='utf8')
