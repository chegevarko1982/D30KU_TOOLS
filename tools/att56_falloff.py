"""Reshape motor_attenuation_5/6/12 VolumeDry curves to a physical distance falloff.

Only YPos values change; point count, XPos, IDs and ShortIDs stay identical.
  att5/att6: unchanged up to REF m (external camera level), then
             min(current, L(REF) - 20*log10(d/REF) - AIR*(d-REF)/100).
             att6 near field is made monotonic (removes the 5-15 m rise).
  att12:     keeps the 12-60 m fade-in, then min(current, L(60) - 20*log10(d/60)),
             so the distant-jet layer no longer rises (+1.5 dB @ 235 m) with distance.
"""
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WWU = ROOT/'WwiseProject/Attenuations/D30KU_Tu154M.wwu'
REF, AIR = 40.0, 0.4
CURVES = {
    'motor_attenuation_5': '{B1E1CD05-304B-4154-8001-000000000002}',
    'motor_attenuation_6': '{B1E1CD06-304B-4154-8001-000000000002}',
    'motor_attenuation_12': None,
}
POINT = re.compile(r'(<XPos>)([^<]+)(</XPos>\s*<YPos>)([^<]+)(</YPos>)')


def interp(pts, d):
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= d <= x1:
            return y0 if x1 == x0 else y0 + (y1 - y0) * (d - x0) / (x1 - x0)
    return pts[-1][1]


def reshape(name, pts):
    out = []
    if name == 'motor_attenuation_12':
        ref = interp(pts, 60.0)
        for x, y in pts:
            out.append(y if x <= 60 or y <= -190 else min(y, ref - 20*math.log10(x/60)))
        return out
    ref = interp(pts, REF)
    last = 0.0
    for i, (x, y) in enumerate(pts):
        if y <= -190:
            out.append(y)
        elif x <= REF:
            # monotonic near field: never louder than the previous point
            y = min(y, out[-1]) if out else y
            out.append(max(y, ref) if x < REF else ref)
        else:
            out.append(min(y, ref - 20*math.log10(x/REF) - AIR*(x-REF)/100))
    return out


def fmt(v):
    return f'{v:.3f}'.rstrip('0').rstrip('.') if v > -190 else f'{v:.1f}'


def main(write):
    text = WWU.read_bytes().decode('utf-8')
    for name in CURVES:
        start = text.index(f'<Attenuation Name="{name}"')
        end = text.index('</Attenuation>', start)
        dry0 = text.index('<VolumeDryUsage>', start, end)
        dry1 = text.index('</VolumeDryUsage>', dry0, end)
        block = text[dry0:dry1]
        pts = [(float(m.group(2)), float(m.group(4))) for m in POINT.finditer(block)]
        new = iter(reshape(name, pts))
        vals = []
        def sub(m):
            v = next(new); vals.append((float(m.group(2)), v))
            return m.group(1) + m.group(2) + m.group(3) + fmt(v) + m.group(5)
        block = POINT.sub(sub, block)
        text = text[:dry0] + block + text[dry1:]
        ys = [v for x, v in vals if name != 'motor_attenuation_12' or x >= 60]
        assert all(b <= a + 1e-9 for a, b in zip(ys, ys[1:])), name + ' not monotonic'
        show = {x: round(v, 1) for x, v in vals if x in (0, 10, 25, 40, 60, 100, 200, 400, 800, 1500, 3000)}
        print(name, len(vals), 'pts', show)
    if write:
        WWU.write_bytes(text.encode('utf-8'))
    return text


if __name__ == '__main__':
    main('--write' in sys.argv)
