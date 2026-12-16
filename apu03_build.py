"""APU -3 dB on every acoustic route, relative to MOTOR-01 C."""
import json
import math
import shutil
import struct
import xml.etree.ElementTree as ET

from motor_build import PROJECT as BASE, b, d, current, window_check

PROJECT = d.ROOT / 'Wwise03-APU03'
GAIN = 10 ** (-3 / 20)
OUTSIDE = 'd30_apu_run_outside_rpm'


def author(am, xml):
    changes = {}
    parent, = am.findall(".//BlendContainer[@Name='d30_apu_run_inside_rpm']")
    assert len(parent.findall('.//Sound')) == 2
    for node in [parent] + [am.find(f".//Sound[@Name='win01_{side}_{OUTSIDE}']")
                            for side in ('left', 'right')]:
        vol = node.find("./PropertyList/Property[@Name='Volume']")
        if node is parent:
            before = float(vol.get('Value'))
            vol.set('Value', str(before - 3))
        else:
            value = vol.find('ValueList/Value')
            before = float(value.text)
            value.text = str(before - 3)
        changes[int(node.get('ShortID'))] = (before, before - 3)
    sound, = xml.findall(f".//Sound[@FileName='{OUTSIDE}']")
    points = sound.findall('VolumeCurve/Point')
    assert len(points) == 9
    for pt in points:
        pt.set('Output', f"{float(pt.get('Output')) * GAIN:.10g}")
    return changes


def verify(dst, base=BASE, count=200):
    assert __debug__
    am = ET.parse(base/d.AM_REL)
    xml = ET.parse(base/'Stage/sound.xml')
    changes = author(am, xml)
    assert ET.tostring(am.getroot()) == ET.tostring(ET.parse(dst/d.AM_REL).getroot())
    assert ET.tostring(xml.getroot()) == ET.tostring(ET.parse(dst/'Stage/sound.xml').getroot())
    old, objects = window_check.unpack(base/'Stage'/d.PCK_NAME)
    new, result = window_check.unpack(dst/'Stage'/d.PCK_NAME)
    assert old == new and len(old) == count and result.keys() == objects.keys()
    diff = {k for k in objects if objects[k] != result[k]}
    assert len(diff) == 3 and {k[1] for k in diff} == changes.keys(), diff
    for key in diff:
        a, z = (struct.pack('<f', v) for v in changes[key[1]])
        index = next(i for i, (x,y) in enumerate(zip(objects[key],result[key])) if x != y)
        assert any(objects[key][i:i+4] == a and objects[key][:i]+z+objects[key][i+4:] == result[key]
                   for i in range(max(0,index-3),index+1)), key
    for name in current.BODY:
        assert d.sha256_file(dst/'Stage'/name) == current.BODY[name]
    points = ".//Sound[@FileName='d30_apu_run_outside_rpm']/VolumeCurve/Point"
    for x,y in zip(ET.parse(base/'Stage/sound.xml').findall(points),xml.findall(points),strict=True):
        a,z = (float(p.get('Output')) for p in (x,y))
        assert abs(20*math.log10(z/a)+3) < 1e-6 if a else z == 0
    print(f'APU PASS: -3 dB cabin, both windows and exterior curve, {count} unchanged media')


def build(project=PROJECT, base=BASE, count=200, label="MOTOR01"):
    if not __debug__ or project.exists():
        raise ValueError('Fresh APU project required')
    current.p.guard(base/'Stage',current.expected(label if label in current.projects else 'All'))
    shutil.copytree(base,project,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage.json','*.akd'))
    am = ET.parse(base/d.AM_REL)
    xml = ET.parse(base/'Stage/sound.xml')
    author(am,xml)
    b.write_wwise_xml(project/d.AM_REL,am.getroot())
    stage = project/'Stage'
    (stage/'sound.xml').write_bytes(ET.tostring(xml.getroot(),encoding='utf-8',xml_declaration=True).replace(b'\n',b'\r\n')+b'\r\n')
    meta = ET.parse(base/d.META_REL)
    b.EXPECTED_EVENTS = [x.get('Name') for x in meta.findall('.//Events/Event')]
    b.EXPECTED_GPS = [x.get('Name') for x in meta.findall('.//GameParameters/GameParameter')]
    b.WWISE_PROJECT = project
    shutil.copyfile(b.generate_bank_and_pck(count),stage/d.PCK_NAME)
    hashes = {p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (project/'Stage.json').write_text(json.dumps(hashes,indent=2))
    verify(project, base, count)


if __name__ == '__main__':
    build()
