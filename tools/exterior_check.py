"""Verify an EXT-02 D candidate against the reference pass without writing WAVs."""

import argparse
import hashlib
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import exterior_pass as ext


REFERENCE = ext.ROOT / '.astra/previews/EXT-02/EXT-02-D.wav'
ENGINES = (1, 2, 3)
BODY_LAYERS = {(f'd30_e{idx}_outside_exhaust_body_d', idx) for idx in ENGINES}
N2 = 100.0
MAX_ERROR = 2.0
BODY_LENGTH = 12 * ext.FS - round(0.020 * ext.FS)


def layer_key(node):
    return node.get('FileName'), int(node.get('EngineIndex'))


def read_pcm(path, ndim, shape=None):
    rate, pcm = wavfile.read(path)
    if rate != ext.FS or pcm.dtype.kind != 'i' or pcm.dtype.itemsize != 2:
        raise ValueError(f'{path}: expected {ext.FS} Hz PCM16')
    if pcm.ndim != ndim or not pcm.size or (shape is not None and pcm.shape != shape):
        raise ValueError(f'{path}: unexpected PCM shape {pcm.shape}')
    return pcm.astype(float)


def read_layers(folder):
    nodes = ext.layers(ext.ET.parse(folder / 'sound.xml').getroot())
    keys = [layer_key(node) for node in nodes]
    source_keys = {
        layer_key(node) for node in ext.layers(ext.ET.parse(ext.XML).getroot())
    } - BODY_LAYERS
    expected = source_keys | BODY_LAYERS
    if len(source_keys) != 29 or len(keys) != 32 or set(keys) != expected:
        missing = sorted(expected - set(keys))
        unexpected = sorted(set(keys) - expected)
        raise ValueError(
            f'Expected 29 original layers and 3 body layers, found {len(keys)}; '
            f'missing={missing}, unexpected={unexpected}'
        )
    return nodes


def baked_loop(pcm, clock, rate, offset):
    # The body WAV already contains the overlap produced by ext._loop.
    positions = (clock * rate + offset) % len(pcm)
    left = positions.astype(np.intp)
    fraction = positions - left
    return pcm[left] * (1.0 - fraction) + pcm[(left + 1) % len(pcm)] * fraction


def render(folder):
    nodes = read_layers(folder)
    base = np.zeros((ext.SECONDS * ext.FS, 2))
    body = np.zeros_like(base)
    for idx in ENGINES:
        clock, distance, angle, pan = ext.trajectory(idx)
        stereo = np.sqrt(0.5 * np.stack([1.0 - 0.85 * pan, 1.0 + 0.85 * pan], axis=1))
        for node in nodes:
            name, engine = layer_key(node)
            if engine != idx:
                continue
            is_body = (name, engine) in BODY_LAYERS
            path = (folder if is_body else ext.SDK_AUDIO) / f'{name}.wav'
            shape = (BODY_LENGTH,) if is_body else None
            pcm = read_pcm(path, 1, shape) / 32768.0
            rate = ext._xml_curve(node, 'PitchCurve', N2, 1.0)
            loop = baked_loop if is_body else ext._loop
            y = loop(pcm, clock, rate, ext.ENGINE_PHASE_OFFSET[idx])
            y *= np.minimum(1.0, float(node.get('FullScaleDistance')) / distance)
            directivity = ext.cone(node, angle, 'amp')
            if float(node.get('OutsideConeVolume')) == 0.0:
                off_axis = np.abs(angle - float(node.get('ConeHeading')))
                directivity[off_axis >= float(node.get('OutsideConeAngle')) / 2.0] = 0.0
            target = body if is_body else base
            target += (y * ext.volume(node, N2) * directivity)[:, None] * stereo

    fade_angle = np.linspace(0.0, np.pi / 2, ext.FS // 2)
    fade_in = np.sin(fade_angle) ** 2
    base[:len(fade_in)] *= fade_in[:, None]
    base[-len(fade_in):] *= fade_in[::-1, None]
    body[-len(fade_in):] *= np.cos(fade_angle)[:, None] ** 2
    return base + body


def check(folder):
    rendered = render(folder)
    if hashlib.sha256(REFERENCE.read_bytes()).hexdigest() != '74c5159a670653faf695011116b20a62da9e4c6884d0ccfb06315622e6e19373':
        raise ValueError('Expected approved EXT-02 D')
    reference = read_pcm(REFERENCE, 2, rendered.shape)
    power = np.vdot(rendered, rendered)
    if not np.isfinite(power) or power <= 0.0:
        raise ValueError('Rendered signal is silent or nonfinite')
    scale = np.vdot(reference, rendered) / power
    error = np.max(np.abs(rendered * scale - reference))
    if scale <= 0.0 or error > MAX_ERROR:
        raise ValueError(f'EXT-02 D mismatch: gain={scale:.6g}, max error={error:.3f} PCM16 steps')
    print(f'EXT-02 D PASS: 29 + 3 layers, gain={scale:.6g}, max error={error:.3f} PCM16 steps')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    try:
        check(parser.parse_args().folder)
    except (OSError, ValueError, TypeError, ext.ET.ParseError) as error:
        parser.exit(1, f'{error}\n')
