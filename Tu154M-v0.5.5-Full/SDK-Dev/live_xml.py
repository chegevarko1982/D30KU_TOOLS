"""Reversible LIVE-01 patch for the verified DEV-01 baseline only."""
import argparse
import hashlib
import os
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET

import dev_project as dev

NAME = 'D30KU_DEV_GPU_ATTEN_PCT'
PROJECT = dev.HERE / 'SDKProject'
BASE_SHA = '365ecedabc83e23db54cfc3f7bf9db416637111b620928c4fedb6d09074e7f29'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def render(base):
    if sha(base) != BASE_SHA:
        raise ValueError('Unverified baseline')
    start = base.index(b'<Sound WwiseData="false" WwiseEvent="custom_misc_sound_09" FileName="t154_s_gpu_run_out"')
    end = base.index(b'</Sound>', start)
    event = base[start:end]
    event = event.replace(b'<VolumeCurve LocalVar="T154SND_master_cut">',
                          f'<VolumeCurve LocalVar="{NAME}">'.encode())
    event = event.replace(b'SimValue="1" Output="0"', b'SimValue="100" Output="0"')
    # Keep presence as the primary gate. Fail silent for nonzero master cut.
    event += (b'  <Requires LocalVar="T154SND_master_cut">\n'
              b'        <Range LowerBound="-0.000001" UpperBound="0.000001" />\n'
              b'      </Requires>\n    ')
    result = base[:start] + event + base[end:]
    root = ET.fromstring(result)
    gpu = root.findall(f".//Sound[VolumeCurve][@FileName='t154_s_gpu_run_out']")
    if len(gpu) != 1 or gpu[0].find('VolumeCurve').get('LocalVar') != NAME:
        raise ValueError('Unexpected GPU event')
    return result


def baseline(project):
    return dev.plain(project/'Baseline/sound.xml').read_bytes()


def position_apu(live):
    # SPACE-01: longitudinal midpoint of the two APU door pivots,
    # projected onto the aircraft centreline. Keep both RPM curves intact.
    for view in ('inside', 'outside'):
        marker = f'FileName="d30_apu_run_{view}_rpm"'.encode()
        if live.count(marker) != 1:
            raise ValueError('Unexpected APU event')
        live = live.replace(marker, marker + b' PositionX="0" PositionY="0" PositionZ="-13.65"')
    ET.fromstring(live)
    return live


def live_hash(project):
    live = render(baseline(project))
    source = dev.plain(project/'PackageSources/Audio/sound.xml').read_bytes()
    if source == live:
        return sha(live)
    spatial = position_apu(live)
    if source != spatial:
        raise ValueError('Unverified LIVE source')
    return sha(spatial)


def change(project, action):
    for folder in (project, project/'Baseline', project/'PackageSources',
                   project/'PackageSources/Audio'):
        dev.plain(folder)
    if os.path.lexists(project/'Baseline/before_gpu_probe.xml'):
        raise ValueError('DEV-01 probe active')
    source = dev.plain(project/'PackageSources/Audio/sound.xml')
    base = baseline(project)
    live = render(base)
    spatial = position_apu(live)
    before, after = {'apply': (base, live), 'restore': (live, base),
                     'apu-position': (live, spatial),
                     'apu-restore': (spatial, live)}[action]
    if source.read_bytes() != before:
        raise ValueError('Source changed or action already performed')
    # Same volume, outside all SDK asset groups.
    with tempfile.TemporaryDirectory(dir=project/'Baseline') as td:
        tmp = Path(td)/'sound.xml'
        tmp.write_bytes(after)
        if tmp.read_bytes() != after or dev.plain(source).read_bytes() != before:
            raise ValueError('Concurrent edit or write error')
        os.replace(tmp, source)
    if dev.digest(source) != sha(after):
        raise RuntimeError('Source verification failed')
    print(action, sha(after))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['apply','restore','apu-position','apu-restore'])
    change(PROJECT, parser.parse_args().action)
