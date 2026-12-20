from cut import *
import sys
count=int(sys.argv[1]) if len(sys.argv)>1 else len(lines())
subs={l.split()[0]:l for l in Path("names.txt").read_text(encoding="utf8").splitlines() if "Riết" not in l}
seq=[subs.get(l.split()[0],l) for l in lines() if not l.startswith("7953 ")][:count]
count=len(seq)
if len(sys.argv)==1:
 assert all(Path("cuts/"+key(l)+".mp4").exists() for l in seq)
 Path("story.txt").write_text("\n".join(seq)+"\n",encoding="utf8")
moviefile='final_review.mp4' if len(sys.argv)==1 else 'mo_dau.mp4'
parts=[]
script=dict(movie_title="Avengers: Ngày Tận Thế",video_title_options=["Avengers: Ngày Tận Thế | Khi Người Nhện phải ngăn dị nhân cứu thế giới","Nếu phải chọn một Trái Đất, bạn cứu ai? | Review Avengers: Doomsday"],thumbnail_ideas=["Người Nhện đối diện Logan, chữ CỨU BÊN NÀO?","Steve và Doom, chữ CÁI GIÁ CỦA BÌNH YÊN"],segments=[],prompt_version="v10")
plan=dict(movie_path=movie,voice_mode="per_segment",clips=[],output_path=str(Path(moviefile).resolve()))
sc=json.loads(Path("scene_map.json").read_text(encoding="utf8"))
with wave.open('mix.wav','wb') as out:
 out.setparams((1,2,48000,0,'NONE','not compressed'))
 for j,l in enumerate(seq,1):
  a,b,s=l.split(' ',2)
  a,b=int(a),int(b)
  h=key(l)
  parts.append("file 'cuts/"+h+".mp4'")
  clips=json.loads(Path('cuts/'+h+'.json').read_text())
  n=sum(c[2] for c in clips)
  f=Path('audio/'+h+'.wav')
  with wave.open(str(f)) as w:out.writeframes(w.readframes(n*1600).ljust(n*3200,b'\0'))
  sid=f'{j:03}'
  sec='hook' if j==1 else 'intro' if j<=3 else 'act1' if a<1900 else 'act2' if a<5800 else 'act3' if a<8118 else 'ending' if j<count else 'outro'
  ids=[]
  for i in range(a//25,(b-1)//25+1):
   item=sc['scenes'][i]
   ids.append(item['scene_id'])
   item.update(visual_summary=s,emotion='căng thẳng' if '?' in s else 'suy tư')
  script['segments'].append(dict(segment_id=sid,section=sec,narration_text=s,estimated_duration_sec=n/30,actual_audio_duration_sec=n/30,voice_file=str(f.resolve()),target_scene_ids=ids,visual_cues=[dict(start_offset_sec=0,end_offset_sec=n/30,source_start_sec=a,source_end_sec=b,note=s)]))
  for u,v,k,r in clips:plan['clips'].append(dict(clip_index=len(plan['clips'])+1,segment_id=sid,source_start_sec=u,source_end_sec=v,target_duration_sec=k/30,speed_factor=r,zoom_factor=1.08))
sc.update(movie_title=script["movie_title"],themes=["Trách nhiệm trước hậu quả","Gia đình và sự hy sinh","Lòng tin giữa các thế giới"],overall_plot_summary="Khi các vũ trụ va chạm, Reed tập hợp nhiều đội để tách các hành tinh. Doom tìm cách dựng thế giới do chính mình cai trị.")
for item in sc["scenes"]:
 if item["start_sec"]>=8200 and item["end_sec"]<=8925: item["copyright_risk_note"]="AVOID: ảnh tĩnh cuối tệp"
if len(sys.argv)==1:
 for name,data in [('scene_map',sc),('review_script',script),('synced_script',script),('edit_plan',plan)]:Path(name+'.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
Path('concat.txt').write_text('\n'.join(parts))
subprocess.run(['ffmpeg','-y','-loglevel','error','-f','concat','-safe','0','-i','concat.txt','-i','mix.wav','-c:v','copy','-c:a','aac','-b:a','160k','-movflags','+faststart',moviefile],check=True)



