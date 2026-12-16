"""Integrate approved RU03 with FO C. Use from the project root."""
from pathlib import Path
import csv, json, shutil, sys, os, wave, subprocess
import xml.etree.ElementTree as ET
import gsh01_package as pkg
from gsh01_package import root, sdk, digest, name, release, dest, source

assert __debug__ and root==Path.cwd()==Path('F:/D30KU_TOOLS')
d=root/'.astra/voice01/ru03'
a=sdk/'PackageSources/Audio'
backup=d/'integration'
old=backup/'previous-release'
installed=Path('F:/MSFS2024_ADDONS')/name
sound=Path('SimObjects/Airplanes/TU154M_NATIVE/common/sound')
def table(path):
    with path.open(encoding='utf-8-sig') as f: return list(csv.DictReader(f,delimiter=';'))
def snapshot(folder):
    assert folder.is_dir() and not folder.is_junction() and not folder.is_symlink()
    files={}
    for f in folder.rglob('*'):
        assert not f.is_junction() and not f.is_symlink()
        if f.is_file(): files[f.relative_to(folder).as_posix()]=digest(f)
    return files

assert digest(d/'plan.csv')=='79a9015cfed96dbba09a35c9db35930e16dfe96e7405a6843263d36e4c1eaa5a'
assert digest(d/'rollback.csv')=='95001c2d372f4e65c479045cbdcfd6a3979a442eb4fb60c8534602afcd8e1d48'
plan={t['file']:t for t in table(d/'plan.csv')}
stock={Path(t['path']).name:t['stock_sha'] for t in table(d/'rollback.csv')}
fo={t['file']:t['sha'] for t in json.loads((d.parent/'fo_new/selected/plan.json').read_bytes())}
assert set(fo)=={n for n,t in plan.items() if t['role']=='ВП'} and len(fo)==44
new={n:t['output'] for n,t in plan.items() if n not in fo}
final=new|fo
assert len(new)==227 and stock.keys()==plan.keys()
baseline=json.loads((d.parent/'fo_new/before-dev/audio.json').read_bytes())|fo
assert all(baseline[n]==stock[n] for n in new)
def verify_routes(path):
    xml=ET.parse(path)
    routes=[r for r in table(d.parent/'registry.csv') if r['file'] in plan]
    assert len(routes)==542
    for n,t in plan.items():
        assert Path(n).name==n and '_rus_' in n
        sounds=xml.findall(".//Sound[@FileName='%s']"%Path(n).stem)
        assert len(sounds)==2 and {s.get('LocalVar') for s in sounds}=={'T154VO_A','T154VO_B'},n
        for s in sounds:
            r,=[r for r in routes if r['file']==n and r['channel']==s.get('LocalVar')]
            assert float(r['id'])==int(t['id']) and r['language']=='rus'
            assert s.get('WwiseData')=='false' and s.get('WwiseEvent')==r['event']
            assert s.find('VolumeCurve').get('LocalVar')==r['mix']
            assert [float(s.find('Range').get(k+'Bound')) for k in ('Lower','Upper')]==[float(r['lower']),float(r['upper'])]
def preflight():
    assert snapshot(a)==baseline
    for n,h in new.items():
        f=d/'candidate'/n
        assert digest(f)==h and h!=stock[n],n
        with wave.open(str(a/n)) as x,wave.open(str(f)) as y:
            assert x.getparams()==y.getparams() and y.getnframes()==int(plan[n]['frames'])
            assert y.getnchannels()==1 and y.getsampwidth()==2 and y.getframerate()==44100
    verify_routes(a/'sound.xml')
    verify_routes(source/'Stage/sound.xml')
    assert digest(release/'sha256.json')=='1614eea4f3653173f2b998fe3c117e6d2fdb59fe2c0e260f02743da45ee5362d'
    assert snapshot(dest)==snapshot(installed)
    print('PASS 227 replacements, 44 retained, 542 routes, previous DEV and installed copy')
def change(reverse=False):
    before,after=(baseline|new,baseline) if reverse else (baseline,baseline|new)
    assert snapshot(a)==before
    saved=backup/'originals'
    if not reverse:
        saved.mkdir(parents=True)
        for n in new: shutil.copy2(a/n,saved/n)
    assert snapshot(saved)=={n:stock[n] for n in new}
    def put(n,h):
        tmp=backup/(n+'.tmp')
        shutil.copy2((saved if h==stock[n] else d/'candidate')/n,tmp)
        assert digest(tmp)==h
        os.replace(tmp,a/n)
    done=[]
    try:
        for n in new:
            assert digest(a/n)==before[n]
            put(n,after[n])
            done.append(n)
        assert snapshot(a)==after
    except BaseException:
        for n in done:
            if digest(a/n)==after[n]: put(n,before[n])
        raise
def verify(folder):
    assert snapshot(a)==baseline|new
    check=pkg.check(folder,pkg.inputs())
    assert check==pkg.readj(release/'sha256.json')
    verify_routes(folder/sound/'sound.xml')
    assert all(digest(folder/sound/n)==h for n,h in final.items())
    before,after=snapshot(old/name),snapshot(folder)
    assert before.keys()==after.keys()
    assert {k for k in before if before[k]!=after[k]}=={'layout.json'}|{(sound/n).as_posix() for n in new}
    print('PASS 271 RU hashes, 542 routes, only 227 WAV and generated layout changed')
def deploy():
    assert installed.resolve()==Path('F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev')
    assert backup.resolve()==Path('F:/D30KU_TOOLS/.astra/voice01/ru03/integration')
    packages=Path(os.environ['APPDATA'])/'Microsoft Flight Simulator 2024/Packages'
    links=[packages/p/name for p in ('Community','Community2024') if (packages/p/name).is_junction()]
    assert len(links)==1 and links[0].resolve()==installed
    before=backup/'before-install'
    temp=backup/'ready'
    assert not before.exists() and not temp.exists()
    verify(dest)
    shutil.copytree(dest,temp)
    assert snapshot(temp)==snapshot(dest)
    assert snapshot(installed)==snapshot(old/name)
    processes=subprocess.check_output(['tasklist','/FO','CSV','/NH']).lower()
    assert not any(n in processes for n in (b'flightsimulator2024.exe',b'fspackagetool.exe',b'msfs_addonslinker'))
    installed.rename(before)
    try:
        temp.rename(installed)
        verify(installed)
        assert links[0].resolve()==installed
        assert all(digest(links[0]/sound/n)==h for n,h in final.items())
        assert digest(links[0]/'layout.json')==digest(dest/'layout.json')
        print('PASS Community',links[0].parent.name,'->',installed)
    except BaseException:
        if not temp.exists() and installed.exists(): installed.rename(temp)
        before.rename(installed)
        raise

if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='preflight': preflight()
    elif mode=='build':
        preflight()
        change()
        release.rename(old)
        try:
            subprocess.run([sys.executable,'-B','gsh01_package.py','build'],check=True)
            verify(dest)
        except BaseException:
            if release.exists(): release.rename(backup/'failed-release')
            old.rename(release)
            change(True)
            raise
    elif mode=='verify': verify(dest)
    elif mode=='deploy': deploy()
    elif mode=='installed': verify(installed)
    else: raise ValueError(mode)
