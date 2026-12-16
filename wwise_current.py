"""Check the accepted active bank (MOTOR-06 C2 + APU cycle + MOTOR-05 D + APU-06 + MOTOR-04 + MOTOR-03 + MOTOR-02 B/C + APU -3 dB + MOTOR-01 C + START-20 C + CABIN-02 B + WINDOW-02 D + AIR-02 B + AIR-01 C + MECH-03 + EXT-02 + PANEL-01 + WINDOW-01 A + DOOR-01 + SPACE-02 + ACCEL-02 + Long2x + GPU V4) and switch DEV to archived banks cleanly."""
import json, os, shutil, tempfile, sys, subprocess, time
from pathlib import Path
import psy01 as p

active = p.root / 'Wwise03-MOTOR06'
mech = p.root / 'Wwise03-MECH03'
panel = p.root / 'Wwise03-PANEL01'
windows = p.root / 'Wwise03-WINDOW01'
filtered = p.root / 'Wwise03-R1B-Long2x'
history = p.root / 'Long2x-Rollback'
XML_W3 = '15649045504fd831316d90c945e03892bec0e2d99f304007949e129b63eb9770'
XML_V4 = 'a878738e04abb647f219b5033f3bd7b5ac0403d006e6f17c0143bd20a2a36db6'
XML_ACCEL02 = 'a899f2d475c98659893492064e85bc39c8db263ed6c053f4fa93ac4df4e90ccc'
XML_SPACE02 = '6ba99512c20f8468735aea8f734382bbce4a7d10cdafb8f48eb26e6bef5cc9d4'
XML_DOOR01 = '421d8fad1f6238e79a0a9ea12b4639d8b57c94b26ac69886a982e737de5875d7'

