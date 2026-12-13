"""DEV mixer. Derive routing and interpolation from the exact SPACE-01 XML."""
from collections import Counter
from dataclasses import dataclass
import hashlib
import math
import re
import xml.etree.ElementTree as ET

CHANNELS = {'apu': ('ВСУ', 150), 'starter': ('Стартеры', 150),
            'ignition': ('Воспламенение', 150), 'body': ('Основной гул', 200),
            'bass': ('Низкие частоты', 200), 'whine': ('Свист компрессора', 200)}
INPUTS = [('L:T154X_sim_custom_gauges_eng_apu_rpm_new', 'number'),
          ('L:T154SND_eng_mix', 'number'), ('L:T154SND_master_cut', 'number'),
          *((f'TURB ENG N2:{i}', 'percent') for i in range(1, 4))]
SPACE = '508202611b8f1e917651e3c6a01ee0dc71e97273a00e6f3e57ecff73e61b0786'


def validate(data):
    if not isinstance(data, dict) or data.keys() != CHANNELS.keys():
        raise ValueError('Нужен профиль шести каналов LIVE MIXER.')
    for key, value in data.items():
        if type(value) is not int or not 0 <= value <= CHANNELS[key][1]:
            raise ValueError('Недопустимый уровень: ' + key)
    return dict(data)


@dataclass(frozen=True)
class Layer:
    channel: str
    source: int
    name: str
    points: tuple

    def volume(self, x):
        if not math.isfinite(x):
            raise ValueError('Invalid mixer input')
        a, b = self.points[0]
        if x <= a:
            return b
        for c, d in self.points[1:]:
            if x <= c:
                return b + (d-b) * (x-a) / (c-a)
            a, b = c, d
        return b


def render(spatial):
    if hashlib.sha256(spatial).hexdigest() != SPACE:
        raise ValueError('Expected SPACE-01')
    layers = []
    def replace(match):
        raw = match[0]
        event = ET.fromstring(raw)
        if event.get('ViewPoint') != 'Inside':
            return raw
        file = event.get('FileName', '')
        if file == 'd30_apu_run_inside_rpm':
            key = 'apu'
        elif re.fullmatch(r'd30_e[123]_(left|center|right)_inside_.*', file):
            suffix = file.split('_inside_')[1]
            key = next((v for k, v in [('engine_body_', 'body'), ('low_frequency_bed', 'bass'),
                        ('compressor_harmonics_', 'whine'), ('starter', 'starter'),
                        ('ignition', 'ignition')] if suffix.startswith(k)), None)
            if not key:
                return raw
        else:
            return raw
        curve, = event.findall('VolumeCurve')
        source = INPUTS.index((curve.get('SimVar') or 'L:'+curve.get('LocalVar'),
                               curve.get('Units', 'number')))
        points = tuple((float(p.get('SimValue')), float(p.get('Output'))) for p in curve)
        if any(a[0] >= b[0] for a, b in zip(points, points[1:])):
            raise ValueError(file)
        name = f'D30KU_DEV_MX_{key.upper()}_{len(layers):02d}'
        layers.append(Layer(key, source, name, points))
        start = raw.index(b'<VolumeCurve ')
        end = raw.index(b'</VolumeCurve>', start)
        return raw[:start] + (f'<VolumeCurve LocalVar="{name}">\n'
                              '        <Point SimValue="0" Output="0" />\n'
                              '        <Point SimValue="100" Output="100" />\n      ').encode() + raw[end:]
    xml = re.sub(rb'<Sound\s[^>]*\bFileName="d30_[^"]*"[^>]*(?<!/)>.*?</Sound>', replace, spatial, flags=re.S)
    if Counter(l.channel for l in layers) != dict(apu=1, starter=3, ignition=3, body=15, bass=2, whine=9):
        raise ValueError('Unexpected mixer routing')
    ET.fromstring(xml)
    return xml, tuple(layers)


def calculate(layers, inputs, levels):
    levels = validate(levels)
    result, limited = [], set()
    for layer in layers:
        value = layer.volume(inputs[layer.source]) * levels[layer.channel] / 100
        if value > 100:
            limited.add(layer.channel)
        result.append(max(0., min(100., value)))
    return tuple(result), sorted(limited)
