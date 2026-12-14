"""Guarded DEV source switch. Never modify Packages or the installed aircraft."""
import json, sys, shutil, tempfile, os
import xml.etree.ElementTree as ET
from pathlib import Path
from wwise03_build import b, project, guard, sha, w2, backup, validate, pck

stage=project/'Stage'
w3=json.loads((project/'Stage.json').read_text())
if set(w3)!=set(w2): raise ValueError('Bad stage manifest')

def audit():
    guard(stage,w3)
    guard(backup,w2)
    validate(stage)
    bank=project/'GeneratedSoundBanks/Windows/D30KU_Tu154M.xml'
    root=ET.parse(bank)
    media={m.get('Id'):m.findtext('ShortName') for m in root.findall('.//Media/File')}
    records=json.loads((project/'Normalization.json').read_text())
    assert len(records)==len(media)==48
    assert {r['name']+'.wav' for r in records}==set(media.values())
    for r in records:
        name=r['name']+'.wav'
        assert sha(b.AUDIO_DIR/name)==r['sha_source']
        assert sha(project/'Originals/SFX'/name)==r['sha_normalized']
    assert bank.with_suffix('.bnk').read_bytes() in (stage/pck).read_bytes()
    covered=set()
    for e in root.findall('.//Events/Event'):
        files={media[x.get('Id')] for x in e.findall('.//MediaRef')}
        assert not covered.intersection(files)
        covered.update(files)
        event=e.get('Name')
        if 'apu_inside' in event:
            assert files=={'d30_apu_run_inside_rpm.wav'}
        else:
            i=next(i for i in '123' if '_eng'+i+'_' in event or '_e'+i+'_' in event)
            assert all(f.startswith('d30_e'+i+'_') for f in files)
            assert len(files)==((12 if i=='2' else 13) if 'continuous' in event else 1)
    assert covered==set(media.values())
    actor=ET.parse(next((project/'Actor-Mixer Hierarchy').rglob('D30KU_Tu154M.wwu')))
    for i in '123':
        container=actor.find(f".//BlendContainer[@Name='d30_e{i}_inside_continuous']")
        refs={x.get('Name') for x in container.findall(".//Reference[@Name='ControlInput']/ObjectRef")}
        assert refs=={f'SIMVAR_TURB_ENG_N2_{i}',f'D30KU_T154SND_E{i}_INT_G','D30KU_T154SND_MASTER_CUT'},refs
    print('PASS: 48 media, 3 independent N2/gates, normalized copies, embedded bank')

def switch(dest,restore=False):
    first,second,source=(w3,w2,backup) if restore else (w2,w3,stage)
    guard(dest,first)
    guard(source,second)
    with tempfile.TemporaryDirectory(dir=dest.parent.parent) as tmp:
        tmp=Path(tmp)
        for n in first:
            shutil.copyfile(dest/n,tmp/('old_'+n))
            shutil.copyfile(source/n,tmp/n)
        guard(tmp,second)
        guard(dest,first)
        changed=[]
        try:
            for n in (pck,'sound.xml'):
                os.replace(tmp/n,dest/n)
                changed.append(n)
            guard(dest,second)
        except BaseException:
            for n in reversed(changed):
                os.replace(tmp/('old_'+n),dest/n)
            guard(dest,first)
            raise

if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    action,=sys.argv[1:]
    if action=='restore':
        switch(b.AUDIO_DIR,True)
    else:
        audit()
        with tempfile.TemporaryDirectory() as td:
            folder=Path(td)/'test/Audio'
            shutil.copytree(backup,folder)
            switch(folder)
            switch(folder,True)
            guard(folder,w2)
            print('PASS: W2 -> W3 -> W2')
        if action=='apply': switch(b.AUDIO_DIR)
        elif action!='test': raise ValueError(action)
