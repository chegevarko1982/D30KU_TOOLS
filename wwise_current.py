"""Check the accepted Long2x and switch DEV to archived banks without old Wwise projects."""
import json,shutil,tempfile,sys,subprocess
from pathlib import Path
import psy01 as p

active=p.root/'Wwise03-R1B-Long2x'
history=p.root/'Long2x-Rollback'
projects={'All':active,'Long2xOrig':history/'Wwise03-R1B-Long2x-Orig','E1':history/'Wwise03-R1B-E1-Long2x','R1B':history/'Wwise03-R1B'}
banks={'All':'3c7eaf888e40bdbc394c60631c63142e61878dcacaf447f949e1e67c8473cbc7',
       'Long2xOrig':'eb85c2bef874e4212e9d946803be397e6ed89675131850155c2e1b9bc03b44a3',
       'E1':'dd7178d90b0290887a30f92fe06c751cab7d9dd9922252e98d4aa31ef482979c',
       'R1B':'c6df24d0156308756213873266cf9fe20607370ae395341b4a155d00c716767e'}
def expected(label):
    return {'sound.xml':'15649045504fd831316d90c945e03892bec0e2d99f304007949e129b63eb9770',p.pck:banks[label]}
def identify(folder):
    for label in projects:
        if all((folder/n).is_file() and p.sha(folder/n)==v for n,v in expected(label).items()):
            return label
    raise ValueError('Unrecognized XML/PCK, refusing to overwrite')
def switch(folder,label):
    source=identify(folder)
    if source==label:return
    p.A,p.B,p.base=projects[source],projects[label],expected(source)
    assert p.hashes()['B']==expected(label)
    p.select(folder,'B')
    assert identify(folder)==label
def test():
    for label,folder in projects.items():
        p.guard(folder/'Stage',expected(label))
    subprocess.run([sys.executable,'-B',str(p.root/'wwise03_check.py'),'--baseline',
                    str(history/'W2-sound.xml'),'--test-dir',str(active/'Stage')],check=True)
    with tempfile.TemporaryDirectory() as td:
        folder=Path(td)/'test/Audio'
        shutil.copytree(active/'Stage',folder)
        for label in ['Long2xOrig','All','E1','All','R1B','All']:switch(folder,label)
        print('PASS All -> Long2xOrig -> All -> E1 -> All -> R1B -> All (copy)')
def rebuild_test():
    with tempfile.TemporaryDirectory(dir=p.root) as td:
        copy=Path(td)/active.name
        shutil.copytree(active,copy,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
            '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json'))
        xml=p.ET.parse(active/'GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
        p.b.EXPECTED_EVENTS=[e.get('Name') for e in xml.findall('.//Events/Event')]
        p.b.EXPECTED_GPS=[e.get('Name') for e in xml.findall('.//GameParameters/GameParameter')]
        p.b.WWISE_PROJECT=copy
        out=p.b.generate_bank_and_pck(51)
        print('rebuild',p.sha(out))
        assert p.sha(out)==banks['All']
if __name__=='__main__':
    if not __debug__:raise RuntimeError('Assertions required')
    action,=sys.argv[1:]
    if action=='test':test()
    elif action=='rebuild-test':rebuild_test()
    elif action in projects:switch(p.audio,action)
    elif action!='status':raise ValueError(action)
    print('DEV source',identify(p.audio))
