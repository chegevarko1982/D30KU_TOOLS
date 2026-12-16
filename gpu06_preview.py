"""Offline GPU-06: unload, settle at idle, then disconnect and coast down."""

import xml.etree.ElementTree as ET

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.io import wavfile
from scipy.signal import butter, fftconvolve, resample_poly, sosfilt

import door01_check as chk
import door01_demo as d
import gpu05_logic as g
from test_gpu_v4_rpn import run_steps, tokenize_rpn

FS = d.FS
BASE = chk.ROOT / "Wwise03-DOOR02"
OUT = chk.ROOT / ".astra/gpu06"
FILE = chk.DEV_AUDIO_DIR / "t154_s_gpu_stop_out.wav"


def rms(x):
    return float(np.mean(x * x) ** 0.5)


def fe_filter(x):
    curve = np.loadtxt(
        chk.ROOT / "Tu154M-v0.5.5-Full/Research/GPU-Acoustic/GPU_V3_transfer.csv",
        delimiter=",",
        skiprows=1,
    )
    hz = np.fft.rfftfreq(32768, 1 / FS)
    gain = 10 ** (
        np.interp(np.log(np.maximum(1, hz)), np.log(curve[:, 0]), curve[:, -1]) / 20
    ) * np.sqrt(hz**4 / (hz**4 + 12**4))
    cep = np.fft.irfft(np.log(np.maximum(gain, 1e-8)))
    cep[1:16384] *= 2
    cep[16385:] = 0
    ir = np.fft.irfft(np.exp(np.fft.rfft(cep)))[:8192]
    ir[-1024:] *= np.linspace(1, 0, 1024)
    return fftconvolve(x, ir)[: len(x)]


def coast(variant):
    assert chk.sha256_file(FILE).startswith("16e5a80b10d7")
    rate, x = wavfile.read(FILE)
    assert rate == 44100 and x.ndim == 1
    x = resample_poly(x.astype(float) / 32768, 160, 147)
    if variant == "B":
        # Start closer to the mechanical run-down. Reinforce the last turns
        # with the existing exterior diesel idle, slowing without pitch jumps.
        x = x[round(2.85 * FS) :]
        t = np.arange(len(x)) / FS
        rate, idle = wavfile.read(BASE / chk.ORIG_REL / "gpu_v3_out_idle_loop.wav")
        assert rate == FS
        speed = PchipInterpolator(
            [0, 0.4, 1.3, 2.4, 3.8, 4.7, 5.55, 6.1, 9],
            [1, 0.99, 0.85, 0.67, 0.52, 0.36, 0.19, 0, 0],
        )(t)
        phase = np.cumsum(speed)
        flywheel = np.interp(phase, np.arange(len(idle)), idle.astype(float) / 32768)
        flywheel = sosfilt(
            butter(3, [28, 1100], fs=FS, btype="bandpass", output="sos"), flywheel
        )
        env = np.interp(t, [0, 1.5, 3.3, 4.7, 5.4, 6.1], [1, 0.81, 0.54, 0.32, 0.11, 0])
        x = x * 10 ** (np.interp(t, [0, 2, 4.6, 5.8, 7.8], [0, 1, 3, 1, 0]) / 20)
        x += flywheel * env * 0.7 * rms(x[:FS]) / rms(flywheel[:FS])
    # Suppress DC/subsonic recording rumble, especially as rotation slows.
    return sosfilt(butter(3, 25, fs=FS, btype="highpass", output="sos"), x)


def timeline():
    import gpu06_logic

    data = (BASE / chk.DEV_EXT_XML.name).read_bytes()
    if b"D30KU_GPU_STOP_COUNT" not in data:
        data = gpu06_logic.patch(data)
    tokens = tokenize_rpn(
        ET.fromstring(data).findtext(
            ".//Component[@ID='D30KU_GPU_V4_LOGIC']/UseTemplate/UPDATE_CODE"
        )
    )
    env = {g.PRESENT: 1, g.HOST_READY: 1, g.RAP_ON: 1, g.LAMP: 0.83, **g.CONSUMERS}
    run_steps(tokens, env, 18)
    hist = run_steps(tokens, env, 3)
    env.update({g.RAP_ON: 0, g.LAMP: 0})
    hist += run_steps(tokens, env, 13)
    env[g.PRESENT] = 0
    hist += run_steps(tokens, env, 13)

    def first(key):
        return (
            next(i for i, s in enumerate(hist) if s.get("L:D30KU_GPU_" + key, 0))
            * FS
            // 20
        )

    down, stop = first("RAMP_DN_TRIG"), first("STOP_COUNT")
    assert down == 3 * FS and 16 * FS <= stop < 17 * FS
    assert hist[14 * 20]["L:D30KU_GPU_IDLE_GAIN"] > 0.99
    assert hist[-1]["L:D30KU_GPU_STOP_COUNT"] == 1
    return hist, down, stop


