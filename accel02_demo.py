"""Offline Wwise-faithful renderer & acoustic diagnostic for ACCEL-02 vs V4 (Long2x).

Parses Wwise Actor-Mixer Hierarchy, Game Parameters (including RTPCRamping=2
FilterTimeUp/FilterTimeDown exponential smoothing), and Originals/SFX WAV loops
for both the active V4 baseline and an ACCEL-02 candidate build.

Outputs (in EngineAcousticV2 by default):
  - ACCEL-02-sweep-AB.wav          : 3-eng smooth sweep N2 59.9->100%, V4 vs ACCEL-02 (-22 LUFS)
  - ACCEL-02-async-3eng.wav        : 3-eng async run-up, thrust trim & beating (-22 LUFS)
  - ACCEL-02-engines-E1-E2-E3.wav  : Solo E1, E2 (S-duct), E3 accelerations (common gain)
  - ACCEL-02-graph.png             : Dark-theme 3-panel Russian diagnostic figure
  - ACCEL-02-full-cycle.wav        : (--full-cycle) E1 startup -> 3-eng async TO -> rapid pullback to idle
"""
import argparse
import hashlib
import math
import re
import subprocess
import wave
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.interpolate import PchipInterpolator
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parent
DEFAULT_V4 = ROOT / 'Wwise03-R1B-Long2x'
DEFAULT_V4_ARCHIVE = ROOT / 'Long2x-Rollback' / 'Wwise03-R1B-Long2x-GPUV4'
DEFAULT_CANDIDATE = Path(r'C:\Users\chege\.bb\thread-storage\thr_kiad35ezth\ACCEL-02-candidate')
DEFAULT_OUT = ROOT / 'EngineAcousticV2'

FS = 48000
CTRL_HOP = 128  # 2.667 ms Wwise-like control frame for RTPC ramping & interpolation
LN_005 = -math.log(0.005)  # 5.298317366548036 (Wwise 99.5% settling in FilterTime)

INT_G = 0.76
MASTER_CUT = 0.0
TARGET_LUFS = -22.0
PEAK_CEIL = 10.0 ** (-1.52 / 20.0)  # <= -1.52 dBFS (strictly <= -1.5 dBFS)

# Flight Engineer seat stereo image for E1=-3m, E2=0m, E3=+3m (equal-power pan).
ENGINE_PAN = {1: -0.45, 2: 0.0, 3: 0.45}
# Fixed per-engine phase origins (samples): distinct across E1/E2/E3, shared
# across all layers within each engine so phase-aligned tonal nodes sum coherently.
ENGINE_PHASE_OFFSET = {1: 0.0, 2: 0.3217 * FS, 3: 0.6434 * FS}

# Consistent D-30KU N2 -> N1 mapping matching ACCEL-02 anchor knots (idle 60.6->23.6, TO 100->100).
_N2_KNOTS = np.array([58.0, 59.9, 60.6, 67.0, 73.0, 79.0, 85.0, 93.0, 100.0])
_N1_KNOTS = np.array([23.6, 23.6, 23.6, 30.74, 38.89, 48.44, 61.21, 79.43, 100.0])
_N2_TO_N1_PCHIP = PchipInterpolator(_N2_KNOTS[2:], _N1_KNOTS[2:])


def n2_to_n1(n2):
    """Map D-30KU N2% to realistic steady-state N1% (flat 23.6% at N2 <= 60.6%)."""
    arr = np.asarray(n2, dtype=float)
    out = np.where(arr <= 60.6, 23.6, _N2_TO_N1_PCHIP(np.clip(arr, 60.6, 100.0)))
    return float(out) if np.ndim(n2) == 0 else out


def db(x):
    return 20.0 * np.log10(np.maximum(1e-12, x))


def rms_db(x):
    return float(db(np.sqrt(np.mean(np.square(x, dtype=np.float64)))))


def peak_db(x):
    return float(db(np.max(np.abs(x))))


def pan_gains(engine_idx):
    pan = ENGINE_PAN[engine_idx]
    theta = (pan + 1.0) * (math.pi / 4.0)
    return math.cos(theta), math.sin(theta)


def mix_stereo(engines_dict):
    """Mix mono per-engine arrays {1, 2, 3} into equal-power stereo (N, 2)."""
    n = len(next(iter(engines_dict.values())))
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)
    for idx, mono in engines_dict.items():
        gl, gr = pan_gains(idx)
        left += mono * gl
        right += mono * gr
    return np.stack((left, right), axis=1)


def _prop_text(el, name, default=None):
    p = el.find(f"./PropertyList/Property[@Name='{name}']")
    if p is None:
        return default
    if 'Value' in p.attrib:
        return p.get('Value')
    v = p.findtext('./ValueList/Value')
    return v if v is not None else default


@dataclass
class GameParameter:
    name: str
    min_val: float
    max_val: float
    initial: float
    ramping: int
    filter_up: float
    filter_down: float
    slew_up: float
    slew_down: float


@dataclass
class RtpcCurve:
    prop: str
    gp_name: str
    xp: np.ndarray
    yp: np.ndarray


@dataclass
class SoundLayer:
    name: str
    wav_name: str
    wav_path: Path
    base_vol: float
    base_pitch: float
    rtpcs: list


@dataclass
class EngineContainer:
    engine_idx: int
    name: str
    base_vol: float
    base_pitch: float
    rtpcs: list
    sounds: list


