"""Build the DEV-only RC-40 EFB layer on top of the verified PANEL-07 package."""
from pathlib import Path
import xml.etree.ElementTree as ET
import shutil, os, sys, json, subprocess
import gsh01_package as pkg
from gsh02_efb import work
from tablet01_volume import SLOTS
import voice01_ru03 as ru
from gsh01_build import digest
from panel07 import base

door_mode='--door02' in sys.argv
motor_mode='--motor07' in sys.argv
fix_mode='--efb04' in sys.argv
motor11_mode='--motor11' in sys.argv or fix_mode
# Select the existing combined release for MOTOR-11, even without the old flag.
# This switch controls historic release paths only, never resource inclusion.
efb_mode='--efb03' in sys.argv or motor11_mode
assert not motor11_mode or ('--motor10' not in sys.argv)
direct_mode='--motor10' in sys.argv or motor11_mode
assert not direct_mode or '--motor09' not in sys.argv
far_mode='--motor09' in sys.argv or efb_mode or direct_mode
assert not far_mode or not {'--elec06','--motor08'}.intersection(sys.argv)
overhead_mode='--elec06' in sys.argv or far_mode
ground_mode='--motor08' in sys.argv or overhead_mode
assert sum((door_mode,motor_mode,ground_mode))<=1
if fix_mode:
    output=work.parent/'efb04-elec07'
elif motor11_mode:
    output=work.parent/('efb03-motor11' if efb_mode else 'motor11')
elif direct_mode:
    output=work.parent/('efb03-motor10' if efb_mode else 'motor10')
else:
    output=work.parent/'efb03' if efb_mode else work.parent/'motor09' if far_mode else work.parent/'elec06' if overhead_mode else work.parent/'motor08' if ground_mode else work.parent/'motor07' if motor_mode else work.parent/'door02' if door_mode else work
release=output/'release'
dest=release/pkg.name
model=ru.sound.parent/'model'/pkg.model
module=ru.sound.parent/'panel/tu154_native.wasm'
old=pkg.release.parent/'release-panel07'/pkg.name
target=ru.installed
link=Path(os.environ['APPDATA'])/'Microsoft Flight Simulator 2024/Packages/Community2024'/pkg.name
if fix_mode:
    previous=work.parent/'efb03-motor11/release'/pkg.name
elif motor11_mode:
    previous=work.parent/('motor11/release' if efb_mode else 'motor10/release')/pkg.name
elif direct_mode:
    previous=work.parent/('motor10/release' if efb_mode else 'motor09/release')/pkg.name
else:
    previous=work.parent/'motor09/release'/pkg.name if efb_mode else work.parent/'elec06/release'/pkg.name if far_mode else work.parent/'motor08/release'/pkg.name if overhead_mode else work.parent/'motor07/release'/pkg.name if ground_mode else work.parent/'door02/release'/pkg.name if motor_mode else old
backup=output/'before-native-DEV'
ready=output/'ready-DEV'
RC40_PREFIX='html_ui/TU154N/'
# Digest of the sorted path -> SHA256 map verified against the RC-40 archive.
RC40_TREE='128f86f718b32c89a7311e4f8c23098a23f2ea52a6fa26ae0e8dad39acef3d6a'

def require_efb(hashes):
    import hashlib
    tree={k:v for k,v in hashes.items() if k.startswith(RC40_PREFIX)}
    if len(tree)!=978 or hashlib.sha256(json.dumps(tree,sort_keys=True).encode()).hexdigest()!=RC40_TREE:
        raise ValueError('EFB-03: incomplete or modified RC-40 package resources')

def rc40_resources():
    native=target.parent/'tu154m-fs-native'
    assert digest(native/'layout.json')=='e86e50ebb812ec9b4cc75c4e2070fdcdca89fcd0425e7ea0f962f4ca3b0655ed'
    stage=output/'PackageSources'
    files={Path(r['path']):native/r['path'] for r in pkg.readj(native/'layout.json')['content']
           if r['path'].startswith(RC40_PREFIX)}
    require_efb({k.as_posix():digest(v) for k,v in files.items()})
    for k,src in files.items():
        dst=stage/k
        if sys.argv[1]=='build' and not dst.exists():
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dst)
        assert dst.read_bytes()==src.read_bytes(),k
        files[k]=dst
    return files

