from cut import *
import sys
s=Path('join.py').read_text(encoding='utf8').split("subprocess.run(['ffmpeg'")[0]
exec(s)
exec(Path('chapters.py').read_text(encoding='utf8'))
times=[]
frame=0
for entry,l in zip(script['segments'],seq):
 a=int(l.split()[0])
 if a in chapters:times.append((round(frame*1000/30),chapters[a]))
 frame+=round(entry['actual_audio_duration_sec']*30)
data=";FFMETADATA1\ntitle=Avengers – Ngày Tận Thế | Review chi tiết\nartist=Trạm Cày Đêm\n"
for (start,title),(end,_) in zip(times,times[1:]+[(round(frame*1000/30),'')]):
 data+=f'[CHAPTER]\nTIMEBASE=1/1000\nSTART={start}\nEND={end}\ntitle={title}\n'
Path('metadata.txt').write_text(data,encoding='utf8')
old=Path('pre_fix.mp4')
if not old.exists():Path(moviefile).rename(old)
ff=['ffmpeg','-y','-loglevel','error','-f','concat','-safe','0','-i','concat.txt','-i',str(old),'-i','metadata.txt','-map','0:v','-map','1:a','-map_metadata','2','-map_chapters','2','-c','copy','-movflags','+faststart',moviefile]
subprocess.run(ff,check=True)