class WwiseProject:
    """Offline parser & faithful RTPC evaluator for a Wwise D30KU project/candidate."""

    def __init__(self, proj_dir: Path | None, fallback_sfx_dir: Path | None = None, label: str = '',
                 am_root: ET.Element | None = None, gp_root: ET.Element | None = None, allow_missing_wavs: bool = False):
        self.proj_dir = Path(proj_dir) if proj_dir is not None else None
        self.label = label or (self.proj_dir.name if self.proj_dir else 'git')
        self.fallback_sfx_dir = Path(fallback_sfx_dir) if fallback_sfx_dir else None
        self._allow_missing_wavs = allow_missing_wavs

        if am_root is None or gp_root is None:
            am_matches = list((self.proj_dir / 'Actor-Mixer Hierarchy').rglob('D30KU_Tu154M.wwu'))
            if not am_matches:
                raise FileNotFoundError(f'D30KU_Tu154M.wwu not found under {self.proj_dir / "Actor-Mixer Hierarchy"}')
            self.am_path = am_matches[0]
            self.gp_path = self.proj_dir / 'Game Parameters' / 'D30KU_Tu154M.wwu'
            if not self.gp_path.is_file():
                raise FileNotFoundError(f'Game Parameters WWU not found: {self.gp_path}')
            am_root = ET.parse(self.am_path).getroot()
            gp_root = ET.parse(self.gp_path).getroot()
        else:
            self.am_path = None
            self.gp_path = None

        self.game_params: dict[str, GameParameter] = self._parse_game_params(gp_root)
        self.containers: dict[int, EngineContainer] = self._parse_containers(am_root)
        self._wav_cache: dict[Path, np.ndarray] = {}

    @classmethod
    def from_git_v4(cls, rev: str, sfx_dir: Path, repo: Path = ROOT):
        am_xml = subprocess.check_output(
            ['git', '-C', str(repo), 'show',
             f'{rev}:Wwise03-R1B-Long2x/Actor-Mixer Hierarchy/AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu']
        )
        gp_xml = subprocess.check_output(
            ['git', '-C', str(repo), 'show', f'{rev}:Wwise03-R1B-Long2x/Game Parameters/D30KU_Tu154M.wwu']
        )
        return cls(
            proj_dir=None,
            fallback_sfx_dir=sfx_dir,
            label=f'V4@{rev}',
            am_root=ET.fromstring(am_xml),
            gp_root=ET.fromstring(gp_xml),
            allow_missing_wavs=True,
        )

    def _parse_game_params(self, root: ET.Element):
        out = {}
        for gp in root.iter('GameParameter'):
            name = gp.get('Name')
            out[name] = GameParameter(
                name=name,
                min_val=float(_prop_text(gp, 'Min', 0.0)),
                max_val=float(_prop_text(gp, 'Max', 100.0)),
                initial=float(_prop_text(gp, 'InitialValue', 0.0)),
                ramping=int(float(_prop_text(gp, 'RTPCRamping', 0))),
                filter_up=float(_prop_text(gp, 'FilterTimeUp', 0.0)),
                filter_down=float(_prop_text(gp, 'FilterTimeDown', 0.0)),
                slew_up=float(_prop_text(gp, 'SlewRateUp', 0.0)),
                slew_down=float(_prop_text(gp, 'SlewRateDown', 0.0)),
            )
        return out

    def _parse_rtpcs(self, obj):
        curves = []
        for rt in obj.findall('./ObjectLists//RTPC'):
            prop_el = rt.find("./PropertyList/Property[@Name='PropertyName']")
            if prop_el is None:
                prop_el = rt.find('.//Property')
            prop = prop_el.get('Value')
            ref = rt.find("./ReferenceList/Reference[@Name='ControlInput']/ObjectRef")
            if ref is None:
                ref = rt.find('.//ObjectRef')
            gp_name = ref.get('Name')
            pts = []
            for pt in rt.findall('.//PointList/Point'):
                shape = pt.findtext('SegmentShape')
                if shape is not None and shape != 'Linear':
                    raise ValueError(f'Unsupported Wwise SegmentShape {shape!r} on {obj.get("Name")}/{prop}')
                pts.append((float(pt.findtext('XPos')), float(pt.findtext('YPos'))))
            pts.sort(key=lambda pair: pair[0])
            xp = np.array([p[0] for p in pts], dtype=np.float64)
            yp = np.array([p[1] for p in pts], dtype=np.float64)
            curves.append(RtpcCurve(prop=prop, gp_name=gp_name, xp=xp, yp=yp))
        return curves

    def _resolve_wav(self, wav_name: str) -> Path | None:
        if self.proj_dir is not None:
            cand = self.proj_dir / 'Originals' / 'SFX' / wav_name
            if cand.is_file():
                return cand
        if self.fallback_sfx_dir is not None:
            fb = self.fallback_sfx_dir / wav_name
            if fb.is_file():
                return fb
        if self._allow_missing_wavs:
            return None
        raise FileNotFoundError(f'WAV not found in {self.proj_dir} or fallback: {wav_name}')

    def _parse_containers(self, root: ET.Element):
        containers = {}
        for i in (1, 2, 3):
            cname = f'd30_e{i}_inside_continuous'
            g = root.find(f".//BlendContainer[@Name='{cname}']")
            if g is None:
                raise KeyError(f'BlendContainer {cname} not found in {self.am_path or self.label}')
            sounds = []
            for s in g.findall('./ChildrenList/Sound'):
                wav_name = s.findtext('.//AudioFile')
                if not wav_name:
                    continue
                sounds.append(SoundLayer(
                    name=s.get('Name'),
                    wav_name=wav_name,
                    wav_path=self._resolve_wav(wav_name),
                    base_vol=float(_prop_text(s, 'Volume', 0.0)),
                    base_pitch=float(_prop_text(s, 'Pitch', 0.0)),
                    rtpcs=self._parse_rtpcs(s),
                ))
            containers[i] = EngineContainer(
                engine_idx=i,
                name=cname,
                base_vol=float(_prop_text(g, 'Volume', 0.0)),
                base_pitch=float(_prop_text(g, 'Pitch', 0.0)),
                rtpcs=self._parse_rtpcs(g),
                sounds=sounds,
            )
        return containers

    def read_wav(self, path: Path) -> np.ndarray:
        if path in self._wav_cache:
            return self._wav_cache[path]
        with wave.open(str(path), 'rb') as wf:
            sr = wf.getframerate()
            sw = wf.getsampwidth()
            ch = wf.getnchannels()
            n = wf.getnframes()
            if sr != FS or sw != 2 or ch != 1:
                raise ValueError(f'Expected 48kHz mono PCM16 for {path}, got {sr}Hz {ch}ch {sw*8}bit')
            pcm = np.frombuffer(wf.readframes(n), '<i2').astype(np.float64) / 32768.0
        self._wav_cache[path] = pcm
        return pcm

    def filter_rtpc(self, gp_name: str, raw_ctrl: np.ndarray, dt: float, steady_init: bool = True) -> np.ndarray:
        """Apply exact Wwise GameParameter clamping and RTPCRamping per control frame."""
        gp = self.game_params.get(gp_name)
        arr = np.asarray(raw_ctrl, dtype=np.float64)
        if gp is None:
            return arr.copy()
        clamped = np.clip(arr, gp.min_val, gp.max_val)
        if gp.ramping == 0 or len(clamped) <= 1:
            return clamped
        out = np.empty_like(clamped)
        cur = float(clamped[0] if steady_init else np.clip(gp.initial, gp.min_val, gp.max_val))
        out[0] = cur
        if gp.ramping == 2:
            # Wwise "Filtering over time": 1st-order asymmetric exponential smoothing,
            # reaching 99.5% of step change in FilterTimeUp / FilterTimeDown seconds.
            a_up = math.exp(-LN_005 * dt / gp.filter_up) if gp.filter_up > 0.0 else 0.0
            a_dn = math.exp(-LN_005 * dt / gp.filter_down) if gp.filter_down > 0.0 else 0.0
            for k in range(1, len(clamped)):
                target = float(clamped[k])
                if target > cur:
                    cur = target + (cur - target) * a_up if a_up > 0.0 else target
                elif target < cur:
                    cur = target + (cur - target) * a_dn if a_dn > 0.0 else target
                out[k] = cur
            return out
        if gp.ramping == 1:
            # Wwise "Slew rate" linear ramping (units/sec).
            du = gp.slew_up * dt if gp.slew_up > 0.0 else float('inf')
            dd = gp.slew_down * dt if gp.slew_down > 0.0 else float('inf')
            for k in range(1, len(clamped)):
                target = float(clamped[k])
                diff = target - cur
                if diff > du:
                    cur += du
                elif diff < -dd:
                    cur -= dd
                else:
                    cur = target
                out[k] = cur
            return out
        raise ValueError(f'Unsupported RTPCRamping={gp.ramping} on {gp_name}')

    def _eval_curves(self, rtpcs: list[RtpcCurve], prop: str, vals: dict[str, np.ndarray], n_ctrl: int) -> np.ndarray:
        total = np.zeros(n_ctrl, dtype=np.float64)
        for c in rtpcs:
            if c.prop != prop:
                continue
            total += np.interp(vals[c.gp_name], c.xp, c.yp)
        return total

    def render_engine(
        self,
        engine_idx: int,
        rtpc_raw_ctrl: dict[str, np.ndarray],
        n_samples: int,
        ctrl_t: np.ndarray,
        apply_ramping: bool = True,
        return_filtered: bool = False,
    ):
        """Render one engine's BlendContainer output (unnormalized Wwise internal bus)."""
        cont = self.containers[engine_idx]
        n_ctrl = len(ctrl_t)
        dt = float(ctrl_t[1] - ctrl_t[0]) if n_ctrl > 1 else (CTRL_HOP / FS)

        # Collect only GPs actually referenced by this engine container & its children.
        needed_gps = {c.gp_name for c in cont.rtpcs}
        for s in cont.sounds:
            for c in s.rtpcs:
                needed_gps.add(c.gp_name)

        vals = {}
        for gp_name in needed_gps:
            raw = np.broadcast_to(np.asarray(rtpc_raw_ctrl[gp_name], dtype=np.float64), (n_ctrl,))
            vals[gp_name] = self.filter_rtpc(gp_name, raw, dt) if apply_ramping else raw.copy()

        c_vol = cont.base_vol + self._eval_curves(cont.rtpcs, 'Volume', vals, n_ctrl)
        c_pitch = cont.base_pitch + self._eval_curves(cont.rtpcs, 'Pitch', vals, n_ctrl)

        sample_t = np.arange(n_samples, dtype=np.float64) / FS
        eng_offset = ENGINE_PHASE_OFFSET[engine_idx]
        out = np.zeros(n_samples, dtype=np.float64)

        for s in cont.sounds:
            vol_db = c_vol + s.base_vol + self._eval_curves(s.rtpcs, 'Volume', vals, n_ctrl)
            if float(np.max(vol_db)) <= -120.0:
                continue
            pitch_cents = c_pitch + s.base_pitch + self._eval_curves(s.rtpcs, 'Pitch', vals, n_ctrl)

            gain_ctrl = np.where(vol_db <= -190.0, 0.0, 10.0 ** (vol_db / 20.0))
            speed_ctrl = 2.0 ** (pitch_cents / 1200.0)

            gain = np.interp(sample_t, ctrl_t, gain_ctrl)
            speed = np.interp(sample_t, ctrl_t, speed_ctrl)

            pcm = self.read_wav(s.wav_path)
            L = len(pcm)
            phase = (eng_offset + np.cumsum(speed)) % L
            j = phase.astype(np.int64)
            x = phase - j
            # 4-point Catmull-Rom cubic periodic interpolation for clean tonal pitch-shifting.
            a = pcm[(j - 1) % L]
            b = pcm[j]
            c = pcm[(j + 1) % L]
            d = pcm[(j + 2) % L]
            y = b + 0.5 * x * (c - a + x * (2.0 * a - 5.0 * b + 4.0 * c - d + x * (3.0 * (b - c) + d - a)))
            out += y * gain

        if return_filtered:
            return out, vals
        return out

    def render_all_engines(
        self,
        rtpc_raw_ctrl: dict[str, np.ndarray],
        n_samples: int,
        ctrl_t: np.ndarray,
        apply_ramping: bool = True,
        return_filtered: bool = False,
    ):
        engines = {}
        filtered_all = {}
        for i in (1, 2, 3):
            res = self.render_engine(i, rtpc_raw_ctrl, n_samples, ctrl_t,
                                     apply_ramping=apply_ramping, return_filtered=return_filtered)
            if return_filtered:
                engines[i], filt = res
                filtered_all.update(filt)
            else:
                engines[i] = res
        if return_filtered:
            return engines, filtered_all
        return engines


def make_ctrl_grid(duration_s: float):
    n_samples = int(round(duration_s * FS))
    n_ctrl = int(math.ceil(n_samples / CTRL_HOP)) + 1
    ctrl_t = np.arange(n_ctrl, dtype=np.float64) * (CTRL_HOP / FS)
    return n_samples, ctrl_t


def make_rtpc_dict(n2_map: dict[int, np.ndarray], n1_map: dict[int, np.ndarray], n_ctrl: int):
    d = {'D30KU_T154SND_MASTER_CUT': np.full(n_ctrl, MASTER_CUT, dtype=np.float64)}
    for i in (1, 2, 3):
        d[f'SIMVAR_TURB_ENG_N2_{i}'] = np.broadcast_to(np.asarray(n2_map[i], dtype=np.float64), (n_ctrl,))
        d[f'SIMVAR_TURB_ENG_N1_{i}'] = np.broadcast_to(np.asarray(n1_map[i], dtype=np.float64), (n_ctrl,))
        d[f'D30KU_T154SND_E{i}_INT_G'] = np.full(n_ctrl, INT_G, dtype=np.float64)
    return d


