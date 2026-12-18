from motor07_preview import *
voices=sources()
def field(a,angle,radius,n2):
    ax=np.deg2rad(np.array(angle))
    eye=center+np.stack([radius*np.sin(ax),radius*ax*0,radius*np.cos(ax)],axis=-1)
    groups={}
    for i,side,k,pcm,v,c in voices:
        d=eye-xyz[i-1]
        r=np.linalg.norm(d,axis=-1)
        theta=np.degrees(np.arccos(np.clip(d[...,2]/r,-1,1)))
        z=10**((v['Volume']+np.interp(n2,*c['Volume'])+response(a[k],r,theta,side))/10)*np.mean(pcm**2)
        groups[k]=groups.get(k,0)+z
    return 10*np.log10(sum(groups.values()))

import hashlib
import shutil
from gsh01_author import listing, verifyconsole
from motor07 import author,prefix
def check():
    target=D/'author'
    if not target.exists():
        shutil.copytree(B,target,ignore=shutil.ignore_patterns(
            '.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
        author(target)
    assert (target/m.ATT_REL).read_bytes()==generate()
    assert (D/'candidate'/m.ATT_REL).read_bytes()==generate()
    installed=Path('F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev/SimObjects/Airplanes/TU154M_NATIVE/common/sound')
    bank=digest(installed/'D30KU_Tu154M.PC.PCK')
    if bank==digest(B/'GeneratedPCK/D30KU_Tu154M.PC.PCK'):
        print('DEV baseline DOOR-02')
    else:
        assert bank=='a49a6fd213eb96939b532c6db9f2553e892b682b1503b7658a210bce4d85dc6a'
        print('DEV MOTOR-07 B')
    assert digest(installed/'sound.xml')==digest(B/'Stage/sound.xml')
    orig={k:v for k,v in listing(B).items() if not k.startswith(('GeneratedSoundBanks','GeneratedPCK'))}
    assert listing(target)==orig|{str(m.ATT_REL):digest(target/m.ATT_REL)}
    assert verifyconsole(B)==verifyconsole(target)
    a,b=[profiles(ET.parse(f/m.ATT_REL)) for f in (B,target)]
    def atts(path):
        return {v.get('Name'):ET.tostring(v) for v in ET.parse(path).iter('Attenuation')}
    left,right=atts(A),atts(target/m.ATT_REL)
    assert set(left)==set(right)
    assert {k for k in left if left[k]!=right[k]}=={prefix+str(k) for k in (0,3,5,6,7,8,9,10,11)}
    res={}
    for n2 in (60,75,82,90,96,100):
        res[n2]={}
        for r in (12,20,30,50,100):
            vals=[]
            for prof in (a,b):
                levels=field(prof,np.arange(361),r,n2)
                vals.append([round(float(np.max(abs(np.diff(levels)))),4),round(float(np.ptp(levels)),3)])
            res[n2][r]=vals
            assert vals[1][0]<vals[0][0],(n2,r,vals)
        print(n2,res[n2][20])
    for n in (5,6,7,8,9,10,11):
        x,y=points(b[n],'VolumeDry')
        assert np.all(np.diff(y)<=0)
        assert np.allclose(np.interp([500,1000,2200,3000],x,y),np.interp([500,1000,2200,3000],*points(a[n],'VolumeDry')))
    (D/'polar.json').write_text(json.dumps(res,indent=2))
    print('PASS 30 angle sweeps, only nine exterior profiles changed')
if __name__=='__main__':check()
