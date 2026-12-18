"""Verify MOTOR-05 authoring and the staged bank against APU-06."""

import argparse
import json
from pathlib import Path
import struct
import wave
import xml.etree.ElementTree as ET

from door01_check import AM_REL, ATT_REL, META_REL, ORIG_REL, PCK_NAME, ROOT, canonical_element, sha256_file
from window_check import unpack


BASE = ROOT / 'Wwise03-APU06'
PROJECT = ROOT / 'Wwise03-MOTOR05'
TAKEOFF = 'd30_e1_left_outside_compressor_whine_takeoff.wav'
TAKEOFF_ID = 129000094
TAKEOFF_SHA256 = 'c756bf4399a54da67347120308735cc22e0f51dd49f5fb9e0272123a0053931b'
CONE_NAMES = ('ConeInnerAngle', 'ConeOuterAngle', 'ConeAttenuation')
CONE = (300, 330, -96)
PROFILES = {'motor_attenuation_5', 'motor_attenuation_6'}
COMPRESSOR_ROLES = {'low', 'mid', 'high', 'takeoff', 'low_aux', 'mid_aux'}


def files(root, pattern):
    return {path.relative_to(root) for path in root.rglob(pattern) if path.is_file()}


def check_same_files(base, dst, pattern, except_paths=()):
    expected = files(base, pattern)
    actual = files(dst, pattern)
    if expected != actual:
        raise ValueError(f'{pattern} inventory changed: {sorted(expected ^ actual)}')
    for rel in sorted(expected.difference(except_paths)):
        if sha256_file(base / rel) != sha256_file(dst / rel):
            raise ValueError(f'Unexpected file changes: {rel}')


def cone_slots(node):
    inner, outer, floor = [node.find(f"./PropertyList/Property[@Name='{name}']") for name in CONE_NAMES]
    return inner, outer, floor.find('./ValueList/Value')


def cone_values(node):
    inner, outer, floor = cone_slots(node)
    return (float(inner.get('Value')), float(outer.get('Value')), float(floor.text))


def verify_authoring(dst):
    check_same_files(BASE, dst, '*.wwu', {ATT_REL})
    # Launcher can add a machine-local key. Compare every other setting.
    def project_settings(path):
        root = ET.parse(path).getroot()
        for parent in root.iter('PropertyList'):
            for key in parent.findall("Property[@Name='LicenseKey'][@Value]"):
                parent.remove(key)
        return canonical_element(root)
    if project_settings(BASE/'FlightSim.wproj') != project_settings(dst/'FlightSim.wproj'):
        raise ValueError('Project settings changed outside the license field')
    for name in ('PCK_PC.wfpproj', 'FlightSim.mediaid'):
        if (BASE / name).read_bytes() != (dst / name).read_bytes():
            raise ValueError(f'Unexpected file changes: {name}')

    baseline = ET.parse(BASE / ATT_REL).getroot()
    candidate = ET.parse(dst / ATT_REL).getroot()
    cones = {}
    for name in sorted(PROFILES):
        old, = baseline.findall(f".//Attenuation[@Name='{name}']")
        new, = candidate.findall(f".//Attenuation[@Name='{name}']")
        old_cone, actual = cone_values(old), cone_values(new)
        if actual != CONE:
            raise ValueError(f'{name}: WWU cone {actual}, expected {CONE}')
        old_inner, old_outer, old_floor = cone_slots(old)
        inner, outer, floor = cone_slots(new)
        inner.set('Value', old_inner.get('Value'))
        outer.set('Value', old_outer.get('Value'))
        floor.text = old_floor.text
        cones[14, int(old.get('ShortID'))] = old_cone
    if canonical_element(candidate) != canonical_element(baseline):
        raise ValueError(f'{ATT_REL}: changed settings outside the two compressor cones')

    mixer = ET.parse(BASE / AM_REL)
    voices = json.loads((BASE / 'MOTOR04.json').read_text(encoding='utf-8'))
    compressor = set()
    takeoffs = set()
    for voice in voices:
        role = voice['name'].partition('_outside_compressor_whine_')[2]
        if role not in COMPRESSOR_ROLES or not voice['event'].endswith('_combustion_motor_intake'):
            continue
        sound, = mixer.findall(f".//Sound[@Name='{voice['name']}']")
        ref = sound.find("./ReferenceList/Reference[@Name='Attenuation']/ObjectRef")
        if ref.get('Name') not in PROFILES:
            raise ValueError(f"{voice['name']}: missing compressor attenuation")
        compressor.add(voice['name'])
        voice['cone'] = list(CONE)
        if role == 'takeoff':
            if (voice['file'], voice['id']) != (TAKEOFF, TAKEOFF_ID):
                raise ValueError(f"{voice['name']}: unexpected takeoff source")
            takeoffs.add((2, int(sound.get('ShortID'))))
    users = {
        sound.get('Name') for sound in mixer.iter('Sound')
        if any(ref.get('Name') in PROFILES for ref in sound.findall('./ReferenceList/Reference/ObjectRef'))
    }
    refs = [ref for ref in mixer.iter('ObjectRef') if ref.get('Name') in PROFILES]
    if len(compressor) != 18 or len(takeoffs) != 3 or users != compressor or len(refs) != 18:
        raise ValueError('Expected the two cones to be used exclusively by 18 exterior compressor voices')
    if json.loads((dst / 'MOTOR05.json').read_text(encoding='utf-8')) != voices:
        raise ValueError('MOTOR05.json differs outside the 18 compressor cones')

    takeoff_rel = ORIG_REL / TAKEOFF
    check_same_files(BASE / 'Originals', dst / 'Originals', '*.wav', {takeoff_rel.relative_to('Originals')})
    if sha256_file(dst / takeoff_rel) != TAKEOFF_SHA256 or sha256_file(BASE / takeoff_rel) == TAKEOFF_SHA256:
        raise ValueError('Expected the approved replacement takeoff WAV')
    with wave.open(str(dst / takeoff_rel), 'rb') as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 48000) or wav.getnframes() == 0:
            raise ValueError('Expected a non-empty 48 kHz mono PCM16 takeoff WAV')
    return cones, takeoffs


