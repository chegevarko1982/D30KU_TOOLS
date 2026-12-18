"""MOTOR-06 C2 engine stems for the Wwise exterior start events."""

import json

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

import motor06_preview as c2
from motor_start import FADE, FS, LOOP, N2, ease


IGNITION = 22 * FS
STARTER_BEGIN = 2 * FS
STARTER_LOOP = tuple(round(seconds * FS) for seconds in LOOP)
BURN_LENGTH = 34 * FS
BODY_VOLUME = [(0, 0), (42, 0)] + [
    (rpm, round(-3 * float(ease((rpm - 42) / 10)), 4)) for rpm in range(43, 53)
] + [(54, -3), (57, -8), (60, -16), (63, -32), (66, -96), (70, -200), (120, -200)]


def body_loop(idx):
    """Return inclusive start and exclusive end in PCM sample frames."""
    end = 36 * FS
    source_rate = .78 + (idx - 1) * .006
    return end - round(2 * (13 - 4 - 1.4) * FS / source_rate), end


def _seal_loop(wave, start, duration):
    # Blend toward the pre-roll right before the loop's first sample.
    n = round(duration * FS)
    weight = ease(np.arange(n) / n)
    wave[-n:] += (wave[start - n:start] - wave[-n:]) * weight


def _stem_floats(idx):
    t, u, rpm = c2.T, c2.U, c2.RPM
    starter_pos = np.where(u < 0, t - 2, LOOP[0] + u % (LOOP[1] - LOOP[0]))
    starter_fade = np.cos(np.pi / 2 * np.clip(u / FADE, 0, 1))
    starter_fade[u >= FADE] = 0
    roll = c2.sample(c2.pcm(c2.SFX / c2.START), starter_pos) * starter_fade
    roll = c2.softer_lead(roll, 1450, 6.5, 5)
    roll *= (1 - .40 * (ease((t - 3.75) / .44) - ease((t - 4.45) / .53))) * c2.gain(6)

    shift = (idx - 1) * .006
    air_source = resample_poly(c2.read('46383-374')[:13 * FS], 1000, 510 + 6 * (idx - 1))
    air = c2.layer(np.pad(air_source, (STARTER_BEGIN, len(t) - STARTER_BEGIN - len(air_source))),
                   420, 6200, (11, 18))
    air = c2.softer_lead(air, 2600, 8, 5)
    air *= ease((t - 4.65) / 1.9) * ease((t - 2) / .4) * (1 - ease((u + 1.6) / 2.8)) * c2.gain(-20)

    speed = np.interp(rpm, [0, 8, 21, 33, 45, 52], [.19, .31, .49, .67, .85, .96]) + shift
    spool = c2._loop(c2.read('compressor_whine_low_aux'), np.cumsum(speed), 1, c2.ENGINE_PHASE_OFFSET[idx])
    spool = c2.layer(spool, 370, 5800, (25, 37))
    spool *= ease((rpm - 6) / 18) * (1 - ease((rpm - 32) / 18)) * c2.gain(-22)

    starter = (roll + air + spool)[STARTER_BEGIN:IGNITION].copy()
    _seal_loop(starter, STARTER_LOOP[0], .16)

    burn_slice = slice(IGNITION, IGNITION + BURN_LENGTH)
    catch = c2.layer(c2.sample(c2.read('46383-383'), u * (.88 + shift)), 180, 2300, (22.2, 24))
    catch *= ease(u / .19) * (1 - ease((u - 1.6) / 4.3)) * c2.gain(-19)
    fire = c2.sample(c2.pcm(c2.SFX / c2.BURN), u) * c2.gain(6 * (1 - ease((rpm - 23) / 19)))
    spool_fade = np.sin(np.pi / 2 * np.clip(u[burn_slice] / FADE, 0, 1))
    added_burn = catch[burn_slice] + spool[burn_slice] * spool_fade
    # Undo the existing N2 curve for these added layers only, at C2 reference RPM.
    # By 49% they are effectively silent, and the original burn remains N2-gated.
    burn_gate = c2.gain(np.interp(rpm[burn_slice], *zip(*N2)))
    burn = fire[burn_slice] + added_burn / np.maximum(burn_gate, c2.gain(-12))

    loop_start, loop_end = body_loop(idx)
    body_slice = slice(IGNITION, IGNITION + loop_end)
    # Keep the timed light-off envelope in PCM. Wwise supplies the sustained N2 trim.
    body = (c2.sustained_core(idx)[body_slice] * c2.gain(-17 + 3 * ease((rpm[body_slice] - 42) / 10)))
    _seal_loop(body, loop_start, .45)
    return {'starter': starter, 'burn': burn, 'body': body}


def generate():
    """Return all nine files as mono 48 kHz signed 16-bit PCM arrays."""
    samples = {f'm6_e{idx}_{stem}.wav': wave
               for idx in (1, 2, 3) for stem, wave in _stem_floats(idx).items()}
    for file, wave in samples.items():
        peak = np.max(np.abs(wave))
        if not np.isfinite(peak) or peak * PCM_SCALE > .96:
            raise ValueError(f'{file}: invalid sample values or insufficient headroom ({peak:.6f})')
    return {file: np.rint(wave * PCM_SCALE * 32768).astype('<i2') for file, wave in samples.items()}


PCM_SCALE = .5
GAIN_COMPENSATION_DB = round(-20 * np.log10(PCM_SCALE), 6)


def main():
    out = c2.OUT / 'pcm'
    out.mkdir(exist_ok=True, parents=True)
    for file, wave in generate().items():
        wavfile.write(out / file, FS, wave)
    metadata = {'sample_rate': FS, 'gain_compensation_db': GAIN_COMPENSATION_DB,
                'starter_loop_samples': STARTER_LOOP, 'burn_n2_volume_db': N2,
                'body_n2_volume_db': BODY_VOLUME,
                'body_loop_samples': {idx: body_loop(idx) for idx in (1, 2, 3)}}
    (out / 'metadata.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
