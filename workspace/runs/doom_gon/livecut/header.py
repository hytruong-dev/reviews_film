from pathlib import Path
import re,subprocess as sp
src=Path('live.ass').read_text(encoding='utf8')
ass=src.split('Dialogue:')[0]
qs=['ĐỂ CỨU CON, BẠN DÁM|ĐÁNH ĐỔI CẢ VŨ TRỤ?','ĐIỀU GÌ KHIẾN|THẦN SẤM SỢ HÃI?','TẠI SAO DOOM|ĐỔI MỤC TIÊU?','CON TRAI STEVE|ĐÃ BIẾN ĐÂU?','THOR QUỲ GỐI|ĐỂ XIN ĐIỀU GÌ?','VÌ SAO STEVE NHẬN RA|PEGGY GIẢ?']
times=['0:'+x[:5]+'.00' for x in Path('chap.txt').read_text(encoding='utf8').splitlines()]+['0:07:20.77']
for a,b,q in zip(times,times[1:],qs):
 x,y=q.split('|')
 ass+=f'Dialogue: 0,{a},{b},Main,,0,0,0,,'+r'{\pos(960,60)\fs68\bord0\shad0\i1}'+x+r' {\c&H32DBFF&}'+y+'\n'
Path('headers.ass').write_text(ass,encoding='utf8')
def stamp(v):return '0'+v.replace('.',',')+'0'
Path('Viet.srt').write_text('\n\n'.join(f'{i+1}\n{stamp(a)} --> {stamp(b)}\n{txt}' for i,(a,b,txt) in enumerate(re.findall(r'Dialogue: 0,([^,]+),([^,]+),.*?\}([^\n]+)',src))),encoding='utf8')
sp.run(['ffmpeg','-v','error','-y','-i','Ba_Nguoi_Cha_Avengers.mp4','-i','Viet.srt','-map','0:v','-map','0:a','-map','1:s','-c:s','mov_text','-metadata:s:s:0','language=vie','-disposition:s:0','0','-vf','drawbox=x=0:y=0:w=iw:h=82:color=black:t=fill,ass=headers.ass','-c:a','copy','-c:v','libx264','-preset','veryfast','-crf','18','-threads','6','-movflags','+faststart','-progress','header.log','Avengers_Ba_Nguoi_Cha.mp4'],check=True)