def inputs():
    files=pkg.inputs(panel=True)
    pkg.check(old,files)
    gui=[k for k in files if k.name in ('panel.cfg','GshMode.html','GshMode.js')]
    assert len(gui)==3
    for k in gui: del files[k]
    # Inherit the RC-40 panel.cfg. Its WASM gauge uses the original filename.
    assert (work/'rc40/panel.cfg').read_bytes().count(b'wasm_module=tu154_native.wasm')==2
    assert digest(work/'rc40/tu154_native.wasm').startswith('89c7c37d5a92')
    assert digest(work/'gsh40.wasm')=='5f7c9c92010a077d319a976154f92616d9770144b9f259ee91a7d845faa05417'
    files[module]=work/'gsh40.wasm'
    orig=(work/'rc40'/pkg.model).read_bytes()
    assert digest(work/'rc40'/pkg.model).startswith('75ce0008f3df')
    data=files[model].read_bytes()
    assert digest(files[model]).startswith('c477d41ca982')
    i=data.index(b'<Component ID="D30KU_ELEC03_LOGIC"')
    j=data.index(b'</Behaviors>',i)
    assert orig.count(b'</Behaviors>')==1
    assert data[i:j].count(b'<Component ID="D30KU_')==7
    merged=orig.replace(b'</Behaviors>',data[i:j]+b'</Behaviors>')
    assert merged.replace(data[i:j],b'')==orig
    ET.fromstring(merged)
    patch=work/'rc40_ext.xml'
    if not patch.exists():patch.write_bytes(merged)
    assert patch.read_bytes()==merged
    files[model]=patch
    if motor_mode or ground_mode:
        if motor11_mode:
            import motor11 as motor07_build
        elif direct_mode:
            import motor10 as motor07_build
        elif far_mode:
            import motor09_build as motor07_build
        elif ground_mode:
            import motor08 as motor07_build
        else:
            import motor07_build
        files[ru.sound/pkg.pck]=motor07_build.verify()
        if overhead_mode:
            import elec06
            files[model]=elec06.author_model(files[model])
            files[ru.sound/'sound.xml']=elec06.author(files[ru.sound/'sound.xml'])
        before=pkg.readj(previous.parent/'sha256.json')
        if any(k.startswith(RC40_PREFIX) for k in before):
            require_efb(before)
            before={k:v for k,v in before.items() if not k.startswith(RC40_PREFIX)}
        after={k.as_posix():digest(f) for k,f in files.items()}
        assert after.keys()==before.keys()
        changed={model.as_posix(),(ru.sound/'sound.xml').as_posix()} if overhead_mode and not far_mode else {(ru.sound/pkg.pck).as_posix()}
        assert {k for k in after if after[k]!=before[k]}==(set() if efb_mode else changed)
    elif door_mode:
        import door02
        files[ru.sound/pkg.pck]=door02.verify()
    # All DEV releases must carry their own WASM resources.
    if fix_mode:
        # Keep every graphic from the verified combined release. Only the
        # instrument and two XML inputs are eligible for replacement.
        import efb04,elec07
        hashes=pkg.readj(previous.parent/'sha256.json')
        require_efb(hashes)
        files.update({Path(k):previous/k for k in hashes if k.startswith(RC40_PREFIX)})
        files[module]=efb04.verify()
        files[model],files[ru.sound/'sound.xml']=elec07.prepare()
        actual={k.as_posix():digest(v) for k,v in files.items()}
        assert len(actual)==2043 and actual.keys()==hashes.keys()
        assert {k for k in actual if actual[k]!=hashes[k]}=={
            module.as_posix(),model.as_posix(),(ru.sound/'sound.xml').as_posix()}
        assert actual[module.as_posix()]=='5c23d339ef5d9c2cc848b4e627fbb319a732a763147f235bfc1e8d3cba9f44b4'
        require_efb(actual)
    else:
        files.update(rc40_resources())
    return files

