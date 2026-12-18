"""Apply the approved TABLET-01 curve to the six GSH-01 legacy one-shots."""
import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path

ORIGINAL = "f12a8d93de9ebcc9450c90fbef42b964072037c9fc4118486123cb0f91bf34fc"
FIXED = "128fcb93bb25062c71e9d7c131305f728879e7f9770d057cb20dd1b08b511d71"
SLOTS = {"startup": 4, "shutdown": 3, "tap": 5, "key": 2, "notify": 1, "error": 1}


def bind_volume(raw):
    if hashlib.sha256(raw).hexdigest() != ORIGINAL:
        raise ValueError("Expected unmodified GSH-01 sound.xml")
    old = b'\r\n'.join([
        b'      <VolumeCurve LocalVar="T154SND_master_cut">',
        b'        <Point SimValue="0" Output="100" />',
        b'        <Point SimValue="1" Output="0" />',
        b'      </VolumeCurve>',
    ])
    new = b'\r\n'.join([
        b'      <Requires LocalVar="T154SND_master_cut">',
        b'        <Range UpperBound="0.5" />',
        b'      </Requires>',
        b'      <VolumeCurve LocalVar="T154M_ST_EFB_VOL">',
        b'        <Point SimValue="0" Output="0" />',
        b'        <Point SimValue="1" Output="100" />',
        b'      </VolumeCurve>',
    ])
    for action in SLOTS:
        marker = f'LocalVar="T154SND_efb_{action}"'.encode()
        start = raw.index(b'\r\n', raw.index(marker)) + 2
        if not raw.startswith(old, start):
            raise ValueError(action)
        raw = raw[:start] + new + raw[start+len(old):]
    if hashlib.sha256(raw).hexdigest() != FIXED:
        raise ValueError("Unexpected TABLET-01 output")
    return raw


if __name__ == "__main__":
    root = Path(__file__).resolve().parent
    before = (root/'.astra/tablet01/volume/sound.xml').read_bytes()
    after = (root/'Wwise03-GSH01/Stage/sound.xml').read_bytes()
    assert __debug__ and bind_volume(before) == after
    xml = ET.fromstring(after)
    assert len(xml.findall(".//VolumeCurve[@LocalVar='T154M_ST_EFB_VOL']")) == 6
    assert len(xml.findall(".//WwiseRTPC[@LocalVar='D30KU_GSH_MODE']")) == 45
    for action, slot in SLOTS.items():
        node, = xml.findall(f".//SimVarSounds/Sound[@LocalVar='T154SND_efb_{action}']")
        assert node.get("FileName") == f"t154_e_{action}"
        assert node.get("WwiseEvent") == f"custom_warning_headset_sound_{slot:02}"
        assert node.get("Continuous") == "false" and node.get("ViewPoint") == "Inside"
        gate = node.find("Requires[@LocalVar='T154SND_master_cut']/Range")
        curve = node.find("VolumeCurve[@LocalVar='T154M_ST_EFB_VOL']")
        assert len(node) == 2 and gate.attrib == {"UpperBound": "0.5"}
        points = [(float(pt.get("SimValue")), float(pt.get("Output"))) for pt in curve]
        assert points == [(0, 0), (1, 100)]
    print("PASS TABLET-01: 6 slider curves, 6 master gates, 45 GSH routes")
