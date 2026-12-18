"""MOTOR-04. High-power external gain plus soft intake distance roll-off."""
import json
import shutil
import xml.etree.ElementTree as ET
import numpy as np
from motor_build import b, d, current
from motor04_preview import BASE, PROFILE, ROOT, curves, power_gain

PROJECT = ROOT/'Wwise03-MOTOR04'


def author(dst):
    am = ET.parse(BASE/d.AM_REL)
    att = ET.parse(BASE/d.ATT_REL)
    voices = json.loads((BASE/'MOTOR03.json').read_text())
    changed = []
    for v in voices:
        if '_combustion_motor_' not in v['event']:
            continue
        node, = am.findall(".//Sound[@Name='%s']"%v['name'])
        rtpc, = [r for r in node.iter('RTPC')
                 if r.find("./PropertyList/Property[@Name='PropertyName']").get('Value')=='Volume']
        spec, = [item for item in v['curves'] if item[0]=='Volume']
        count = 0
        for pt,pair in zip(rtpc.iter('Point'),spec[2],strict=True):
            rpm = float(pt.findtext('XPos'))
            before = float(pt.findtext('YPos'))
            assert np.allclose([rpm,before],pair,atol=1.e-7)
            if rpm<=82 or before<=-96:
                continue
            after = before+float(power_gain('selected',rpm))
            assert after<=6
            pt.find('YPos').text = f'{after:.12g}'
            pair[1] = after
            count += 1
        if count:
            changed.append(v['name'])
    assert len(changed)==26
    target = att.find(f".//Attenuation[@Name='{PROFILE}']//Curve[@Name='VolumeDry']")
    source = curves()
    for pt,(r,db),new in zip(target.iter('Point'),source['A'].T,source['selected'][1],strict=True):
        assert float(pt.findtext('XPos'))==r and float(pt.findtext('YPos'))==db
        if db!=new:
            pt.find('YPos').text = f'{new:.12g}'
    b.write_wwise_xml(dst/d.AM_REL,am.getroot())
    b.write_wwise_xml(dst/d.ATT_REL,att.getroot())
    (dst/'MOTOR04.json').write_text(json.dumps(voices,indent=2))


def build():
    if not __debug__ or PROJECT.exists():
        raise ValueError('Fresh MOTOR04 project required')
    current.p.guard(BASE/'Stage',current.expected('MOTOR03' if 'MOTOR03' in current.projects else 'All'))
    shutil.copytree(BASE,PROJECT,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage.json','*.akd','MOTOR03.json'))
    author(PROJECT)
    meta = ET.parse(BASE/d.META_REL)
    b.EXPECTED_EVENTS = [x.get('Name') for x in meta.findall('.//Events/Event')]
    b.EXPECTED_GPS = [x.get('Name') for x in meta.findall('.//GameParameters/GameParameter')]
    b.WWISE_PROJECT = PROJECT
    stage = PROJECT/'Stage'
    shutil.copyfile(b.generate_bank_and_pck(199),stage/d.PCK_NAME)
    hashes = {p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (PROJECT/'Stage.json').write_text(json.dumps(hashes,indent=2))
    print(hashes[d.PCK_NAME],hashes['sound.xml'])


if __name__=='__main__':
    build()
