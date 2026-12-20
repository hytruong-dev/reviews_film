from pathlib import Path
import os,subprocess,time,wave,hashlib,json,math
os.chdir(Path(__file__).parent)
movie=json.loads(Path('scene_map.json').read_text(encoding='utf8'))['movie_path']
Path('cuts').mkdir(exist_ok=True)
def key(l):return hashlib.md5(l.encode()).hexdigest()
def lines():return Path('story.txt').read_text(encoding='utf8').strip().splitlines()
def make(l):
 a,b,s=l.split(' ',2)
 a,b=int(a),int(b)
 h=key(l)
 out=Path('cuts/'+h+'.mp4')
 if out.exists():return True
 f=Path('audio/'+h+'.wav')
 if not f.exists():return False
 with wave.open(str(f)) as w:n=round(w.getnframes()/1600)
 k=math.ceil(n/105)
 speed=min(1.03,(b-a-.35)*30/n)
 clips=[]
 filters=[]
 for j in range(k):
  length=(j+1)*n//k-j*n//k
  span=length*speed/30
  st=a+j*n//k*speed/30+j*(b-a-n*speed/30-.15)/(k-1 if k>1 else 1)
  clips.append([st,st+span,length,speed])
  size=1248 if j%2==0 else 1184
  filters.append(f'[v{j}]trim=start={st-a:.4f}:duration={span:.5f},setpts=(PTS-STARTPTS)/{speed:.6f},fps=30,tpad=stop_mode=clone:stop_duration=0.2,trim=end_frame={length},crop={size}:{size*9//16}:(iw-ow)/2:8,scale=1920:1080:flags=bilinear,setsar=1[o{j}]')
 graph=f'[0:v]split={k}'+''.join(f'[v{i}]' for i in range(k))+';'+';'.join(filters)+';'+''.join(f'[o{i}]' for i in range(k))+f'concat=n={k}:v=1:a=0[v]'
 subprocess.run(['ffmpeg','-v','error','-y','-threads','2','-ss',str(a),'-t',str(b-a+.2),'-i',movie,'-filter_complex_threads','2','-filter_complex',graph,'-map','[v]','-an','-c:v','libx264','-threads','3','-preset','veryfast','-crf','19','-r','30','-bf','0','-video_track_timescale','90000','cuts/temp.mp4'],check=True)
 actual=int(subprocess.check_output(['ffprobe','-v','error','-show_entries','stream=nb_frames','-of','csv=p=0','cuts/temp.mp4']))
 assert actual==n,(actual,n,a)
 out.with_suffix('.json').write_text(json.dumps(clips))
 Path('cuts/temp.mp4').replace(out)
 print(a,n,speed,flush=True)
 return True
if __name__=='__main__':
 while True:
  ready=all(make(l) for l in lines())
  if ready and Path('done').exists():break
  time.sleep(4)
