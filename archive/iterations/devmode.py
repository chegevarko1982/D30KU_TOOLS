"""Create an isolated MSFS 2024 Project Editor workspace. Never write to Community."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT/'DevMode'
TEMPLATE = ROOT/'Tu154M-v0.5.5-Full/SDK-Dev/SDKProject'
NAME = 'zz-tu154m-d30ku-sound-dev'
BASE = ROOT/'.astra/efb03-motor11/release'
INSTALLED = Path('F:/MSFS2024_ADDONS')/NAME
SIM = Path(os.environ['APPDATA'])/'Microsoft Flight Simulator 2024'
COMMON = 'SimObjects/Airplanes/TU154M_NATIVE/common/'
EFB = 'html_ui/TU154N/'
GROUPS = {
    'ContentInfo': (f'PackageDefinitions/{NAME}/ContentInfo/', f'ContentInfo/{NAME}/'),
    'Tu154MAudioCopy': ('PackageSources/Audio/', COMMON+'sound/'),
    'Tu154MModelCopy': ('PackageSources/Model/', COMMON+'model/'),
    'Tu154MPanelCopy': ('PackageSources/Panel/', COMMON+'panel/'),
    'Tu154MEfbCopy': ('PackageSources/EFB/', EFB),
}
FILE = 'Tu154M-LIVE.xml'
DEF = f'PackageDefinitions/{NAME}.xml'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def baseline():
    index = BASE/'sha256.json'
    require(sha(index) == 'ed852530ea474fc9e394e58459392b3819140b36fbc87e2c2c6f4514f935acf4',
            'Unexpected MOTOR-11 input manifest')
    return read(index)


def compare(expected, actual, label):
    diff = sorted(k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k))
    require(not diff, f'{label}: {len(diff)} mismatches: {diff[:5]}')
    print(f'PASS {label}: {len(expected)}')


def sources():
    project = ET.parse(PROJECT/FILE)
    require(project.findtext('Packages/Package').replace('\\','/') == DEF, FILE)
    definition = ET.parse(PROJECT/DEF)
    require(definition.findtext('PackageOrderHint') == 'CUSTOM_SIMOBJECTS_PATCH', 'Patch order')
    require(definition.findtext('Dependencies/Dependency/Name') == 'tu154m-fs-native', 'Base dependency')
    groups = definition.findall('AssetGroups/AssetGroup')
    require(len(groups) == len(GROUPS), 'Group count')
    result = {}
    for g in groups:
        name = g.get('Name')
        src, dst = GROUPS[name]
        require(g.findtext('Type') == ('ContentInfo' if name == 'ContentInfo' else 'Copy'), name)
        require((g.findtext('AssetDir').replace('\\','/'),g.findtext('OutputDir').replace('\\','/'))
                == (src,dst), name)
        folder = PROJECT/src
        require(folder.is_dir(), folder)
        for f in folder.rglob('*'):
            if f.is_file():
                k = dst + f.relative_to(folder).as_posix()
                require(k not in result, k)
                result[k] = sha(f)
    require(len(result) == len({k.lower() for k in result}), 'Duplicate destination')
    efb = {k:v for k,v in result.items() if k.startswith(EFB)}
    require(len(efb) == 978 and hashlib.sha256(json.dumps(efb,sort_keys=True).encode()).hexdigest()
            == '128f86f718b32c89a7311e4f8c23098a23f2ea52a6fa26ae0e8dad39acef3d6a', 'EFB-03 RC-40 tree')
    for f in ['panel/tu154_native.wasm','sound/D30KU_Tu154M.PC.PCK','model/TU154M_2024_ext.xml']:
        require(COMMON+f in result, f)
    require(COMMON+'panel/panel.cfg' not in result, 'Obsolete panel.cfg')
    tree = ET.parse(PROJECT/'PackageSources/Audio/sound.xml')
    require(len(tree.findall(".//WwiseRTPC[@LocalVar='D30KU_GSH_MODE']")) == 45, 'GSH controls')
    for f in (PROJECT/'PackageSources/Model').glob('*.xml'):
        ET.parse(f)
    print(f'PASS source: {len(result)} files, 978 EFB, 45 GSH')
    return result


def xml_save(tree, path):
    ET.indent(tree, space='  ')
    tree.write(path, encoding='utf-8', xml_declaration=True)


def init():
    ref = baseline()
    for folder in (BASE/NAME, INSTALLED):
        check_output(folder, ref)
    PROJECT.mkdir(exist_ok=False)
    (PROJECT/'.gitignore').write_text('*\n!.gitignore\n', encoding='ascii')
    tree = ET.parse(TEMPLATE/'Tu154M-Audio-Dev.xml')
    tree.getroot().set('Name', Path(FILE).stem)
    xml_save(tree, PROJECT/FILE)
    definition = ET.parse(TEMPLATE/DEF)
    definition.find('ItemSettings/Title').text = 'Tu154M Audio LIVE'
    definition.find('ItemSettings/Description').text = 'Local DevMode RC-40 / MOTOR-11 + EFB-03'
    groups = definition.find('AssetGroups')
    groups.clear()
    assigned = set()
    for name,(src,dst) in GROUPS.items():
        g = ET.SubElement(groups,'AssetGroup',Name=name)
        ET.SubElement(g,'Type').text = 'ContentInfo' if name == 'ContentInfo' else 'Copy'
        ET.SubElement(ET.SubElement(g,'Flags'),'FSXCompatibility').text = 'false'
        ET.SubElement(g,'AssetDir').text = src.replace('/','\\')
        ET.SubElement(g,'OutputDir').text = dst.replace('/','\\')
        for k in ref:
            if k.startswith(dst):
                f = PROJECT/src/k[len(dst):]
                f.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(BASE/NAME/k,f)
                assigned.add(k)
    require(assigned == set(ref),'Unmapped assets')
    xml_save(definition,PROJECT/DEF)
    for action in ('source','check','vfs'):
        (PROJECT/(action.upper()+'.cmd')).write_bytes(
            ('@echo off\r\ncd /d "%~dp0.."\r\npython -B devmode.py '+action+
             '\r\nset "rc=%errorlevel%"\r\npause\r\nexit /b %rc%\r\n').encode('ascii'))
    compare(ref,sources(),'MOTOR-11 -> Project Editor')
    print(PROJECT/FILE)


def check_output(folder, expected):
    manifest = read(folder/'manifest.json')
    require(manifest.get('package_order_hint') == 'CUSTOM_SIMOBJECTS_PATCH', 'Wrong priority')
    require(any(x.get('name') == 'tu154m-fs-native' for x in manifest['dependencies']), 'Base')
    rows = read(folder/'layout.json')['content']
    layout = {r['path'].replace('\\','/').lower():r['size'] for r in rows}
    require(len(layout) == len(rows), 'Duplicate layout entries')
    files = {f.relative_to(folder).as_posix().lower():f for f in folder.rglob('*')
             if f.is_file() and f.relative_to(folder).as_posix().lower() not in ('manifest.json','layout.json')}
    compare(layout,{k:f.stat().st_size for k,f in files.items()},'layout')
    compare({k.lower():v for k,v in expected.items()},{k:sha(f) for k,f in files.items()},str(folder))


def main(action):
    if action == 'init':
        init()
        return
    require(action in ('source','check','vfs','verify'), 'Use init | source | check | vfs | verify')
    expected = sources()
    lock = PROJECT/'LIVE-01.sha256.json'
    if lock.is_file() or action == 'verify':
        require(sha(lock) == '3ef36ba2b56874a260cb6639537300082ede6b98aace2ce7276c2ae8d5340a77',
                'LIVE-01 reference has changed')
        ref = read(lock)
        label = 'LIVE-01'
        if action == 'verify':
            compare(ref,expected,label)
            require(sha(PROJECT/DEF)=='8e75e035864030243ba3d920dfe57163ca00fcc409aff1b7c31f58a80c40236a',
                    'LIVE-01 definition changed')
            require(sha(PROJECT/FILE)=='6acefb51a7f73297b60de6f9fff670a7d3b2746264c1fe457330c27f210cd035',
                    'LIVE-01 project changed')
    else:
        ref = baseline()
        label = 'MOTOR-11'
    changed = sorted(k for k in ref.keys() | expected.keys() if ref.get(k) != expected.get(k))
    print('Changes vs '+label+':',len(changed), *changed[:8], sep='\n')
    community = SIM/'Packages/Community2024'
    for name in (NAME,'zz-tu154m-d30ku-sound-overhaul'):
        if (community/name).exists():
            print('WARNING: disable in Addons Linker before the DevMode session:',name)
    if action == 'source':
        return
    check_output(PROJECT/'Packages'/NAME,expected)
    if action == 'vfs':
        root = SIM/'VFSProjection'
        require(root.is_dir(),'Start VFS Projector in DevMode')
        active = {k:v for k,v in expected.items() if not k.startswith('ContentInfo/')}
        compare(active,{k:sha(root/k) for k in active if (root/k).is_file()}, 'VFS projection')


if __name__ == '__main__':
    try:
        main(sys.argv[1] if len(sys.argv)>1 else 'source')
    except (ValueError, KeyError, OSError, ET.ParseError) as exc:
        sys.exit(f'FAIL: {exc}')
