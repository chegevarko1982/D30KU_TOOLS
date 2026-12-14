"""Plot the measured preview band and recorded N2 on the same timeline."""
from pathlib import Path
import csv,os,datetime
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator
from scipy import signal
from scipy.io import wavfile
import numpy as np
root=Path(__file__).parent/'EngineAcousticV2'
rows=list(csv.DictReader((Path(os.environ['BB_THREAD_STORAGE'])/'ENG01-133417.csv').open()))[291:321]
ts=np.array([datetime.datetime.fromisoformat(r['time']).timestamp() for r in rows])
ts-=ts[0]
n2=np.array([float(r['n2_1']) for r in rows])
import sys
sharp='--sharp' in sys.argv
prefix='E1-sharp' if sharp else 'E1-pass'
sr,x=wavfile.read(root/(prefix+'-AB.wav'))
assert sr==48000 and len(x)==51*sr
def band(y):
    z=signal.sosfilt(signal.butter(4,[3200,4800],fs=sr,btype='bandpass',output='sos'),y/32768.)
    return 10*np.log10(np.mean(z.reshape(-1,sr//2)**2,axis=1))
a,b=band(x[:25*sr]),band(x[26*sr:])
t=np.arange(.25,25,.5)
j=b.argmax()
peak=t[j]
rpm=np.interp(peak,ts,n2)
def first(r):
    k=np.where(n2>=r)[0][0]
    return np.interp(r,n2[k-1:k+1],ts[k-1:k+1])
crest=first(50.5)
idle=first(59.5)
ix=(t>=idle)&(t<24.5)
level=lambda y:10*np.log10(np.mean(10**(y[ix]/10)))
print(peak,rpm,crest,idle,b[j],level(b),b[j]-level(b),a.max()-level(a))
with (root/(prefix+'-graph.csv')).open('w',newline='') as f:
    w=csv.writer(f);w.writerow(['s_center','N2_pct','E1_pass_band_dBFS' if sharp else 'R1B_band_dBFS',prefix+'_band_dBFS'])
    w.writerows(np.round(np.stack([t,np.interp(t,ts,n2),a,b],axis=1),4))
navy='#172f46'; teal='#007b73'; grey='#738395'; red='#bb401d'
plt.rcParams.update({'font.family':'DejaVu Sans','text.color':navy,'axes.labelcolor':navy,'xtick.color':navy,'ytick.color':navy,'font.size':11})
fig,(ax,lo)=plt.subplots(2,1,figsize=(12,7.4),sharex=True,gridspec_kw={'height_ratios':[1.55,1]})
fig.subplots_adjust(left=.085,right=.97,top=.815,bottom=.165,hspace=.22)
fig.text(.085,.927,'Ту-154М   /   Свист компрессора № 1 при выходе на малый газ',size=19,weight='bold')
fig.text(.085,.874,'Место бортинженера    •    Офлайн-микс двигателя    •    Полоса 3,2–4,8 кГц    •    RMS за 0,5 с',size=12,color=grey)
for q in (ax,lo):
    q.set_xlim(0,25)
    q.axvspan(idle,25,color='#e3f3ee')
    q.grid(axis='y',color='#dce4eb',lw=.8)
    q.spines[:].set_visible(False)
    q.tick_params(length=0,pad=8)
    for sec,col in [(peak,red),(crest,'#9066ae'),(idle,teal)]:
        q.axvline(sec,color=col,ls=':',lw=1.5)
ax.set_ylim(-41,-20)
ax.set_yticks([-39,-36,-33,-30,-27,-24,-21])
ax.set_ylabel('Уровень, дБFS',labelpad=9)
if sharp:
    ax.set_ylim(-48,-20)
    ax.set_yticks([-46,-43,-40,-37,-34,-31,-28,-25,-22])
ax.plot(t,a,color=grey,lw=2,ls='--',label='E1 Pass' if sharp else 'R1B   /   раньше')
ax.plot(t,b,color=teal,lw=2.7,label='E1 Sharp' if sharp else 'E1 Pass   /   новая кривая')
ax.scatter(peak,b[j],s=70,color=red,zorder=5,edgecolor='white')
ax.annotate(f'Пик в смеси   {b[j]:.1f} дБFS',xy=(peak,b[j]),xytext=(.15,-21.5),color=red,weight='bold',arrowprops=dict(arrowstyle='-',color=red))
ax.text(7.05,-21.5,'Пик кривой Wwise',color='#774696',weight='bold')
ax.text(7.05,-23,'50,5% N2',color='#774696')
ax.text(18.65,-26.3,'Малый газ',weight='bold',color=teal)
ax.text(18.65,-28.3,f'В среднем {level(b):.1f} дБFS',color=teal)
ax.text(18.65,-30.3,f'Спад на {b[j]-level(b):.1f} дБ',color=teal,weight='bold')
ax.legend(frameon=True,facecolor='white',framealpha=1,edgecolor='none',loc='lower left',fontsize=11)
lo.set_ylim(42,63)
lo.set_yticks([45,50,55,60])
lo.plot(ts,n2,'o-',color=navy,lw=2,ms=4)
lo.scatter(peak,rpm,color=red,s=65,edgecolor='white',zorder=5)
lo.text(peak-.3,rpm+2,f'{rpm:.1f}%',ha='right',color=red,weight='bold')
lo.text(idle+.38,55.8,'≈ 60% N2',color=teal,weight='bold')
lo.set_ylabel('N2, %',labelpad=9)
lo.set_xticks(np.arange(0,26,2))
lo.set_xlabel('Время от начала каждого фрагмента, с',labelpad=9)
fig.text(.085,.038,'N2 по телеметрии ENG01, шаг около 1 с. Пунктирные вертикали показывают моменты пиков и достижение 59,5% N2.',size=10,color=grey)
for txt in fig.findobj(matplotlib.text.Text):
    import re
    txt.set_text(re.sub(r'(?<=\d)\.(?=\d)',',',txt.get_text()))
    if txt.get_text().startswith('Пик в смеси'):txt.set_bbox(dict(facecolor='white',edgecolor='none',pad=1))
fig.savefig(root/(prefix+'-graph.png'),dpi=145)
