"""EXT-START C. Split the approved close-up at light-off and bridge to N2-driven idle."""
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
from scipy.io import wavfile
from scipy import signal
from window_sources import SDK_AUDIO, FS, _loop
import door01_check as d

REF = d.ROOT/'.astra/extstart/EXT-START-C.wav'
HASH = 'b502e91ac6a07ea918bd4a62a086af9653e1bb7d749ebf5fb08dcc63b05cd834'
START = 'motor_c_starter.wav'
BURN = 'motor_c_lightoff.wav'
LOOP = (16.5,20.)
FADE = 1.2
N2 = [(0,-200),(4,-200),(10,-30),(15,0),(37,0),(40,-.7),(43,-1.7),
      (45,-3),(47,-5),(48,-7),(49,-11),(50,-22),(51,-60),(52,-200),(120,-200)]


def ease(x):
    a=np.clip(x,0,1)
    return a*a*(3-2*a)


def generate():
    assert d.sha256_file(REF)==HASH
    sr,ref=wavfile.read(REF)
    assert sr==FS and ref.shape==(37*FS,2) and np.array_equal(ref[:,0],ref[:,1])
    ref=ref[:,0].astype(float)/32768
    lo,hi=[round(t*FS) for t in LOOP]
    starter=ref[:hi].copy()
    # Do not let a delayed start play ignition. Hold an equal-power seam to the roll.
    n=round(.42*FS)
    w=ease(np.arange(n)/n)*np.pi/2
    starter[-n:]=starter[-n:]*np.cos(w)+starter[lo-n:lo]*np.sin(w)
    # Light-off is a separate Start -> On event. Preserve its time relative to that event.
    t=np.arange(34*FS)/FS
    burn=np.zeros_like(t)
    burn[:17*FS]=ref[hi:]
    burn*=np.sin(np.clip(t/FADE,0,1)*np.pi/2)
    # The demo fades out at 37 s. Rejoin running textures before that editorial fade.
    bridge=np.zeros_like(t)
    for name,pitch,target in [('compressor_whine_low',.963,-22.6),
                              ('compressor_whine_low_aux',.948,-26.6),
                              ('exhaust_broadband_bed',.883,-31.)]:
        rate,pcm=wavfile.read(SDK_AUDIO/('d30_e3_right_outside_'+name+'.wav'))
        assert rate==FS
        phase=np.cumsum(np.interp(t,[0,14,18,29,34],[pitch-.10,pitch-.04,pitch,pitch+.024,pitch+.03]))
        y=_loop(pcm.astype(float)/32768,phase,1.,0.)
        bridge+=y*(10**(target/20)/np.std(y))
    w=ease((t-15)/1.65)*np.pi/2
    burn=burn*np.cos(w)+bridge*np.sin(w)
    burn*=1-ease((t-30)/4)
    result={}
    for file,y in ((START,starter),(BURN,burn)):
        assert np.isfinite(y).all() and np.max(np.abs(y))<.96
        result[file]=np.rint(y*32768).astype('<i2')
    return result


def author(root,add):
    presets=root.find('EngineSoundPresets')
    sim=root.find('SimVarSounds')
    for idx in ('1','2','3'):
        old,=presets.findall(f"Sound[@WwiseEvent='Starter'][@EngineIndex='{idx}'][@ViewPoint='Outside']")
        presets.remove(old)
        base=sim.find(f"Sound[@WwiseEvent='eng{idx}_starter_inside']")
        start=f'motor_e{idx}_outside_starter'
        ignite=f'eng{idx}_combustion_start_outside'
        n2='SIMVAR_TURB_ENG_N2_'+idx
        master='D30KU_T154SND_MASTER_CUT'
        mix='D30KU_T154SND_ENG_MIX'
        xyz={k:base.get(k) for k in ('PositionX','PositionY','PositionZ')}
        node=ET.SubElement(sim,'Sound',WwiseData='true',WwiseEvent=start,SimVar='GENERAL ENG STARTER',
                           Index=idx,Units='Bool',Continuous='true',ViewPoint='Outside',
                           FadeOutType='2',FadeOutTime=str(FADE),**xyz)
        ET.SubElement(node,'Range',LowerBound='0.5',UpperBound='1.5')
        req=ET.SubElement(node,'Requires',SimVar='GENERAL ENG COMBUSTION',Units='Bool',Index=idx)
        ET.SubElement(req,'Range',LowerBound='-0.5',UpperBound='0.5')
        ET.SubElement(node,'WwiseRTPC',LocalVar='T154SND_eng_mix',RTPCName=mix)
        add(start,start,START,'jetwhine_outside_generic',True,0.,
            [('Volume',mix,[(0,-200),(1,0)])],60)
        old,=root.findall(f"./EngineSoundTransitions/Sound[@WwiseEvent='eng{idx}_combustion_start'][@ViewPoint='Outside']")
        for key in ('FileName','CustomSuffix','FullScaleDistance'):
            del old.attrib[key]
        old.attrib.update(WwiseData='true',WwiseEvent=ignite)
        old[:]=[]
        ET.SubElement(old,'WwiseRTPC',LocalVar='T154SND_master_cut',RTPCName=master)
        ET.SubElement(old,'WwiseRTPC',SimVar='TURB ENG N2',Units='PERCENT',Index=idx,RTPCName=n2)
        add(ignite,'motor_e'+idx+'_outside_ignition',BURN,'combustion_outside_generic',False,0.,
            [('Volume',master,[(0,0),(1,-200)]),('Volume',n2,N2)],60)