def fade_edges(stereo: np.ndarray, fade_s: float = 0.18) -> np.ndarray:
    t = np.arange(len(stereo), dtype=np.float64) / FS
    fade = np.sin(np.minimum(1.0, np.minimum(t, t[-1] - t) / fade_s) * (math.pi / 2.0)) ** 2
    return stereo * fade[:, None]


def measure_lufs(stereo: np.ndarray) -> float:
    proc = subprocess.run(
        ['ffmpeg', '-hide_banner', '-nostats', '-f', 'f32le', '-ar', str(FS),
         '-ac', '2', '-i', '-', '-af', 'ebur128', '-f', 'null', '-'],
        input=np.ascontiguousarray(stereo, dtype='<f4').tobytes(),
        capture_output=True,
        check=True,
    )
    matches = re.findall(rb'I:\s+(-?[0-9.]+) LUFS', proc.stderr)
    if not matches:
        raise RuntimeError(f'Failed to parse LUFS from ffmpeg output:\n{proc.stderr.decode(errors="replace")}')
    return float(matches[-1])


def save_stereo_wav(path: Path, stereo: np.ndarray) -> dict:
    assert stereo.ndim == 2 and stereo.shape[1] == 2
    assert np.isfinite(stereo).all(), f'Non-finite samples in {path.name}'
    pk = float(np.max(np.abs(stereo)))
    assert pk <= 10.0 ** (-1.49 / 20.0), f'Peak {db(pk):.2f} dBFS exceeds -1.5 dBFS ceiling in {path.name}'
    pcm = np.rint(stereo * 32768.0).astype('<i2')
    path.parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(path, FS, pcm)
    sr, chk = wavfile.read(path)
    assert sr == FS and chk.dtype == np.int16 and np.array_equal(chk, pcm)
    decoded = chk.astype(np.float64) / 32768.0
    lufs = measure_lufs(decoded)
    return dict(
        path=str(path),
        duration_s=round(len(decoded) / FS, 3),
        lufs=round(lufs, 2),
        peak_dbfs=round(peak_db(decoded), 2),
        rms_dbfs=round(rms_db(decoded), 2),
    )


def smooth_ramp_trajectory(t: np.ndarray, t0: float, t1: float, v0: float, v1: float) -> np.ndarray:
    u = np.clip((t - t0) / (t1 - t0), 0.0, 1.0)
    # Smooth S-curve (cubic Hermite) for natural lever advance.
    s = u * u * (3.0 - 2.0 * u)
    return v0 + (v1 - v0) * s


def build_async_trajectories(ctrl_t: np.ndarray):
    """Realistic 26 s 3-engine Tu-154M asynchronous run-up, thrust trim & takeoff."""
    # E1: lags slightly behind E3, holds ~53% N1 during E3 trim, then nudges up and climbs to 98.2% N1
    e1_t = [0.0, 2.0, 3.2, 6.0, 9.0, 11.5, 13.5, 15.0, 18.0, 21.0, 23.0, 24.5, 26.0]
    e1_n2 = [60.0, 60.0, 62.5, 73.5, 81.2, 81.5, 84.5, 86.0, 93.0, 98.8, 99.1, 98.9, 99.2]
    e1_n1 = [23.6, 23.6, 26.0, 40.0, 53.0, 53.5, 60.0, 63.0, 79.5, 97.6, 98.3, 97.9, 98.2]

    # E2 (center S-duct): intermediate lead, holds ~59% N1, leads final climb to 100.0% N1
    e2_t = [0.0, 2.0, 2.8, 5.5, 8.8, 11.5, 14.0, 16.5, 19.5, 21.2, 23.0, 24.5, 26.0]
    e2_n2 = [59.9, 59.9, 63.0, 75.0, 83.8, 84.0, 84.2, 90.0, 97.5, 100.0, 100.0, 99.8, 100.0]
    e2_n1 = [23.5, 23.5, 26.8, 42.2, 58.6, 59.0, 59.4, 72.5, 93.2, 100.0, 100.0, 99.6, 100.0]

    # E3: advances ~1.2 s earlier to ~70% N1, trims back sharply (~22% N1 drop!) crossing E2 & E1,
    # then climbs back up to 96.8% N1 so all 3 engines beat organically at takeoff.
    e3_t = [0.0, 1.8, 2.4, 5.0, 8.2, 9.4, 11.4, 12.6, 14.2, 16.8, 19.8, 21.8, 23.5, 24.8, 26.0]
    e3_n2 = [60.1, 60.1, 65.0, 79.5, 88.2, 88.5, 79.2, 78.6, 83.2, 88.5, 95.5, 98.3, 98.6, 98.3, 98.5]
    e3_n1 = [23.7, 23.7, 29.0, 49.5, 69.5, 70.0, 48.0, 47.0, 57.5, 69.5, 87.0, 96.4, 97.0, 96.5, 96.8]

    n2_map = {
        1: PchipInterpolator(e1_t, e1_n2)(ctrl_t),
        2: PchipInterpolator(e2_t, e2_n2)(ctrl_t),
        3: PchipInterpolator(e3_t, e3_n2)(ctrl_t),
    }
    n1_map = {
        1: PchipInterpolator(e1_t, e1_n1)(ctrl_t),
        2: PchipInterpolator(e2_t, e2_n1)(ctrl_t),
        3: PchipInterpolator(e3_t, e3_n1)(ctrl_t),
    }
    return n2_map, n1_map


def compute_static_sweep(proj: WwiseProject, n2_grid: np.ndarray, slice_s: float = 0.40):
    """Measure steady-state unnormalized RMS (dBFS) across N2_grid for E1, E2, E3 & 3-eng sum."""
    n_samples, ctrl_t = make_ctrl_grid(slice_s)
    n_ctrl = len(ctrl_t)
    res = {1: [], 2: [], 3: [], 'sum3': []}
    for n2_val in n2_grid:
        n1_val = n2_to_n1(n2_val)
        rtpc = make_rtpc_dict({1: n2_val, 2: n2_val, 3: n2_val}, {1: n1_val, 2: n1_val, 3: n1_val}, n_ctrl)
        engs = proj.render_all_engines(rtpc, n_samples, ctrl_t, apply_ramping=False)
        for i in (1, 2, 3):
            res[i].append(rms_db(engs[i]))
        stereo = mix_stereo(engs)
        # Stereo equal-power total power = L^2 + R^2 = 2 * mean(stereo^2); report per-channel RMS
        # AND consistent mono-equivalent RMS (here stereo RMS = mean across L/R).
        res['sum3'].append(rms_db(engs[1] + engs[2] + engs[3]))
    return {k: np.array(v, dtype=np.float64) for k, v in res.items()}


