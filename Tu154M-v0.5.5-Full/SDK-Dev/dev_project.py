#!/usr/bin/env python3
"""Local development workspace for Tu154M audio. Does not write into Community."""
import argparse, hashlib, json, os, shutil, stat, sys, uuid
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET
HERE=Path(__file__).resolve().parent
DEFAULT=Path(os.environ['MSFS2024_ADDONS'])/'zz-tu154m-d30ku-sound-overhaul' if os.getenv('MSFS2024_ADDONS') else None
ROOT=HERE.parents[1]
DEV='zz-tu154m-d30ku-sound-dev'
DEV_HINT='CUSTOM_SIMOBJECTS_PATCH'
SOUND=Path('SimObjects/Airplanes/TU154M_NATIVE/common/sound')
PROJECT='Tu154M-Audio-Dev.xml'

def readj(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def digest(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def plain(p):
    st=p.lstat()
    if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400: raise ValueError(f'Link/reparse point not allowed: {p}')
    return p

def xmlwrite(p,root):
    ET.indent(root,space='  ');ET.ElementTree(root).write(p,encoding='utf-8',xml_declaration=True)
def add(root,tag,text='',**attrs):
    e=ET.SubElement(root,tag,attrs);e.text=text;return e

def validate_sound(folder):
    root=ET.parse(plain(folder/'sound.xml')).getroot()
    if root.tag!='SoundInfo': raise ValueError('Not a SoundInfo XML')
    refs=set()
    for e in root.iter('Sound'):
        if e.get('WwiseData','').lower()!='false':continue
        for name in e.get('FileName','').split(','):
            name=name.strip()
            if not name or '/' in name or '\\' in name or ':' in name or name in ('.','..'): raise ValueError(f'Invalid legacy file reference: {name}')
            refs.add((name if name.lower().endswith('.wav') else name+'.wav').lower())
    actual={p.name.lower() for p in folder.iterdir() if plain(p).is_file() and p.suffix.lower()=='.wav'}
    if refs-actual: raise ValueError('Missing WAV: '+', '.join(sorted(refs-actual)[:20]))
    return len(refs)

def source_files(src):
    plain(src);m=readj(plain(src/'manifest.json'))
    if m.get('title')!='Tu154M D-30KU Sound Overhaul' or m.get('creator')!='D30KU Personal Sound Mod' or m.get('package_version')!='0.5.4':
        raise ValueError('Expected installed sound mod v0.5.4 (not original aircraft). Install the previous hotfix first.')
    entries=readj(plain(src/'layout.json'))['content']; files={}
    for e in entries:
        path=PurePosixPath(e['path'].replace('\\','/'))
        if path.is_absolute() or '..' in path.parts or ':' in str(path) or path.parent.as_posix().lower()!=SOUND.as_posix().lower(): raise ValueError(f'Unexpected layout path: {path}')
        if path.suffix.lower() not in ('.wav','.xml') or (path.suffix.lower()=='.xml' and path.name.lower()!='sound.xml'): raise ValueError(f'Unexpected asset: {path}')
        key=path.name.lower()
        if key in files: raise ValueError(f'Duplicate layout entry: {path}')
        p=src
        for part in path.parts:p=plain(p/part)
        if not p.is_file() or p.stat().st_size!=e['size']:raise ValueError(f'Layout size/file mismatch: {path}')
        files[key]=p
    if 'sound.xml' not in files:raise ValueError('Missing sound.xml in layout')
    validate_sound(src/SOUND)
    return files

def definitions(dest):
    root=ET.Element('Project',Version='2',Name='Tu154M-Audio-Dev',FolderName='Packages',MetadataFolderName='PackagesMetadata',PublishingGroupFolderName='PublishingGroupsContent',PublishingGroupMetadataFolderName='PublishingGroupsMetadata')
    add(root,'OutputDirectory','.');add(root,'TemporaryOutputDirectory','_PackageInt');add(add(root,'Packages'),'Package',f'PackageDefinitions\\{DEV}.xml');add(root,'PublishingGroups');xmlwrite(dest/PROJECT,root)
    root=ET.Element('AssetPackage',Version='0.5.5');add(root,'PackageOrderHint',DEV_HINT)
    settings=add(root,'ItemSettings');add(settings,'ContentType','MISC');add(settings,'Title','Tu154M Audio DEV');add(settings,'Manufacturer');add(settings,'Creator','D30KU Personal Sound Mod');add(settings,'Description','Local sound development snapshot of v0.5.4')
    flags=add(root,'Flags');add(flags,'VisibleInStore','false');add(flags,'CanBeReferenced','false')
    add(add(add(root,'Dependencies'),'Dependency',Version='0.1.0'),'Name','tu154m-fs-native')
    groups=add(root,'AssetGroups')
    for name,typ,src,out in [('D30KUSoundBridge','Copy',r'PackageSources\modules','modules'),('ContentInfo','ContentInfo',f'PackageDefinitions\\{DEV}\\ContentInfo',f'ContentInfo\\{DEV}'),('Tu154MAudioCopy','Copy','PackageSources\\Audio',str(SOUND).replace('/','\\'))]:
        g=add(groups,'AssetGroup',Name=name);add(g,'Type',typ);add(add(g,'Flags'),'FSXCompatibility','false');add(g,'AssetDir',src+'\\');add(g,'OutputDir',out+'\\')
    bridge=ROOT/'DevMode/PackageSources/modules/d30ku_sound_bridge.wasm'
    modules=dest/'PackageSources/modules'
    modules.mkdir(exist_ok=True,parents=True)
    shutil.copy2(bridge,modules/bridge.name)
    info=dest/'PackageDefinitions'/DEV/'ContentInfo';info.mkdir(parents=True);shutil.copyfile(HERE/'thumbnail.jpg',info/'Thumbnail.jpg');xmlwrite(dest/'PackageDefinitions'/f'{DEV}.xml',root)

def init(src,dest):
    src=src.absolute();dest=dest.absolute()
    if dest.exists() or dest.is_symlink():raise ValueError('Workspace exists. Keep it; use --workspace with a new folder for a fresh import.')
    if any(p.name.lower() in ('community','community2024','msfs2024_addons') for p in [dest,*dest.parents]) or src.parent.resolve() in dest.resolve().parents or src.resolve()==dest.resolve():raise ValueError('Workspace must be OUTSIDE addon library and Community')
    files=source_files(src);dest.parent.mkdir(parents=True,exist_ok=True)
    stage=dest.parent/('audio-dev-stage-'+uuid.uuid4().hex);stage.mkdir(mode=0o777)
    try:
        audio=stage/'PackageSources'/'Audio';audio.mkdir(parents=True)
        hashes={}
        for p in files.values():
            target=audio/p.name;shutil.copyfile(p,target);hashes[p.name]=digest(target)
            if hashes[p.name]!=digest(p):raise ValueError(f'Copy verification failed: {p}')
        n=validate_sound(audio);definitions(stage)
        baseline=stage/'Baseline';baseline.mkdir();shutil.copyfile(audio/'sound.xml',baseline/'sound.xml');(baseline/'source_hashes.json').write_text(json.dumps(hashes,indent=2),encoding='utf-8')
        (stage/'IMPORT.json').write_text(json.dumps({'source':str(src),'source_version':'0.5.4','workspace_version':'0.5.5','wav_references':n},indent=2),encoding='utf-8')
        stage.rename(dest)
    finally:
        if stage.exists():shutil.rmtree(stage)
    print(f'PASS: imported {len(files)} files, {n} WAV references. Original untouched.\nOpen in DevMode: {dest/PROJECT}')

def probe(dest,action):
    audio=dest/'PackageSources'/'Audio';p=plain(audio/'sound.xml');plain(dest/'IMPORT.json');backup=dest/'Baseline'/'before_gpu_probe.xml'
    if action=='restore':
        if not backup.is_file():raise ValueError('No saved probe baseline')
        plain(backup);ET.parse(backup)
        # The SDK Copy group records timestamps in whole seconds. A rename
        # alone preserves the backup's time, often identical to the muted XML.
        import time
        previous = p.stat().st_mtime_ns // 1_000_000_000
        now = time.time()
        if int(now) == previous:
            time.sleep(previous + 1 - now + 0.01)
        os.utime(backup, None)
        os.replace(backup,p)
        print('PASS: original pre-probe XML restored. Build and Mount again.')
        return
    if backup.exists():raise ValueError('Probe already active; restore before starting another')
    root=ET.parse(p).getroot();events=[e for e in root.iter('Sound') if e.get('WwiseEvent') in {'custom_misc_sound_09','custom_misc_sound_10','custom_misc_sound_11'} and 'gpu' in e.get('FileName','').lower()]
    if len(events)!=3 or any(not e.findall('VolumeCurve/Point') for e in events):raise ValueError('Expected three GPU events with volume curves. No changes made.')
    if any(e.find("VolumeCurve[@LocalVar='D30KU_DEV_GPU_ATTEN_PCT']") is not None for e in events):
        raise ValueError('LIVE-01 active. Reset live_gpu.py and restore live_xml.py before DEV-01 mute.')
    shutil.copyfile(p,backup)
    for e in events:
        for point in e.findall('VolumeCurve/Point'):point.set('Output','0')
    tmp=p.with_suffix('.probe.tmp')
    try:xmlwrite(tmp,root);os.replace(tmp,p)
    finally:
        if tmp.exists():tmp.unlink()
    print('PASS: GPU probe muted three GPU events in PROJECT SOURCE ONLY. Build and Mount. Restore after test.')

def check(dest):
    source=dest/'PackageSources'/'Audio';n=validate_sound(source);output=dest/'Packages'/DEV;target=output/SOUND
    m=readj(output/'manifest.json');entries=readj(output/'layout.json')['content'];layout={e['path'].replace('\\','/').lower():e['size'] for e in entries}
    hint=ET.parse(dest/'PackageDefinitions'/f'{DEV}.xml').findtext('PackageOrderHint')
    if hint!=DEV_HINT:
        raise ValueError(f'DEV definition requires {DEV_HINT}, found {hint!r}')
    if m.get('package_order_hint')!=hint:
        raise ValueError(f"Built manifest has {m.get('package_order_hint')!r}, expected {hint}. Reopen DEV project and Build and Mount.")
    if not any(d.get('name')=='tu154m-fs-native' for d in m.get('dependencies',[])):raise ValueError('Built manifest missing aircraft dependency')
    for p in source.iterdir():
        if not p.is_file() or p.suffix.lower() not in ('.xml','.wav','.pck'):raise ValueError(f'Unexpected source file: {p}')
        q=target/p.name
        if layout.get((SOUND/p.name).as_posix().lower())!=p.stat().st_size or not q.is_file() or digest(p)!=digest(q):raise ValueError(f'Built file does not match source/layout: {p.name}')
    if 'modules/d30ku_sound_bridge.wasm' not in layout or any('/model/' in k for k in layout):
        raise ValueError('Missing standalone bridge or stale model overlay')
    extra_groups = [
        (dest/'PackageSources'/'Panel', Path('SimObjects/Airplanes/TU154M_NATIVE/common/panel'), {'.cfg'}),
        (dest/'PackageSources'/'GshMode', Path('html_ui/Pages/VCockpit/Instruments/D30KU/GshMode'), {'.html', '.js'}),
        (dest/'PackageSources'/'modules', Path('modules'), {'.wasm'}),
    ]
    for src_dir, rel_out, exts in extra_groups:
        if not src_dir.is_dir(): continue
        for p in src_dir.iterdir():
            if not p.is_file() or p.suffix.lower() not in exts: raise ValueError(f'Unexpected extra source file: {p}')
            q = output / rel_out / p.name
            if layout.get((rel_out / p.name).as_posix().lower()) != p.stat().st_size or not q.is_file() or digest(p) != digest(q):
                raise ValueError(f'Built extra file does not match source/layout: {rel_out / p.name}')
    print(f'PASS: SDK output matches source ({n} WAV references). This does not prove active VFS or sound playback.')

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=['init','mute','restore','check']);parser.add_argument('--mod',type=Path,default=DEFAULT);parser.add_argument('--workspace',type=Path,default=HERE/'SDKProject');a=parser.parse_args()
    try:
        if a.action=='init':
            if not a.mod:raise ValueError('Set MSFS2024_ADDONS or supply --mod')
            init(a.mod,a.workspace)
        elif a.action=='check':
            if '--workspace' in sys.argv or any(v.startswith('--workspace=') for v in sys.argv):
                check(a.workspace)
            else:
                import subprocess
                return subprocess.call([sys.executable,'-B',ROOT/'tools/dev_project.py','check'])
        else:probe(a.workspace,a.action)
    except (OSError,ValueError,KeyError,ET.ParseError) as e:print('ERROR:',e,file=sys.stderr);return 1
    return 0
if __name__=='__main__':sys.exit(main())
