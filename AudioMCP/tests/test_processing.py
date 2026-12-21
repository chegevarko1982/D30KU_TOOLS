"""Black-box DSP checks at 48 kHz with isolated temporary audio roots."""

import shutil

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf

from audio_mcp import audio_io
from audio_mcp.loops import audio_loop, audio_loop_validate
from audio_mcp.processing import audio_export, audio_layer, audio_process, audio_trim

SR = 48000
TIME = np.arange(SR) / SR


@pytest.fixture
def tone(tmp_path, monkeypatch):
    monkeypatch.setattr(audio_io, "OUTPUT", tmp_path)
    monkeypatch.setattr(audio_io, "INPUTS", [tmp_path])
    path = tmp_path / "Д-30 КУ.wav"
    sf.write(path, 0.4 * np.sin(2 * np.pi * 440 * TIME), SR, subtype="FLOAT")
    return str(path)


def _read(report):
    return sf.read(report["path"], always_2d=True)[0]


@pytest.mark.parametrize(
    "fmt,subtype",
    [("wav16", "PCM_16"), ("wav24", "PCM_24"), ("float", "FLOAT"), ("flac", "PCM_24")],
)
def test_export(tone, fmt, subtype):
    sf.write(
        tone, np.array([np.sin(2 * np.pi * f * TIME) * 0.3 for f in (440, 880)]).T, SR
    )
    old = sf.read(tone)[0]
    r = audio_export(tone, fmt=fmt, sample_rate=44100, dither=True)
    file = sf.info(r["path"])
    assert file.subtype == subtype and file.frames == 44100
    assert file.samplerate == 44100 and file.channels == 2
    np.testing.assert_array_equal(
        np.abs(np.fft.rfft(_read(r), axis=0)).argmax(axis=0), [440, 880]
    )
    np.testing.assert_array_equal(old, sf.read(tone)[0])


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg unavailable")
def test_mp3(tone):
    r = audio_export(tone, "mp3")
    assert sf.info(r["path"]).format == "MP3"
    assert _read(r).shape == (SR, 1)


def test_trim(tone):
    expected = sf.read(tone)[0][4800:24000]
    for unit, a, b in [
        ("samples", 4800, 24000),
        ("seconds", 0.1, 0.5),
        ("milliseconds", 100, 500),
    ]:
        r = audio_trim(tone, a, b, unit)
        # PCM24 truncation <1 LSB.
        np.testing.assert_allclose(_read(r)[:, 0], expected, atol=1.2e-7)
    snap = audio_trim(tone, 4805, 24009, "samples", True, 10, 5)
    assert abs(snap["start_frame"] - 4800) <= 1 and abs(snap["end_frame"] - 24000) <= 1
    assert _read(snap)[[0, -1]].max() == 0


def test_trim_decodes_only_selection(tone, monkeypatch):
    monkeypatch.setattr(audio_io, "MAX_VALUES", 1024)
    with pytest.raises(ValueError):
        audio_io.load(tone)
    r = audio_trim(tone, 12345, 13369, "samples")
    assert _read(r).shape == (1024, 1)