def verify_metadata(dst):
    folder = META_REL.parent
    if files(BASE / folder, '*.xml') != files(dst / folder, '*.xml'):
        raise ValueError('Generated SoundBank XML inventory changed')
    for rel in sorted(files(BASE / folder, '*.xml')):
        roots = [ET.parse(root / folder / rel).getroot() for root in (BASE, dst)]
        for root in roots:
            for bank in root.findall('./SoundBanks/SoundBank'):
                bank.attrib.pop('Hash', None)
            file_hash = root.find('./FileHash')
            if file_hash is not None:
                file_hash.text = ''
        if canonical_element(roots[0]) != canonical_element(roots[1]):
            raise ValueError(f'{rel}: generated metadata differs outside the bank hashes')
    meta = ET.parse(dst / META_REL)
    if meta.getroot().get('SoundBankVersion') != '145':
        raise ValueError('HIRC record offsets are defined for SoundBank version 145')
    media, = meta.findall(f".//Media/File[@Id='{TAKEOFF_ID}']")
    if media.findtext('ShortName') != TAKEOFF:
        raise ValueError('Takeoff Media ID changed its source')
    return Path(media.findtext('CachePath'))


def verify(dst: Path) -> None:
    if not __debug__:
        raise RuntimeError('window_check.unpack requires assertions')
    cones, takeoffs = verify_authoring(dst)
    cache_rel = verify_metadata(dst)
    stage = dst / 'Stage'
    check_same_files(BASE / 'Stage', stage, '*', {Path(PCK_NAME)})
    stage_hashes = {path.name: sha256_file(path) for path in stage.iterdir()}
    if json.loads((dst / 'Stage.json').read_text(encoding='utf-8')) != stage_hashes:
        raise ValueError('Stage manifest does not match staged files')
    if stage_hashes[PCK_NAME] != sha256_file(dst / 'GeneratedPCK' / PCK_NAME):
        raise ValueError('Stage and GeneratedPCK packages differ')

    old_media, old_hirc = unpack(BASE / 'Stage' / PCK_NAME)
    media, hirc = unpack(stage / PCK_NAME)
    if media.keys() != old_media.keys() or len(media) != 199:
        raise ValueError('Expected the same 199 Media IDs as APU-06')
    media_diff = {key for key, digest in old_media.items() if media[key] != digest}
    if media_diff != {TAKEOFF_ID}:
        raise ValueError(f'Expected only takeoff media {TAKEOFF_ID} to change, got {sorted(media_diff)}')
    if hirc.keys() != old_hirc.keys():
        raise ValueError(f'HIRC inventory changed: {sorted(hirc.keys() ^ old_hirc.keys())}')

    sizes = []
    for project, hashes in ((BASE, old_media), (dst, media)):
        wem = project / '.cache_norm' / 'Windows' / cache_rel
        if sha256_file(wem) != hashes[TAKEOFF_ID]:
            raise ValueError(f'{project.name}: compiled takeoff WEM differs from staged media')
        sizes.append(wem.stat().st_size)

    expected = dict(old_hirc)
    for key, old_cone in cones.items():
        record = old_hirc[key]
        # Version 145 Attenuation record: height and cone flags, then three floats at offset 11.
        if record[10] != 1 or struct.unpack_from('<3f', record, 11) != old_cone:
            raise ValueError(f'{key}: baseline HIRC does not match its WWU cone')
        actual = struct.unpack_from('<3f', hirc[key], 11)
        if hirc[key][10] != 1 or actual != CONE:
            raise ValueError(f'{key}: compiled HIRC cone {actual}, expected {CONE}')
        expected[key] = record[:11] + struct.pack('<3f', *CONE) + record[23:]
    for key in takeoffs:
        record = old_hirc[key]
        # Version 145 Sound record: source Media ID and in-memory WEM byte length at offset 14.
        if struct.unpack_from('<II', record, 14) != (TAKEOFF_ID, sizes[0]):
            raise ValueError(f'{key}: baseline HIRC does not match its takeoff WEM')
        expected[key] = record[:18] + struct.pack('<I', sizes[1]) + record[22:]
    invalid = {key for key, record in expected.items() if hirc[key] != record}
    if invalid:
        raise ValueError(f'Unexpected HIRC byte changes: {sorted(invalid)}')

    print(f'PASS MOTOR-05: 199 media with only {TAKEOFF_ID} replaced, unchanged Stage XML, '
          '18 exterior compressor voices on two compiled 300/330/-96 cones; '
          'takeoff HIRC differences limited to WEM size')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path, nargs='?', default=PROJECT)
    verify(parser.parse_args().project)
