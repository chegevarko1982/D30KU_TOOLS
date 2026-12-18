"""MOTOR-03: retire only the standalone external fan clatter loop."""
import json
import shutil
import xml.etree.ElementTree as ET
from motor02_build import PROJECT as BASE, b, d, current

PROJECT = d.ROOT/'Wwise03-MOTOR03'
EVENT = 'eng1_fan_rattle'
SOURCE = 't154_s_engines_fan_rattle_l.wav'


def detach(doc, tag, name):
    node, = doc.findall(f".//{tag}[@Name='{name}']")
    parent, = [p for p in doc.iter() if node in p]
    parent.remove(node)
    return node


def build():
    if not __debug__ or PROJECT.exists():
        raise ValueError('Fresh MOTOR03 project required')
    current.p.guard(BASE/'Stage',current.expected('MOTOR02' if 'MOTOR02' in current.projects else 'All'))
    shutil.copytree(BASE,PROJECT,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage.json','*.akd',SOURCE,
        'MOTOR01.json','MOTOR02.json'))
    am,ev,att = docs = [ET.parse(BASE/rel).getroot() for rel in (d.AM_REL,d.EV_REL,d.ATT_REL)]
    sound = detach(am,'Sound','motor_aux_'+EVENT)
    assert sound.findtext('.//AudioFile')==SOURCE
    event = detach(ev,'Event','Play_D30KU_Tu154M_'+EVENT)
    assert event.find(".//Reference[@Name='Target']/ObjectRef").get('ID')==sound.get('ID')
    profile = sound.find(".//Reference[@Name='Attenuation']/ObjectRef")
    assert not am.findall(".//ObjectRef[@ID='%s']"%profile.get('ID'))
    detach(att,'Attenuation',profile.get('Name'))
    for rel,doc in zip((d.AM_REL,d.EV_REL,d.ATT_REL),docs,strict=True):
        b.write_wwise_xml(PROJECT/rel,doc)
    ids = ET.parse(BASE/'FlightSim.mediaid')
    file = detach(ids,'File',SOURCE)
    assert len(file.findall('WObject'))==1
    ids.write(PROJECT/'FlightSim.mediaid',encoding='utf-8',xml_declaration=True)
    stage = PROJECT/'Stage'
    xml = (BASE/'Stage/sound.xml').read_bytes()
    start = xml.index(b'    <Sound WwiseData="true" WwiseEvent="eng1_fan_rattle"')
    end = xml.index(b'\n',xml.index(b'</Sound>',start))+1
    xml = xml[:start]+xml[end:]
    assert b'fan_rattle' not in xml
    ET.fromstring(xml)
    (stage/'sound.xml').write_bytes(xml)
    voices = json.loads((BASE/'MOTOR02.json').read_text())
    kept = [v for v in voices if v['event']!=EVENT]
    assert len(kept)==len(voices)-1
    (PROJECT/'MOTOR03.json').write_text(json.dumps(kept,indent=2))
    meta = ET.parse(BASE/d.META_REL)
    b.EXPECTED_EVENTS = [x.get('Name') for x in meta.findall('.//Events/Event') if x.get('Name')!=event.get('Name')]
    b.EXPECTED_GPS = [x.get('Name') for x in meta.findall('.//GameParameters/GameParameter')]
    b.WWISE_PROJECT = PROJECT
    shutil.copyfile(b.generate_bank_and_pck(199),stage/d.PCK_NAME)
    hashes = {p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (PROJECT/'Stage.json').write_text(json.dumps(hashes,indent=2))
    print(hashes[d.PCK_NAME], hashes['sound.xml'])


if __name__ == '__main__':
    build()
