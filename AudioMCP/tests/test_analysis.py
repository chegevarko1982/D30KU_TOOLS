import asyncio
import json

import numpy as np
import pytest
import soundfile as sf

from audio_mcp import audio_io as io
from audio_mcp.analysis import audio_analyze, audio_info, audio_spectrogram
from audio_mcp.entry import MANIFEST, build, execute
from audio_mcp.loops import audio_loop_validate
from audio_mcp.spectral import audio_fft, audio_harmonics
from scripts.diag import probe
from scripts.fixtures import generate


@pytest.fixture
def clips(tmp_path, monkeypatch):
    monkeypatch.setattr(io, "OUTPUT", tmp_path)
    return generate(tmp_path)


def test_levels(clips):
    assert len(clips) == 15
    p = clips["440 Гц"]
    a = audio_info(p)
    assert a["frames"] == 48000 and a["bit_depth"] == 24
    assert a["rms_dbfs"][0] == pytest.approx(-9.0309, abs=0.001)
    assert a["peak_dbfs"][0] == pytest.approx(-6.0206, abs=0.001)
    v = audio_analyze(p)
    assert v["channels"][0]["dominant_hz"] == pytest.approx([440], abs=1)
    assert v["channels"][0]["true_peak_est_dbtp"] == pytest.approx(-6.02, abs=0.03)
    assert v["lufs_i"] == pytest.approx(-9.76, abs=0.1)
    assert audio_info(clips["dc"])["dc"][0] == pytest.approx(0.08, abs=1e-6)
    assert audio_info(clips["clipped"])["near_clip_samples"][0] > 1000
    assert audio_loop_validate(clips["clean"])["pass_boundary"]
    assert not audio_loop_validate(clips["defective"])["pass_boundary"]


def test_spectra(clips):
    r = audio_fft(clips["stereo"], size=48000, scale="linear")
    for ch, hz in zip(r["channels"], [440, 880], strict=True):
        assert ch["peaks_hz_dbfs"][0] == pytest.approx((hz, -6.0206), abs=0.01)
    assert np.loadtxt(r["csv"], delimiter=",", skiprows=1).shape == (24001, 3)
    for name, hz in (("series", 100), ("electrical", 400)):
        h = audio_harmonics(clips[name])
        assert h["candidates"][0]["f0_hz"] == pytest.approx(hz, abs=1)
        assert h["tonal_fraction"] > 0.99
    assert audio_harmonics(clips["acceleration"], size=4096)["dominant_std_hz"] > 20
    assert audio_spectrogram(clips["sweep"], scale="log", low=20)["frame_stride"] == 1
    assert audio_analyze(clips["idle-load-idle"])["channels"][0]["dynamic_range_db"] > 5
    assert (
        audio_analyze(clips["pink"])["channels"][0]["centroid_hz"]
        < audio_analyze(clips["white"])["channels"][0]["centroid_hz"]
    )


def test_limits_cache(clips, tmp_path):
    p = clips["white"]
    for bad in [
        "../escape.wav",
        "not_audio.txt",
        str(tmp_path / "absent.wav"),
        "//server/share/test.wav",
    ]:
        with pytest.raises(ValueError):
            io.load(bad)
    with pytest.raises(ValueError):
        io.load(p, channel=1)
    with pytest.raises(ValueError):
        audio_fft(p, size=2**28)
    with pytest.raises(ValueError):
        audio_spectrogram(p, overlap=1)
    (tmp_path / "corrupt.wav").write_bytes(b"broken")
    with pytest.raises(sf.LibsndfileError):
        io.load(str(tmp_path / "corrupt.wav"))
    a = execute("audio_info", {"path": p})
    assert execute("audio_info", {"path": p})["cached"]
    sf.write(p, np.zeros(200), 48000)
    assert execute("audio_info", {"path": p})["frames"] != a["frames"]


def test_catalog():
    tools = build()
    assert len(tools) == 20
    assert tools == json.loads(MANIFEST.read_text())


def test_protocol():
    assert asyncio.run(probe())["shutdown"]
