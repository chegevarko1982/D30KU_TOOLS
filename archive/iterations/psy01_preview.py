"""Offline mono audition of the E1 start transition. Not a recording of MSFS."""
import re, subprocess
from pathlib import Path
from psy01 import A,B,actor,read,ET,np,wave,root
rate=48000
t=np.arange(rate*20)/rate
n2=np.interp(t,[0,4,20],[17,21,37])
gate=np.interp(t,[0,4,20],[0.52,0.52,0.66])

def curve(s,prop):
    y=0.
    for r in s.findall('./ObjectLists//RTPC'):
        if r.find('.//Property').get('Value')!=prop: continue
        gp=r.find('.//ObjectRef').get('Name')
        x={'D30KU_APU_RPM':99,'D30KU_T154SND_ENG_MIX':1,'D30KU_T154SND_MASTER_CUT':0,
           'SIMVAR_TURB_ENG_N2_1':n2,'D30KU_T154SND_E1_INT_G':gate}[gp]
        pts=[(float(p.findtext('XPos')),float(p.findtext('YPos'))) for p in r.iter('Point')]
        y=y+np.interp(x,*zip(*pts))
    return y

def render(proj):
    tree=ET.parse(actor(proj))
    group=tree.find(".//BlendContainer[@Name='d30_e1_inside_continuous']")
    mix=np.zeros_like(t)
    for s in tree.iter('Sound'):
        name=s.get('Name')
        if not ('e1_' in name or name.startswith('d30_apu')) or name.endswith('shutdown'): continue
        loop=name.startswith('e1_in')
        vol=float(s.findtext("./PropertyList/Property[@Name='Volume']/ValueList/Value"))+curve(s,'Volume')
        if loop: vol+=curve(group,'Volume')
        if np.max(vol)<-80:continue
        samples=read(proj/'Originals/SFX'/s.findtext('.//AudioFile'))
        speed=2**(curve(s,'Pitch')/1200)
        if loop or name.endswith('rpm'):
            idx=np.cumsum(np.broadcast_to(speed,t.shape)) if not loop else np.cumsum(np.where(t>=4,speed,0))
            val=np.interp(idx%len(samples),np.arange(len(samples)),samples)
            if loop:val[t<4]=0
        else:
            val=np.interp((t+(16 if name.endswith('starter') else -4))*rate,np.arange(len(samples)),samples,left=0,right=0)
        mix+=val*10**(vol/20)
    return mix*np.clip(np.minimum(t,20-t)/0.07,0,1)

def loud(x):
    out=subprocess.run(['ffmpeg','-hide_banner','-nostats','-f','f32le','-ar','48000','-ac','1','-i','-',
        '-filter:a','ebur128','-f','null','-'],input=x.astype('<f4').tobytes(),capture_output=True,check=True)
    return float(re.findall(rb'I:\s+(-?[0-9.]+) LUFS',out.stderr)[-1])

if __name__=='__main__':
    a,b=map(render,(A,B))
    ia,ib=loud(a),loud(b)
    print('raw LUFS',ia,ib)
    b*=10**((ia-ib)/20)
    k=min(10**((-22-ia)/20),0.82/max(abs(a).max(),abs(b).max()))
    a*=k
    b*=k
    print('matched LUFS',loud(a),loud(b),'difference RMS',np.sqrt(np.mean((a-b)**2)))
    with wave.open(str(root/'PSY-01-AB.wav'),'wb') as f:
        f.setparams((1,2,rate,0,'NONE','NONE'))
        f.writeframes(np.rint(np.concatenate([a,np.zeros(rate),b])*32768).astype('<i2').tobytes())