projects = {
    'All': p.root / '.astra/panel02',
    'MOTOR06': active,
    'MOTOR05': p.root / 'Wwise03-MOTOR05',
    'APU06': p.root / 'Wwise03-APU06',
    'MOTOR04': p.root / 'Wwise03-MOTOR04',
    'MOTOR03': p.root / 'Wwise03-MOTOR03',
    'MOTOR02': p.root / 'Wwise03-MOTOR02',
    'APU03': p.root / 'Wwise03-APU03',
    'MOTOR01': p.root / 'Wwise03-MOTOR01',
    'START20': p.root / 'Wwise03-START20',
    'CABIN02': p.root / 'Wwise03-CABIN02',
    'WINDOW02': p.root / 'Wwise03-WINDOW02',
    'AIR02': p.root / 'Wwise03-AIR02',
    'AIR01': mech / 'AIR-01-C',
    'MECH': mech,
    'EXT': panel / 'EXT-02-D',
    'PANEL': panel,
    'WINDOW': windows,
    'FILTER': filtered,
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
    'All': ('12de99cd02814e43c376c11d413fd20ab4e4f16776e4c250c9d96c473ea0835e', 'ba71bc80760efc2a9190840dc1c07dd86bba9ef1bd82638e1e333ce6e9bce894'),
    'MOTOR06': ('12de99cd02814e43c376c11d413fd20ab4e4f16776e4c250c9d96c473ea0835e', '7c2393a8ce54486efd664fb312b6fe92c5745c4b51e69344766278f40e11b063'),
    'MOTOR05': ('0610d83e989a9c5027fc3e0c7e595a4835feba68a79aed41af3300f7ef5f165e', '77b4e295d9a38b87af4f4bebcad23f528f4555ae723d14b5ca3b9384f7cde563'),
    'APU06': ('56108710fb2c3a9bb2a5fc4d21faaeb186c089d2bee402b33a817244c36b9c0c', '77b4e295d9a38b87af4f4bebcad23f528f4555ae723d14b5ca3b9384f7cde563'),
    'MOTOR04': ('668edc894121f16038efa28b15a47e5b76b6f82bce0ad03a44b9ffc44fe072d7', '9bf6fe9c80763978f3136d1b9eb658f353a67614a8c03b0627a150cc3a65d2ba'),
    'MOTOR03': ('96398fe7824b4a70b83696849e7ad3ad16516f04e89730bba222457da9e46535', '9bf6fe9c80763978f3136d1b9eb658f353a67614a8c03b0627a150cc3a65d2ba'),
    'MOTOR02': ('1c893d9976dd24808b00915f8868c8ce8c611b514b2e87d9be31f106846c6e0f', '4a8ba58f7f903abbd6a1f698f66da316ce4714466e23c28f85b00d2d101bd0c9'),
    'APU03': ('848d58db6de8ed1032efdb01c13f64726204c12311bafbb3230cb82f5189b0a2', '4a8ba58f7f903abbd6a1f698f66da316ce4714466e23c28f85b00d2d101bd0c9'),
    'MOTOR01': ('f9c6428ac9a9adc7ffb057495c9af8c4bc914227730be571042d714027d23aa3', '834c894eba6fe4049ad13733360721399281172f2697c2031f4a55c27133ae9b'),
    'START20': ('e469226a21717cf895194387cbfb446903dbe41c4976477853feea37c946c7c6', '77654f8c9f181249a6ce438be60877de120244dad16cc8836b40a5eb3fbd07e7'),
    'CABIN02': ('1abf49ed87e455e3ff4c409d9c482a79db404068133eee4d4e4d6b049e975987', 'acdaf078041803c4e01f9e24215f859f42719fcbe4399c8dd8e6b9cbae830fcd'),
    'WINDOW02': ('ef2f5759c596bbeb6aed4ba0c0f500ee5d4690eb6eb8c4ffb3971af8f6f47a83', 'acdaf078041803c4e01f9e24215f859f42719fcbe4399c8dd8e6b9cbae830fcd'),
    'AIR02': ('1f5baf7edb000f7b82a3beebb43661e1151b62ae8887c221de63b13937861288', 'acdaf078041803c4e01f9e24215f859f42719fcbe4399c8dd8e6b9cbae830fcd'),
    'AIR01': ('2e38a10e462f61cd32d67684b17516b65151eac99f841b328e3e5ff6ae227092', '7440dfd5f2e3ab2b0e1a960e6c404fa83ee8db777311fe9c324ddd8cb76cf599'),
    'MECH': ('2e38a10e462f61cd32d67684b17516b65151eac99f841b328e3e5ff6ae227092', 'a9a3783202684796adf1660b4a3bd877ee388f1075c21af1dfcea84a9ed7b7a8'),
    'EXT': ('f3d08b7982146366daa2f8f8f3f89acff60d39a6ac3ddd3fc9ae7104e1a38b42', '8e743b683785006cd0a432a1808953d30e843a991cfecdec8cef0c98e7cd9a1c'),
    'PANEL': ('f3d08b7982146366daa2f8f8f3f89acff60d39a6ac3ddd3fc9ae7104e1a38b42', '24e703e46a0b11a790b3eb1df02ffb831ae2546085712819c5d4d0854ded72bc'),
    'WINDOW': ('077e572ed79716dd8f9f9f29536ffbc857c4828788e9d61927e39e2ad489f527', '6fb8b6bb8df59136d8cd68b96e53be3c8808469470e8c42f593613b27ee8fc11'),
    'FILTER': ('ac6b634ed484407a668e858cc25002c4c4716f5f29545b655c8225e6e23089a0', XML_DOOR01),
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

BODY = {
    "d30_e1_outside_exhaust_body_d.wav": "e813a1438c50218a1f4b63a6d3210ca2dcd6a549cf35aaffcee6348c225609c8",
    "d30_e2_outside_exhaust_body_d.wav": "0cde884532ec9fba15c0f2b3bdb28affaece9d9d106630072b19c38d8e262152",
    "d30_e3_outside_exhaust_body_d.wav": "6d29fece20ec2a5021fc79ab504b5a1a92cc6e2570412d0781e5071d81a88ed2"
}

AIR = {"d30_air_inside_c.wav": "4987f06be3db4b8ff3545a233a18ac8824546845f6755d114cdc24518f72c93a"}

def loose_media(label):
    if label == 'AIR01':
        return {**BODY, **AIR}
    return BODY if label in ('All', 'MOTOR06', 'MOTOR05', 'APU06', 'MOTOR04', 'MOTOR03', 'MOTOR02', 'APU03', 'MOTOR01', 'START20', 'CABIN02', 'WINDOW02', 'AIR02', 'MECH', 'EXT') else {}

def expected(label):
    pck_sha, xml_sha = banks[label]
    return {'sound.xml': xml_sha, p.pck: pck_sha, **loose_media(label)}

def identify(folder):
    for label in projects:
        if all((folder / n).is_file() and p.sha(folder / n) == v for n, v in expected(label).items()):
            return label
    raise ValueError('Unrecognized XML/PCK, refusing to overwrite')

def switch(folder, label):
    # The cycle gates must travel together with the DEV audio. Archived
    # profiles before MOTOR06 keep the pre-cycle GPU model.
    if folder.resolve() != p.audio.resolve():
        return _switch_audio(folder, label)
    from motor06_build import MODEL, OLD_MODEL
    from motor06_check import MODEL_SHA
    model = folder.parent / 'Model' / MODEL
    source = identify(folder)
    from door01_check import DEV_EXT_XML_SHA256
    def model_for(key):
        if key == 'All':
            return projects[key]/MODEL, DEV_EXT_XML_SHA256
        if key == 'MOTOR06':
            return active/MODEL, MODEL_SHA
        return p.root/'.astra/motor06'/MODEL, OLD_MODEL
    _, previous = model_for(source)
    if p.sha(model) != previous:
        raise ValueError('Unexpected DEV model, refusing to overwrite')
    target, digest = model_for(label)
    if previous == digest:
        return _switch_audio(folder, label)
    if p.sha(target) != digest:
        raise ValueError('Invalid rollback or active model')
    with tempfile.TemporaryDirectory(dir=folder.parent.parent) as temp:
        backup, staged = Path(temp)/'before', Path(temp)/'after'
        shutil.copyfile(model, backup)
        shutil.copyfile(target, staged)
        os.replace(staged, model)
        try:
            if p.sha(model) != digest:
                raise ValueError('Model copy verification failed')
            _switch_audio(folder, label)
        except BaseException:
            os.replace(backup, model)
            raise


def _switch_audio(folder, label):
    source = identify(folder)
    if source == label:
        return
    src_stage = projects[label] / 'Stage'
    p.guard(src_stage, expected(label))
    p.guard(folder, expected(source))
    with tempfile.TemporaryDirectory(dir=folder.parent.parent) as td:
        tmp = Path(td)
        # Install verified legacy media before enabling the XML. Older
        # profiles leave these unreferenced files intact for a safe return.
        if loose_media(label):
            for name, digest in loose_media(label).items():
                target = folder / name
                if target.exists():
                    p.guard(folder, {name: digest})
                else:
                    shutil.copyfile(src_stage / name, tmp / name)
                    p.guard(tmp, {name: digest})
                    os.link(tmp / name, target)
        # An XML-only profile must leave the bank in place, even when in use.
        changed = [fn for fn in ('sound.xml', p.pck)
                   if expected(source)[fn] != expected(label)[fn]]
        if not changed:
            raise ValueError('Profiles have no distinct audio files')
        prev_sec = max((folder / fn).stat().st_mtime_ns // 1_000_000_000 for fn in changed)
        for fn in changed:
            shutil.copyfile(src_stage / fn, tmp / ('new_' + fn))
            shutil.copyfile(folder / fn, tmp / ('old_' + fn))
        now = time.time()
        if prev_sec and int(now) <= prev_sec:
            time.sleep(prev_sec + 1 - now + 0.02)
        for fn in changed:
            os.utime(tmp / ('new_' + fn), None)
        try:
            for fn in changed:
                os.replace(tmp / ('new_' + fn), folder / fn)
            p.guard(folder, expected(label))
        except BaseException:
            for fn in changed:
                if (tmp / ('old_' + fn)).exists():
                    os.replace(tmp / ('old_' + fn), folder / fn)
            raise
    assert identify(folder) == label

def test():
    for label, folder in projects.items():
        p.guard(folder / 'Stage', expected(label))
    subprocess.run([sys.executable, '-B', str(p.root / 'wwise03_check.py'), '--baseline',
                    str(history / 'W2-sound.xml'), '--test-dir', str(filtered / 'Stage')], check=True)
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td) / 'test/Audio'
        shutil.copytree(projects['All'] / 'Stage', folder)
        steps = [step for key in projects if key != 'All' for step in (key, 'All')]
        for label in steps:
            switch(folder, label)
        print('PASS All -> ' + ' -> '.join(steps) + ' (copy)')

def rebuild_test():
    with tempfile.TemporaryDirectory(dir=p.root) as td:
        copy = Path(td) / active.name
        shutil.copytree(active, copy, ignore=shutil.ignore_patterns('.cache*', '*.prof', '*.wsettings',
            '*.validationcache', 'GeneratedPCK', 'GeneratedSoundBanks', 'Stage', 'Stage.json', 'AIR-01-C'))
        xml = p.ET.parse(active / 'GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
        p.b.EXPECTED_EVENTS = [e.get('Name') for e in xml.findall('.//Events/Event')]
        p.b.EXPECTED_GPS = [e.get('Name') for e in xml.findall('.//GameParameters/GameParameter')]
        p.b.WWISE_PROJECT = copy
        out = p.b.generate_bank_and_pck(210)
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
