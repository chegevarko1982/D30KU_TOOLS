"""Build the LIVE bank with a local license and a sanitized, tracked FlightSim project."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
WW = ROOT / 'WwiseProject'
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
    exe = WW / 'MediaIDCheck.exe'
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
    data = (WW / 'FlightSim.wproj').read_bytes()
    if b'LicenseKey' in data:
        raise ValueError('Remove license fields from the tracked project')
    licensed = re.search(rb'<Property Name="LicenseKey" Type="string" Value="[^"]+"/>', ref.read_bytes())
    if not licensed:
        raise ValueError('Local project has no license property')
    pos = data.index(b'<PropertyList>') + len(b'<PropertyList>')
    project = WW / 'Local.wproj'
    project.write_bytes(data[:pos] + b'\n' + licensed[0] + data[pos:])
    return project


def run(cmd, bank=False):
    p = subprocess.run(cmd, cwd=WW, capture_output=True, encoding='utf-8', errors='replace')
    lines = (p.stdout + '\n' + p.stderr).splitlines()
    safe = [s for s in lines if not re.search('licen|key|token', s, re.I) and
            re.search('Warning|Error|Status:|MediaIDCheck', s, re.I)]
    print('\n'.join(s[:260] for s in safe[:12]))
    if bank:
        # Init is supplied by the simulator. Check the actual custom bank separately.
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


def build():
    import leaf_bus
    leaf_bus.check(WW, ROOT/'DevMode/PackageSources/Audio/sound.xml')
    tools = sdk_tools()
    if not (WW/'Originals').is_dir():
        raise SystemExit('Provide local WwiseProject/Originals before building')
    before = contract(WW/META)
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
    if before != contract(WW/META):
        raise ValueError('Event/RTPC/media IDs differ from authoring baseline')
    target = ROOT/'DevMode/PackageSources/Audio'/PCK.name
    tmp = target.with_suffix('.tmp')
    tmp.write_bytes(data)
    tmp.replace(target)
    print('PASS PCK', hashlib.sha256(data).hexdigest(), 'contract', list(map(len,before)))


if __name__ == '__main__':
    build()
