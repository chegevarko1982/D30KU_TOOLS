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
    if list(map(len,contract(SOURCE/META))) != [391,48,298]:
        raise ValueError('Unexpected LIVE-01 bank contract')
    print('PASS PCK', hashlib.sha256(data).hexdigest(), flush=True)
    import sync_base_sound as sync
    patch = sync.parse(AUDIO/'sound.xml')
    issues = sync.validate(patch, sync.parse(SOURCE/META), [AUDIO])
    if issues:
        raise ValueError(issues[:10])
    print('PASS sound.xml', len(list(patch.iter('Sound'))), 'sounds,',
          len(list(patch.iter('WwiseRTPC'))), 'RTPC references', flush=True)
    if full:
        run(TOOLS/'build_bank.py', '--verify')
        run(TOOLS/'sync_base_sound.py', sync.BASELINE)
        run(ROOT/'tests/test_gpu_v4_rpn.py')
        run(TOOLS/'dev_project.py', 'verify')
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
    if not __debug__:
        parser.error('Assertions required')
    if len(sys.argv)>1 and sys.argv[1] in ('banks','analyze','report','preview','rollback'):
        # Keep the original CLI for the analysis library and old SDKProject snapshots.
        import runpy
        history = ROOT/'archive/iterations'
        sys.path.append(str(history))
        import os
        os.environ['PYTHONPATH'] = os.pathsep.join([str(TOOLS),str(history),os.environ.get('PYTHONPATH','')])
        runpy.run_path(str(history/'astra.py'),run_name='__main__')
        return
    parser.add_argument('action', choices=['check','status','build','banks','analyze','report','preview','rollback'])
    parser.add_argument('mode', nargs='?', type=str.upper, choices=['QUICK','FULL','LIVE'], default='QUICK')
    args = parser.parse_args()
    if args.action == 'build':
        run(TOOLS/'build_bank.py')
        return
    if args.action == 'status':
        print('LIVE-01', SOURCE, 'sound.xml', hashlib.sha256((AUDIO/'sound.xml').read_bytes()).hexdigest())
        check(False)
        return
    from datetime import datetime
    stamp = datetime.now().astimezone().isoformat(timespec='seconds')
    report = ROOT/'.astra'/(args.mode+'.txt')
    report.parent.mkdir(exist_ok=True)
    report.write_text(f'{stamp} {args.mode} INCOMPLETE\n')
    try:
        check(args.mode == 'FULL')
        if args.mode == 'LIVE':
            run(TOOLS/'dev_project.py','vfs')
    except Exception:
        report.write_text(f'{stamp} {args.mode} FAIL\n')
        raise
    report.write_text(f'{stamp} {args.mode} PASS\n')
    print('PASS', args.mode)


if __name__ == '__main__':
    main()
