"""Validate the two WINDOW-02 wind Volume RTPCs against Wwise03-AIR02."""

import argparse
from bisect import bisect_right
from dataclasses import dataclass
from math import isclose, isfinite, log10
from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parent
WORK_UNIT = Path('Actor-Mixer Hierarchy/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu')
NAMES = ('win01_left_wind', 'win01_right_wind')
TAS = 'D30KU_WINDOW_TAS'
MUTE_DB = -200.0
ATTENUATION_DB = 30.0
GATE_START = 3.0
GATE_END = 8.0
DB_TOLERANCE = 0.001  # Decimal serialization of WWU points.
JOIN_TOLERANCE_DB = 0.003  # Analytic ramp meets the piecewise-linear AIR02 curve.
RAMP_TOLERANCE = 0.003  # Relative to the fully open gate amplitude at 8 knots.


@dataclass(frozen=True)
class Point:
    speed: float
    db: float
    flags: str
    shape: str | None


def only(items, label):
    matches = list(items)
    if len(matches) != 1:
        raise ValueError(f'{label}: expected one match, found {len(matches)}')
    return matches[0]


class Curve:
    def __init__(self, point_list, label):
        self.points = [Point(float(point.findtext('XPos', 'nan')),
                             float(point.findtext('YPos', 'nan')),
                             point.findtext('Flags', ''), point.findtext('SegmentShape'))
                       for point in point_list.findall('Point')]
        self.speeds = [point.speed for point in self.points]
        if not self.points or self.speeds[0] != 0.0 or self.speeds[-1] != 600.0:
            raise ValueError(f'{label}: expected a curve spanning 0–600 knots')
        if any(not isfinite(point.db) or not isfinite(point.speed) for point in self.points):
            raise ValueError(f'{label}: missing or non-finite curve coordinates')
        if any(left >= right for left, right in zip(self.speeds, self.speeds[1:])):
            raise ValueError(f'{label}: speeds must be strictly increasing')
        if any(point.shape != 'Linear' for point in self.points[:-1]):
            raise ValueError(f'{label}: expected linear interpolation between WWU points')
        if self.points[-1].shape not in (None, 'Linear'):
            raise ValueError(f'{label}: unexpected final point shape')

    def db(self, speed):
        right_index = bisect_right(self.speeds, speed)
        if right_index == len(self.points):
            return self.points[-1].db
        left, right = self.points[right_index - 1:right_index + 1]
        weight = (speed - left.speed) / (right.speed - left.speed)
        return left.db + weight * (right.db - left.db)


def read_curves(project):
    root = ET.parse(project / WORK_UNIT).getroot()
    sounds = list(root.iter('Sound'))
    curves = {}
    for name in NAMES:
        label = f'{project.name}/{name}'
        sound = only((sound for sound in sounds if sound.get('Name') == name), label)
        rtpcs = sound.findall('./ObjectLists/ObjectList[@Name="RTPC"]/Reference/Local/RTPC')
        rtpc = only((rtpc for rtpc in rtpcs
                     if rtpc.find('./PropertyList/Property[@Name="PropertyName"][@Value="Volume"]') is not None
                     and rtpc.find(f'./ReferenceList/Reference[@Name="ControlInput"]/ObjectRef[@Name="{TAS}"]') is not None),
                    f'{label} Volume {TAS}')
        point_list = only(rtpc.findall('./ReferenceList/Reference[@Name="Curve"]/Custom/Curve/PointList'), label)
        curves[name] = Curve(point_list, label)
    return curves


def expected_db(source, speed):
    if speed <= GATE_START:
        return MUTE_DB
    if speed >= GATE_END:
        return source.db(speed) - ATTENUATION_DB
    position = (speed - GATE_START) / (GATE_END - GATE_START)
    gain = position * position * (3 - 2 * position)
    air02_model_db = 32 * log10(speed / 12)
    return max(MUTE_DB, air02_model_db - ATTENUATION_DB + 20 * log10(gain))


def check_curve(name, source, candidate):
    if GATE_START not in candidate.speeds or GATE_END not in candidate.speeds:
        raise ValueError(f'{name}: missing 3 or 8 knot boundary')
    source_top = [point for point in source.points if point.speed > GATE_END]
    candidate_top = {point.speed: point for point in candidate.points if point.speed > GATE_END}
    for before in source_top:
        after = candidate_top.get(before.speed)
        if after is None or after.flags != before.flags:
            raise ValueError(f'{name}: original knot or metadata changed at {before.speed:g} knots')

    for point in candidate.points:
        expected = expected_db(source, point.speed)
        tolerance = JOIN_TOLERANCE_DB if point.speed == GATE_END else DB_TOLERANCE
        if not isclose(point.db, expected, abs_tol=tolerance, rel_tol=0.0):
            raise ValueError(f'{name}: at {point.speed:g} knots got {point.db:g} dB, expected {expected:.6f} dB')

    # Every AIR02 breakpoint above 8 is also a checked candidate point, so the
    # difference on each intervening linear segment is bounded by the endpoint errors.

    # Wwise interpolates these points in dB. Check the amplitude between them as well.
    gate_end_db = expected_db(source, GATE_END)
    largest_error = 0.0
    for index in range(1, 2000):
        speed = GATE_START + (GATE_END - GATE_START) * index / 2000
        actual = 10 ** ((candidate.db(speed) - gate_end_db) / 20)
        expected = 10 ** ((expected_db(source, speed) - gate_end_db) / 20)
        largest_error = max(largest_error, abs(actual - expected))
    if largest_error > RAMP_TOLERANCE:
        raise ValueError(f'{name}: interpolated gate amplitude error {largest_error:.2%} exceeds {RAMP_TOLERANCE:.2%}')
    return len(source_top), largest_error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path, nargs='?', default=ROOT / 'Wwise03-AIR02')
    parser.add_argument('candidate', type=Path, nargs='?', default=ROOT / 'Wwise03-WINDOW02')
    args = parser.parse_args()
    try:
        source = read_curves(args.baseline)
        candidate = read_curves(args.candidate)
        for name in NAMES:
            count, error = check_curve(name, source[name], candidate[name])
            print(f'PASS {name}: {count} original knots above 8 preserved, ramp amplitude error {error:.2%}')
    except (OSError, ET.ParseError, ValueError) as error:
        parser.exit(1, f'FAIL {error}\n')


if __name__ == '__main__':
    main()
