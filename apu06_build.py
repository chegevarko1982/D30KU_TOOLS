"""Apply the second global -3 dB step on top of MOTOR-04."""
import apu03_build as apu

BASE = apu.d.ROOT / 'Wwise03-MOTOR04'
PROJECT = apu.d.ROOT / 'Wwise03-APU06'


def verify(dst):
    apu.verify(dst, BASE, 199)


if __name__ == '__main__':
    apu.build(PROJECT, BASE, 199, 'MOTOR04')
