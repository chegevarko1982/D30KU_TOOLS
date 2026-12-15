"""Recreate EXT-START C locally from the approved bank recordings."""
from pathlib import Path
import numpy as np
from scipy import signal
from scipy.io import wavfile

import bank_index
import door01_demo as d
from motor_start import REF, HASH
from window_sources import SDK_AUDIO as src, FS as fs, _loop


def read(name):
    if name[0].isdigit():
        row, = [v for v in bank_index.catalog()['files'] if v['id']==name]
        f=bank_index.extract(row)
    else:
        f=src/('d30_e3_right_outside_'+name+'.wav')
    rate,x=wavfile.read(f)
    x=x.astype(float).reshape(len(x),-1).mean(1)/32768
    return signal.resample_poly(x,fs,rate) if rate!=fs else x


def render():
    def band(x,lo,hi):
     return signal.sosfilt(signal.butter(3,[lo,hi],fs=fs,btype='bandpass',output='sos'),x)
    def smooth(t):
     a=np.clip(t,0,1)
     return a*a*(3-2*a)
    def norm(x,target,at):
     ref=x[(t>=at[0])&(t<at[1])]
     return x*10**((target-d.rms_db(ref))/20)
    t=np.arange(fs*37)/fs
    def rate(t,knots,v):
     return np.cumsum(np.interp(t,knots,v))-v[0]
    def samp(x,idx):
     return np.interp(idx,np.arange(len(x)),x,left=0,right=0)
    u=t-20
    start=read('46383-427')
    ix=rate(t,[0,6,12,17,20,22],[.8,.61,.62,.75,.9,.95])
    st=samp(start,ix)
    st=norm(band(st,85,12000),-21,[15,19])
    st*=np.cos(np.pi/2*smooth((u+.3)/1.9))
    # Retain a unique part of the second recording, after the common start.
    burn=samp(read('46383-433'),4.15*fs+rate(u.clip(min=0),[0,6,17],[.63,.8,.93])-20*.63*fs)
    burn=norm(band(burn,95,9000),-20,[24,30])*np.sin(np.pi/2*smooth((u+.25)/2.1))
    core=samp(read('56076-011'),u*fs*.98)
    core=norm(band(core,44,380),-24,[21,28])*smooth(u/1.35)
    def spin(name,r,target,gate):
     z=_loop(read(name),rate(t,[0,8,17,20,25,31,37],r),1,0)
     return norm(z,target,[30,36])*gate
    whine=spin('compressor_whine_low',[.22,.34,.50,.55,.72,.86,.97],-21,smooth((t-8)/19))
    aux=spin('compressor_whine_low_aux',[.19,.28,.40,.48,.60,.77,.94],-25,smooth((t-6)/20))
    air=spin('exhaust_broadband_bed',[.44,.55,.61,.63,.70,.79,.87],-27,smooth((t-5)/19))
    rum=norm(band(samp(read('56076-004'),t*fs*.945),50,410),-29,[14,18])*(1-smooth((u+.4)/1.7))
    tail=smooth((u-9)/7)
    x=st+rum*1.36+burn*.74*(1-.80*tail)+core*1.36+whine*1.14+aux*1.14+air
    x=band(x,34,15000)
    z=d.fade_edges(np.column_stack([x,x]),.3)
    return z*10**((-19-d.measure_lufs(z))/20)


def restore():
    import hashlib
    import io
    buf=io.BytesIO()
    wavfile.write(buf,fs,np.rint(render()*32768).astype('<i2'))
    raw=buf.getvalue()
    if hashlib.sha256(raw).hexdigest()!=HASH:
        raise ValueError('EXT-START C does not match approved SHA-256')
    if REF.exists():
        if REF.read_bytes()!=raw:
            raise ValueError('Existing local reference differs')
    else:
        REF.parent.mkdir(parents=True,exist_ok=True)
        with REF.open('xb') as f:
            f.write(raw)
    print('EXT-START C reference PASS',HASH[:12])


if __name__=='__main__':
    restore()
