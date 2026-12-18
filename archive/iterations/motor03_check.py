"""Verify the MOTOR-03 fan-rattle removal against the MOTOR-02 bank."""

import argparse
from pathlib import Path
import struct
import xml.etree.ElementTree as ET

from door01_check import META_REL, PCK_NAME, ROOT, canonical_element, sha256_file
from window_check import unpack


BASE = ROOT / 'Wwise03-MOTOR02'
PROJECT = ROOT / 'Wwise03-MOTOR03'
MEDIA_ID = 129000039
EVENT_ID = 2506635713
EVENT_NAME = 'eng1_fan_rattle'
SOUND_ID = 129000040
REMOVED_HIRC = {(4, EVENT_ID), (3, 129000043), (14, 129000042), (2, SOUND_ID)}
PARENT = (7, 100000011)


def parent_without_sound(record: bytes) -> bytes:
    # In the MOTOR-02 root Actor-Mixer the trailing child list count starts at byte 42.
    count_offset = 42
    children_offset = count_offset + 4
    count, = struct.unpack_from('<I', record, count_offset)
    children = list(struct.unpack(f'<{count}I', record[children_offset:]))
    if children.count(SOUND_ID) != 1:
        raise ValueError(f'Expected exactly one child {SOUND_ID} in the baseline Actor-Mixer')
    children.remove(SOUND_ID)
    return (record[:1] + struct.pack('<I', len(record) - 9) + record[5:count_offset]
            + struct.pack(f'<{count}I', count - 1, *children))


def verify(dst: Path) -> None:
    if not __debug__:
        raise RuntimeError('window_check.unpack requires assertions')
    stage_pck = dst / 'Stage' / PCK_NAME
    if sha256_file(stage_pck) != sha256_file(dst / 'GeneratedPCK' / PCK_NAME):
        raise ValueError('Stage and GeneratedPCK packages differ')
    expected_media, expected_hirc = unpack(BASE / 'Stage' / PCK_NAME)
    media, hirc = unpack(stage_pck)
    del expected_media[MEDIA_ID]
    if len(expected_media) != 199 or media != expected_media:
        raise ValueError(f'Expected exactly the 199 unchanged media IDs and hashes, excluding {MEDIA_ID}')
    for key in REMOVED_HIRC:
        del expected_hirc[key]
    expected_hirc[PARENT] = parent_without_sound(expected_hirc[PARENT])
    if hirc != expected_hirc:
        differences = {key for key in hirc.keys() | expected_hirc.keys() if hirc.get(key) != expected_hirc.get(key)}
        raise ValueError(f'Unexpected HIRC differences after excluding the fan rattle: {sorted(differences)}')

    expected_xml = ET.parse(BASE / 'Stage' / 'sound.xml').getroot()
    xml = ET.parse(dst / 'Stage' / 'sound.xml').getroot()
    rattle_entries = [(parent, child) for parent in expected_xml.iter()
                      for child in parent.findall(f"./Sound[@WwiseEvent='{EVENT_NAME}']")]
    if len(rattle_entries) != 1:
        raise ValueError(f'Expected exactly one baseline XML Sound for {EVENT_NAME}')
    parent, sound = rattle_entries[0]
    parent.remove(sound)
    if canonical_element(xml) != canonical_element(expected_xml):
        raise ValueError(f'Expected sound.xml to differ only by removal of Sound {EVENT_NAME}')

    event_path = './/Events/Event'
    expected_events = ET.parse(BASE / META_REL).findall(event_path)
    events = ET.parse(dst / META_REL).findall(event_path)
    expected_retained = [event for event in expected_events if event.get('Id') != str(EVENT_ID)]
    if (len(expected_events) != 66 or len(expected_retained) != 65
            or list(map(canonical_element, events)) != list(map(canonical_element, expected_retained))):
        raise ValueError(f'Expected exactly 65 unchanged metadata events, excluding {EVENT_ID}')
    print(f'PASS MOTOR-03: {len(media)} unchanged media, {len(hirc)} HIRC objects, {len(events)} metadata events')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', nargs='?', type=Path, default=PROJECT)
    verify(parser.parse_args().project)