@pytest.mark.parametrize(
    "step,target_db",
    [
        ({"op": "gain", "db": -6}, -6),
        ({"op": "lowpass", "hz": 440}, -3.0103),
        ({"op": "highpass", "hz": 440}, -3.0103),
        ({"op": "bandpass", "hz": [220, 880]}, 0),
        ({"op": "eq", "hz": 440, "db": 4}, 4),
        ({"op": "low_shelf", "hz": 440, "db": -8}, -4),
        ({"op": "high_shelf", "hz": 440, "db": -8}, -4),
    ],
)
def test_steady_state_gain(tone, step, target_db):
    y = _read(audio_process(tone, [step]))[SR // 2 :]
    # Half a second contains 220 full cycles, beyond causal filter settling.
    assert 20 * np.log10(y.std() / (0.4 / np.sqrt(2))) == pytest.approx(
        target_db, abs=0.01
    )


def test_rejection(tone):
    # Geometric center of the stop band is the 440 Hz test frequency.
    for step in ({"op": "bandstop", "hz": [220, 880]}, {"op": "notch", "hz": 440}):
        assert np.max(abs(_read(audio_process(tone, [step]))[SR // 2 :])) < 1e-5


def test_dynamics(tone):
    peak = audio_process(tone, [{"op": "peak", "db": -3}])
    assert peak["peak_dbfs"] == pytest.approx(-3, abs=1e-5)
    loud = audio_process(tone, [{"op": "loudness", "lufs": -20}])
    assert pyln.Meter(SR).integrated_loudness(_read(loud)) == pytest.approx(
        -20, abs=0.01
    )
    limited = audio_process(
        tone, [{"op": "gain", "db": 15}, {"op": "limit", "ceiling_db": -2}]
    )
    assert limited["peak_dbfs"] == pytest.approx(-2, abs=0.01)
    comp = audio_process(tone, [{"op": "compress", "threshold_db": -23, "ratio": 3}])
    assert _read(comp)[SR // 2 :].std() < 0.15
    clean = audio_process(
        tone, [{"op": "denoise", "reduction_db": 0}, {"op": "dc_remove"}]
    )
    np.testing.assert_allclose(_read(clean)[:, 0], sf.read(tone)[0], atol=2e-7)


def test_overlap_and_mix(tone):
    r = audio_process(
        tone,
        [
            {"op": "crossfade", "path": tone, "ms": 50},
            {"op": "channels", "count": 2},
            {"op": "resample", "sample_rate": 24000},
        ],
    )
    assert _read(r).shape == (46800, 2)
    p = {"path": tone}
    mix = audio_layer([p, dict(p, invert=True), dict(p, mute=True)])
    assert np.max(abs(_read(mix))) == 0
    mix = audio_layer(
        [p, dict(p, phase_deg=90, offset_ms=1000), dict(p, gain_db=6)], headroom_db=3
    )
    assert mix["peak_dbfs"] == pytest.approx(-3, abs=1e-5)
    assert _read(mix)[SR, 0] > 0.2
    assert mix["frames"] == 2 * SR


def test_validation(tone):
    ok = audio_loop_validate(tone)
    assert ok["pass_boundary"] and abs(ok["phase_deg"]) < 0.01
    assert sf.info(ok["preview"]).frames == 3 * SR
    # A half-cycle mismatch leaves the samples near zero but flips the slope.
    sf.write(tone, 0.4 * np.sin(2 * np.pi * 440.5 * TIME), SR)
    bad = audio_loop_validate(tone)
    assert not bad["pass_boundary"] and bad["derivative_ratio"] > 6
    sf.write(
        tone,
        0.4 * np.sin(2 * np.pi * 440 * TIME) * (1 + 0.6 * np.cos(2 * np.pi * 4 * TIME)),
        SR,
    )
    modulated = audio_loop_validate(tone)
    assert modulated["check_periodic_pumping"] and modulated["modulation_hz"] == 4


def test_candidates(tone):
    r = audio_loop(tone, duration=0.5, crossfade_ms=50)
    assert len(r["candidates"]) == 3
    assert _read(r).shape == (SR // 2, 1)
    assert audio_loop_validate(r["path"])["pass_boundary"]
    costs = [c["cost"] for c in r["candidates"]]
    assert costs == sorted(costs)
    exact = audio_loop(tone, start=0, end=1, crossfade_ms=0)
    assert exact["candidates"][0]["pass_boundary"]
    auto = audio_loop(tone)
    assert abs(auto["candidates"][0]["correlation"] - 1) < 0.001
    equal = audio_loop(tone, start=0, end=1, curve="equal_power")
    assert _read(equal).shape == (45600, 1)


def test_stereo_loop(tone):
    y = np.array([np.sin(2 * np.pi * f * TIME) * 0.3 for f in (440, 880)]).T
    y[-1, 1] = -0.8
    sf.write(tone, y, SR)
    assert not audio_loop_validate(tone)["pass_boundary"]
    r = audio_loop(tone, start=0, end=1, crossfade_ms=50)
    assert _read(r).shape == (45600, 2)
    assert audio_loop_validate(r["path"])["pass_boundary"]
    sf.write(tone, np.zeros(SR), SR)
    with pytest.raises(ValueError):
        audio_loop(tone)


def test_reject_invalid(tone):
    for step in [
        {"op": "gain", "db": float("nan")},
        {"op": "highpass", "hz": 24000},
        {"op": "resample", "sample_rate": 10**9},
        {"op": "gain", "db": 1, "extra": True},
        {"op": "crossfade", "path": tone, "ms": 2000},
    ]:
        with pytest.raises(ValueError):
            audio_process(tone, [step])
    with pytest.raises(ValueError):
        audio_layer([{"path": tone, "offset_ms": 10**9}])
    with pytest.raises(ValueError):
        audio_loop(tone, start=0, end=0.05, crossfade_ms=80)
