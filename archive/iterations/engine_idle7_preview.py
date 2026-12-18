from engine_idle7 import *
import csv,os,datetime
rows=list(csv.DictReader((Path(os.environ['BB_THREAD_STORAGE'])/'ENG01-133417.csv').open()))[291:321]
ts=np.array([datetime.datetime.fromisoformat(r['time']).timestamp() for r in rows])
t=np.arange(25*rate)/rate
def read(k):return np.interp(t,ts-ts[0],[float(r[k]) for r in rows])
n=read('n2_1')
clips=[]
for proj in [p.root/'Wwise03-R1B-E1-Sharp' if wide else p.root/'Wwise03-R1B-E1-Pass' if sharp else R,S]:
 v.D=proj
 if wide and proj==S and '--draft' in sys.argv:
  v.tree=modify(p.ET.parse(p.actor(R)))
  v.D=R
 else:v.tree=p.ET.parse(p.actor(proj))
 y=sum(v.stems(1,(t,40,n,read('int_1'),None),True)[:2])
 clips.append(y*np.clip(np.minimum(t,25-t)/.12,0,1))
 def band(lo,hi):
  w=signal.sosfilt(signal.butter(4,[lo,hi],fs=rate,btype='bandpass',output='sos'),y)
  return 10*np.log10(np.mean(w.reshape(-1,rate//2)**2,axis=1))
 a=band(3200,4800)
 print('peak',np.argmax(a)/2,n[np.argmax(a)*rate//2],a.max(),'idle',np.mean(a[-8:-1]))
 print(a[4:30:2].round(1))
assert np.max(abs(clips[0][n<=46]-clips[1][n<=46]))<1e-6
out=np.r_[clips[0],np.zeros(rate),clips[1]]
if sharp:
 assert np.max(abs(clips[0][n>=59.5]-clips[1][n>=59.5]))<1e-6
 print('raw peak',abs(out).max())
out*=(.42 if sharp else .78)/np.max(abs(out))
path=v.dest/('E1-long-AB.wav' if wide else 'E1-sharp-AB.wav' if sharp else 'E1-pass-AB.wav')
if wide:
 from scipy.ndimage import uniform_filter1d
 def width(x):
  w=signal.sosfilt(signal.butter(4,[3200,4800],fs=rate,btype='bandpass',output='sos'),x)
  level=10*np.log10(uniform_filter1d(np.mean(w.reshape(-1,480)**2,axis=1),50))
  j=level.argmax()
  low=level<level[j]-3
  l=j-low[:j+1][::-1].argmax()
  r=j+low[j:].argmax()
  print('start, peak, end, width, max',l/100,j/100,r/100,(r-l)/100,level[j])
  return r-l,level[j]
 before,after=map(width,clips)
 if '--draft' in sys.argv:sys.exit(0)
 assert abs(after[0]/before[0]-2)<.04 and abs(after[1]-before[1])<.3
wavfile.write(path,rate,np.rint(out*32768).astype('<i2'))
assert np.max(abs(p.read(path)-out))<1.6e-5
print('peak and idle',t[n>=50.5][0],t[n>=59.5][0])
