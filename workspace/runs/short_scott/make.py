import wave,hashlib,subprocess as sp,os
from pathlib import Path
os.chdir(Path(__file__).parent)
movie=next(Path('../../input_movies').glob('Avengers*.mp4'))
clips=[[(5226.2,870)],[(5170,750)],[(5203.86,900,1.3),(5229.3,850)],[(5244.2,985)],[(2029,845)],[(5311.9,1110)],[(5325.1,826)],[(5372.05,1370)],[(5387.8,1015,1.9),(5390.8,1330)],[(5434.86,1470)],[(5444.23,1000,1.44),(5459.1,917)],[(5485,1070,1.9),(4708.9,527)]]
text="""Sắp hết giờ, sao Người Kiến|còn gọi điện|dạy con làm bánh?
Bên trong khẩu pháo,|chỉ mình anh đủ nhỏ|để chui vào rút dây.
Nhưng đến lúc ấy,|bộ đồ của anh|sẽ chẳng chịu nổi sức nóng.
Ở đầu dây bên kia,|con gái anh vẫn nghĩ|bố sẽ về.
Hai bố con còn hẹn nhau|làm bánh cơ mà.
Vậy mà hôm nay,|bố lại dặn lần sau|con cứ tự làm nhé.
Cô bé hỏi bí quyết.|Bố bảo, nhớ cho|nhiều trứng vào.
Rồi đến dâu tươi,|rồi đến kem.|Cứ thích bao nhiêu|thì cho bấy nhiêu.
Mình nghĩ anh cố kể thật chậm,|để được nghe con|hỏi thêm một câu.
Nhưng tiếng đếm ngược|đã vang lên.|Anh chỉ kịp nói,|bố yêu con.
Khẩu pháo ngừng hoạt động.|Còn cô bé vẫn ngồi chờ|bên điện thoại.
Vì sao họ phải phá|chính thứ mình vừa lắp?|Xem bản dài trên|Trạm Cày Đêm nhé.""".splitlines()
def stamp(n):
 t=round(n*100/30)
 return f'0:00:{t//100:02}.{t%100:02}'
ass="""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,Segoe UI Black,72,&H00FFFFFF,&H00FFFFFF,&H0013100C,&H70000000,0,0,0,0,100,100,0,0,1,2,1,5,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
def line(start,end,x,y,size,s,tags=''):
 global ass
 ass+=f'Dialogue: 0,{stamp(start)},{stamp(end)},Main,,0,0,0,,{{\\pos({x},{y})\\fs{size}{tags}}}{s}\n'
green=r'\c&H49E3A3&'
line(0,1500,540,170,47,'AVENGERS  /  NGÀY TẬN THẾ',green+r'\fsp3')
line(0,1500,540,253,89,'CUỘC GỌI CỦA BỐ',r'\i1')
line(0,1500,825,1414,39,'TRẠM CÀY ĐÊM',r'\i1\alpha&H78&')
t=0
files=[]
with wave.open('voice.wav','wb') as out:
 out.setparams((1,2,48000,0,'NONE','not compressed'))
 for i,l in enumerate(Path('story.txt').read_text(encoding='utf8').splitlines()):
  f='audio/'+hashlib.md5(l.encode()).hexdigest()+'.wav'
  with wave.open(f) as w:
   n=round(w.getnframes()/1600)+(7 if i==9 else 0)
   out.writeframes(w.readframes(n*1600).ljust(n*3200,b'\0'))
  rest=n
  for j,(start,center,*dur) in enumerate(clips[i]):
   k=round(dur[0]*30) if dur else rest
   rest-=k
   name=f'part{i:02}_{j}_{center}_{start}_{k}.mp4'
   if not Path(name).exists():
    x=max(0,min(1280,center-320))
    sp.run(['ffmpeg','-v','error','-y','-ss',str(start),'-i',str(movie),'-an','-vf',f'crop=640:680:{x}:12,scale=1080:1148:flags=lanczos,setsar=1,fps=30','-frames:v',str(k),'-c:v','libx264','-preset','veryfast','-crf','16',name],check=True)
   files.append("file '"+name+"'")
  assert rest==0
  a=text[i].split('|')
  assert ' '.join(a)==l.split(' ',2)[2]
  split=t+round(n*len(' '.join(a[:2]).split())/len(' '.join(a).split()))
  if len(a)==3:split=t+round(n*len(a[0].split())/len(' '.join(a).split()))
  batches=[(t,t+n,a)] if len(a)==2 else [(t,split,a[:-2]),(split,t+n,a[-2:])]
  for st,en,parts in batches:
   for z,s in enumerate(parts):
    line(st,en,495,1556+(z-(len(parts)-1)/2)*77,min(75,int(1720/len(s))),s,green if z else '')
  t+=n
Path('short.ass').write_text(ass,encoding='utf8')
Path('parts.txt').write_text('\n'.join(files))
print(t,t/30,flush=True)
vf=r"[0:v]pad=1080:1920:0:328:color=0x090D13,drawbox=x=473:y=323:w=134:h=5:color=0xA3E349:t=fill,ass=short.ass[b];[1:v]scale=126:126,format=yuva420p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='153*clip(62-hypot(X-62.5,Y-62.5),0,1)'[logo];[b][logo]overlay=52:382:format=yuv420[v]"
sp.run(['ffmpeg','-loglevel','error','-y','-f','concat','-safe','0','-i','parts.txt','-i','../../../assets/branding/tram_cay_dem/youtube-logo-800x800.png','-i','voice.wav','-filter_complex',vf,'-map','[v]','-map','2:a','-c:v','libx264','-preset','veryfast','-crf','18','-af','loudnorm=I=-14.5:TP=-1.5:LRA=5','-ar','48000','-c:a','aac','-b:a','160k','-movflags','+faststart','Cuoc_goi_cua_bo.mp4'],check=True)

