#!/usr/bin/env python3
"""Build a separate MSFS 2024 Community sound package from the installed aircraft. No writes to the original aircraft."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, wave, uuid, stat
from pathlib import Path
import xml.etree.ElementTree as ET
from patch_xml import patch_xml
HERE=Path(__file__).resolve().parent
BASE='tu154m-fs-native'
MOD='zz-tu154m-d30ku-sound-overhaul'
SOUND=Path('SimObjects/Airplanes/TU154M_NATIVE/common/sound')
VERSION='0.5.4'
def readj(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def writej(p,v): p.write_text(json.dumps(v,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def is_reparse(p):
    try:
        st=p.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st,'st_file_attributes',0) & 0x400)

def guard():
    if os.name=='nt':
        r=subprocess.run(['tasklist','/FO','CSV','/NH'],capture_output=True,check=True)
        if any(s in r.stdout.lower() for s in (b'flightsimulator2024.exe',b'fspackagetool.exe')): raise RuntimeError('Close MSFS 2024 and the package tool first.')
        if b'msfs_addonslinker' in r.stdout.lower(): raise RuntimeError('Close MSFS Addons Linker before building or replacing the package.')
def candidates():
    if os.name=='nt': yield Path(r'F:\MSFS2024_ADDONS')/BASE
    roots=[Path(os.getenv('APPDATA',''))/'Microsoft Flight Simulator 2024',Path(os.getenv('LOCALAPPDATA',''))/'Packages/Microsoft.Limitless_8wekyb3d8bbwe/LocalCache']
    for r in roots:
        cfg=r/'UserCfg.opt'; paths=[r/'Packages']
        if cfg.is_file():
            m=re.search(r'^\s*InstalledPackagesPath\s+"(.+?)"',cfg.read_text(encoding='utf-8-sig',errors='replace'),re.M)
            if m: paths.insert(0,Path(m.group(1)))
        for p in paths:
            for name in ('Community2024','Community'): yield p/name/BASE

def find_base(given):
    if given:
        p=Path(given).expanduser().resolve()
        if p.name.lower()!=BASE: p=p/BASE
        paths=[p]
    else: paths=list(candidates())
    found=list(dict.fromkeys(p.resolve() for p in paths if (p/SOUND/'sound.xml').is_file() and (p/'manifest.json').is_file() and (p/'layout.json').is_file()))
    if len(found)!=1: raise RuntimeError('Expected exactly one installed MSFS 2024 Tu154M package. Use --package "D:\\MSFS\\Community\\tu154m-fs-native". Found: '+str(found))
    return found[0]
def installed_dest(base):
    p=base.parent
    if p.name.lower() not in ('community','community2024'): print('Addon library detected: building next to aircraft. Enable the generated package in Addons Linker.')
    # Use the same Community directory as the aircraft: explicit order hint and zz name.
    return p/MOD

def entry(root,p):
    st=p.stat(); return {'path':p.relative_to(root).as_posix(),'size':st.st_size,'date':st.st_mtime_ns//100+116444736000000000}
def references(xml):
    root=ET.fromstring(xml)
    files=set()
    for s in root.iter('Sound'):
        if s.get('WwiseData','').lower()!='false': continue
        for name in s.get('FileName','').split(','):
            name=name.strip()
            if not name: continue
            if '/' in name or '\\' in name or name in ('.','..'): raise RuntimeError('Unsupported nonlocal sound reference: '+name)
            files.add(name if name.lower().endswith('.wav') else name+'.wav')
    return files

def prepare(base,a):
    stock=base/SOUND/'sound.xml'; before=stock.read_bytes(); manifest=readj(base/'manifest.json')
    lay=readj(base/'layout.json')
    if not any(e['path'].replace('\\','/').lower()==(SOUND/'sound.xml').as_posix().lower() for e in lay['content']): raise RuntimeError('Original sound.xml absent from original layout.json.')
    xml,used,added,removed=patch_xml(before,a)
    stockw={p.name.lower():p for p in stock.parent.glob('*') if p.is_file() and p.suffix.lower()=='.wav'}
    neww={f'd30_{n}.wav':HERE/'samples'/f'd30_{n}.wav' for n in used}
    for name,p in neww.items():
        with wave.open(str(p),'rb') as w:
            if (w.getframerate(),w.getsampwidth(),w.getcomptype())!=(48000,2,'NONE') or w.getnframes()==0: raise RuntimeError('Invalid converted sample: '+name)
    refs=references(xml)
    copies={}; missing=[]
    for name in sorted(refs,key=str.lower):
        k=name.lower(); src=neww.get(k) or stockw.get(k)
        if not src: missing.append(name); continue
        copies[name]=src
    if missing: raise RuntimeError('Referenced WAV files missing from aircraft/source: '+', '.join(missing[:25])+f' ({len(missing)} total). Original files not changed.')
    if set(neww)-{k.lower() for k in copies}: raise RuntimeError('Unused new samples in build plan')
    return xml,copies,manifest,added,removed,len(neww)

def build(base,a):
    dest=(Path(a.output).expanduser().resolve()/MOD if a.output else installed_dest(base))
    if HERE==dest or HERE in dest.parents: raise RuntimeError('Do not build inside the builder folder. Choose a separate addon library.')
    if is_reparse(dest): raise RuntimeError('Destination is a junction/symlink. Disable or remove the link using Addons Linker first; do not overwrite it.')
    if dest==base or base in dest.parents: raise RuntimeError('Refusing to build inside the original aircraft.')
    xml,copies,oldmanifest,added,removed,nnew=prepare(base,a)
    print(f'Aircraft: {base}\nTarget: {dest}\nNew sound events: {added}, replaced: {removed}\nNew WAV: {nnew}; original WAV retained: {len(copies)-nnew}\nSource version: {oldmanifest.get("package_version","unknown")}')
    if a.check: print('PASS: compatibility / XML / referenced WAV validation. No writes.');return
    if dest.exists() and not a.replace: raise RuntimeError('Output exists. Remove the old sound mod first or use --replace.')
    if dest.exists():
        m=readj(dest/'manifest.json')
        if m.get('title')!='Tu154M D-30KU Sound Overhaul' or m.get('creator')!='D30KU Personal Sound Mod': raise RuntimeError('Existing folder is not this mod; refusing to replace.')
    dest.parent.mkdir(parents=True,exist_ok=True)
    # Stage in the same parent to inherit the same NTFS directory permissions.
    # Addons Linker and MSFS must be closed during replacement.
    stageparent=dest.parent
    # Python 3.13+ on Windows gives mkdir(mode=0o700) a protected DACL.
    # tempfile.mkdtemp uses that mode; renaming retains the DACL.
    # A unique directory created with default NTFS inheritance avoids this.
    stage=stageparent/('.d30ku-stage-'+uuid.uuid4().hex)
    stage.mkdir(mode=0o777, exist_ok=False)
    backup=None
    try:
        sound=stage/SOUND;sound.mkdir(parents=True)
        (sound/'sound.xml').write_bytes(xml)
        for name,src in copies.items(): shutil.copy2(src,sound/name)
        # Copying the remaining stock WAVs keeps all referenced resources local to the override package.
        content=[entry(stage,p) for p in sorted(stage.rglob('*')) if p.is_file()]
        manifest={
            'dependencies':[{'name':BASE,'package_version':'0.1.0'}],
            'content_type':'MISC','title':'Tu154M D-30KU Sound Overhaul','manufacturer':'Tupolev','creator':'D30KU Personal Sound Mod',
            'package_version':VERSION,'minimum_game_version':'1.0.0','package_order_hint':'SIMOBJECTS_PATCH',
            'total_package_size':str(sum(x['size'] for x in content)),
            'release_notes':{'neutral':{'LastUpdate':'','OlderHistory':''}}
        }
        writej(stage/'manifest.json',manifest);writej(stage/'layout.json',{'content':content})
        # Validate generated package including paths, sizes, XML and all WAV references.
        for e in readj(stage/'layout.json')['content']:
            assert (stage/e['path']).stat().st_size==e['size']
        actual={p.name.lower() for p in sound.glob('*.wav')}
        assert {n.lower() for n in references((sound/'sound.xml').read_bytes())}==actual
        if dest.exists():
            backup=stageparent/(MOD+'.old-'+uuid.uuid4().hex[:12]);dest.rename(backup)
        stage.rename(dest)
        if backup:
            try: shutil.rmtree(backup)
            except OSError as exc: print(f'WARNING: new package installed, old backup could not be removed: {backup}: {exc}',file=sys.stderr)
            backup=None
    except BaseException:
        if backup and not dest.exists(): backup.rename(dest)
        raise
    finally:
        if stage.exists(): shutil.rmtree(stage)
    print(f'PASS: package built: {dest}\nLayout entries: {len(content)}; payload: {sum(x["size"] for x in content)/1048576:.1f} MiB')
    print('Original aircraft was not modified. Start MSFS 2024; check package load order if stock sounds remain.')

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--package');p.add_argument('--output');p.add_argument('--install',action='store_true');p.add_argument('--replace',action='store_true');p.add_argument('--check',action='store_true');p.add_argument('--rpm',choices=['n1','n2'],default='n2');p.add_argument('--whine-rpm',choices=['n1','n2'],default='n2');p.add_argument('--inside-gain',type=float,default=.85);p.add_argument('--outside-gain',type=float,default=.70);p.add_argument('--rumble-gain',type=float,default=.55);p.add_argument('--tone-gain',type=float,default=1.0);p.add_argument('--exhaust-gain',type=float,default=1.0);p.add_argument('--keep-transitions',action='store_true');p.add_argument('--stock-apu',action='store_true',help='Keep original APU events');p.add_argument('--apu-gain',type=float,default=.85);p.add_argument('--rasp-gain',type=float,default=1.0);p.add_argument('--cabin-body-distance',type=float,default=8.0);p.add_argument('--cabin-tone-distance',type=float,default=3.0);p.add_argument('--stock-gear',action='store_true');p.add_argument('--stock-cockpit',action='store_true');p.add_argument('--stock-engines',action='store_true',help='Use all original main engine sounds for diagnosis');p.add_argument('--apu-rpm',action='store_true',help='RPM mode (now default)');p.add_argument('--apu-native',action='store_true',help='Diagnostic: native view-specific gates with constant gain and no RPM curves');p.add_argument('--start-distance',type=float,default=10.0);p.add_argument('--ignition-gain',type=float,default=.35);p.add_argument('--new-ac',action='store_true',help='Enable experimental new air conditioning sample');p.add_argument('--stock-gpu',action='store_true');p.add_argument('--gpu-gain',type=float,default=.25);a=p.parse_args()
    if (a.apu_rpm and (a.stock_apu or a.apu_native)) or (a.apu_native and a.stock_apu):p.error('Choose one APU mode')
    if not 1<=a.start_distance<=50 or not 0<=a.ignition_gain<=1:p.error('Invalid start distance or ignition gain')
    if a.install and a.output:p.error('--install and --output are mutually exclusive')
    if any(not 0<=getattr(a,k)<=1 for k in ('inside_gain','outside_gain','rumble_gain','tone_gain','exhaust_gain','rasp_gain','apu_gain','gpu_gain')):p.error('Gain factors must be in [0,1]')
    if not 0.5<=a.cabin_tone_distance<=30 or not 1<=a.cabin_body_distance<=50:p.error('Cabin distances must be within 0.5-30 and 1-50 metres')
    try: guard();build(find_base(a.package),a)
    except Exception as e: print('ERROR:',e,file=sys.stderr);return 1
    return 0
if __name__=='__main__':sys.exit(main())
