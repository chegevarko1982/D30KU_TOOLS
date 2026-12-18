"""Reversible LIVE-01 patch for the verified DEV-01 baseline only."""
import argparse
import hashlib
import os
import re
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET

import dev_project as dev
import mixer_core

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
    legacy = project/'Baseline/sound-v0.5.4.xml'
    return dev.plain(legacy if legacy.exists() else project/'Baseline/sound.xml').read_bytes()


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


def mute_ignition(spatial):
    """ENG-02 B: silence only engine 1's interior Start -> On transition."""
    if sha(spatial) != '508202611b8f1e917651e3c6a01ee0dc71e97273a00e6f3e57ecff73e61b0786':
        raise ValueError('Expected verified SPACE-01')
    start = spatial.index(b'FileName="d30_e1_left_inside_ignition"')
    end = spatial.index(b'</Sound>', start)
    point = b'SimValue="0" Output="35"'
    event = spatial[start:end]
    if event.count(point) != 1:
        raise ValueError('Unexpected ignition curve')
    return spatial[:start] + event.replace(point, b'SimValue="0" Output="0"') + spatial[end:]


def ramp_idle(spatial):
    """ENG-02 C: keep ignition intact, ramp only cabin idle #1 by N2."""
    if sha(spatial) != '508202611b8f1e917651e3c6a01ee0dc71e97273a00e6f3e57ecff73e61b0786':
        raise ValueError('Expected verified SPACE-01')
    marker = b'FileName="d30_e1_left_inside_engine_body_idle"'
    if spatial.count(marker) != 1:
        raise ValueError('Unexpected idle event')
    start = spatial.index(marker)
    end = spatial.index(b'</Sound>', start)
    event = spatial[start:end]
    anchor = b'        <Point SimValue="15" Output="0" />\n'
    if event.count(anchor) != 1:
        raise ValueError('Unexpected idle curve')
    # Rejoin the original segment at 23.5: 10.700355 * 8.5 / 14.9187.
    points = (b'        <Point SimValue="22.5" Output="0" />\n'
              b'        <Point SimValue="23.5" Output="6.096578" />\n')
    result = spatial[:start] + event.replace(anchor, anchor + points) + spatial[end:]
    ET.fromstring(result)
    return result


def mix_apu(spatial, percent=50):
    """Scale only cabin APU VolumeCurve outputs, preserving RPM."""
    if percent not in (20, 50):
        raise ValueError('Unknown APU preset')
    if sha(spatial) != '508202611b8f1e917651e3c6a01ee0dc71e97273a00e6f3e57ecff73e61b0786':
        raise ValueError('Expected verified SPACE-01')
    marker = b'FileName="d30_apu_run_inside_rpm"'
    if spatial.count(marker) != 1:
        raise ValueError('Unexpected APU event')
    event = spatial.index(marker)
    stop = spatial.index(b'</Sound>', event)
    start = spatial.index(b'<VolumeCurve ', event, stop)
    end = spatial.index(b'</VolumeCurve>', start, stop)
    curve, count = re.subn(rb'Output="([0-9.]+)"',
                           lambda m: f'Output="{float(m[1]) * percent / 100:g}"'.encode(),
                           spatial[start:end])
    if count != 9:
        raise ValueError('Unexpected APU curve')
    result = spatial[:start] + curve + spatial[end:]
    ET.fromstring(result)
    return result


def live_hash(project):
    live = render(baseline(project))
    source = dev.plain(project/'PackageSources/Audio/sound.xml').read_bytes()
    if source == live:
        return sha(live)
    spatial = position_apu(live)
    if source in (spatial, mute_ignition(spatial), ramp_idle(spatial), mix_apu(spatial), mix_apu(spatial, 20)):
        return sha(source)
    if source == mixer_core.render(spatial)[0]:
        return sha(source)
    raise ValueError('Unverified LIVE source')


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
    probe = mute_ignition(spatial) if action in ('ignition-mute', 'ignition-restore') else None
    ramp = ramp_idle(spatial) if action in ('idle-ramp', 'idle-restore') else None
    mix = mix_apu(spatial) if action in ('mix-apu', 'mix-restore') else None
    panel = mixer_core.render(spatial)[0] if action in ('mixer', 'mixer-restore', 'apu20', 'apu20-restore') else None
    standalone = mix_apu(spatial, 20) if action in ('apu20', 'apu20-restore') else None
    before, after = {'apply': (base, live), 'restore': (live, base),
                     'mixer': (spatial, panel),
                     'mixer-restore': (panel, spatial),
                     'apu20': (panel, standalone),
                     'apu20-restore': (standalone, panel),
                     'mix-apu': (spatial, mix),
                     'mix-restore': (mix, spatial),
                     'idle-ramp': (spatial, ramp),
                     'idle-restore': (ramp, spatial),
                     'ignition-mute': (spatial, probe),
                     'ignition-restore': (probe, spatial),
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
    parser.add_argument('action', choices=['apply','restore','apu-position','apu-restore',
                                           'ignition-mute','ignition-restore',
                                           'idle-ramp','idle-restore',
                                           'apu20','apu20-restore',
                                           'mix-apu','mix-restore','mixer','mixer-restore'])
    change(PROJECT, parser.parse_args().action)
