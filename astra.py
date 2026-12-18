"""LIVE-01 offline validation. Never deploy from this entry point."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT/'tools'
sys.path.insert(0, str(TOOLS))
import leaf_bus
from build_bank import SOURCE, META, PCK, contract

AUDIO = ROOT/'DevMode/PackageSources/Audio'


def run(*args):
    subprocess.run([sys.executable, '-B', *args], cwd=ROOT, check=True)


def check(full):
    for folder in (TOOLS, ROOT/'tests'):
        for f in folder.glob('*.py'):
            compile(f.read_bytes(), str(f), 'exec')
    if b'LicenseKey' in (SOURCE/'FlightSim.wproj').read_bytes():
        raise ValueError('License material in tracked Wwise project')
    count = leaf_bus.check(SOURCE, AUDIO/'sound.xml')
    print(f'PASS {count} leaf routes', flush=True)
    data = (SOURCE/PCK).read_bytes()
    if not data.startswith(b'AKPK') or data != (AUDIO/PCK.name).read_bytes():
        raise ValueError('PCK does not match DevMode')
    if list(map(len,contract(SOURCE/META))) != [390,45,308]:
        raise ValueError('Unexpected LIVE-01 bank contract')
    print('PASS PCK', hashlib.sha256(data).hexdigest(), flush=True)
    if full:
        for path in SOURCE.iterdir():
            if path.name not in ('Originals','GeneratedPCK','GeneratedSoundBanks') and not path.name.startswith('.') and path.is_dir():
                for unit in path.rglob('*.wwu'):
                    ET.parse(unit)
        bnk = (SOURCE/META.with_suffix('.bnk')).read_bytes()
        if not bnk.startswith(b'BKHD') or bnk not in data:
            raise ValueError('Rebuild Wwise first. BNK and PCK do not match')
        run('-c', "import sys,unittest; sys.path.insert(0,'tools'); suite=unittest.defaultTestLoader.discover('tests'); sys.exit(not unittest.TextTestRunner().run(suite).wasSuccessful())")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check','status'])
    parser.add_argument('mode', nargs='?', choices=['QUICK','FULL','LIVE'], default='QUICK')
    args = parser.parse_args()
    check(args.mode == 'FULL')
    print('PASS', args.mode)


if __name__ == '__main__':
    main()
