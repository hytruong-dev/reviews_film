from pathlib import Path
import subprocess as sp,json,re,sys,bisect
def run(*a):
 sp.run(['ffmpeg','-y','-v','error',*a],check=True)
for j,f in enumerate(['a','b']):
 if Path(f'{j*12+11}.jpg').exists(): continue
 for i in range(12):
  run('-i',f+'.png','-vf',f'crop=iw/3-18:ih/4-14:iw/3*{i%3}+9:ih/4*{i//3}+7,scale=1280:720:flags=lanczos,setsar=1','-q:v','2',str(i+12*j)+'.jpg')
run('-i','../thumbnail/earth.png','-vf','scale=1280:720,setsar=1','-q:v','2','24.jpg')
chap=Path('../chapters.meta').read_text(encoding='utf8')
times=[int(x)/1000 for x in re.findall('START=(\\d+)',chap)]+[2340.7]
titles=re.findall('title=(.*)',chap)[1:]
groups=['24 0 1','0 1 16','2 0 16','3 21 22','4 21 23','5 18 4','6 0 24','21 6 9','7 16 13','0 15 6','8 12 7','4 23 21','9 6 15','10 9 22','11 24 4','7 1 13','12 8 7','14 13 7','15 0 6','16 24 11','17 0 21','18 5 4','19 17 18','20 11 2','21 23 3','21 4 19','22 14 3','23 11 4','24 0 23']
ass=Path('../../short_scott/short.ass').read_text(encoding='utf8').split('Dialogue:')[0].replace('PlayResX: 1080','PlayResX: 1280').replace('PlayResY: 1920','PlayResY: 720')
def stamp(t):
 n=round(100*t)
 return f'0:{n//6000:02}:{n//100%60:02}.{n%100:02}'
def line(a,b,tag,text):
 global ass
 ass+=f'Dialogue: 0,{stamp(a)},{stamp(b)},Main,,0,0,0,,{{{tag}}}{text}\n'
lime=r'\c&H67EDB4&'
line(0,2340.7,r'\an4\pos(63,37)\fs26\bord0\shad0','AVENGERS   '+'{'+lime+'}NGÀY TẬN THẾ')
line(0,2340.7,r'\an6\pos(1218,38)\fs22\bord0\shad0\alpha&H60&','TRẠM CÀY ĐÊM')
files=[]
for k,group in enumerate(groups):
 a,b=times[k:k+2]
 line(a,b,rf'\an4\pos(66,505)\fs24\bord0\shad1{lime}',f'CHƯƠNG {k+1:02}   /   '+titles[k].upper())
 line(a,b,rf'\an7\move(-1280,703,0,703)\p1\bord0\shad0{lime}','m 0 0 l 1280 0 1280 4 0 4')
 g=group.split()
 n=max(2,round((b-a)/14))
 for h in range(n):
  files.append(f"file '{g[[0,1,0,2,1,2][h%6]]}.jpg'\nduration {(b-a)/n:.7f}\n")
Path('pics.txt').write_text(''.join(files)+"file '24.jpg'\n")
t=0
for s in json.load(open('../synced_script.json',encoding='utf8'))['segments']:
 txt=s['narration_text'].strip()
 w=txt.split()
 d=s['actual_audio_duration_sec']
 p=0
 while p<len(w):
  q=p
  while q<len(w) and len(' '.join(w[p:q+1]))<=84:q+=1
  if q<len(w):
   q=next((i for i in range(q,p+6,-1) if w[i-1][-1] in '.,!?;:'),q)
  text=' '.join(w[p:q])
  if len(text)>43:
   idx=min([i for i,c in enumerate(text) if c==' '],key=lambda i:abs(i-len(text)/2)-(4 if text[i-1] in '.!?,:' else 0))
   text=text[:idx]+r'\N'+text[idx+1:]
  line(t+d*p/len(w),t+d*q/len(w),r'\pos(640,603)\fs44\fnSegoe UI\B1\bord1\shad1\fad(65,0)'.replace('B1','b1'),text)
  p=q
 t+=d
Path('film.ass').write_text(ass,encoding='utf8')
vf=r"[0:v]fps=10,format=yuv420p,setsar=1,drawbox=y=0:h=73:w=iw:color=black@0.85:t=fill,drawbox=y=467:h=253:w=iw:color=0x050B14@0.9:t=fill,ass=film.ass[v];[1:v]scale=86:86,format=yuva420p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='153*clip(42-hypot(X-42.5,Y-42.5),0,1)'[logo];[v][logo]overlay=58:97[out]"
run('-f','concat','-safe','0','-i','pics.txt','-i','../../../../assets/branding/tram_cay_dem/youtube-logo-800x800.png','-i','../narration.wav','-i','../chapters.meta','-filter_complex',vf,'-map','[out]','-map','2:a','-map_chapters','3','-c:v','libx264','-preset','veryfast','-crf','19','-threads','6','-af','acompressor=threshold=0.16:ratio=2:attack=10:release=110,volume=0dB,alimiter=limit=0.87:level=0','-c:a','aac','-b:a','112k','-ar','48000','-t','10' if len(sys.argv)>1 else '2340.7','-progress','progress.log','-movflags','+faststart','test.mp4' if len(sys.argv)>1 else 'Avengers_Tram_Cay_Dem_Minh_Hoa.mp4')

