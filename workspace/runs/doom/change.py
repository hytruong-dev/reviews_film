import time,subprocess,wave,hashlib,os
from pathlib import Path
from reviews_phim.stages.s3_voice_sync import _load_vieneu_tts
os.chdir(Path(__file__).parent)
Path('audio').mkdir(exist_ok=True)
t=_load_vieneu_tts()
v=t.get_preset_voice('Ngọc Huyền')
while True:
 lines=Path('change.txt').read_text(encoding='utf8').strip().splitlines()
 for j,l in enumerate(lines,1):
  a,b,s=l.split(' ',2)
  f=Path('audio/'+hashlib.md5(l.encode()).hexdigest()+'.wav')
  if f.exists():continue
  for k in range(4):
   t.save(t.infer(text=s,voice=v),'newraw.wav')
   af='silenceremove=start_periods=1:start_threshold=-40dB:stop_periods=-1:stop_duration=0.19:stop_threshold=-38dB,atempo=1.15,acompressor=threshold=-20dB:ratio=2.2:attack=5:release=60:makeup=2,loudnorm=I=-14.7:TP=-1.5:LRA=2,apad=pad_dur=0.1'
   subprocess.run(['ffmpeg','-v','error','-y','-i','newraw.wav','-af',af,'-ar','48000','-ac','1','newproc.wav'],check=True)
   with wave.open('newproc.wav') as w:d=w.getnframes()/48000
   print(j,a,round(d,2),round(60*len(s.split())/d),flush=True)
   if len(s.split())/7.3<d<min(14 if j==1 else 24,len(s.split())/3.7):break
  Path('newproc.wav').replace(f)
 if Path('done').exists() and len(lines)==len(Path('change.txt').read_text(encoding='utf8').strip().splitlines()):break
 time.sleep(2)

