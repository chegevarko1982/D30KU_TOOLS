"""ELEC-07: initialize dedicated one-shot counters before the first physical edge."""
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import elec06 as old

ROOT = old.e.ROOT
BASE = ROOT/'.astra/efb03-motor11/release/zz-tu154m-d30ku-sound-dev'/old.COMMON
WORK = ROOT/'.astra/elec07'
MODEL = old.e.MODEL
SOUND = Path('sound.xml')


def counter(key):
    return 'D30KU_E07_' + old.e.panel.output({'family':'metal','lvar':key}).rsplit('_',1)[1]


def generate():
    model = (BASE/'model'/MODEL).read_bytes()
    xml = (BASE/'sound'/SOUND).read_bytes()
    assert old.e.sha(model) == '5ef02ed4f2da2d220801f9dc2d0d9e2ae4d7be9ba2bd1df7aeb929aaab557899'
    assert old.e.sha(xml) == '327f6873cca2b937a6574e4d56438d4fa9d1e64b6e38d0d4916c28b67a8069f9'
    assert b'D30KU_E07_' not in xml+model
    keys = sorted(old.routes().values())
    assert len(set(map(counter,keys))) == len(keys) == 118
    # Retain PANEL-06's handling of the generic native clock. Its per-control
    # output is already disconnected by ELEC-06. Count the raw edge separately
    # inside the existing HOST_READY / !master_cut / elapsed-time guard.
    prime = []
    for key in keys:
        name = counter(key)
        prefix = rb'\(L:' + key.encode() + rb', number\) sp4 \(L:D30KU_PANEL06_RAW_\d+, number\) sp5\r\nl4 l5 != if\{\r\n'
        line, = re.findall(prefix,model)
        inc = f'(L:{name}, number) 1 + (&gt;L:{name}, number)\r\n'.encode()
        model = model.replace(line,line+inc)
        # 0 -> 1 establishes the initial value and cannot trigger the event.
        # Never reset a live count on re-arm, clock jumps or return from pause.
        prime.append(f'(L:{name}, number) 1 max (&gt;L:{name}, number)\r\n'.encode())
        a = xml.index(f'LocalVar="{key}"'.encode())
        b = xml.index(b'</Sound>',a)
        part = xml[a:b]
        gate = b'<Requires LocalVar="T154_HOST_READY"><Range LowerBound="0.5" /></Requires>'
        assert part.count(gate)==1
        gate2 = f'<Requires LocalVar="{name}"><Range LowerBound="1.5" /></Requires>'.encode()
        xml = xml[:a]+part.replace(gate,gate2).replace(key.encode(),name.encode(),1)+xml[b:]
    arm = b'1 (&gt;L:D30KU_PANEL06_ACTIVE, bool)'
    assert model.count(arm)==1
    model = model.replace(arm,b''.join(prime)+arm)
    ET.fromstring(model)
    ET.fromstring(xml)
    return {MODEL:model, SOUND:xml}


def prepare(write=False):
    data = generate()
    if write:
        WORK.mkdir(exist_ok=True)
    for k,b in data.items():
        path = WORK/k
        if write and not path.exists():
            path.write_bytes(b)
        assert path.read_bytes()==b
        print('ELEC-07',k,old.e.sha(b)[:16])
    return WORK/MODEL, WORK/SOUND


if __name__ == '__main__':
    assert __debug__
    prepare(True)
