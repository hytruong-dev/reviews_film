from pathlib import Path
import os,subprocess
from PIL import Image,ImageDraw
os.chdir(Path(__file__).parent)
movie=next(Path('../../input_movies').glob('Avengers*.mp4'))
times=[5225,5170,5205,5244,2029,5312,5324,5372,5388,5435,5445,5459,4706,5485]
out=Image.new('RGB',(880,len(times)*100))
for j,t in enumerate(times):
 subprocess.run(['ffmpeg','-loglevel','error','-y','-ss',str(t),'-i',str(movie),'-frames:v','1','-vf','fps=1,scale=210:92,tile=4x1','row.jpg'],check=True)
 out.paste(Image.open('row.jpg'),(40,j*100))
 ImageDraw.Draw(out).text((1,j*100+25),str(t))
out.save('rows.jpg',quality=92)
