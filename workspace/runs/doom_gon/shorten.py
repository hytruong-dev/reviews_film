from pathlib import Path
import json,subprocess,wave,hashlib,os,ast
os.chdir(Path(__file__).parent)
p=Path('../doom')
keep=list(map(int,'34 49 66 140 167 195 209 223 254 280 295 307 449 498 598 620 645 682 700 719 734 747 760 774 787 806 831 881 953 968 998 1012 1080 1097 1148 1164 1181 1197 1242 1288 1321 1349 1380 1404 1424 1458 1472 1525 1557 1574 1597 1612 1627 1678 1730 1747 1899 1921 1940 1957 1973 1987 2003 2034 2050 2066 2135 2150 2165 2212 2227 2244 2281 2302 2400 2416 2433 2450 2549 2685 2707 2734 2798 2826 2846 2880 2981 3081 3106 3123 3140 3155 3191 3228 3281 3315 3333 3350 3370 3390 3449 3500 3517 3541 3557 3597 3653 3755 3772 3787 4008 4054 4078 4113 4147 4165 4183 4201 4225 4261 4370 4387 4404 4421 4455 4472 4489 4507 4580 4609 4645 4681 4699 4780 4797 4890 4910 4933 4951 4991 5009 5100 5120 5167 5187 5204 5226 5243 5293 5309 5326 5343 5396 5429 5450 5474 5498 5518 5547 5593 5621 5640 5750 5769 5788 5806 5828 5879 5928 5952 6020 6041 6062 6082 6134 6152 6171 6191 6211 6249 6268 6304 6323 6342 6360 6378 6417 6530 6571 6591 6610 6655 6784 6806 6826 6871 6891 6911 6953 6972 6993 7011 7053 7073 7111 7296 7319 7340 7361 7381 7401 7421 7460 7480 7525 7546 7567 7586 7604 7626 7710 7754 7777 7794 7816 7835 7854 7872 7892 7912 7933 7977 8002 8060 8080 8099 8118 8136 8157 8174 8951'.split()))
read=lambda s:json.loads((p/(s+'.json')).read_text(encoding='utf8'))
script=read('synced_script')
plan=read('edit_plan')
clips=plan['clips']
plan.update(clips=[],output_path=str(Path("final_review.mp4").resolve()))
chap=ast.literal_eval((p/'chapters.py').read_text(encoding='utf8').splitlines()[1].split('=',1)[1])
chap[6020]=chap.pop(6001)
chap.pop(8951)
parts=[];chapters=[];seq=[];segments=[];frames=0;prev=0;last=0
with wave.open('narration.wav','wb') as mix:
 mix.setparams((1,2,48000,0,'NONE','not compressed'))
 for l,g in zip((p/'story.txt').read_text(encoding='utf8').splitlines(),script['segments'],strict=True):
  a,b,s=l.split(' ',2)
  a=int(a)
  if a not in keep:continue
  assert a==keep[len(seq)] and s==g['narration_text']
  seq.append(l)
  if a in chap:chapters.append((round(frames*1000/30),chap[a]))
  h=hashlib.md5(l.encode()).hexdigest()
  v=p/'cuts'/(h+'.mp4')
  assert v.exists()
  parts.append(f"file '{v.as_posix()}'")
  sid=f'{len(seq):03}'
  n=round(g['actual_audio_duration_sec']*30)
  for c in clips:
   if c['segment_id']!=g['segment_id']:continue
   assert c['source_start_sec']>=last
   last=c['source_end_sec']
   plan['clips'].append(dict(c,segment_id=sid,clip_index=len(plan['clips'])+1))
  with wave.open(str(p/'audio'/(h+'.wav'))) as w:mix.writeframes(w.readframes(n*1600).ljust(n*3200,b'\0'))
  frames+=n
  segments.append(dict(g,segment_id=sid))
assert len(seq)==len(keep)
script['segments']=segments
print(len(seq),frames/30,len(plan['clips']),flush=True)
assert 2100<=frames/30<=2400
for name,data in [('scene_map',read('scene_map')),('review_script',script),('synced_script',script),('edit_plan',plan)]:Path(name+'.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
def write(f,ls):Path(f).write_text('\n'.join(ls)+'\n',encoding='utf8')
write('story.txt',seq)
write('concat.txt',parts)
meta=[';FFMETADATA1','title=Avengers – Ngày Tận Thế | Bản rút gọn','artist=Trạm Cày Đêm']
for (t,name),(end,_) in zip(chapters,chapters[1:]+[(round(frames*1000/30),'')]):
 meta+=['[CHAPTER]','TIMEBASE=1/1000',f'START={t}',f'END={end}',f'title={name}']
write('chapters.meta',meta)
write('chuong.txt',[f'{t//60000:02}:{t//1000%60:02}  {name}' for t,name in chapters])
subprocess.run("ffmpeg -v error -n -f concat -safe 0 -i concat.txt -i narration.wav -i chapters.meta -map 0:v -map 1:a -map_metadata 2 -map_chapters 2 -c:v copy -c:a aac -b:a 160k -movflags +faststart final_review.mp4".split(),check=True)
