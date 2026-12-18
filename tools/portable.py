"""Verify the portable LIVE-01 distribution or create it from a working checkout."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WW = ROOT / 'WwiseProject'
DEV = ROOT / 'DevMode'
NAME = 'zz-tu154m-d30ku-sound-dev'
NATIVE = ROOT / 'NativeProject/rc40/native'
BASE = 'Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/Baseline/'
MANIFEST = 'PORTABLE.sha256.json'
SECRET = re.compile(rb'(?i)-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|github_pat_[a-z0-9_]{25,}|gh[pousr]_[a-z0-9]{28,}|(?:bearer[ :]+|api[_-]?key\s*[:=]\s*["\x27]?|password\s*[:=]\s*["\x27]?)[a-z0-9_.+/=-]{20,}|LicenseKey"[^>]*Value="[^"]{15,}|https?://[^/\s:]+:[^/\s]+@')


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def originals():
    # Resolve exact authoring references, never crawl an Originals directory.
    media = set()
    for unit in (WW/'Actor-Mixer Hierarchy').rglob('*.wwu'):
        for node in ET.parse(unit).iter('AudioFileSource'):
            name = node.findtext('AudioFile')
            if node.findtext('Language') != 'SFX' or not name or Path(name).name != name or not name.lower().endswith('.wav'):
                raise ValueError(f'Unrecognised SFX entry in {unit}')
            media.add(WW/'Originals/SFX'/name)
    if len(media) != 308:
        raise ValueError(f'Expected 308 Wwise sources, got {len(media)}')
    return media


def local_inputs():
    for path in originals():
        yield path.relative_to(ROOT).as_posix(), path
    for folder in ('Audio','EFB','Panel','Model'):
        for path in (DEV/'PackageSources'/folder).rglob('*'):
            if path.is_file() and not (folder == 'Audio' and path.name == 'sound.xml'):
                if path.suffix.lower() not in {'.wav','.pck','.bin','.png','.txt','.fnt','.ttf','.dat','.lua','.otf','.wasm','.xml','.gltf'}:
                    raise ValueError(path)
                if folder == 'Model' and path.name not in {'TU154M_2024_interior.xml','x0_TU154M_2024_interior.bin','x0_TU154M_2024_interior.gltf'}:
                    raise ValueError(path)
                yield path.relative_to(ROOT).as_posix(), path
    native = NATIVE if NATIVE.is_dir() else ROOT/'.astra/live01/rc40/native'
    for path in native.rglob('*'):
        if path.is_file() and path.suffix.lower() in {'.cpp','.h','.inc','.js','.json'}:
            yield (NATIVE.relative_to(ROOT)/path.relative_to(native)).as_posix(), path
    for rel in ['GeneratedPCK/D30KU_Tu154M.PC.PCK','GeneratedSoundBanks/Windows/D30KU_Tu154M.bnk']:
        yield 'WwiseProject/'+rel, WW/rel
    for path in (DEV/'Packages'/NAME).rglob('*'):
        if path.is_file():
            yield path.relative_to(ROOT).as_posix(), path


def project_files():
    raw = subprocess.check_output(['git','ls-files','-z'],cwd=ROOT)
    prefixes = ('DevMode/','tools/','archive/iterations/','tests/','wasm/','docs/','WwiseProject/', BASE)
    for name in raw.decode('utf8').split('\0'):
        if not name or not (name.startswith(prefixes) or ('/' not in name and not name.endswith('.zip'))):
            continue
        if name.startswith(('WwiseProject/Originals/', 'NativeProject/','DevMode/Packages/')):
            continue
        yield name, ROOT/name


def pack(out):
    import dev_project
    dev_project.main('verify')
    files = dict(project_files())
    files.update(local_inputs())
    if not any(n.startswith('NativeProject/') for n in files):
        raise ValueError('Missing panel sources')
    hashes = {}
    out.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(out,'x',zipfile.ZIP_DEFLATED,compresslevel=4) as z:
        for name,path in sorted(files.items()):
            if path.is_symlink() or path.suffix.lower() in {'.exe','.key','.pem','.pfx','.user','.env'}:
                raise ValueError(name)
            content = path.read_bytes()
            if path.suffix.lower() in {'.md','.py','.cfg','.cmd','.xml','.json','.h','.cpp','.inc','.js','.lua','.txt','.wproj','.wwu','.wfpproj'}:
                if SECRET.search(content) or (path.suffix=='.wproj' and b'LicenseKey' in content):
                    raise ValueError(f'Potential secret in {name}')
            if content.startswith(b'version https://git-lfs.github.com/spec/v1'):
                raise ValueError(f'LFS pointer in {name}')
            hashes[name] = hashlib.sha256(content).hexdigest()
            z.writestr(name,content)
        z.writestr(MANIFEST,json.dumps(hashes,sort_keys=True,indent=2))
    print('Packed',len(hashes),'files',out.stat().st_size,'bytes',sha(out))


def verify():
    hashes = json.loads((ROOT/MANIFEST).read_text(encoding='utf8'))
    for name,expected in hashes.items():
        path = ROOT/name
        if not path.resolve().is_relative_to(ROOT) or sha(path) != expected:
            raise ValueError(f'File mismatch: {name}')
    if not all(p.is_file() for p in originals()) or len(list(NATIVE.rglob('*.cpp'))) != 284:
        raise ValueError('Missing Wwise or panel sources')
    import dev_project
    dev_project.main('verify')
    print('PASS portable distribution:',len(hashes),'files')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pack', type=Path, help='Create a new private ZIP from the checkout')
    args = parser.parse_args()
    if args.pack:
        pack(args.pack)
    else:
        verify()
