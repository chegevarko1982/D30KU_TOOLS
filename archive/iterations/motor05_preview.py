"""MOTOR-05 offline rear orbit, 95% N2, 45 m from engine centroid."""
import json
import numpy as np
from scipy.io import wavfile
from exterior_pass import ENGINES
from motor02_check import ENGINE_PHASE_OFFSET, FS, gain, baked_loop, source_pcm, measure_lufs
from motor05_build import PROJECT, BASE, d


def orbit(project, name):
    voices = json.loads((project/name).read_text())
    t = np.arange(16*FS)/FS
    theta = np.radians(12*(t-8))
    out = np.zeros((len(t), 2))
    for i,(x,z) in enumerate(ENGINES-ENGINES.mean(axis=0),1):
        lat = 45*np.sin(theta)-x
        aft = 45*np.cos(theta)+z
        radius = np.hypot(lat,aft)
        angle = np.degrees(np.arccos(aft/radius))
        pan = np.sin(np.arctan2(lat,aft)-theta)
        stereo = np.sqrt(.5*np.stack((1-pan,1+pan),axis=1))
        for v in voices:
            if not v['event'].startswith(f'eng{i}_combustion_motor_'):
                continue
            ctrl = {k:np.interp(95,*zip(*q)) for k,_,q in v['curves']}
            level = v['volume']+ctrl['Volume']
            if level < -85:
                continue
            rate = 2**((ctrl['Pitch']+v['pitch'])/1200)
            wave = baked_loop(source_pcm(project/d.ORIG_REL/v['file']),t*FS,rate,ENGINE_PHASE_OFFSET[i])
            inner,outer,floor = v['cone']
            # Same amplitude interpolation as the earlier offline auditions.
            off = 180-angle if v['event'].endswith('intake') else angle
            fac = np.clip((2*off-inner)/(outer-inner),0,1)
            direct = 1-fac*(1-gain(floor))
            if project==PROJECT and '_compressor_whine_' in v['name']:
                np.testing.assert_allclose(direct[angle<=15],gain(-96),atol=1.e-10)
                assert np.all(direct[angle>=30]==1)
            out += stereo*(wave*gain(level)*direct*np.minimum(1,v['distance']/radius))[:,None]
    return out*np.minimum(1,np.minimum(t,t[-1]-t)/.2)[:,None]


if __name__ == '__main__':
    old = orbit(BASE,'MOTOR04.json')
    new = orbit(PROJECT,'MOTOR05.json')
    scale = min(gain(-21-measure_lufs(new)),.9/max(np.max(abs(k)) for k in (old,new)))
    for label,y in [('MOTOR05',new),('APU06-MOTOR05',np.concatenate([old,np.zeros((FS,2)),new]))]:
        output = d.ROOT/'.astra/motor05'/(label+'.wav')
        wavfile.write(output,FS,np.rint(y*scale*32767).astype('<i2'))
        print(label,measure_lufs(y*scale),np.max(abs(y*scale)))
