"""Reversible DEV-only ELEC-02. Run from SDK-Dev with an external backup path."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import tempfile
import wave

import numpy as np
from scipy import signal

import dev_project as dev

BASE = '173f0b1c6db16dbc78b8cea9f726a6991329acf5415e46f7d999700e014494de'
RATE = 44100
N = RATE * 8


def render(base):
    if hashlib.sha256(base).hexdigest() != BASE:
        raise ValueError('Expected ELEC-01 B')
    with wave.open(io.BytesIO(base)) as f:
        original = np.frombuffer(f.readframes(f.getnframes()), '<i2') / 32768.
    # Crossfade each repeat, then wrap the last partial repeat into the first.
    def wrap(x, length):
        fade = .5 - .5*np.cos(np.linspace(0, np.pi, length))
        y = x[:-length].copy()
        y[:length] = x[-length:]*(1-fade) + x[:length]*fade
        return y

    original = wrap(original, round(.03*RATE))
    k = RATE//5
    loop = wrap(np.resize(original, N+k), k)
    rng = np.random.default_rng(174806)
    t = np.arange(N)/RATE

    def norm(x):
        return x/np.sqrt(np.mean(x*x))

    def band(low, high):
        noise = rng.standard_normal(N)
        sos = signal.butter(3, (low, high), fs=RATE, btype='bandpass', output='sos')
        return norm(signal.sosfilt(sos, np.r_[noise[-RATE:], noise])[RATE:])

    def tones(items):
        return norm(sum(a*np.sin(2*np.pi*f*t+rng.uniform(0, 2*np.pi)) for f,a in items))

    bed = norm(.42*band(85,145)+band(135,218)+.95*band(215,330)+
               .5*band(325,560)+.15*band(1200,5200))
    low = norm(bed+.35*tones([(129.5,1),(170.5,1.15),(183,1),(258.5,.9),(286,.75)]))
    high = tones([(394.25,.25),(788.5,1),(1182.75,.24),(1577,.52),
                  (1971.25,.24),(2365.5,.96),(3154,.39)])
    # Pre-normalization RMS of the B preview. No reference or sim audio embedded.
    mix = loop + .03513080716556*(1.05*low+.49*high)
    mix -= mix.mean()
    if not np.isfinite(mix).all() or np.max(np.abs(mix)) >= .8:
        raise ValueError('Insufficient headroom')
    buf = io.BytesIO()
    with wave.open(buf,'wb') as f:
        f.setparams((1,2,RATE,N,'NONE','not compressed'))
        f.writeframes(np.rint(mix*32768).astype('<i2').tobytes())
    return buf.getvalue()


def change(root, backup, action):
    root = dev.plain(root)
    src = dev.plain(dev.plain(dev.plain(root/'PackageSources')/'Audio')/'t154_s_inverters.wav')
    if backup.resolve().is_relative_to(root.resolve()):
        raise ValueError('Keep backup outside SDKProject')
    if action == 'apply' and not backup.exists():
        original = src.read_bytes()
        if hashlib.sha256(original).hexdigest() != BASE:
            raise ValueError('Unexpected source')
        with backup.open('xb') as f:
            f.write(original)
    base = dev.plain(backup).read_bytes()
    result = render(base)
    before, after = {'apply': (base,result), 'restore': (result,base)}[action]
    with tempfile.TemporaryDirectory(dir=dev.plain(root/'Baseline')) as td:
        tmp = Path(td)/src.name
        tmp.write_bytes(after)
        if tmp.read_bytes()!=after or dev.plain(src).read_bytes()!=before:
            raise ValueError('Source changed or action already performed')
        os.replace(tmp,src)
    if src.read_bytes()!=after:
        raise RuntimeError('Verification failed')
    print(action, dev.digest(src))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['apply','restore'])
    parser.add_argument('backup',type=Path)
    args = parser.parse_args()
    change(dev.HERE/'SDKProject',args.backup,args.action)