def verify(folder,files):
    hashes=pkg.check(folder,files)
    require_efb(hashes)
    assert len(hashes)==2043 and not any('GshMode' in p for p in hashes)
    xml=folder/ru.sound/'sound.xml'
    ru.verify_routes(xml)
    assert len(ru.final)==271 and all(digest(xml.parent/n)==h for n,h in ru.final.items())
    t=ET.parse(xml)
    for action in SLOTS:
        s,=t.findall(f".//Sound[@LocalVar='T154SND_efb_{action}']")
        curve=s.find("VolumeCurve[@LocalVar='T154M_ST_EFB_VOL']")
        assert [(a.get('SimValue'),a.get('Output')) for a in curve]==[('0','0'),('1','100')]
        assert s.find("Requires[@LocalVar='T154SND_master_cut']/Range").get('UpperBound')=='0.5'
    assert len(t.findall(".//WwiseRTPC[@LocalVar='D30KU_GSH_MODE'][@RTPCName='D30KU_GSH_MODE']"))==45
    assert (folder/module).read_bytes().count(b'D30KU_GSH_MODE')==1
    assert not (folder/module.parent/'panel.cfg').exists()
    expected='be95595c07cf8c09ed84054019a64d631be7d4fe17a9e1a202d4d9409b008ab6' if door_mode else 'a1dcf96b830106fd5dfcc1252399eb8f8bd3cf9409b21af1ea61f7cdf475906e'
    if motor_mode:
        expected='a49a6fd213eb96939b532c6db9f2553e892b682b1503b7658a210bce4d85dc6a'
    if ground_mode:
        expected=digest(files[ru.sound/pkg.pck])
    if motor11_mode:
        expected='ab3c89828242db85a87be3c1f8f9774cef6039cdb84f3314470378978d7bffb6'
    assert digest(xml.parent/pkg.pck)==expected
    print('PASS native RC-40 EFB, no global HTML, 45 GSH, 6 EFB volume gates, 271 RU hashes')
    return hashes

def build(files):
    assert not release.exists()
    temp=output/'staging'/pkg.name
    temp.mkdir(parents=True)
    for k,f in files.items():
        (temp/k).parent.mkdir(exist_ok=True,parents=True)
        shutil.copy2(f,temp/k)
    rows=[pkg.entry(temp,temp/k) for k in sorted(files)]
    pkg.writej(temp/'manifest.json',pkg.manifest(rows))
    pkg.writej(temp/'layout.json',{'content':rows})
    pkg.writej(temp.parent/'sha256.json',verify(temp,files))
    temp.parent.rename(release)

def installed(files):
    assert ru.snapshot(target)==ru.snapshot(dest)
    assert verify(target,files)==pkg.readj(release/'sha256.json')
    if link.is_junction():
        assert link.resolve()==target
        assert all(digest(link/k)==digest(dest/k) for k in [*files,Path('manifest.json'),Path('layout.json')])
        print('PASS Community2024 link and all files')
    else:
        print('DEV not linked, Linker unchanged')

def deploy(files):
    require_efb({k.as_posix():digest(dest/k) for k in files})
    assert target.resolve()==Path('F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev')
    assert work.resolve()==Path('F:/D30KU_TOOLS/.astra/gsh02')
    assert output.resolve() in (work,work.parent/'door02',work.parent/'motor07',work.parent/'motor08',work.parent/'elec06',work.parent/'motor09',work.parent/'efb03',work.parent/'motor10',work.parent/'efb03-motor10',work.parent/'motor11',work.parent/'efb03-motor11',work.parent/'efb04-elec07')
    assert not backup.exists() and not ready.exists()
    assert ru.snapshot(target)==ru.snapshot(previous)
    if motor_mode or ground_mode:
        assert link.is_junction() and link.resolve()==target
        assert digest(link.parent/'tu154m-fs-native'/module)==digest(work/'rc40/tu154_native.wasm')
    assert not link.exists() or link.resolve()==target
    packages=link.parent
    assert not (packages/'zz-tu154m-d30ku-sound-overhaul').exists()
    native=target.parent/'tu154m-fs-native'
    if (native/module).exists():assert digest(native/module)==digest(work/'rc40/tu154_native.wasm')
    shutil.copytree(dest,ready)
    assert ru.snapshot(ready)==ru.snapshot(dest)
    processes=subprocess.check_output(['tasklist','/FO','CSV','/NH']).lower()
    assert not any(n in processes for n in (b'flightsimulator2024.exe',b'fspackagetool.exe',b'msfs_addonslinker'))
    target.rename(backup)
    try:
        ready.rename(target)
        assert ru.snapshot(backup)==ru.snapshot(previous)
        installed(files)
    except BaseException:
        if target.exists() and not ready.exists():target.rename(ready)
        backup.rename(target)
        raise

if __name__=='__main__':
    assert __debug__ and sys.argv[1] in ('build','verify','install','installed')
    files=inputs()
    if sys.argv[1]=='build':build(files)
    assert verify(dest,files)==pkg.readj(release/'sha256.json')
    if sys.argv[1]=='install':deploy(files)
    if sys.argv[1]=='installed':installed(files)
