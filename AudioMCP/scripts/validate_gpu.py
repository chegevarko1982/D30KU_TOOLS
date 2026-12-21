"""Offline validation against the accepted V3 archive, never modify the package."""

import hashlib
import json
import os
import sys
import zipfile
from datetime import datetime
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
os.environ.update(MPLBACKEND="Agg", MPLCONFIGDIR=str(root / "logs/mpl"))
from audio_mcp import audio_io
from audio_mcp.analysis import audio_analyze, audio_info, audio_spectrogram
from audio_mcp.comparison import audio_compare
from audio_mcp.spatial import audio_stereo
from audio_mcp.spectral import audio_fft, audio_harmonics

archive = (
    root.parent
    / "Tu154M-v0.5.5-Full/Research/GPU-Acoustic/GPU_V3_state_samples_WAV.zip"
)
digest = "a5bb4ee5b731ec456d0b5f1811fb504b5cddc3eb2abbe75b96128deeae8a1fd6"


def verify():
    with archive.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError("Archive differs from accepted V3 checkpoint")


def run():
    verify()
    folder = (
        root / "reports" / datetime.now().astimezone().strftime("GPU-V3-%Y%m%d-%H%M%S")
    )
    folder.mkdir(parents=True)
    audio_io.OUTPUT = folder
    report = {}
    md = [
        "# GPU V3 · offline measurements",
        "",
        "Source: [alex36917, Freesound #615556](https://freesound.org/people/alex36917/sounds/615556/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). V3 state samples consist of edited loops with crossfades and simulated cockpit filtering. This report adds digital measurements and plots. The labels describe the project states. Actual electrical load is unknown. The cockpit transfer includes propagation.",
        "",
        f"Archive SHA-256 verified before and after analysis: `{digest}`. Stereo PCM24, 44.1 kHz, 882001 frames each (20 s plus one frame). FFT covers both channels. Time-frequency plots and harmonic hypotheses use channel 0.",
        "",
        "| Clip | LUFS-I | RMS L/R dBFS | Peak L/R dBFS | L/R correlation | Leading FFT tone L (Hz) | Artifacts |",
        "|---|---:|---|---|---:|---:|---|",
    ]

    def fmt(seq):
        return " / ".join(f"{v:.2f}" for v in seq)

    def link(label, p):
        return f"[{label}]({Path(p).name})"

    with zipfile.ZipFile(archive) as z:
        (folder / "README.txt").write_bytes(z.read("README.txt"))
        for pos in ("Exterior", "Cockpit"):
            paths = []
            for state in ("Idle", "Run"):
                label = f"{pos}_{state}"
                p = folder / f"GPU_{label}_Loop.wav"
                p.write_bytes(z.read(p.name))
                paths.append(str(p))
                info = audio_info(str(p))
                assert (
                    info["sample_rate"],
                    info["channels"],
                    info["bit_depth"],
                    info["frames"],
                ) == (44100, 2, 24, 882001)
                a = audio_analyze(str(p))
                f = audio_fft(str(p))
                s = audio_spectrogram(str(p), size=8192, scale="log", low=20)
                h = audio_harmonics(str(p))
                lr = audio_stereo(str(p))
                report[label] = {
                    "info": info,
                    "analysis": a,
                    "fft": f,
                    "spectrogram": s,
                    "harmonics": h,
                    "stereo": lr,
                }
                plots = " ".join(
                    link(k, d["png"])
                    for k, d in [("FFT", f), ("STFT", s), ("tones", h)]
                )
                md.append(
                    f"| {label} | {a['lufs_i']:.2f} | {fmt(info['rms_dbfs'])} | {fmt(info['peak_dbfs'])} | {lr['correlation']:.3f} | {f['channels'][0]['peaks_hz_dbfs'][0][0]:.2f} | {plots} |"
                )
            report[pos] = audio_compare(*paths)
    for pos in ("Exterior", "Cockpit"):
        c = report[pos]
        md.extend(
            [
                "",
                f"{pos} run minus idle: {c['b_minus_a']['lufs']:+.2f} LU, {c['b_minus_a']['rms_dbfs']:+.2f} dB RMS. "
                + link("Comparison", c["plot_png"])
                + " · "
                + link("CSV", c["delta_csv"]),
            ]
        )
    md.extend(
        [
            "",
            "[Detailed technical report](results.json) · [V3 source notes](README.txt)",
            "",
            "No matching or alignment applied. Detected peaks may be harmonics or independent tones. No calibrated SPL, RPM or simulator validation.",
        ]
    )
    verify()
    (folder / "results.json").write_text(
        json.dumps(report, indent=2, allow_nan=False), encoding="utf8"
    )
    (folder / "REPORT.md").write_text("\n".join(md), encoding="utf8")
    print(folder)
    for line in md:
        if " | " in line or "minus idle" in line:
            print(line.split("[")[0])


if __name__ == "__main__":
    run()
