"""MOTOR-05 D: forward-facing intake cones, private two-source whistle loop."""
import json
import shutil
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfiltfilt

import bank_index
from motor_build import b, d, db, current

BASE = d.ROOT / 'Wwise03-APU06'
PROJECT = d.ROOT / 'Wwise03-MOTOR05'
TAKEOFF = 'd30_e1_left_outside_compressor_whine_takeoff.wav'
SOURCE = '17958bf695bf159c66698fb9a77124e01a436e4e97ad6476cc290aa9c5800823'
CONE = (300, 330, -96)
FS = 48000


def unit(x):
    return x / np.std(x)


def band(x, center, width):
    filt = butter(3, [center-width, center+width], fs=FS, btype='bandpass', output='sos')
    # Periodic extensions avoid filter transients at the Wwise loop boundary.
    pad = FS // 4
    return unit(sosfiltfilt(filt, np.pad(x, pad, mode='wrap'))[pad:-pad])


def whistle():
    row, = [v for v in bank_index.catalog()['files'] if v['id'] == '46383-424']
    path = bank_index.extract(row)
    assert d.sha256_file(path) == SOURCE
    sr, a = wavfile.read(path)
    rate, pcm = wavfile.read(BASE / d.ORIG_REL / TAKEOFF)
    assert rate == FS and pcm.ndim == 1 and pcm.dtype == np.int16
    s = pcm.astype(float) / 32768
    a = resample_poly(a.astype(float).mean(1), FS*100, sr*99)
    first = unit(band(s,2312,83) + .28*band(s,4628,120) + .23*band(s,2612,85))
    # Shift the second layer down 1%, as in D, including its filter centers.
    second = unit(band(a,1881,73.26) + .68*band(a,2260.17,69.3) + .34*band(a,2442.33,64.35))
    n = len(s)
    k = FS // 3
    w = np.linspace(0, np.pi/2, k)
    loop = second[k:k+n].copy()
    loop[-k:] = second[n:n+k]*np.cos(w) + second[:k]*np.sin(w)
    # Keep broadband intake detail, the original RMS and pitch/volume automation.
    y = unit(unit(s) + unit(first + .76*loop))*s.std()
    assert np.max(abs(y)) < .98 and abs(y[0]-y[-1]) < 5*np.std(np.diff(y))
    print('Loop peak, RMS, seam', np.max(abs(y)), y.std(), abs(y[0]-y[-1]), flush=True)
    return np.rint(y*32768).astype('<i2')


def author(dst, pcm):
    att = ET.parse(BASE / d.ATT_REL).getroot()
    for i in (5, 6):
        node, = att.findall(f".//Attenuation[@Name='motor_attenuation_{i}']")
        for key, value in zip(('ConeInnerAngle','ConeOuterAngle'), CONE[:2]):
            db.set_property(node, key, 'int32', str(value))
        node.find("./PropertyList/Property[@Name='ConeAttenuation']/ValueList/Value").text = str(CONE[2])
    b.write_wwise_xml(dst / d.ATT_REL, att)
    wavfile.write(dst / d.ORIG_REL / TAKEOFF, FS, pcm)
    voices = json.loads((BASE/'MOTOR04.json').read_text())
    changed = [v for v in voices if '_combustion_motor_intake' in v['event'] and '_compressor_whine_' in v['name']]
    assert len(changed) == 18
    for v in changed:
        v['cone'] = CONE
    (dst/'MOTOR05.json').write_text(json.dumps(voices, indent=2))


def build():
    if not __debug__ or PROJECT.exists():
        raise ValueError('Fresh MOTOR05 project required')
    current.p.guard(BASE/'Stage', current.expected('APU06' if 'APU06' in current.projects else 'All'))
    pcm = whistle()
    shutil.copytree(BASE, PROJECT, ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage.json','*.akd','MOTOR04.json'))
    author(PROJECT, pcm)
    meta = ET.parse(BASE/d.META_REL)
    b.EXPECTED_EVENTS = [x.get('Name') for x in meta.findall('.//Events/Event')]
    b.EXPECTED_GPS = [x.get('Name') for x in meta.findall('.//GameParameters/GameParameter')]
    b.WWISE_PROJECT = PROJECT
    stage = PROJECT/'Stage'
    shutil.copyfile(b.generate_bank_and_pck(199), stage/d.PCK_NAME)
    hashes = {p.name:d.sha256_file(p) for p in sorted(stage.iterdir())}
    (PROJECT/'Stage.json').write_text(json.dumps(hashes, indent=2))
    print(hashes[d.PCK_NAME], hashes['sound.xml'])


if __name__ == '__main__':
    build()
