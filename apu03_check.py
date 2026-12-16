"""Verify the global APU gain with isolated WWU renders at the captain seat."""
import numpy as np
from scipy.io import wavfile

import apu03_build as apu
import window_listen as w


def check(base=apu.BASE, project=apu.PROJECT, name="apu03"):
    n,t = w.demo.make_ctrl_grid(3.)
    xyz = np.broadcast_to(w.window.CAPTAIN,(len(t),3))
    projects = [w.WindowWwiseProject(p) for p in (base,project)]
    takes = [[],[]]
    for door, emitter in ((.1,'apu'),(.55,'apu'),(1.,'apu'),(.1,'left'),(.1,'right')):
        controls = w.demo.make_rtpcs(len(t),door,'idle_low')
        controls.update(dict.fromkeys(w.WINDOW_PARAMS,1.))
        controls.update({w.GPU_ACTIVE:0.,w.TAS:0.,'D30KU_APU_RPM':100.})
        for i,p in enumerate(projects):
            if emitter != 'apu':
                leaves = p.emitters[emitter].leaves
                leaves[:] = [leaf for leaf in leaves if 'apu' in leaf.name]
                assert len(leaves) == 1
            takes[i].append(p.render_emitter(emitter,xyz,controls,n,t,apply_ramping=False))
        a,b = (k[-1] for k in takes)
        assert np.max(abs(a)) > 1e-7
        np.testing.assert_allclose(b,apu.GAIN*a,atol=1e-9)
        print(emitter,door,round(10*np.log10(np.sum(b*b)/np.sum(a*a)),5),'dB')
    dest = apu.d.ROOT/'.astra'/name
    dest.mkdir(exist_ok=True,parents=True)
    a,b = (w.demo.fade_edges(k[0]) for k in takes)
    pair = np.concatenate((a,np.zeros((w.demo.FS//2,2)),b))
    wavfile.write(dest/'APU-AB.wav',w.demo.FS,np.rint(pair*24000/np.max(abs(pair))).astype('<i2'))


if __name__ == '__main__':
    check()
