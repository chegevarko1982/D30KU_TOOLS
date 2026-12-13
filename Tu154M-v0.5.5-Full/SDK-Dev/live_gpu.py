"""LIVE-01. Only write the mod's GPU attenuation, never an aircraft control."""
import argparse
import ctypes as C
import json
import math
import os
from pathlib import Path
import sys
import time

import dev_project as dev
from live_xml import NAME, PROJECT, BASE_SHA, live_hash

sys.path.insert(0, str(dev.HERE.parent / 'Diagnostics'))
from diagnose import Client

SLOTS = (NAME, 'T154_anim_gpu_present', 'T154SND_master_cut', 'T154SND_gpu_run_LP')


def valid(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 100:
        raise ValueError('Expected 0..100 percent of baseline')
    return value


def profile(path):
    data = dev.readj(path)
    if not isinstance(data, dict) or set(data) != {'gpu_percent'}:
        raise ValueError('Expected only gpu_percent')
    return valid(data['gpu_percent'])


class Link(Client):
    def __init__(self):
        dll = Path(os.environ['MSFS2024_SDK']) / 'SimConnect SDK/lib/SimConnect.dll'
        super().__init__(dll.resolve(strict=True))
        self._set = self.dll.SimConnect_SetDataOnSimObject
        self._set.argtypes = [C.c_void_p] + [C.c_uint32]*5 + [C.c_void_p]
        self._set.restype = C.c_long

    def start(self):
        self.connect()
        for i, name in enumerate(SLOTS, 1):
            self.track(self.add(self.h, i, ('L:'+name).encode('ascii'), b'number',
                                4, 0.0, 0xffffffff), 'define '+name)
            self.track(self.request(self.h, i, i, 0, 3, 0, 0, 0, 0), 'subscribe '+name)
        return self.sample()

    def sample(self, target=None):
        values = {}
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            for event in self.drain():
                if event[0] in ('exception','quit'):
                    raise RuntimeError(str(event))
                if event[0] == 'value':
                    values[event[1]] = event[2]
            if self.errors:
                raise RuntimeError(str(self.errors[:3]))
            if all(i in values for i in range(1,5)):
                gain = valid(100 - values[1])
                if target is None or abs(gain-target) < 1e-5:
                    return dict(gpu_percent=gain, present=values[2],
                                master_cut=values[3], loop=values[4])
            time.sleep(.005)
        raise TimeoutError(f'No matching SimConnect readback: {values}')

    def gain(self, percent):
        attenuation = C.c_double(100 - valid(percent))
        # Definition 1 is fixed to NAME. All other definitions are read only.
        started = time.monotonic()
        self.track(self._set(self.h, 1, 0, 0, 1, C.sizeof(attenuation),
                              C.byref(attenuation)), 'set '+NAME)
        result = self.sample(percent)
        result['readback_ms'] = round((time.monotonic()-started)*1000,1)
        if sys.stdout is not None:
            print(json.dumps(result), flush=True)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['status','test','set','reset','save','load'])
    parser.add_argument('value', nargs='?')
    args = parser.parse_args()
    if (args.action in ('set','save','load')) != (args.value is not None):
        parser.error('set requires a percent; save/load require a JSON path')
    link = Link()
    try:
        initial = link.start()
        print(json.dumps(initial), flush=True)
        if args.action == 'status':
            return
        if args.action == 'save':
            with Path(args.value).open('x', encoding='utf-8') as f:
                json.dump({'gpu_percent': initial['gpu_percent']}, f)
            return
        if args.action == 'test':
            # Transport test is only for the unmodified baseline.
            verify_vfs(BASE_SHA)
            try:
                for level in (50, 0, 100):
                    link.gain(level)
            finally:
                link.gain(initial['gpu_percent'])
        elif args.action == 'reset':
            link.gain(100)
        else:
            verify_vfs(live_hash(PROJECT))
            level = profile(Path(args.value)) if args.action == 'load' else float(args.value)
            link.gain(level)
    finally:
        link.disconnect()


def verify_vfs(expected):
    root = Path(os.environ['APPDATA']) / 'Microsoft Flight Simulator 2024/VFSProjection'
    for path in (root/dev.SOUND/'sound.xml',
                 PROJECT/'Packages'/dev.DEV/dev.SOUND/'sound.xml',
                 PROJECT/'PackageSources/Audio/sound.xml'):
        if dev.digest(path) != expected:
            raise ValueError(f'Unexpected XML: {path}')


if __name__ == '__main__':
    main()
