from pathlib import Path
import subprocess as sp,sys
ass=Path('../livecut/live.ass').read_text(encoding='utf8').split('Dialogue:')[0]
def text(x,y,size,txt,color='FFFFFF',border=8,alpha='00'):
 global ass
 ass+=f'Dialogue: 0,0:00:00.00,0:39:00.70,Main,,0,0,0,,'+r'{\pos(%s,%s)\fs%s\bord%s\shad1\1c&H%s&\alpha&H%s&}'%(x,y,size,border,color,alpha)+txt+'\n'
text(960,59,62,'Nếu Chỉ Cứu Được Một Trái Đất, Bạn Chọn Bên Nào?','42E2FF')
text(960,1017,58,'Review Phim: Avengers – Ngày Tận Thế (2026)')
text(174,862,37,'Trạm Cày Đêm','FFFFFF',3,'72')
text(174,905,29,'Review Phim','42E2FF',2,'72')
Path('look.ass').write_text(ass,encoding='utf8')
vf=r"[0:v]scale=1280:720:flags=fast_bilinear,crop=1260:552:10:84,pad=1280:720:10:84:color=0xD5A41A,drawbox=x=8:y=82:w=1264:h=556:t=2:c=0x674B05,drawbox=x=0:y=0:w=iw:h=6:t=fill:c=0xF9D84B,drawbox=x=0:y=715:w=iw:h=6:t=fill:c=0xA07002,ass=look.ass[v];[1:v]scale=84:84,format=yuva420p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':a='153*clip(42-hypot(X-41.5,Y-41.5),0,1)'[l];[v][l]overlay=32:110[out]"
args=['ffmpeg','-hide_banner','-loglevel','error','-y','-threads','4','-i','../final_review.mp4','-i','../../../../assets/branding/tram_cay_dem/youtube-logo-800x800.png','-filter_complex',vf,'-map','[out]','-map','0:a','-map_chapters','0','-c:v','libx264','-preset','veryfast','-crf','20','-threads','6','-g','60','-c:a','copy','-progress','status.txt','-movflags','+faststart']
sp.run(args+(['-t','15','test.mp4'] if len(sys.argv)>1 else ['Avengers_Tram_Cay_Dem_39p.mp4']),check=True)
