"""Verify MOTOR-04 authoring and the staged bank against MOTOR-03."""

import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np

from door01_check import (
    AM_REL, ATT_REL, EV_REL, META_REL, PCK_NAME, ROOT, canonical_element, sha256_file,
)
from motor02_check import PREFIX, curve_points, property_value, ref
from motor04_preview import curves
from window_check import unpack


BASE = ROOT / 'Wwise03-MOTOR03'
PROJECT = ROOT / 'Wwise03-MOTOR04'
PROFILE = 'motor_attenuation_6'
ATTENUATION_PATH = './CurveUsageInfoList/VolumeDryUsage/CurveUsageInfo/Curve'
VOLUME_PATH = "./ReferenceList/Reference[@Name='Curve']/Custom/Curve"


def volume_curve(sound, engine):
    controls = [
        control for control in sound.findall('./ObjectLists/ObjectList/Reference/Local/RTPC')
        if property_value(control, 'PropertyName') == 'Volume'
    ]
    name = sound.get('Name')
    if len(controls) != 1 or ref(controls[0], 'ControlInput').get('Name') != f'SIMVAR_TURB_ENG_N2_{engine}':
        raise ValueError(f'{name}: expected one Volume RTPC for engine {engine} N2')
    curve = controls[0].find(VOLUME_PATH)
    if curve is None:
        raise ValueError(f'{name}: missing Volume curve')
    return curve


def exterior_voices(mixer):
    sounds = {node.get('ID'): node for node in mixer.iter('Sound')}
    events = {node.get('Name'): node for node in ET.parse(BASE / EV_REL).iter('Event')}
    voices = {}
    for engine in (1, 2, 3):
        for side in ('intake', 'exhaust'):
            event = events[f'{PREFIX}{engine}_combustion_motor_{side}']
            for action in event.findall('./ChildrenList/Action'):
                target = ref(action, 'Target')
                uid = target.get('ID')
                sound = sounds[uid]
                if uid in voices or target.get('Name') != sound.get('Name'):
                    raise ValueError(f"{event.get('Name')}: invalid target {uid}")
                voices[uid] = (engine, sound)
    changed = {
        uid: voice for uid, voice in voices.items()
        if not voice[1].get('Name').endswith(('_low', '_low_aux'))
    }
    if len(voices) != 32 or len(changed) != 26:
        raise ValueError('Expected 26 affected voices among 32 exterior voices')
    return changed


def verify_curve(label, baseline, candidate, expected):
    x, y = curve_points(candidate)
    expected_x, expected_y = expected
    if not np.array_equal(x, expected_x):
        raise ValueError(f'{label}: curve nodes changed')
    if not np.allclose(y, expected_y, rtol=0, atol=1e-8):
        worst = np.argmax(abs(y - expected_y))
        raise ValueError(
            f'{label} at {x[worst]:g}: expected {expected_y[worst]:.10g} dB, got {y[worst]:.10g} dB'
        )
    old_values = baseline.findall('./PointList/Point/YPos')
    new_values = candidate.findall('./PointList/Point/YPos')
    for index, (old, new) in enumerate(zip(old_values, new_values, strict=True)):
        if float(old.text) != expected_y[index]:
            # Restore the baseline text in memory before checking the whole WWU.
            new.text = old.text
        elif float(new.text) != float(old.text):
            raise ValueError(f'{label} at {x[index]:g}: expected an unchanged level')