def run_metrics(v4: WwiseProject, cand: WwiseProject):
    """Run all objective numeric verification metrics."""
    # 1. High-precision 4s idle check at exact N2=60.0%, N1=23.6%
    n_idle, ct_idle = make_ctrl_grid(4.0)
    rtpc_idle = make_rtpc_dict({1: 60.0, 2: 60.0, 3: 60.0}, {1: 23.6, 2: 23.6, 3: 23.6}, len(ct_idle))
    v4_idle_e = v4.render_all_engines(rtpc_idle, n_idle, ct_idle, apply_ramping=False)
    ca_idle_e = cand.render_all_engines(rtpc_idle, n_idle, ct_idle, apply_ramping=False)

    idle_match = {}
    for i in (1, 2, 3):
        v_db = rms_db(v4_idle_e[i])
        c_db = rms_db(ca_idle_e[i])
        idle_match[f'E{i}'] = dict(v4_dbfs=round(v_db, 3), cand_dbfs=round(c_db, 3), delta_db=round(c_db - v_db, 3))
    v_sum = rms_db(v4_idle_e[1] + v4_idle_e[2] + v4_idle_e[3])
    c_sum = rms_db(ca_idle_e[1] + ca_idle_e[2] + ca_idle_e[3])
    idle_match['sum3'] = dict(v4_dbfs=round(v_sum, 3), cand_dbfs=round(c_sum, 3), delta_db=round(c_sum - v_sum, 3))

    # 2. Dense static RMS sweep N2 = 58.0 .. 100.0% (step 0.5%)
    n2_grid = np.round(np.arange(58.0, 100.01, 0.5), 2)
    v4_sweep = compute_static_sweep(v4, n2_grid)
    ca_sweep = compute_static_sweep(cand, n2_grid)

    idx_60 = int(np.argmin(np.abs(n2_grid - 60.0)))
    mask_acc = n2_grid >= 60.6

    def sweep_stats(sw, idle_ref_map):
        out = {}
        for key in (1, 2, 3, 'sum3'):
            label = f'E{key}' if isinstance(key, int) else 'sum3'
            idle_ref = idle_ref_map[label]
            acc_vals = sw[key][mask_acc]
            acc_n2 = n2_grid[mask_acc]
            min_idx = int(np.argmin(acc_vals))
            min_val = float(acc_vals[min_idx])
            min_n2 = float(acc_n2[min_idx])
            dip = max(0.0, idle_ref - min_val)
            # Local non-monotonic drop: max drop below running maximum across N2 >= 60.6
            run_max = np.maximum.accumulate(acc_vals)
            max_local_drop = float(np.max(run_max - acc_vals))
            takeoff_val = float(acc_vals[-1])
            out[label] = dict(
                idle_dbfs=round(idle_ref, 2),
                min_acc_dbfs=round(min_val, 2),
                min_acc_n2=min_n2,
                dip_below_idle_db=round(dip, 2),
                max_local_drop_db=round(max_local_drop, 2),
                takeoff_dbfs=round(takeoff_val, 2),
                rise_idle_to_to_db=round(takeoff_val - idle_ref, 2),
            )
        return out

    v4_stats = sweep_stats(v4_sweep, {k: v['v4_dbfs'] for k, v in idle_match.items()})
    ca_stats = sweep_stats(ca_sweep, {k: v['cand_dbfs'] for k, v in idle_match.items()})

    # 3. Takeoff 3-engine unnormalized internal RMS & peak dBFS (4s steady N2=N1=100%)
    n_to, ct_to = make_ctrl_grid(4.0)
    rtpc_to = make_rtpc_dict({1: 100.0, 2: 100.0, 3: 100.0}, {1: 100.0, 2: 100.0, 3: 100.0}, len(ct_to))
    ca_to_e = cand.render_all_engines(rtpc_to, n_to, ct_to, apply_ramping=False)
    to_mono_sum = ca_to_e[1] + ca_to_e[2] + ca_to_e[3]
    to_stereo = mix_stereo(ca_to_e)

    # S-duct high-band check (1.5-5 kHz) at takeoff: E2 vs mean(E1, E3)
    def band_db(x, f0, f1):
        f, pxx = signal.welch(x, FS, nperseg=8192)
        return float(10.0 * np.log10(np.maximum(1e-20, pxx[(f >= f0) & (f <= f1)].sum())))

    b_e1 = band_db(ca_to_e[1], 1500, 5000)
    b_e2 = band_db(ca_to_e[2], 1500, 5000)
    b_e3 = band_db(ca_to_e[3], 1500, 5000)
    takeoff_headroom = dict(
        mono_sum_rms_dbfs=round(rms_db(to_mono_sum), 2),
        mono_sum_peak_dbfs=round(peak_db(to_mono_sum), 2),
        stereo_rms_dbfs=round(rms_db(to_stereo), 2),
        stereo_peak_dbfs=round(peak_db(to_stereo), 2),
        e2_sduct_1p5_5khz_vs_e1e3_db=round(b_e2 - 0.5 * (b_e1 + b_e3), 2),
    )

    # 4. Per-engine independence test (2s, changing E3 must cause exact 0.000000 diff in E1 & E2)
    n_ind, ct_ind = make_ctrl_grid(2.0)
    e3_ramp_n2 = smooth_ramp_trajectory(ct_ind, 0.2, 1.8, 60.0, 100.0)
    e3_ramp_n1 = smooth_ramp_trajectory(ct_ind, 0.2, 1.8, 23.6, 100.0)
    rtpc_a = make_rtpc_dict({1: 60.0, 2: 80.0, 3: 60.0}, {1: 23.6, 2: 50.0, 3: 23.6}, len(ct_ind))
    rtpc_b = make_rtpc_dict({1: 60.0, 2: 80.0, 3: e3_ramp_n2}, {1: 23.6, 2: 50.0, 3: e3_ramp_n1}, len(ct_ind))
    out_a = cand.render_all_engines(rtpc_a, n_ind, ct_ind, apply_ramping=True)
    out_b = cand.render_all_engines(rtpc_b, n_ind, ct_ind, apply_ramping=True)
    independence = dict(
        e1_max_abs_diff=float(np.max(np.abs(out_a[1] - out_b[1]))),
        e2_max_abs_diff=float(np.max(np.abs(out_a[2] - out_b[2]))),
        e3_rms_diff_dbfs=round(rms_db(out_b[3] - out_a[3]), 2),
    )

    return dict(
        n2_grid=n2_grid,
        v4_sweep=v4_sweep,
        ca_sweep=ca_sweep,
        idle_match=idle_match,
        v4_stats=v4_stats,
        ca_stats=ca_stats,
        takeoff_headroom=takeoff_headroom,
        independence=independence,
    )


def render_audition_wavs(v4: WwiseProject, cand: WwiseProject, out_dir: Path):
    """Render all 3 audition WAVs and return audio/trajectory data for plotting & stats."""
    wav_stats = {}

    # 1. ACCEL-02-sweep-AB.wav: 3-engine smooth ramp N2 59.9->100% (V4 vs ACCEL-02)
    n_sw, ct_sw = make_ctrl_grid(18.0)
    n2_sw = smooth_ramp_trajectory(ct_sw, 2.0, 15.0, 59.9, 100.0)
    n1_sw = n2_to_n1(n2_sw)
    rtpc_sw = make_rtpc_dict({1: n2_sw, 2: n2_sw, 3: n2_sw}, {1: n1_sw, 2: n1_sw, 3: n1_sw}, len(ct_sw))
    st_v4 = fade_edges(mix_stereo(v4.render_all_engines(rtpc_sw, n_sw, ct_sw, apply_ramping=True)))
    st_ca = fade_edges(mix_stereo(cand.render_all_engines(rtpc_sw, n_sw, ct_sw, apply_ramping=True)))

    lufs_v4 = measure_lufs(st_v4)
    lufs_ca = measure_lufs(st_ca)
    st_v4_m = st_v4 * (10.0 ** ((TARGET_LUFS - lufs_v4) / 20.0))
    st_ca_m = st_ca * (10.0 ** ((TARGET_LUFS - lufs_ca) / 20.0))
    ab = np.concatenate([st_v4_m, np.zeros((FS, 2), dtype=np.float64), st_ca_m], axis=0)
    ab_scale = min(1.0, PEAK_CEIL / float(np.max(np.abs(ab))))
    ab *= ab_scale
    st_ab = save_stereo_wav(out_dir / 'ACCEL-02-sweep-AB.wav', ab)
    st_ab['v4_part_lufs'] = round(measure_lufs(st_v4_m * ab_scale), 2)
    st_ab['cand_part_lufs'] = round(measure_lufs(st_ca_m * ab_scale), 2)
    wav_stats['ACCEL-02-sweep-AB.wav'] = st_ab

    # 2. ACCEL-02-async-3eng.wav: 26 s realistic 3-engine asynchronous run-up & thrust trim
    n_as, ct_as = make_ctrl_grid(26.0)
    n2_as, n1_as = build_async_trajectories(ct_as)
    rtpc_as = make_rtpc_dict(n2_as, n1_as, len(ct_as))
    engs_as, filt_as = cand.render_all_engines(rtpc_as, n_as, ct_as, apply_ramping=True, return_filtered=True)
    st_as = fade_edges(mix_stereo(engs_as))
    lufs_as = measure_lufs(st_as)
    gain_as = min(10.0 ** ((TARGET_LUFS - lufs_as) / 20.0), PEAK_CEIL / float(np.max(np.abs(st_as))))
    st_as_out = st_as * gain_as
    wav_stats['ACCEL-02-async-3eng.wav'] = save_stereo_wav(out_dir / 'ACCEL-02-async-3eng.wav', st_as_out)

    # 3. ACCEL-02-engines-E1-E2-E3.wav: Solo E1, E2 (S-duct), E3 accelerations with single common gain
    n_so, ct_so = make_ctrl_grid(12.0)
    n2_so = smooth_ramp_trajectory(ct_so, 1.5, 10.0, 59.9, 100.0)
    n1_so = n2_to_n1(n2_so)
    rtpc_so = make_rtpc_dict({1: n2_so, 2: n2_so, 3: n2_so}, {1: n1_so, 2: n1_so, 3: n1_so}, len(ct_so))
    solo_clips = []
    for i in (1, 2, 3):
        mono = cand.render_engine(i, rtpc_so, n_so, ct_so, apply_ramping=True)
        solo_clips.append(fade_edges(mix_stereo({i: mono})))
    concat_solo = np.concatenate(
        [solo_clips[0], np.zeros((FS, 2)), solo_clips[1], np.zeros((FS, 2)), solo_clips[2]],
        axis=0,
    )
    # Match integrated loudness across the non-silent concatenated clips using ONE common gain
    # so E2's S-duct attenuation relative to E1 and E3 is faithfully preserved!
    lufs_so = measure_lufs(np.concatenate(solo_clips, axis=0))
    gain_so = min(10.0 ** ((TARGET_LUFS - lufs_so) / 20.0), PEAK_CEIL / float(np.max(np.abs(concat_solo))))
    concat_solo *= gain_so
    st_so = save_stereo_wav(out_dir / 'ACCEL-02-engines-E1-E2-E3.wav', concat_solo)
    st_so['e1_lufs'] = round(measure_lufs(solo_clips[0] * gain_so), 2)
    st_so['e2_lufs'] = round(measure_lufs(solo_clips[1] * gain_so), 2)
    st_so['e3_lufs'] = round(measure_lufs(solo_clips[2] * gain_so), 2)
    wav_stats['ACCEL-02-engines-E1-E2-E3.wav'] = st_so

    async_data = dict(
        audio=st_as_out,
        ctrl_t=ct_as,
        n2_map=n2_as,
        n1_raw=n1_as,
        n1_filt={i: filt_as.get(f'SIMVAR_TURB_ENG_N1_{i}', n1_as[i]) for i in (1, 2, 3)},
    )
    return wav_stats, async_data


