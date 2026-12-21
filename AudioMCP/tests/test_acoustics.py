import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from audio_mcp import audio_io
from audio_mcp.acoustics import audio_acoustic_transfer, audio_cabin_simulate
from audio_mcp.comparison import audio_compare, audio_difference
from audio_mcp.spatial import audio_spatial_compare, audio_stereo


@pytest.fixture
def wav(tmp_path, monkeypatch):
    monkeypatch.setattr(audio_io, "OUTPUT", tmp_path)

    def write(name, data, sr=48000):
        p = tmp_path / (name + ".wav")
        sf.write(p, data, sr, subtype="FLOAT")
        return str(p)

    return write


def test_tones_and_polarity(wav):
    t = np.arange(48000) / 48000
    left = 0.4 * np.sin(2 * np.pi * 440 * t)
    a = wav("тон", np.c_[left, 0.2 * np.sin(2 * np.pi * 880 * t)])
    b = wav("inverse", np.c_[left, -left])
    stereo = audio_stereo(a)
    assert stereo["classification"] == "distinct_tones"
    assert stereo["dominant_hz"] == pytest.approx([440.0, 880.0], abs=1.0)
    assert stereo["ild_db"] == pytest.approx(-6.0206, abs=0.01)
    assert stereo["right_delay"]["ambiguous"]
    compare = audio_spatial_compare(a, b)
    assert compare["b"]["classification"] == "inverted"
    assert compare["b"]["cancellation_risk"]
    assert compare["b"]["side_energy_fraction"] == pytest.approx(1.0)
    assert len(Path(compare["trajectory_csv"]).read_text().splitlines()) == 3


def test_gain_lag_and_report(wav):
    x = 0.1 * np.random.default_rng(42).standard_normal(48000)
    y = np.r_[np.zeros(53), 0.5 * x[:-53]]
    stereo = audio_stereo(wav("LR", np.c_[x, y]))
    assert abs(stereo["right_delay"]["samples"] - 53) <= 1
    assert not stereo["right_delay"]["ambiguous"]
    compare = audio_difference(wav("before", x), wav("after", y))
    assert compare["shift_samples"] == 53
    assert compare["b_minus_a"]["rms_dbfs"] == pytest.approx(-6.0206, abs=0.1)
    assert compare["b_minus_a"]["lufs"] == pytest.approx(-6.0206, abs=0.1)
    assert compare["matched"] is False
    residual, sr = sf.read(compare["residual"]["path"])
    assert sr == 48000
    np.testing.assert_allclose(residual, -0.5 * x[:-53], atol=1e-7)
    assert json.loads(Path(compare["report_json"]).read_text())["frames"] == len(
        residual
    )
    assert Path(compare["plot_png"]).read_bytes().startswith(b"\x89PNG")
    assert np.loadtxt(compare["delta_csv"], skiprows=1, delimiter=",").shape[1] == 7


def test_tone_ambiguity_and_resampling(wav):
    tone = lambda rate: np.sin(2 * np.pi * 400 * np.arange(rate) / rate)
    a = wav("a", 0.4 * tone(48000))
    b = wav("b", 0.2 * tone(44100), 44100)
    assert "residual_skipped" in audio_difference(a, b)
    result = audio_compare(a, b, match_loudness=True)
    assert result["b_gain_db"] == pytest.approx(6.0206, abs=0.1)
    assert abs(result["b_minus_a"]["lufs"]) < 0.1


def test_spreading_and_air():
    t = audio_acoustic_transfer(4, 2)
    assert t["spreading_db"] == pytest.approx(-6.0205999, abs=0.00001)
    assert t["gain_db"] == pytest.approx([-6.0206] * 10, abs=0.0001)
    t = audio_acoustic_transfer(
        4, 2, [100, 1000], {"air_db_m": [[100, 0.01], [1000, 0.1]]}
    )
    assert t["gain_db"] == pytest.approx([-6.0406, -6.2206], abs=0.0001)


def test_image_source_and_stems(wav):
    m = {
        "source_m": [0, 1, 0],
        "listener_m": [0, 2, 0],
        "ground_y_m": 0,
        "ground_rho": 0.9,
    }
    transfer = audio_acoustic_transfer(frequencies_hz=[343, 343 / 4], model=m)
    assert [p["length_m"] for p in transfer["paths"]] == [1.0, 3.0]
    np.testing.assert_allclose(
        transfer["gain_db"], 20 * np.log10([1.3, 0.7]), atol=1e-6
    )
    x = np.zeros(48000)
    x[1000] = 0.5
    output = audio_cabin_simulate(wav("pulse", x), model=m)
    direct, sr = sf.read(output["stems"]["direct"])
    reflected, _ = sf.read(output["stems"]["reflected"])
    assert np.argmax(direct) == 1000 + round(sr / 343)
    assert np.argmax(reflected) == 1000 + round(3 * sr / 343)
    np.testing.assert_allclose(
        sf.read(output["path"])[0], direct + reflected, atol=2e-7
    )


def test_ir_and_transmission(wav):
    m = {
        "window_fraction": 0.25,
        "window_db": 0,
        "fuselage_db": 20,
        "include_delay": False,
    }
    x = 0.1 * np.random.default_rng(16).standard_normal((48000, 2))
    out = audio_cabin_simulate(
        wav("exterior", x), model=m, ir_path=wav("ir", np.array([0.5]))
    )
    np.testing.assert_allclose(
        sf.read(out["path"])[0], x * 0.5 * np.sqrt(0.25 + 0.75 * 0.01), atol=2e-7
    )
    with pytest.raises(ValueError):
        audio_acoustic_transfer(model={"door_fraction": 1.1})


def test_gpu_v3(wav):
    if not (
        audio_io.PROJECT
        / "Tu154M-v0.5.5-Full/Research/GPU-Acoustic/GPU_V3_transfer.csv"
    ).exists():
        pytest.skip("Project-specific GPU V3 CSV unavailable")
    x = 0.5 * np.sin(2 * np.pi * 1000 * np.arange(44100) / 44100)
    path = wav("external", x, 44100)
    with pytest.raises(ValueError):
        audio_cabin_simulate(path, gpu_v3="Captain", distance_m=3.0)
    result = audio_cabin_simulate(path, gpu_v3="Captain")
    y, sr = sf.read(result["path"])
    assert sr == 44100 and len(y) == len(x)
    measured = 20 * np.log10(np.std(y[sr // 2 :]) / np.std(x[sr // 2 :]))
    assert measured == pytest.approx(-39.53, abs=0.1)
