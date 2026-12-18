"""Create an isolated MSFS 2024 Project Editor workspace. Never write to Community."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT/'DevMode'
NAME = 'zz-tu154m-d30ku-sound-dev'
SIM = Path(os.environ['APPDATA'])/'Microsoft Flight Simulator 2024'
COMMON = 'SimObjects/Airplanes/TU154M_NATIVE/common/'
EFB = 'html_ui/TU154N/'
GROUPS = {
    'ContentInfo': (f'PackageDefinitions/{NAME}/ContentInfo/', f'ContentInfo/{NAME}/'),
    'Tu154MAudioCopy': ('PackageSources/Audio/', COMMON+'sound/'),
    'D30KUSoundBridge': ('PackageSources/modules/', 'modules/'),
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
    for f in ['panel/tu154_native.wasm','sound/D30KU_Tu154M.PC.PCK']:
        require(COMMON+f in result, f)
    require(COMMON+'panel/panel.cfg' not in result, 'Obsolete panel.cfg')
    tree = ET.parse(PROJECT/'PackageSources/Audio/sound.xml')
    require(len(tree.findall(".//WwiseRTPC[@LocalVar='D30KU_GSH_MODE']")) == 45, 'GSH controls')
    require('modules/d30ku_sound_bridge.wasm' in result, 'Missing bridge')
    require(not any('/model/' in k.lower() for k in result), 'Unexpected model override')
    require(not tree.findall(".//Sound[@NodeName='D30KU_CLOCK_EMITTER']"), 'Clock needs optional interior overlay')
    ref = read(PROJECT/'LIVE-01.sha256.json')
    for k in ref:
        if k.lower().endswith(('.wav','/tu154_native.wasm')):
            require(result.get(k)==ref[k], 'LIVE-01 asset mismatch: '+k)
    print(f'PASS source: {len(result)} files, 978 EFB, 45 GSH')
    return result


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
    require(action in ('source','check','vfs','verify','build'), 'Use source | check | vfs | verify | build')
    expected = sources()
    if action=='verify':
        compare(read(PROJECT/'unified.sha256.json'),expected,'Release lock')
    if action=='build':
        import subprocess
        require(os.getenv('MSFS2024_SDK'), 'Set MSFS2024_SDK to the SDK root')
        exe=Path(os.environ['MSFS2024_SDK'])/'Tools/bin/fspackagetool.exe'
        subprocess.run([exe, PROJECT/FILE, '-rebuild', '-nopause'],cwd=PROJECT,check=True)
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