def plot_diagnostics(cand: WwiseProject, metrics: dict, async_data: dict, out_path: Path):
    """Generate clean dark-theme 3-panel Russian diagnostic figure matching ACCEL-01.png."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.gridspec import GridSpec
    from matplotlib.ticker import MultipleLocator

    bg_fig = '#101928'
    bg_ax = '#131f33'
    fg_sub = '#c4d7e5'
    fg_tick = '#bed4e5'
    grid_col = '#263854'
    colors = {1: '#38bdf8', 2: '#fbbf24', 3: '#fb7185'}

    fig = plt.figure(figsize=(13.5, 10.6), facecolor=bg_fig)
    gs = GridSpec(3, 1, figure=fig, height_ratios=[1.12, 1.15, 0.92],
                  left=0.075, right=0.97, top=0.885, bottom=0.065, hspace=0.34)

    # Extract FilterTimeUp/Down for subtitle & Panel 3 annotation
    gp1 = cand.game_params.get('SIMVAR_TURB_ENG_N1_1')
    ramp_txt = (
        f'RTPCRamping={gp1.ramping} (вверх {gp1.filter_up:.2f} с / вниз {gp1.filter_down:.2f} с)'
        if gp1 and gp1.ramping == 2 else 'без сглаживания N1'
    )

    fig.text(0.075, 0.955, 'Ту-154М   /   ACCEL-02: независимый разгон Д-30КУ в кабине',
             fontsize=17, color='white', weight='bold')
    fig.text(0.075, 0.922,
             f'Сравнение V4 (Long2x) и ACCEL-02  •  Wwise RTPC (int_G = {INT_G:.2f}, {ramp_txt})  •  Место БИ',
             fontsize=10.5, color=fg_sub)

    # --- Panel 1: Total cockpit RMS (dBFS) vs N2 (58..100%) ---
    ax1 = fig.add_subplot(gs[0])
    ax1.set_facecolor(bg_ax)
    n2 = metrics['n2_grid']
    v4s = metrics['v4_sweep']
    cas = metrics['ca_sweep']

    for i, lbl in [(1, 'Дв. 1 (лев.)'), (2, 'Дв. 2 (S-канал)'), (3, 'Дв. 3 (прав.)')]:
        ax1.plot(n2, v4s[i], ls='--', lw=1.35, color=colors[i], alpha=0.58, label=f'V4 {lbl}')
        ax1.plot(n2, cas[i], ls='-', lw=2.15, color=colors[i], alpha=0.96, label=f'ACCEL-02 {lbl}')

    ax1.plot(n2, v4s['sum3'], ls='--', lw=1.5, color='#e2e8f0', alpha=0.55, label='V4 сумма 3 дв.')
    ax1.plot(n2, cas['sum3'], ls='-', lw=2.4, color='#ffffff', alpha=0.95, label='ACCEL-02 сумма 3 дв.')

    ax1.axvline(60.6, color='#94a3b8', lw=1.0, ls=':', alpha=0.8)
    # Clamp bottom at -46 dBFS so E2 V4's extreme -76 dBFS dropout doesn't squash the scale.
    y_min = max(-46.0, min(float(np.min(v4s[1])), float(np.min(v4s[3])), float(np.min(cas[2]))) - 4.0)
    y_max = max(float(np.max(cas['sum3'])), float(np.max(v4s['sum3']))) + 5.5
    ax1.set_xlim(58.0, 100.0)
    ax1.set_ylim(y_min, y_max)

    ax1.text(60.95, y_max - 1.0, 'МГ 60.6% (стык Long2x)', color='#cbd5e1', fontsize=8.8, va='top')

    # Note if V4 E2 drops below y_min
    v4_e2_min = float(np.min(v4s[2]))
    if v4_e2_min < y_min:
        e2_min_x = float(n2[int(np.argmin(v4s[2]))])
        ax1.text(e2_min_x + 0.6, y_min + 1.0, f'↓ V4 Дв. 2 до {v4_e2_min:.0f} dBFS',
                 color='#fbbf24', fontsize=8.0, alpha=0.85, va='bottom')

    # Annotate V4 dip dynamically (E1 / sum3)
    v4_e1_dip = metrics['v4_stats']['E1']
    ca_e1_st = metrics['ca_stats']['E1']
    if v4_e1_dip['dip_below_idle_db'] > 3.0:
        dip_x = v4_e1_dip['min_acc_n2']
        dip_y = max(y_min + 2.0, v4_e1_dip['min_acc_dbfs'])
        ax1.annotate(
            f"Провал V4 (Дв. 1): −{v4_e1_dip['dip_below_idle_db']:.1f} дБ\n(N2 = {dip_x:.1f}%)",
            xy=(dip_x, dip_y),
            xytext=(min(dip_x + 6.5, 76.0), min(dip_y + 5.0, y_max - 12.0)),
            color='#fda4af',
            fontsize=8.6,
            weight='bold',
            arrowprops=dict(arrowstyle='->', color='#fda4af', lw=1.1, connectionstyle='arc3,rad=-0.12'),
            bbox=dict(boxstyle='round,pad=0.3', fc='#1e293b', ec='#fb7185', lw=0.8, alpha=0.92),
        )

    delta_e1 = metrics['idle_match']['E1']['delta_db']
    if abs(delta_e1) < 0.005:
        delta_e1 = 0.0
    ax1.set_title('1. Уровень в кабине (внутр. шина Wwise, dBFS) от N2',
                  loc='left', color='white', fontsize=11.5, pad=8)
    ax1.set_title(
        f"ACCEL-02 (Дв. 1): провал {ca_e1_st['dip_below_idle_db']:.2f} дБ  •  "
        f"рост МГ→Взл. {ca_e1_st['rise_idle_to_to_db']:+.1f} дБ  •  стык МГ Δ={delta_e1:+.2f} дБ",
        loc='right', color='#6ee7b7', fontsize=9.2, pad=8,
    )
    ax1.set_xlabel('Обороты КВД N2, %', color=fg_tick, fontsize=9.5, labelpad=4)
    ax1.set_ylabel('RMS, dBFS', color=fg_tick, fontsize=9.5)
    ax1.xaxis.set_major_locator(MultipleLocator(4))
    ax1.yaxis.set_major_locator(MultipleLocator(6))
    ax1.grid(True, color=grid_col, ls='--', lw=0.7, alpha=0.6)
    ax1.tick_params(colors=fg_tick, labelsize=9, length=0, pad=5)
    for sp in ax1.spines.values():
        sp.set_visible(False)
    leg1 = ax1.legend(loc='lower right', ncol=2, fontsize=7.9, frameon=True,
                      facecolor='#0f172a', edgecolor='#334155', labelcolor='#e2e8f0',
                      columnspacing=1.1, handlelength=2.0)
    leg1.get_frame().set_alpha(0.92)

    # --- Panel 2: Spectrogram (500-5000 Hz) of ACCEL-02-async-3eng.wav ---
    ax2 = fig.add_subplot(gs[1])
    y_mono = async_data['audio'].mean(axis=1)
    y_norm = y_mono / max(1e-12, float(np.sqrt(np.mean(y_mono ** 2))))
    f, t_stft, z = signal.stft(y_norm, FS, nperseg=6144, noverlap=6144 - 960)
    sel = (f >= 500.0) & (f <= 5000.0)
    spec_db = 20.0 * np.log10(np.abs(z[sel]) + 1e-10)
    vmax = float(np.percentile(spec_db, 99.7))
    vmax = max(-24.0, min(-16.0, vmax + 2.0))
    vmin = vmax - 36.0

    dur = len(y_mono) / FS
    ax2.imshow(spec_db, aspect='auto', origin='lower',
               extent=[0.0, dur, 0.5, 5.0], cmap='inferno', vmin=vmin, vmax=vmax)
    ax2.set_title('2. Спектрограмма ACCEL-02-async-3eng.wav (500–5000 Гц): три независимые линии и биения',
                  loc='left', color='white', fontsize=11.5, pad=8)
    ax2.set_ylabel('кГц', rotation=0, labelpad=18, color=fg_tick, fontsize=9.5)
    ax2.xaxis.set_major_locator(MultipleLocator(2))
    ax2.yaxis.set_major_locator(MultipleLocator(1))
    ax2.tick_params(colors=fg_tick, labelsize=9, length=0, pad=5)
    for sp in ax2.spines.values():
        sp.set_visible(False)

    phase_marks = [(2.0, 'Разгон E3'), (9.4, 'Тримм / сброс E3'), (14.5, 'Вывод на взлётный'), (21.5, 'Биения на взлётном')]
    for sec, txt in phase_marks:
        ax2.axvline(sec, color='white', lw=0.85, ls='--', alpha=0.55)
        ax2.text(sec + 0.18, 4.78, txt, color='#f8fafc', fontsize=8.3, va='top',
                 bbox=dict(boxstyle='round,pad=0.18', fc='#0f172a', ec='none', alpha=0.62))

    # --- Panel 3: N1 (raw vs Wwise filtered) and N2 trajectories ---
    ax3 = fig.add_subplot(gs[2], sharex=ax2)
    ax3.set_facecolor(bg_ax)
    ct = async_data['ctrl_t']

    for i in (1, 2, 3):
        ax3.plot(ct, async_data['n1_raw'][i], ls=':', lw=1.45, color=colors[i], alpha=0.72,
                 label=f'E{i} N1 исх.')
        ax3.plot(ct, async_data['n1_filt'][i], ls='-', lw=2.15, color=colors[i], alpha=0.98,
                 label=f'E{i} N1 сгл. (Wwise)')
        ax3.plot(ct, async_data['n2_map'][i], ls='-.', lw=1.05, color=colors[i], alpha=0.45,
                 label=f'E{i} N2')

    for sec, _ in phase_marks:
        ax3.axvline(sec, color='#94a3b8', lw=0.8, ls='--', alpha=0.45)

    # Highlight maximum lag on E3 during rapid thrust trim
    lag_e3 = async_data['n1_filt'][3] - async_data['n1_raw'][3]
    k_lag = int(np.argmax(np.abs(lag_e3)))
    if abs(lag_e3[k_lag]) >= 0.3:
        t_lag = float(ct[k_lag])
        y_lag = float(async_data['n1_filt'][3][k_lag])
        ax3.annotate(
            f"Инерция E3: {lag_e3[k_lag]:+.1f}% N1",
            xy=(t_lag, y_lag),
            xytext=(min(t_lag + 1.3, 18.0), min(y_lag + 16.0, 95.0)),
            color='#fda4af',
            fontsize=8.5,
            weight='bold',
            arrowprops=dict(arrowstyle='->', color='#fda4af', lw=1.0),
            bbox=dict(boxstyle='round,pad=0.25', fc='#1e293b', ec='#fb7185', lw=0.8, alpha=0.9),
        )

    ax3.set_title(f'3. Траектории N1 (исходные и после Wwise {ramp_txt}) и N2 для E1 / E2 / E3',
                  loc='left', color='white', fontsize=11.5, pad=8)
    ax3.set_xlabel('Время сценария, с', color=fg_tick, fontsize=9.5, labelpad=6)
    ax3.set_ylabel('Обороты, %', color=fg_tick, fontsize=9.5)
    ax3.set_xlim(0.0, dur)
    ax3.set_ylim(18.0, 106.0)
    ax3.yaxis.set_major_locator(MultipleLocator(20))
    ax3.grid(True, color=grid_col, ls='--', lw=0.7, alpha=0.6)
    ax3.tick_params(colors=fg_tick, labelsize=9, length=0, pad=5)
    for sp in ax3.spines.values():
        sp.set_visible(False)
    leg3 = ax3.legend(loc='lower right', ncol=3, fontsize=7.9, frameon=True,
                      facecolor='#0f172a', edgecolor='#334155', labelcolor='#e2e8f0',
                      columnspacing=1.0, handlelength=2.1)
    leg3.get_frame().set_alpha(0.92)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=135, facecolor=bg_fig)
    plt.close(fig)


def print_report(cand: WwiseProject, metrics: dict, wav_stats: dict):
    print('=' * 76)
    print(f'ACCEL-02 OFFLINE WWISE DIAGNOSTIC REPORT  |  candidate: {cand.proj_dir}')
    print('=' * 76)

    print('\n[1] Parsed GameParameter Ramping (candidate):')
    for name in sorted(cand.game_params):
        if 'N1' in name or 'N2' in name:
            gp = cand.game_params[name]
            print(f'  {name:24s} min={gp.min_val:5.1f} max={gp.max_val:5.1f} '
                  f'ramping={gp.ramping} up={gp.filter_up:.3f}s down={gp.filter_down:.3f}s')

    print('\n[2] Idle Level Match at N2 = 60.0%, N1 = 23.6% (target |delta| < 0.20 dB):')
    for k, v in metrics['idle_match'].items():
        flag = 'PASS' if abs(v['delta_db']) < 0.20 else 'FAIL'
        print(f"  {k:4s}  V4={v['v4_dbfs']:7.3f} dBFS  ACCEL-02={v['cand_dbfs']:7.3f} dBFS  "
              f"delta={v['delta_db']:+7.3f} dB  [{flag}]")

    print('\n[3] Acceleration Sweep N2 in [60.6, 100.0]% (V4 vs ACCEL-02):')
    for k in ('E1', 'E2', 'E3', 'sum3'):
        v = metrics['v4_stats'][k]
        c = metrics['ca_stats'][k]
        print(f"  {k:4s}  V4: min={v['min_acc_dbfs']:6.2f} dBFS @N2={v['min_acc_n2']:5.1f}% "
              f"(dip={v['dip_below_idle_db']:5.2f} dB, rise={v['rise_idle_to_to_db']:+5.2f} dB)")
        print(f"        A2: min={c['min_acc_dbfs']:6.2f} dBFS @N2={c['min_acc_n2']:5.1f}% "
              f"(dip={c['dip_below_idle_db']:5.2f} dB, local_drop={c['max_local_drop_db']:4.2f} dB, "
              f"TO={c['takeoff_dbfs']:6.2f} dBFS, rise={c['rise_idle_to_to_db']:+5.2f} dB)")

    th = metrics['takeoff_headroom']
    print('\n[4] Takeoff 3-Engine Unnormalized Internal Headroom (N2=N1=100%, int_G=0.76):')
    print(f"  Mono sum : RMS={th['mono_sum_rms_dbfs']:6.2f} dBFS, Peak={th['mono_sum_peak_dbfs']:6.2f} dBFS")
    print(f"  Stereo   : RMS={th['stereo_rms_dbfs']:6.2f} dBFS, Peak={th['stereo_peak_dbfs']:6.2f} dBFS")
    print(f"  E2 S-duct 1.5-5 kHz vs mean(E1,E3): {th['e2_sduct_1p5_5khz_vs_e1e3_db']:+.2f} dB")

    ind = metrics['independence']
    ind_ok = ind['e1_max_abs_diff'] == 0.0 and ind['e2_max_abs_diff'] == 0.0 and ind['e3_rms_diff_dbfs'] > -60.0
    print('\n[5] Per-Engine Independence Test (changing E3 N1/N2 idle -> takeoff):')
    print(f"  E1 max|diff| = {ind['e1_max_abs_diff']:.6f}  |  E2 max|diff| = {ind['e2_max_abs_diff']:.6f}  |  "
          f"E3 diff RMS = {ind['e3_rms_diff_dbfs']:.2f} dBFS  [{'PASS' if ind_ok else 'FAIL'}]")

    print('\n[6] Rendered Audition WAVs (48 kHz stereo PCM16):')
    for name, st in wav_stats.items():
        extra = ''
        if 'v4_part_lufs' in st:
            extra = f" | V4={st['v4_part_lufs']:.2f} LUFS, A2={st['cand_part_lufs']:.2f} LUFS"
        elif 'e1_lufs' in st:
            extra = f" | E1={st['e1_lufs']:.2f}, E2={st['e2_lufs']:.2f}, E3={st['e3_lufs']:.2f} LUFS"
        print(f"  {name:32s}  {st['duration_s']:5.1f}s  LUFS={st['lufs']:6.2f}  "
              f"Peak={st['peak_dbfs']:6.2f} dBFS{extra}")
    print('=' * 76)


def build_full_cycle_trajectories(ctrl_t: np.ndarray):
    """50 s full operational sequence from Flight Engineer seat:
      0.0-14.8 s: E1 solo startup ramp (N2 20% -> 50.5% cutting peak -> 60.0% idle, int_G=0.76)
     14.8-16.5 s: E2 & E3 join smoothly at idle (int_G 0 -> 0.76)
     16.5-18.5 s: All 3 engines steady at idle (N2=60.0%, N1=23.6%, int_G=0.76)
     18.5-36.5 s: Async 3-eng run-up, E3 mid-power trim (-18% N1), full takeoff (N2=N1=100%, int_G 0.76->1.00)
     36.5-39.0 s: Steady full takeoff hold (N2=100%, N1=100%, int_G=1.00)
     39.0-42.5 s: Rapid throttle pull-back takeoff -> idle (N1 100->23.6%, N2 100->60.0%, int_G 1.00->0.76)
     42.5-50.0 s: Settle into steady Long2x idle (N2=60.0%, N1=23.6%, int_G=0.76)
    """
    # Phase 1 + Phase 2 + Phase 3 piecewise trajectories via PCHIP
    e1_t = [0.0, 1.0, 5.0, 9.0, 12.5, 16.5, 18.5, 20.0, 23.0, 26.5, 29.0, 31.0, 34.0, 36.2, 39.0, 40.2, 41.6, 42.6, 46.0, 50.0]
    e1_n2 = [20.0, 20.0, 36.0, 50.5, 60.0, 60.0, 60.0, 63.0, 74.0, 81.2, 81.8, 84.8, 94.0, 100.0, 100.0, 87.0, 68.0, 60.0, 60.0, 60.0]
    e1_n1 = [0.0, 0.0, 7.0, 16.5, 23.6, 23.6, 23.6, 26.5, 40.5, 53.0, 54.0, 60.5, 82.0, 100.0, 100.0, 66.0, 32.0, 23.6, 23.6, 23.6]

    e2_t = [0.0, 14.8, 16.5, 18.5, 19.6, 22.8, 26.5, 29.0, 31.2, 34.0, 35.8, 39.0, 40.3, 41.8, 42.8, 46.0, 50.0]
    e2_n2 = [60.0, 60.0, 60.0, 60.0, 63.5, 76.0, 83.8, 84.0, 84.5, 95.0, 100.0, 100.0, 88.5, 69.0, 60.0, 60.0, 60.0]
    e2_n1 = [23.6, 23.6, 23.6, 23.6, 27.2, 43.5, 58.6, 59.0, 60.0, 85.0, 100.0, 100.0, 69.0, 33.5, 23.6, 23.6, 23.6]

    e3_t = [0.0, 14.8, 16.5, 18.5, 19.0, 22.0, 25.5, 26.5, 28.6, 30.0, 31.5, 34.2, 36.5, 39.0, 40.0, 41.4, 42.4, 46.0, 50.0]
    e3_n2 = [60.0, 60.0, 60.0, 60.0, 64.5, 79.5, 88.2, 88.5, 80.0, 79.5, 84.0, 93.5, 100.0, 100.0, 86.0, 67.5, 60.0, 60.0, 60.0]
    e3_n1 = [23.6, 23.6, 23.6, 23.6, 28.5, 49.5, 69.5, 70.0, 50.0, 49.0, 59.0, 81.0, 100.0, 100.0, 63.0, 31.0, 23.6, 23.6, 23.6]

    n2_map = {
        1: PchipInterpolator(e1_t, e1_n2)(ctrl_t),
        2: PchipInterpolator(e2_t, e2_n2)(ctrl_t),
        3: PchipInterpolator(e3_t, e3_n2)(ctrl_t),
    }
    n1_map = {
        1: PchipInterpolator(e1_t, e1_n1)(ctrl_t),
        2: PchipInterpolator(e2_t, e2_n1)(ctrl_t),
        3: PchipInterpolator(e3_t, e3_n1)(ctrl_t),
    }

    # Realistic in-sim int_G progression:
    # - E1 active at 0.76 throughout startup/idle, rising smoothly 0.76 -> 1.00 across N2 60.6 -> 100%.
    # - E2/E3 off (0.0) during E1 startup, smoothly joining at 14.8..16.3 s, then 0.76 -> 1.00 with N2.
    def _n2_to_intg(n2_arr):
        u = np.clip((n2_arr - 60.6) / (100.0 - 60.6), 0.0, 1.0)
        return 0.76 + 0.24 * u

    join_gate = smooth_ramp_trajectory(ctrl_t, 14.8, 16.3, 0.0, 1.0)
    intg_map = {
        1: _n2_to_intg(n2_map[1]),
        2: _n2_to_intg(n2_map[2]) * join_gate,
        3: _n2_to_intg(n2_map[3]) * join_gate,
    }
    return n2_map, n1_map, intg_map


def _band_rms_db(x: np.ndarray, f0: float, f1: float) -> float:
    f, pxx = signal.welch(x, FS, nperseg=min(8192, len(x)))
    sel = (f >= f0) & (f <= f1)
    return float(10.0 * np.log10(np.maximum(1e-20, pxx[sel].sum() * (f[1] - f[0]))))


def _short_time_rms_db(stereo: np.ndarray, win_s: float = 0.10, hop_s: float = 0.025):
    w = int(round(win_s * FS))
    h = int(round(hop_s * FS))
    pwr = np.mean(stereo ** 2, axis=1)
    # Cumulative sum for exact sliding-window RMS
    cs = np.concatenate(([0.0], np.cumsum(pwr)))
    starts = np.arange(0, len(pwr) - w + 1, h)
    means = (cs[starts + w] - cs[starts]) / w
    times = (starts + 0.5 * w) / FS
    return times, 10.0 * np.log10(np.maximum(1e-20, means))


def run_full_cycle(promoted_dir: Path, v4_archive_dir: Path | None, out_dir: Path):
    """Render ACCEL-02-full-cycle.wav directly from promoted Wwise03-R1B-Long2x and verify."""
    prom = WwiseProject(promoted_dir, fallback_sfx_dir=promoted_dir / 'Originals' / 'SFX', label='PROMOTED')
    v4_arch = None
    if v4_archive_dir is not None and (v4_archive_dir / 'Actor-Mixer Hierarchy').is_dir():
        v4_arch = WwiseProject(v4_archive_dir, fallback_sfx_dir=v4_archive_dir / 'Originals' / 'SFX', label='V4-GPUV4')
    else:
        try:
            v4_arch = WwiseProject.from_git_v4('3e3b200', promoted_dir / 'Originals' / 'SFX')
        except Exception:
            v4_arch = None

    n_fc, ct_fc = make_ctrl_grid(50.0)
    n2_fc, n1_fc, intg_fc = build_full_cycle_trajectories(ct_fc)
    rtpc_fc = {'D30KU_T154SND_MASTER_CUT': np.full(len(ct_fc), MASTER_CUT, dtype=np.float64)}
    for i in (1, 2, 3):
        rtpc_fc[f'SIMVAR_TURB_ENG_N2_{i}'] = n2_fc[i]
        rtpc_fc[f'SIMVAR_TURB_ENG_N1_{i}'] = n1_fc[i]
        rtpc_fc[f'D30KU_T154SND_E{i}_INT_G'] = intg_fc[i]

    engs_fc, filt_fc = prom.render_all_engines(rtpc_fc, n_fc, ct_fc, apply_ramping=True, return_filtered=True)
    raw_stereo = mix_stereo(engs_fc)

    # Master full-cycle WAV to -22 LUFS (peak <= -1.52 dBFS, smooth fade-in/out)
    faded = fade_edges(raw_stereo, fade_s=0.18)
    lufs_raw = measure_lufs(faded)
    gain = min(10.0 ** ((TARGET_LUFS - lufs_raw) / 20.0), PEAK_CEIL / float(np.max(np.abs(faded))))
    out_stereo = faded * gain
    wav_path = out_dir / 'ACCEL-02-full-cycle.wav'
    wav_info = save_stereo_wav(wav_path, out_stereo)
    wav_sha = hashlib.sha256(wav_path.read_bytes()).hexdigest()

    # 1. Startup preservation vs V4 archive (E1 solo N2=20%..60.0% ramp & N2=50.5% steady cutting peak)
    startup_end = int(round(14.5 * FS))
    startup_diff = None
    peak505_prom = peak505_v4 = None
    n_st, ct_st = make_ctrl_grid(4.0)
    rt_505 = make_rtpc_dict({1: 50.5, 2: 50.5, 3: 50.5}, {1: 16.5, 2: 16.5, 3: 16.5}, len(ct_st))
    e1_505_prom = prom.render_engine(1, rt_505, n_st, ct_st, apply_ramping=False)
    peak505_prom = (rms_db(e1_505_prom), _band_rms_db(e1_505_prom, 3200.0, 4800.0))
    if v4_arch is not None:
        # Render only the 0..14.5 s startup slice on V4 (where only preserved startup/idle WAVs are active)
        n_st_slice = startup_end
        n_ct_slice = int(math.ceil(n_st_slice / CTRL_HOP)) + 1
        ct_st_slice = ct_fc[:n_ct_slice]
        rtpc_st_slice = {k: v[:n_ct_slice] for k, v in rtpc_fc.items()}
        e1_fc_v4 = v4_arch.render_engine(1, rtpc_st_slice, n_st_slice, ct_st_slice, apply_ramping=True)
        startup_diff = float(np.max(np.abs(engs_fc[1][:startup_end] - e1_fc_v4)))
        e1_505_v4 = v4_arch.render_engine(1, rt_505, n_st, ct_st, apply_ramping=False)
        peak505_v4 = (rms_db(e1_505_v4), _band_rms_db(e1_505_v4, 3200.0, 4800.0))

    # 2. Idle -> Takeoff -> Idle symmetry & spool-down artifact checks (unnormalized raw_stereo)
    sl_pre_idle = raw_stereo[int(16.6 * FS):int(18.4 * FS)]
    sl_post_idle = raw_stereo[int(45.5 * FS):int(49.5 * FS)]
    pre_idle_rms = rms_db(sl_pre_idle)
    post_idle_rms = rms_db(sl_post_idle)
    band_deltas = {}
    for bname, (f0, f1) in [('20-250Hz', (20, 250)), ('250-1500Hz', (250, 1500)), ('1.5-5kHz', (1500, 5000))]:
        b_pre = _band_rms_db(sl_pre_idle.mean(axis=1), f0, f1)
        b_post = _band_rms_db(sl_post_idle.mean(axis=1), f0, f1)
        band_deltas[bname] = round(b_post - b_pre, 3)

    env_t, env_db = _short_time_rms_db(raw_stereo, win_s=0.50, hop_s=0.05)
    idle_settle_mask = (env_t >= 45.0) & (env_t <= 49.5)
    idle_env_min = float(np.min(env_db[idle_settle_mask]))
    acc_mask = (env_t >= 18.5) & (env_t <= 36.5)
    dec_mask = (env_t >= 39.0) & (env_t <= 45.0)
    acc_min_db = float(np.min(env_db[acc_mask]))
    acc_min_t = float(env_t[acc_mask][int(np.argmin(env_db[acc_mask]))])
    dec_min_db = float(np.min(env_db[dec_mask]))
    dec_min_t = float(env_t[dec_mask][int(np.argmin(env_db[dec_mask]))])

    # Click check during spool-down handoff (N2 68% -> 60.6%, t = 41.2..43.8 s) vs steady idle
    handoff_sl = raw_stereo[int(41.2 * FS):int(43.8 * FS)]
    idle_step_std = float(np.std(np.diff(sl_post_idle, axis=0)))
    handoff_max_step = float(np.max(np.abs(np.diff(handoff_sl, axis=0))))
    idle_max_step = float(np.max(np.abs(np.diff(sl_post_idle, axis=0))))

    # Double-peak check on spool-down handoff (3.2-4.8 kHz whine band in 200 ms windows over 41.0..44.0 s)
    sos_whine = signal.butter(4, [3200.0, 4800.0], btype='bandpass', fs=FS, output='sos')
    whine_mono = signal.sosfiltfilt(sos_whine, raw_stereo.mean(axis=1))
    wt, wdb = _short_time_rms_db(whine_mono[:, None], win_s=0.20, hop_s=0.05)
    whine_idle_db = float(np.mean(wdb[(wt >= 45.5) & (wt <= 49.0)]))
    whine_handoff_mask = (wt >= 41.2) & (wt <= 43.8)
    whine_handoff_max = float(np.max(wdb[whine_handoff_mask]))
    whine_handoff_t = float(wt[whine_handoff_mask][int(np.argmax(wdb[whine_handoff_mask]))])

    # 3. Spool-down & trim N1 inertia lag metrics
    lag_metrics = {}
    for i in (1, 2, 3):
        raw_n1 = n1_fc[i]
        flt_n1 = filt_fc[f'SIMVAR_TURB_ENG_N1_{i}']
        diff_n1 = flt_n1 - raw_n1
        climb_m = (ct_fc >= 18.5) & (ct_fc <= 36.5)
        dec_m = (ct_fc >= 39.0) & (ct_fc <= 44.5)
        # Positive diff_n1 = filtered lags above raw during deceleration; negative = lags below raw during climb
        max_up_lag = float(np.min(diff_n1[climb_m]))
        max_dn_lag = float(np.max(diff_n1[dec_m]))
        k_dn = int(np.argmax(diff_n1[dec_m]))
        t_dn = float(ct_fc[dec_m][k_dn])
        # Measure time lag crossing N1=60% during rapid pull-back (39.0..44.5 s)
        t_raw_60 = float(np.interp(60.0, raw_n1[dec_m][::-1], ct_fc[dec_m][::-1]))
        t_flt_60 = float(np.interp(60.0, flt_n1[dec_m][::-1], ct_fc[dec_m][::-1]))
        lag_metrics[f'E{i}'] = dict(
            climb_lag_n1=round(max_up_lag, 2),
            pulldown_lag_n1=round(max_dn_lag, 2),
            pulldown_lag_hz=round(max_dn_lag * (2315.0 - 859.0) / (100.0 - 23.6), 1),
            pulldown_peak_t=round(t_dn, 2),
            cross60_delay_ms=round((t_flt_60 - t_raw_60) * 1000.0, 1),
        )
    # E3 mid-power trim lag (26.5..31.0 s)
    trim_m = (ct_fc >= 26.5) & (ct_fc <= 31.0)
    e3_trim_lag = float(np.max((filt_fc['SIMVAR_TURB_ENG_N1_3'] - n1_fc[3])[trim_m]))

    # 4. Unnormalized 3-engine bus RMS & peak at takeoff (N2=N1=100%) for BOTH int_G=0.76 and int_G=1.00
    n_to, ct_to = make_ctrl_grid(4.0)
    bus_headroom = {}
    for ig in (0.76, 1.00):
        rt_to = {'D30KU_T154SND_MASTER_CUT': np.full(len(ct_to), MASTER_CUT, dtype=np.float64)}
        for i in (1, 2, 3):
            rt_to[f'SIMVAR_TURB_ENG_N2_{i}'] = np.full(len(ct_to), 100.0, dtype=np.float64)
            rt_to[f'SIMVAR_TURB_ENG_N1_{i}'] = np.full(len(ct_to), 100.0, dtype=np.float64)
            rt_to[f'D30KU_T154SND_E{i}_INT_G'] = np.full(len(ct_to), ig, dtype=np.float64)
        e_to = prom.render_all_engines(rt_to, n_to, ct_to, apply_ramping=False)
        st_to = mix_stereo(e_to)
        mo_to = e_to[1] + e_to[2] + e_to[3]
        bus_headroom[ig] = dict(
            e1=(round(rms_db(e_to[1]), 2), round(peak_db(e_to[1]), 2)),
            e2=(round(rms_db(e_to[2]), 2), round(peak_db(e_to[2]), 2)),
            e3=(round(rms_db(e_to[3]), 2), round(peak_db(e_to[3]), 2)),
            stereo=(round(rms_db(st_to), 2), round(peak_db(st_to), 2)),
            mono=(round(rms_db(mo_to), 2), round(peak_db(mo_to), 2)),
        )

    # Print full report
    print('=' * 78)
    print(f'ACCEL-02 FULL-CYCLE OFFLINE STRESS REPORT  |  promoted: {promoted_dir}')
    print('=' * 78)

    print('\n[1] E1 Startup Preservation vs V4 (N2 20% -> 50.5% cutting peak -> 60.0% idle, int_G=0.76):')
    print(f"  Promoted N2=50.5% cutting peak : RMS={peak505_prom[0]:6.2f} dBFS, 3.2-4.8kHz={peak505_prom[1]:6.2f} dBFS")
    if peak505_v4 is not None:
        print(f"  V4 GPUV4 N2=50.5% cutting peak : RMS={peak505_v4[0]:6.2f} dBFS, 3.2-4.8kHz={peak505_v4[1]:6.2f} dBFS")
        print(f"  Delta @50.5% (Prom - V4)       : RMS={peak505_prom[0]-peak505_v4[0]:+6.3f} dB, "
              f"3.2-4.8kHz={peak505_prom[1]-peak505_v4[1]:+6.3f} dB")
        flag_st = 'PASS' if startup_diff < 1e-4 else 'FAIL'
        print(f"  Full 0..14.5s E1 startup ramp max|diff| vs V4: {startup_diff:.6f} ({db(startup_diff):.1f} dBFS)  [{flag_st}]")
    else:
        print('  (V4 archive not provided / not found; skipping bit-exact V4 startup diff)')

    print('\n[2] Idle -> Takeoff -> Idle Symmetry & Spool-Down Quality (unnormalized 3-eng stereo):')
    sym_delta = post_idle_rms - pre_idle_rms
    print(f"  Pre-TO idle (16.6-18.4s)   : {pre_idle_rms:7.3f} dBFS")
    print(f"  Post-TO idle (45.5-49.5s)  : {post_idle_rms:7.3f} dBFS  (delta={sym_delta:+.3f} dB)  "
          f"[{'PASS' if abs(sym_delta) < 0.2 else 'WARN'}]")
    print(f"  Spectral band deltas (post-pre idle): {band_deltas}")
    acc_dip = max(0.0, idle_env_min - acc_min_db)
    dec_dip = max(0.0, idle_env_min - dec_min_db)
    print(f"  500ms RMS min: settled idle={idle_env_min:6.2f} dBFS | "
          f"accel={acc_min_db:6.2f} dBFS @t={acc_min_t:5.2f}s (below idle min={acc_dip:.2f} dB) | "
          f"decel={dec_min_db:6.2f} dBFS @t={dec_min_t:5.2f}s (below idle min={dec_dip:.2f} dB)")
    print(f"  Spool-down handoff click check (41.2-43.8s): max|step|={handoff_max_step:.5f} "
          f"(steady idle max|step|={idle_max_step:.5f}, idle step_std={idle_step_std:.5f}, "
          f"ratio={handoff_max_step/idle_step_std:.2f}x)")
    print(f"  Spool-down 3.2-4.8kHz double-peak check    : handoff max={whine_handoff_max:6.2f} dBFS @t={whine_handoff_t:5.2f}s "
          f"vs idle={whine_idle_db:6.2f} dBFS (excess={whine_handoff_max-whine_idle_db:+.2f} dB)")

    gp1 = prom.game_params.get('SIMVAR_TURB_ENG_N1_1')
    print(f"\n[3] N1 Timbral Inertia Lag (RTPCRamping={gp1.ramping}, Up={gp1.filter_up:.2f}s, Down={gp1.filter_down:.2f}s):")
    print(f"  Mid-power E3 trim peak lag (26.5-31.0s): {e3_trim_lag:+.2f}% N1")
    for k, m in lag_metrics.items():
        print(f"  {k}: climb peak lag={m['climb_lag_n1']:+6.2f}% N1 | "
              f"pull-back peak lag={m['pulldown_lag_n1']:+6.2f}% N1 (+{m['pulldown_lag_hz']:.1f} Hz @t={m['pulldown_peak_t']:.2f}s) | "
              f"N1=60% crossing delay={m['cross60_delay_ms']:.1f} ms")

    print('\n[4] Takeoff 3-Engine Unnormalized Internal Bus Headroom (N2=N1=100%):')
    for ig in (0.76, 1.00):
        bh = bus_headroom[ig]
        print(f"  int_G={ig:.2f}: E1({bh['e1'][0]:6.2f}/{bh['e1'][1]:+5.2f}) "
              f"E2({bh['e2'][0]:6.2f}/{bh['e2'][1]:+5.2f}) E3({bh['e3'][0]:6.2f}/{bh['e3'][1]:+5.2f}) | "
              f"Stereo RMS={bh['stereo'][0]:6.2f} Peak={bh['stereo'][1]:+5.2f} dBFS | "
              f"Mono RMS={bh['mono'][0]:6.2f} Peak={bh['mono'][1]:+5.2f} dBFS")
    print(f"  Delta int_G 1.00 vs 0.76 (Stereo RMS): "
          f"{bus_headroom[1.00]['stereo'][0] - bus_headroom[0.76]['stereo'][0]:+.2f} dB")

    print('\n[5] Rendered Full-Cycle Audition WAV (48 kHz stereo PCM16):')
    print(f"  {wav_path.name:32s}  {wav_info['duration_s']:5.1f}s  LUFS={wav_info['lufs']:6.2f}  "
          f"Peak={wav_info['peak_dbfs']:6.2f} dBFS")
    print(f"  SHA256: {wav_sha}  ({wav_path.stat().st_size} B)")
    print('=' * 78)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--v4', type=Path, default=DEFAULT_V4, help='Active V4 baseline project directory')
    parser.add_argument('--candidate', type=Path, default=DEFAULT_CANDIDATE, help='ACCEL-02 candidate directory')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT, help='Output directory for WAVs and PNG')
    parser.add_argument('--full-cycle', action='store_true',
                        help='Render ACCEL-02-full-cycle.wav directly from promoted Wwise03-R1B-Long2x')
    parser.add_argument('--promoted', type=Path, default=DEFAULT_V4,
                        help='Promoted Wwise03-R1B-Long2x directory for --full-cycle mode')
    parser.add_argument('--v4-archive', type=Path, default=DEFAULT_V4_ARCHIVE,
                        help='Archived GPUV4 baseline directory for startup comparison in --full-cycle mode')
    args = parser.parse_args()

    if args.full_cycle:
        run_full_cycle(args.promoted, args.v4_archive, args.out)
        return

    v4 = WwiseProject(args.v4, fallback_sfx_dir=args.v4 / 'Originals' / 'SFX', label='V4')
    cand = WwiseProject(args.candidate, fallback_sfx_dir=args.v4 / 'Originals' / 'SFX', label='ACCEL-02')

    metrics = run_metrics(v4, cand)
    wav_stats, async_data = render_audition_wavs(v4, cand, args.out)
    plot_path = args.out / 'ACCEL-02-graph.png'
    plot_diagnostics(cand, metrics, async_data, plot_path)
    print_report(cand, metrics, wav_stats)
    print(f'Saved diagnostic plot: {plot_path}')


if __name__ == '__main__':
    main()
