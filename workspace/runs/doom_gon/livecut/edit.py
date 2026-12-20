import wave,hashlib,json,subprocess as sp,re,time
from pathlib import Path
import numpy as np
s=json.loads(Path('../synced_script.json').read_text(encoding='utf8'))['segments']
b=np.rint(np.cumsum([0]+[x['actual_audio_duration_sec'] for x in s])*30).astype(int)
story=Path('story.txt').read_text(encoding='utf8').strip().splitlines()
ass=Path('../original/film.ass').read_text(encoding='utf8').split('Dialogue:')[0].replace('PlayResX: 1280','PlayResX: 1920').replace('PlayResY: 720','PlayResY: 1080')
def ts(f):
 n=round(f*100/30)
 return f'0:{n//6000:02}:{n//100%60:02}.{n%100:02}'
def caps(txt,start,n):
 global ass
 for k,v in [('Sờ Típ','Steve'),('Péc Ghi','Peggy'),('Rô Giơ','Rogers'),('Vích To','Victor'),('Lô Ki','Loki'),('Rít','Reed'),('Đum','Doom'),('Sờ Cốt','Scott'),('Su','Sue')]:
  txt=re.sub(r'\b'+k+r'\b',v,txt)
 w=txt.split()
 p=0
 while p<len(w):
  q=p
  while q<len(w) and len(' '.join(w[p:q+1]))<=68:q+=1
  if q<len(w):
   q=next((i for i in range(q,p+6,-1) if w[i-1][-1] in '.,?!:' and len(w)-i>3),q)
  text=' '.join(w[p:q])
  a=ts(start+n*p/len(w));z=ts(start+n*q/len(w))
  ass+=f'Dialogue: 0,{a},{z},Main,,0,0,0,,'+r'{\pos(960,61)\fnSegoe UI\b1\fs54\bord0\shad0}'+text+'\n'
  p=q
total=0
clips=[]
audio=[]
chap=[]
def chapter(title):
 chap.append((int(total),title))
def take(st,n):
 assert not any(st<hi*30 and st+n>lo*30 for lo,hi in [(0,354),(407,502),(530,806),(835,874),(903,965),(1024,1280),(1336,1562),(1607,1620),(1857,1927),(2081,2333)]),(st/30,(st+n)/30)
 clips.append([int(st),int(n)])
def push(data,n):
 global total
 x=np.frombuffer(data,dtype='<i2').copy()[:n*1600]
 x=np.pad(x,(0,n*1600-len(x)))
 x[:250]=(x[:250]*np.linspace(0,1,250)).astype('int16')
 x[-250:]=(x[-250:]*np.linspace(1,0,250)).astype('int16')
 audio.append(x.tobytes());total+=n
def orig(i,j):
 n=b[j+1]-b[i]
 take(b[i],n)
 for k in range(i,j+1):caps(s[k]['narration_text'],total+b[k]-b[i],b[k+1]-b[k])
 with wave.open('../narration.wav') as f:
  f.setpos(int(b[i])*1600)
  push(f.readframes(int(n)*1600),n)
def new(i,*shots):
 l=story[i-1]
 f=Path('audio/'+hashlib.md5(l.encode()).hexdigest()+'.wav')
 while not f.exists():time.sleep(1)
 with wave.open(str(f)) as w:
  n=round(w.getnframes()/1600)
  caps(l.split(' ',2)[2],total,n)
  for j,start in enumerate(shots):take(round(start*30),round(n*(j+1)/len(shots))-round(n*j/len(shots)))
  push(w.readframes(w.getnframes()),n)
chapter('Ba người cha, ba điều ước')
new(1,1782,366,1584)
new(2,2070,356)
orig(38,41)
orig(53,54)
chapter('Nỗi sợ của Thor và Steve')
new(3,1015)
orig(101,105)
chapter('Vì sao Doom đổi mục tiêu?')
new(4,1281)
orig(134,135)
new(5,1326,1627)
orig(162,164)
new(6,1598,1681)
chapter('Căn nhà sau buổi sinh nhật')
orig(170,176)
new(7,1712,1730)
orig(182,183)
chapter('Lời cầu nguyện của Thor')
orig(184,186)
new(8,1809,1936)
chapter('Ai đang đứng sau song chắn?')
orig(202,204)
orig(206,209)
new(9,2010,2058)
orig(210,213)
new(10,523,386)
new(11,2075,1788)
Path('cuts.json').write_text(json.dumps(clips))
Path('live.ass').write_text(ass,encoding='utf8')
Path('chap.txt').write_text('\n'.join(f'{t//1800:02}:{t//30%60:02}  {name}' for t,name in chap),encoding='utf8')
with wave.open('voice.wav','wb') as w:
 w.setparams((1,2,48000,0,'NONE','NONE'));w.writeframes(b''.join(audio))
print(total/30,len(clips),flush=True)
cmd=['ffmpeg','-hide_banner','-v','error','-y']
vf=''
for i,(start,n) in enumerate(clips):
 cmd+=['-threads','1','-ss',f'{start/30:.7f}','-t',f'{n/30:.7f}','-i','../Avengers_Ngay_Tan_The_Tram_Cay_Dem.mp4']
 vf+=f'[{i}:v]trim=end_frame={n},setpts=PTS-STARTPTS[v{i}];'
vf+=''.join(f'[v{i}]' for i in range(len(clips)))+f'concat=n={len(clips)}:v=1:a=0,ass=live.ass,scale=1280:720:flags=lanczos,setsar=1[v]'
cmd+=['-i','voice.wav','-filter_complex_threads','3','-filter_complex',vf,'-map','[v]','-map',f'{len(clips)}:a','-map_chapters','-1','-c:v','libx264','-preset','veryfast','-crf','19','-threads','5','-c:a','aac','-b:a','128k','-movflags','+faststart','-progress','render.txt','Ba_Nguoi_Cha_Avengers.mp4']
sp.run(cmd,check=True)

