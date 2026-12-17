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
output=work.parent/'door02' if door_mode else work
release=output/'release'
dest=release/pkg.name
model=ru.sound.parent/'model'/pkg.model
module=ru.sound.parent/'panel/tu154_native.wasm'
old=pkg.release.parent/'release-panel07'/pkg.name
target=ru.installed
link=Path(os.environ['APPDATA'])/'Microsoft Flight Simulator 2024/Packages/Community2024'/pkg.name
backup=output/'before-native-DEV'
ready=output/'ready-DEV'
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
    if door_mode:
        import door02
        files[ru.sound/pkg.pck]=door02.verify()
    return files

def verify(folder,files):
    hashes=pkg.check(folder,files)
    assert len(hashes)==1065 and not any('GshMode' in p for p in hashes)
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
    assert target.resolve()==Path('F:/MSFS2024_ADDONS/zz-tu154m-d30ku-sound-dev')
    assert work.resolve()==Path('F:/D30KU_TOOLS/.astra/gsh02')
    assert output.resolve() in (work,work.parent/'door02')
    assert not backup.exists() and not ready.exists()
    assert ru.snapshot(target)==ru.snapshot(old)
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