def verify_authoring(dst: Path) -> set[tuple[int, int]]:
    expected_mixer = ET.parse(BASE / AM_REL).getroot()
    mixer = ET.parse(dst / AM_REL).getroot()
    sounds = {node.get('ID'): node for node in mixer.iter('Sound')}
    changed = set()
    for uid, (engine, baseline) in exterior_voices(expected_mixer).items():
        old_curve = volume_curve(baseline, engine)
        new_curve = volume_curve(sounds[uid], engine)
        n2, db = curve_points(old_curve)
        u = np.clip((n2 - 82) / 14, 0, 1)
        expected_db = np.where(db == -96, db, db + 5 * u**2 * (3 - 2 * u))
        verify_curve(baseline.get('Name'), old_curve, new_curve, (n2, expected_db))
        changed.add((2, int(baseline.get('ShortID'))))
    if canonical_element(mixer) != canonical_element(expected_mixer):
        raise ValueError(f'{AM_REL}: settings outside the expected N2 gain nodes changed')

    expected_attenuations = ET.parse(BASE / ATT_REL).getroot()
    attenuations = ET.parse(dst / ATT_REL).getroot()
    old_profile = expected_attenuations.find(f".//Attenuation[@Name='{PROFILE}']")
    profile = attenuations.find(f".//Attenuation[@Name='{PROFILE}']")
    if old_profile is None or profile is None:
        raise ValueError(f'Missing profile {PROFILE}')
    verify_curve(
        PROFILE, old_profile.find(ATTENUATION_PATH), profile.find(ATTENUATION_PATH), curves()['B'],
    )
    if canonical_element(attenuations) != canonical_element(expected_attenuations):
        raise ValueError(f'{ATT_REL}: settings outside the expected VolumeDry nodes changed')
    changed.add((14, int(old_profile.get('ShortID'))))

    other_wwus = {file.relative_to(BASE) for file in BASE.rglob('*.wwu')} - {AM_REL, ATT_REL}
    candidate_wwus = {file.relative_to(dst) for file in dst.rglob('*.wwu')} - {AM_REL, ATT_REL}
    if candidate_wwus != other_wwus:
        raise ValueError(f'WWU inventory changed: {sorted(candidate_wwus ^ other_wwus)}')
    for rel in sorted(other_wwus):
        if sha256_file(dst / rel) != sha256_file(BASE / rel):
            raise ValueError(f'Unexpected WWU changes in {rel}')
    return changed


def verify(dst: Path) -> None:
    if not __debug__:
        raise RuntimeError('window_check.unpack requires assertions')
    expected_changes = verify_authoring(dst)
    stage = dst / 'Stage'
    if (stage / 'sound.xml').read_bytes() != (BASE / 'Stage' / 'sound.xml').read_bytes():
        raise ValueError('Stage sound.xml changed')

    expected_metadata = ET.parse(BASE / META_REL).getroot()
    metadata = ET.parse(dst / META_REL).getroot()
    for root in (expected_metadata, metadata):
        for bank in root.findall('./SoundBanks/SoundBank'):
            bank.attrib.pop('Hash', None)
        file_hash = root.find('./FileHash')
        if file_hash is not None:
            file_hash.text = ''
    if canonical_element(metadata) != canonical_element(expected_metadata):
        raise ValueError('Sound bank metadata differs outside the generated hashes')

    if sha256_file(stage / PCK_NAME) != sha256_file(dst / 'GeneratedPCK' / PCK_NAME):
        raise ValueError('Stage and GeneratedPCK packages differ')
    old_media, old_hirc = unpack(BASE / 'Stage' / PCK_NAME)
    media, hirc = unpack(stage / PCK_NAME)
    if len(media) != 199 or media != old_media:
        raise ValueError('Expected exactly 199 unchanged media IDs and hashes')
    if hirc.keys() != old_hirc.keys():
        raise ValueError(f'HIRC inventory changed: {sorted(hirc.keys() ^ old_hirc.keys())}')
    changed = {key for key, record in old_hirc.items() if hirc[key] != record}
    if changed != expected_changes:
        raise ValueError(
            f'Unexpected HIRC changes: {sorted(changed - expected_changes)}, '
            f'missing changes: {sorted(expected_changes - changed)}'
        )
    print('PASS MOTOR-04: 199 unchanged media and unchanged sound.xml, '
          '26 N2 Volume curves and profile 6 VolumeDry verified in WWU, '
          'HIRC changes limited to the corresponding 27 objects')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', nargs='?', type=Path, default=PROJECT)
    verify(parser.parse_args().project)
