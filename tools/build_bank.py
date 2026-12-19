"""Build the LIVE bank with a local license and a sanitized, tracked FlightSim project."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'WwiseProject'
WW = ROOT / '.astra' / 'wwise-build'
BANK = 'D30KU_Tu154M'
META = Path('GeneratedSoundBanks/Windows') / (BANK + '.xml')
PCK = Path('GeneratedPCK') / (BANK + '.PC.PCK')


def env_path(name):
    value = os.getenv(name)
    if not value:
        raise SystemExit(f'Set {name} to the installation directory')
    return Path(value)


def sdk_tools():
    sdk = env_path('MSFS2024_SDK')
    exe = SOURCE / 'MediaIDCheck.exe'
    if not exe.exists():
        source = sdk / 'Samples/WWise/WwiseSampleProject_MFS2024/MediaIDCheck.exe'
        if not source.is_file():
            raise FileNotFoundError(source)
        shutil.copy2(source, exe)
    return env_path('WWISEROOT') / 'Authoring/x64/Release/bin'


def local_project():
    # Keep secrets out of both the index and the tracked .wproj, even on failure.
    ref = Path(os.environ.get('D30KU_LICENSE_PROJECT', ROOT / '.astra/live01/bank-first/FlightSim.wproj'))
    if not ref.is_file():
        raise SystemExit('Set D30KU_LICENSE_PROJECT to a local licensed Wwise project')
    data = (SOURCE / 'FlightSim.wproj').read_bytes()
    if b'LicenseKey' in data:
        raise ValueError('Remove license fields from the tracked project')
    licensed = re.search(rb'<Property Name="LicenseKey" Type="string" Value="[^"]+"/>', ref.read_bytes())
    if not licensed:
        raise ValueError('Local project has no license property')
    pos = data.index(b'<PropertyList>') + len(b'<PropertyList>')
    project = WW / 'FlightSim.wproj'
    project.write_bytes(data[:pos] + b'\n' + licensed[0] + data[pos:])
    return project


def run(cmd, bank=False):
    p = subprocess.run(cmd, cwd=WW, capture_output=True, encoding='utf-8', errors='replace')
    lines = (p.stdout + '\n' + p.stderr).splitlines()
    safe = [s for s in lines if not re.search('licen|key|token', s, re.I) and
            re.search('Warning|Error|Status:|MediaIDCheck', s, re.I)]
    from collections import Counter
    if bank:
        print('Wwise diagnostics:', Counter(s.split('\t')[2] for s in safe if s.count('\t') >= 2).most_common(10))
    print('\n'.join(s[:250] for s in safe if 'Status:' in s)[:500])
    errors = [s for s in safe if 'Error' in s]
    if errors:
        print(len(errors), 'diagnostics, first:', errors[0][:210])
    def failed(s):
        if 'CustomStepExecFailure' in s:
            return not ('update-media-ids-in-single-file' in s and 'error id 2:' in s
                        and 'Process completed with warning(s).' in p.stdout)
        return 'OutputBusNotFound' in s or 'CustomStepExecNotFound' in s
    if any(map(failed, lines)):
        print([s[:270] for s in safe if any(x in s for x in ('OutputBusNotFound','CustomStepExecFailure','CustomStepExecNotFound'))][:4])
        print([s[:270] for s in safe if 'PostPreSoundbankGenerationStepStdOut' in s][-4:])
        raise RuntimeError('Invalid output route or missing SDK preprocessing')
    if bank:
        # Init is supplied by the simulator. Check the actual custom bank separately.
        unexpected = [s for s in lines if '\tError\t' in s and
                      not ("Bank 'Init'" in s and 'MissingPlugin' in s and 'Convolution Reverb' in s)]
        if unexpected:
            raise RuntimeError(f'{len(unexpected)} unexpected Wwise errors')
        if (not any(f'Name: {BANK} ' in s and 'Platform: Windows' in s and
                    'Status: Successful' in s for s in lines)
                or any('SoundBankGeneration\tError' in s and '\t'+BANK in s for s in lines)
                or any('MediaIDCheck' in s and 'error' in s.lower() for s in lines)):
            raise RuntimeError(f'Wwise generation failed ({p.returncode})')
    elif p.returncode:
        raise RuntimeError(f'FilePackager failed ({p.returncode})')


def contract(path):
    tree = ET.parse(path)
    return tuple({(e.get('Id'), e.get('Name')) for e in tree.iter(tag)}
                 for tag in ('Event', 'GameParameter', 'File'))


def build(verify_only=False):
    import leaf_bus
    leaf_bus.check(SOURCE, ROOT/'DevMode/PackageSources/Audio/sound.xml')
    tools = sdk_tools()
    originals = SOURCE/'Originals'
    if not originals.is_dir():
        raise SystemExit('Provide local WwiseProject/Originals before building')
    WW.mkdir(parents=True, exist_ok=True)
    link = WW/'Originals'
    if not link.exists():
        subprocess.run(['powershell.exe', '-NoProfile', '-Command',
                        'New-Item -ItemType Junction -Path $env:D30KU_LINK -Target $env:D30KU_SRC | Out-Null'],
                       env=dict(os.environ, D30KU_LINK=str(link), D30KU_SRC=str(originals.resolve())), check=True)
    if link.resolve() != originals.resolve():
        raise ValueError('Wrong Originals junction in build cache')
    for folder in SOURCE.iterdir():
        if folder.is_dir() and folder.name not in {'Originals','GeneratedPCK','GeneratedSoundBanks','Stage'} and not folder.name.startswith('.'):
            shutil.copytree(folder, WW/folder.name, dirs_exist_ok=True)
    for name in ['FlightSim.mediaid','PCK_PC.wfpproj','mediaIDs.txt','structureIDs.txt','MediaIDCheck.exe']:
        shutil.copy2(SOURCE/name, WW/name)
    before = contract(SOURCE/META)
    project = local_project()
    try:
        run([tools/'WwiseConsole.exe', 'generate-soundbank', project,
             '--bank', BANK, '--platform', 'Windows', '--cache', '.cache_norm',
             '--no-wwise-dat', '--verbose'], bank=True)
        run([tools/'Tools/FilePackager.Console.exe', '-generate', WW/'PCK_PC.wfpproj'])
    finally:
        project.unlink(missing_ok=True)
    data = (WW/PCK).read_bytes()
    bnk = (WW/META.with_suffix('.bnk')).read_bytes()
    if not bnk.startswith(b'BKHD') or not data.startswith(b'AKPK') or bnk not in data:
        raise ValueError('Invalid or stale package')
    after = contract(WW/META)
    # Tolerated drift: exactly +1 Event and +1 File (apu_outside_rpm), no removals or RTPC changes.
    if ([len(a) - len(b) for b, a in zip(before, after)] != [1, 0, 1]
            or any(not b <= a for b, a in zip(before, after))):
        raise ValueError('Event/RTPC/media IDs differ from authoring baseline (+1 Event, +1 File expected)')
    if verify_only:
        if data != (SOURCE/PCK).read_bytes():
            raise ValueError('Rebuilt PCK differs from the active package')
        print('PASS reproducible PCK', hashlib.sha256(data).hexdigest())
        return
    for rel in (META, META.with_suffix('.bnk'), PCK):
        (SOURCE/rel).parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(WW/rel, SOURCE/rel)
    target = ROOT/'DevMode/PackageSources/Audio'/PCK.name
    tmp = target.with_suffix('.tmp')
    tmp.write_bytes(data)
    tmp.replace(target)
    print('PASS PCK', hashlib.sha256(data).hexdigest(), 'contract', list(map(len, after)))


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true', help='Compare the rebuild without replacing the active bank')
    build(parser.parse_args().verify)
