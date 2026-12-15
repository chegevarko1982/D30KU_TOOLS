"""Check the accepted active bank (DOOR-01 + SPACE-02 + ACCEL-02 + Long2x + GPU V4) and switch DEV to archived banks cleanly."""
import json, os, shutil, tempfile, sys, subprocess, time
from pathlib import Path
import psy01 as p

active = p.root / 'Wwise03-R1B-Long2x'
history = p.root / 'Long2x-Rollback'
XML_W3 = '15649045504fd831316d90c945e03892bec0e2d99f304007949e129b63eb9770'
XML_V4 = 'a878738e04abb647f219b5033f3bd7b5ac0403d006e6f17c0143bd20a2a36db6'
XML_ACCEL02 = 'a899f2d475c98659893492064e85bc39c8db263ed6c053f4fa93ac4df4e90ccc'
XML_SPACE02 = '6ba99512c20f8468735aea8f734382bbce4a7d10cdafb8f48eb26e6bef5cc9d4'
XML_DOOR01 = '421d8fad1f6238e79a0a9ea12b4639d8b57c94b26ac69886a982e737de5875d7'

projects = {
    'All': active,
    'PATH': history / 'Wwise03-R1B-Long2x-DOOR01-PATH',
    'DOOR01': history / 'Wwise03-R1B-Long2x-DOOR01',
    'SPACE02': history / 'Wwise03-R1B-Long2x-SPACE02',
    'ACCEL02': history / 'Wwise03-R1B-Long2x-ACCEL02',
    'GPUV4': history / 'Wwise03-R1B-Long2x-GPUV4',
    'Long2xM2dB': history / 'Wwise03-R1B-Long2x-m2dB',
    'Long2xOrig': history / 'Wwise03-R1B-Long2x-Orig',
    'E1': history / 'Wwise03-R1B-E1-Long2x',
    'R1B': history / 'Wwise03-R1B',
}
banks = {
    'All': ('ac6b634ed484407a668e858cc25002c4c4716f5f29545b655c8225e6e23089a0', XML_DOOR01),
    'PATH': ('98030a0b3ceebb3bfb790bedf42466f2eef103f29d6e90b5b26cc5561ae3e73d', XML_DOOR01),
    'DOOR01': ('58ec28ebc16eddc981a71a0d1537d3df56206ca2f035175f2bc2e6bd00b83db2', XML_DOOR01),
    'SPACE02': ('a9ea2bfc8b93aafec99280ae27475a4565a875b97663d5b270becf6b80271969', XML_SPACE02),
    'ACCEL02': ('d5e40fb93949f1a9a0e0e84e1f8cfdb3e5c1c44d8d2f85e047428f039d4fdda2', XML_ACCEL02),
    'GPUV4': ('2c3a1b89d61d1a1fc311e01dc88b194b08881ed0af0f7b1e2129e9e797e1238f', XML_V4),
    'Long2xM2dB': ('3c7eaf888e40bdbc394c60631c63142e61878dcacaf447f949e1e67c8473cbc7', XML_W3),
    'Long2xOrig': ('eb85c2bef874e4212e9d946803be397e6ed89675131850155c2e1b9bc03b44a3', XML_W3),
    'E1': ('dd7178d90b0290887a30f92fe06c751cab7d9dd9922252e98d4aa31ef482979c', XML_W3),
    'R1B': ('c6df24d0156308756213873266cf9fe20607370ae395341b4a155d00c716767e', XML_W3),
}

def expected(label):
    pck_sha, xml_sha = banks[label]
    return {'sound.xml': xml_sha, p.pck: pck_sha}

def identify(folder):
    for label in projects:
        if all((folder / n).is_file() and p.sha(folder / n) == v for n, v in expected(label).items()):
            return label
    raise ValueError('Unrecognized XML/PCK, refusing to overwrite')

def switch(folder, label):
    source = identify(folder)
    if source == label:
        return
    src_stage = projects[label] / 'Stage'
    p.guard(src_stage, expected(label))
    p.guard(folder, expected(source))
    with tempfile.TemporaryDirectory(dir=folder.parent.parent) as td:
        tmp = Path(td)
        prev_sec = max((folder / fn).stat().st_mtime_ns // 1_000_000_000 for fn in ('sound.xml', p.pck))
        for fn in ('sound.xml', p.pck):
            shutil.copyfile(src_stage / fn, tmp / ('new_' + fn))
            shutil.copyfile(folder / fn, tmp / ('old_' + fn))
        now = time.time()
        if prev_sec and int(now) <= prev_sec:
            time.sleep(prev_sec + 1 - now + 0.02)
        for fn in ('sound.xml', p.pck):
            os.utime(tmp / ('new_' + fn), None)
        try:
            for fn in ('sound.xml', p.pck):
                os.replace(tmp / ('new_' + fn), folder / fn)
            p.guard(folder, expected(label))
        except BaseException:
            for fn in ('sound.xml', p.pck):
                if (tmp / ('old_' + fn)).exists():
                    os.replace(tmp / ('old_' + fn), folder / fn)
            raise
    assert identify(folder) == label

def test():
    for label, folder in projects.items():
        p.guard(folder / 'Stage', expected(label))
    subprocess.run([sys.executable, '-B', str(p.root / 'wwise03_check.py'), '--baseline',
                    str(history / 'W2-sound.xml'), '--test-dir', str(active / 'Stage')], check=True)
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td) / 'test/Audio'
        shutil.copytree(active / 'Stage', folder)
        steps = [step for key in projects if key != 'All' for step in (key, 'All')]
        for label in steps:
            switch(folder, label)
        print('PASS All -> ' + ' -> '.join(steps) + ' (copy)')

def rebuild_test():
    with tempfile.TemporaryDirectory(dir=p.root) as td:
        copy = Path(td) / active.name
        shutil.copytree(active, copy, ignore=shutil.ignore_patterns('.cache*', '*.prof', '*.wsettings',
            '*.validationcache', 'GeneratedPCK', 'GeneratedSoundBanks', 'Stage', 'Stage.json'))
        xml = p.ET.parse(active / 'GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
        p.b.EXPECTED_EVENTS = [e.get('Name') for e in xml.findall('.//Events/Event')]
        p.b.EXPECTED_GPS = [e.get('Name') for e in xml.findall('.//GameParameters/GameParameter')]
        p.b.WWISE_PROJECT = copy
        out = p.b.generate_bank_and_pck(76)
        print('rebuild', p.sha(out))
        assert p.sha(out) == banks['All'][0]

if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    action, = sys.argv[1:]
    if action == 'test':
        test()
    elif action == 'rebuild-test':
        rebuild_test()
    elif action in projects:
        switch(p.audio, action)
    elif action != 'status':
        raise ValueError(action)
    print('DEV source', identify(p.audio))