def emitter(p, key, ev, offset=0):
    node = p._find_event_root(ev, ())
    leaves = []
    p._collect_leaves(node, 0.0, 0.0, 0.0, [], None, 0, leaves)
    p.emitters[key] = d.EmitterDef(
        event_name=ev,
        root_name=node.get("Name"),
        position=p.positions[ev],
        leaves=leaves,
        phase_offset=offset,
    )


def render(side, hist, down, stop, *, sources=False):
    p = d.DoorWwiseProject(BASE)
    emitter(p, "bed", "gpu_v4_" + side)
    emitter(p, "down", "gpu_v4_ramp_down_" + side, -1)
    fe = side == "inside"
    seat = [0, d.Y_CABIN, d.Z_FE] if fe else p.positions["gpu_v4_outside"] + [0, 0, 2]
    n, t = d.make_ctrl_grid(len(hist) / 20)
    controls = d.make_rtpcs(len(t), 0)
    for k in ("IDLE_GAIN", "RUN_GAIN", "LOAD", "DIP"):
        key = "D30KU_GPU_" + k
        controls[key] = np.interp(
            t, np.arange(len(hist)) / 20, [s.get("L:" + key, 0) for s in hist]
        )
    bed = p.render_emitter("bed", np.tile(seat, (len(t), 1)), controls, n, t, True)
    nr, tr = d.make_ctrl_grid(9)
    ramp = p.render_emitter(
        "down",
        np.tile(seat, (len(tr), 1)),
        {**d.make_rtpcs(len(tr), 0), "D30KU_GPU_RAMP_DN_GAIN": 1.0},
        nr,
        tr,
        False,
    )

    def envelope(key, begin, size):
        return np.interp(
            (begin + np.arange(size)) / FS,
            np.arange(len(hist)) / 20,
            [s["L:D30KU_GPU_" + key] for s in hist],
        )[:, None]

    bed[down : down + nr] += ramp * envelope("RAMP_DN_GAIN", down, nr)
    idle = rms(bed[13 * FS : 16 * FS])
    print(
        side,
        "idle",
        round(20 * np.log10(idle), 2),
        "bed at stop",
        [
            round(d.rms_db(bed[stop + i * 4800 : stop + (i + 1) * 4800]), 1)
            for i in range(7)
        ],
    )
    takes = []
    for variant in "AB":
        x = coast(variant)
        if fe:
            x = fe_filter(x)
        t = np.arange(len(x)) / FS
        x *= idle / rms(x[: int(0.65 * FS)])
        x *= np.sin(np.clip(t / 0.35, 0, 1) * np.pi / 2) * np.sin(
            np.clip((t[-1] - t) / 0.45, 0, 1) * np.pi / 2
        )
        if sources and variant == "B":
            return bed, x, seat
        mix = bed.copy()
        mix[stop : stop + len(x)] += x[:, None] * envelope("STOP_GAIN", stop, len(x))
        takes.append(d.fade_edges(mix))
    scale = min(
        0.82 / max(abs(m).max() for m in takes),
        10 ** ((-21 - d.measure_lufs(takes[0])) / 20),
    )
    pair = []
    for key, m in zip("AB", takes):
        pcm = np.rint(m * scale * 32767).astype("<i2")
        assert not pcm[-FS:].any() and np.max(np.abs(pcm.astype(float))) < 28000
        path = OUT / f"GPU06-{side}-{key}.wav"
        wavfile.write(path, FS, pcm)
        assert np.array_equal(wavfile.read(path)[1], pcm)
        print(
            path.name,
            chk.sha256_file(path)[:12],
            np.max(np.abs(pcm)),
            [
                round(d.rms_db(m[stop + i * FS : stop + (i + 1) * FS]), 1)
                for i in range(11)
            ],
        )
        pair.append(pcm)
    assert np.array_equal(pair[0][:stop], pair[1][:stop])
    cuts = [
        np.rint(d.fade_edges(m[14 * FS : 28 * FS].astype(float), 0.055)).astype("<i2")
        for m in pair
    ]
    wavfile.write(
        OUT / f"GPU06-{side}-AB.wav",
        FS,
        np.vstack([cuts[0], np.zeros((FS, 2), dtype="<i2"), cuts[1]]),
    )


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    args = timeline()
    print("unload, stop", args[1] / FS, args[2] / FS)
    for side in ["inside", "outside"]:
        render(side, *args)
