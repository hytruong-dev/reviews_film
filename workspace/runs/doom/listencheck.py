from cut import *
import numpy as np
os.environ['OPENBLAS_NUM_THREADS']='1'
subs={l.split()[0]:l for l in Path("names.txt").read_text(encoding="utf8").splitlines() if "Riết" not in l}
scores=[]
for j,ll in enumerate(lines(),1):
 l=subs.get(ll.split()[0],ll)
 f=Path('audio/'+key(l)+'.wav')
 if not f.exists():continue
 with wave.open(str(f)) as w:x=np.frombuffer(w.readframes(w.getnframes()),'<i2')[::4].astype(float)
 x=x[-60000:]
 spec=abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(x,480)[::240]*np.hanning(480)))[:,1:201]
 z=np.log(1+spec.reshape(len(spec),40,5).mean(2))
 z-=z.mean(axis=0)
 z/=np.linalg.norm(z,axis=1,keepdims=True)+1e-5
 v=z@z.T
 matches=[]
 for i in range(28,min(120,len(z)-30)):
  q=v.diagonal(i)
  matches.append((np.convolve(q,np.ones(min(i,45))/min(i,45),'valid').max(),i))
 scores.append((*max(matches),j))
print(sorted(scores,reverse=True)[:8])
