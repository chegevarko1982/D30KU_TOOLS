"""Offline Wwise-faithful 3D cabin spatialization renderer & diagnostics for SPACE-02.

Dynamically parses Attenuation ShareSets (VolumeDry, LowPassFilter, Spread),
Actor-Mixer Hierarchy (per-layer OverridePositioning & inheritance), Game
Parameters (including RTPCRamping=2), Stage/sound.xml emitter positions, and
Originals/SFX WAVs (mono & stereo) to simulate walking along the Tu-154M cabin
centerline from Cockpit (FE Z=+18.19m) -> Mid Cabin (+3.0m) -> Rear Cabin (-11.5m).

Outputs (in EngineAcousticV2 by default):
  - SPACE-02-cabin-walk.wav : GPU+APU walk (0-18s) + 3-Engine walk (19-37s), honest gain
  - SPACE-02-AB-seats.wav   : ACCEL-02 (flat) vs SPACE-02 at FE / Mid / Rear seats
  - SPACE-02-graph.png      : Dark-theme 3-panel Russian diagnostic figure
"""
import argparse
import hashlib
import json
import math
import re
import subprocess
import wave
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parent
DEFAULT_PROMOTED = ROOT / 'Wwise03-R1B-Long2x'
DEFAULT_BASELINE = Path(r'C:\Users\chege\.bb\thread-storage\thr_kiad35ezth\ACCEL-02-candidate')
DEFAULT_OUT = ROOT / 'EngineAcousticV2'
GEOM_JSON = ROOT / 'Tu154M-v0.5.5-Full' / 'Research' / 'GPU-Acoustic' / 'GPU_V3_geometry.json'

FS = 48000
CTRL_HOP = 128  # 2.667 ms Wwise-like audio frame for RTPC + attenuation + biquad updates
LN_005 = -math.log(0.005)

TARGET_LUFS = -22.0
PEAK_CEIL = 10.0 ** (-1.55 / 20.0)  # <= -1.55 dBFS (strictly <= -1.5 dBFS)

# Cabin longitudinal reference points (datum-relative meters, +Z forward, +X right)
Z_CAPTAIN = 19.38
Z_FE = 18.19
Z_MID = 3.0
Z_REAR = -11.5
Z_TAIL_END = -13.0
Y_CABIN = 0.76  # Flight_Engineer eye_m[1] from GPU_V3_geometry.json (0.7595 m)

# Fixed per-engine phase origins (identical across layers within an engine)
ENGINE_PHASE_OFFSET = {1: 0.0, 2: 0.3217 * FS, 3: 0.6434 * FS}


def db(x):
    return 20.0 * np.log10(np.maximum(1e-12, x))


def rms_db(x):
    return float(db(np.sqrt(np.mean(np.square(x, dtype=np.float64)))))


def peak_db(x):
    return float(db(np.max(np.abs(x))))


def wwise_lpf_pct_to_hz(lpf_pct):
    """Exact Audiokinetic Wwise LPF (0..100%) -> cutoff frequency (Hz) curve.

    Matches Audiokinetic's official table to ~1 Hz:
      0..30% : linear 20,000 Hz -> 7,000 Hz (0%=20000, 10%=15667, 20%=11333, 30%=7000)
     30..100%: exponential 7,000 * 0.65**((x-30)/5) clamped at 20 Hz (35%=4550, 40%=2957, 50%=1249)
    """
    arr = np.clip(np.asarray(lpf_pct, dtype=np.float64), 0.0, 100.0)
    hz = np.where(
        arr <= 30.0,
        20000.0 - (13000.0 / 30.0) * arr,
        np.maximum(20.0, 7000.0 * (0.65 ** ((arr - 30.0) / 5.0))),
    )
    return float(hz) if np.ndim(lpf_pct) == 0 else hz


def _butter2_lpf_coeffs(fc: float, fs: float = FS):
    """2nd-order Butterworth (Q = 1/sqrt(2)) digital biquad low-pass coefficients."""
    fc = max(20.0, min(fc, 0.48 * fs))
    w0 = 2.0 * math.pi * fc / fs
    cw = math.cos(w0)
    sw = math.sin(w0)
    alpha = sw / math.sqrt(2.0)  # Q = 0.70710678
    b0 = (1.0 - cw) * 0.5
    b1 = 1.0 - cw
    b2 = b0
    a0 = 1.0 + alpha
    a1 = -2.0 * cw
    a2 = 1.0 - alpha
    return (b0 / a0, b1 / a0, b2 / a0), (1.0, a1 / a0, a2 / a0)


def apply_time_varying_lpf(audio: np.ndarray, lpf_pct_ctrl: np.ndarray, hop: int = CTRL_HOP) -> np.ndarray:
    """Apply Wwise-faithful block-updated 2nd-order Butterworth LPF with continuous state."""
    if float(np.max(lpf_pct_ctrl)) <= 0.05:
        return audio
    is_mono = audio.ndim == 1
    x = audio[:, None] if is_mono else audio
    n_samples, n_ch = x.shape
    out = np.empty_like(x)
    zi = np.zeros((2, n_ch), dtype=np.float64)
    n_blocks = int(math.ceil(n_samples / hop))
    for b_idx in range(n_blocks):
        s0 = b_idx * hop
        s1 = min(n_samples, s0 + hop)
        pct = float(lpf_pct_ctrl[min(b_idx, len(lpf_pct_ctrl) - 1)])
        if pct <= 0.05:
            # Smoothly bypass when fully open (use ~20 kHz LPF to keep filter state continuous)
            fc = 20000.0
        else:
            fc = wwise_lpf_pct_to_hz(pct)
        b_coef, a_coef = _butter2_lpf_coeffs(fc, FS)
        for ch in range(n_ch):
            y_blk, zi[:, ch] = signal.lfilter(b_coef, a_coef, x[s0:s1, ch], zi=zi[:, ch])
            out[s0:s1, ch] = y_blk
    return out[:, 0] if is_mono else out


def _prop_text(el, name, default=None):
    p = el.find(f"./PropertyList/Property[@Name='{name}']")
    if p is None:
        return default
    if 'Value' in p.attrib:
        return p.get('Value')
    v = p.findtext('./ValueList/Value')
    return v if v is not None else default


def _prop_bool(el, name, default=False) -> bool:
    v = _prop_text(el, name)
    if v is None:
        return default
    return str(v).strip().lower() in ('true', '1', 'yes')


@dataclass
class GameParameter:
    name: str
    min_val: float
    max_val: float
    initial: float
    ramping: int
    filter_up: float
    filter_down: float


@dataclass
class AttenuationShareSet:
    name: str
    radius_max: float
    vol_xp: np.ndarray | None
    vol_yp: np.ndarray | None
    lpf_xp: np.ndarray | None
    lpf_yp: np.ndarray | None
    hpf_xp: np.ndarray | None
    hpf_yp: np.ndarray | None
    spread_xp: np.ndarray | None
    spread_yp: np.ndarray | None

    def eval_vol_db(self, dist_m):
        if self.vol_xp is None:
            return np.zeros_like(dist_m, dtype=np.float64) if np.ndim(dist_m) else 0.0
        return np.interp(dist_m, self.vol_xp, self.vol_yp)

    def eval_lpf_pct(self, dist_m):
        if self.lpf_xp is None:
            return np.zeros_like(dist_m, dtype=np.float64) if np.ndim(dist_m) else 0.0
        return np.interp(dist_m, self.lpf_xp, self.lpf_yp)

    def eval_spread_pct(self, dist_m):
        if self.spread_xp is None:
            return np.zeros_like(dist_m, dtype=np.float64) if np.ndim(dist_m) else 0.0
        return np.interp(dist_m, self.spread_xp, self.spread_yp)


@dataclass
class RtpcCurve:
    prop: str
    gp_name: str
    xp: np.ndarray
    yp: np.ndarray


@dataclass
class SoundNode:
    name: str
    wav_name: str
    wav_path: Path
    base_vol: float
    base_pitch: float
    base_lpf: float
    rtpcs: list
    attenuation_name: str | None
    spatial_3d: int


@dataclass
class EmitterGroup:
    event_name: str
    object_name: str
    position: np.ndarray | None  # (x, y, z) from sound.xml, or None if 2D/unpositioned
    base_vol: float
    base_pitch: float
    base_lpf: float
    rtpcs: list
    sounds: list
    phase_offset: float = 0.0


class SpatialWwiseProject:
    """Wwise project parser with full Attenuation ShareSets, Positioning & sound.xml."""

    def __init__(
        self,
        proj_dir: Path,
        fallback_sfx_dir: Path | None = None,
        fallback_att_dir: Path | None = None,
        label: str = '',
    ):
        self.proj_dir = Path(proj_dir)
        self.label = label or self.proj_dir.name
        self.fallback_sfx_dir = Path(fallback_sfx_dir) if fallback_sfx_dir else None
        self.fallback_att_dir = Path(fallback_att_dir) if fallback_att_dir else None

        am_matches = list((self.proj_dir / 'Actor-Mixer Hierarchy').rglob('D30KU_Tu154M.wwu'))
        if not am_matches:
            raise FileNotFoundError(f'D30KU_Tu154M.wwu not found under {self.proj_dir / "Actor-Mixer Hierarchy"}')
        self.am_path = am_matches[0]
        self.gp_path = self.proj_dir / 'Game Parameters' / 'D30KU_Tu154M.wwu'
        self.sxml_path = self.proj_dir / 'Stage' / 'sound.xml'
        if not self.gp_path.is_file():
            raise FileNotFoundError(f'Game Parameters WWU not found: {self.gp_path}')
        if not self.sxml_path.is_file():
            raise FileNotFoundError(f'Stage/sound.xml not found: {self.sxml_path}')

        self.game_params = self._parse_game_params()
        self.attenuations = self._parse_attenuations()
        self.positions = self._parse_sound_xml_positions()
        self.am_root = ET.parse(self.am_path).getroot()
        self._wav_cache: dict[Path, np.ndarray] = {}

        self.emitters: dict[str, EmitterGroup] = self._build_emitters()

    def _parse_game_params(self) -> dict[str, GameParameter]:
        tree = ET.parse(self.gp_path)
        out = {}
        for gp in tree.iter('GameParameter'):
            name = gp.get('Name')
            out[name] = GameParameter(
                name=name,
                min_val=float(_prop_text(gp, 'Min', 0.0)),
                max_val=float(_prop_text(gp, 'Max', 100.0)),
                initial=float(_prop_text(gp, 'InitialValue', 0.0)),
                ramping=int(float(_prop_text(gp, 'RTPCRamping', 0))),
                filter_up=float(_prop_text(gp, 'FilterTimeUp', 0.0)),
                filter_down=float(_prop_text(gp, 'FilterTimeDown', 0.0)),
            )
        return out

    @staticmethod
    def _parse_att_curve(att_el, usage_tag: str):
        usage = att_el.find(f'./CurveUsageInfoList/{usage_tag}/CurveUsageInfo')
        if usage is None or usage.get('CurveToUse') != 'Custom':
            return None, None
        pts = []
        for pt in usage.findall('.//PointList/Point'):
            pts.append((float(pt.findtext('XPos')), float(pt.findtext('YPos'))))
        if not pts:
            return None, None
        pts.sort(key=lambda p: p[0])
        return np.array([p[0] for p in pts], dtype=np.float64), np.array([p[1] for p in pts], dtype=np.float64)

    def _parse_attenuations(self) -> dict[str, AttenuationShareSet]:
        out: dict[str, AttenuationShareSet] = {}
        dirs = []
        if self.fallback_att_dir is not None and self.fallback_att_dir.is_dir():
            dirs.append(self.fallback_att_dir)
        local_att = self.proj_dir / 'Attenuations'
        if local_att.is_dir() and local_att not in dirs:
            dirs.append(local_att)
        for d in dirs:
            for wwu in sorted(d.rglob('*.wwu')):
                tree = ET.parse(wwu)
                for att in tree.iter('Attenuation'):
                    name = att.get('Name')
                    if not name:
                        continue
                    rmax = float(_prop_text(att, 'RadiusMax', 100.0))
                    vx, vy = self._parse_att_curve(att, 'VolumeDryUsage')
                    lx, ly = self._parse_att_curve(att, 'LowPassFilterUsage')
                    hx, hy = self._parse_att_curve(att, 'HighPassFilterUsage')
                    sx, sy = self._parse_att_curve(att, 'SpreadUsage')
                    out[name] = AttenuationShareSet(
                        name=name,
                        radius_max=rmax,
                        vol_xp=vx, vol_yp=vy,
                        lpf_xp=lx, lpf_yp=ly,
                        hpf_xp=hx, hpf_yp=hy,
                        spread_xp=sx, spread_yp=sy,
                    )
        return out

    def _parse_sound_xml_positions(self) -> dict[str, np.ndarray | None]:
        tree = ET.parse(self.sxml_path)
        pos = {}
        for el in tree.iter('Sound'):
            ev = el.get('WwiseEvent')
            if not ev:
                continue
            if all(k in el.attrib for k in ('PositionX', 'PositionY', 'PositionZ')):
                pos[ev] = np.array([
                    float(el.get('PositionX')),
                    float(el.get('PositionY')),
                    float(el.get('PositionZ')),
                ], dtype=np.float64)
            else:
                pos.setdefault(ev, None)
        return pos

    def _parse_rtpcs(self, obj) -> list[RtpcCurve]:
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
                pts.append((float(pt.findtext('XPos')), float(pt.findtext('YPos'))))
            pts.sort(key=lambda pair: pair[0])
            curves.append(RtpcCurve(
                prop=prop,
                gp_name=gp_name,
                xp=np.array([p[0] for p in pts], dtype=np.float64),
                yp=np.array([p[1] for p in pts], dtype=np.float64),
            ))
        return curves

    @staticmethod
    def _att_ref_name(el) -> str | None:
        ref = el.find("./ReferenceList/Reference[@Name='Attenuation']/ObjectRef")
        return ref.get('Name') if ref is not None else None

    def _resolve_wav(self, wav_name: str) -> Path:
        cand = self.proj_dir / 'Originals' / 'SFX' / wav_name
        if cand.is_file():
            return cand
        if self.fallback_sfx_dir is not None:
            fb = self.fallback_sfx_dir / wav_name
            if fb.is_file():
                return fb
        raise FileNotFoundError(f'WAV not found in {self.proj_dir} or fallback: {wav_name}')

    def _parse_blend_emitter(self, event_name: str, container_name: str, phase_offset: float = 0.0) -> EmitterGroup:
        g = self.am_root.find(f".//BlendContainer[@Name='{container_name}']")
        if g is None:
            raise KeyError(f'BlendContainer {container_name} not found in {self.am_path}')
        parent_att = self._att_ref_name(g) if _prop_bool(g, 'OverridePositioning', False) else None
        parent_3d = int(float(_prop_text(g, '3DSpatialization', 0))) if _prop_bool(g, 'OverridePositioning', False) else 0

        sounds = []
        for s in g.findall('./ChildrenList/Sound'):
            wav_name = s.findtext('.//AudioFile')
            if not wav_name:
                continue
            ovp = _prop_bool(s, 'OverridePositioning', False)
            s_att = self._att_ref_name(s) if ovp else parent_att
            s_3d = int(float(_prop_text(s, '3DSpatialization', 0))) if ovp else parent_3d
            sounds.append(SoundNode(
                name=s.get('Name'),
                wav_name=wav_name,
                wav_path=self._resolve_wav(wav_name),
                base_vol=float(_prop_text(s, 'Volume', 0.0)),
                base_pitch=float(_prop_text(s, 'Pitch', 0.0)),
                base_lpf=float(_prop_text(s, 'Lowpass', 0.0)),
                rtpcs=self._parse_rtpcs(s),
                attenuation_name=s_att,
                spatial_3d=s_3d,
            ))
        return EmitterGroup(
            event_name=event_name,
            object_name=container_name,
            position=self.positions.get(event_name),
            base_vol=float(_prop_text(g, 'Volume', 0.0)),
            base_pitch=float(_prop_text(g, 'Pitch', 0.0)),
            base_lpf=float(_prop_text(g, 'Lowpass', 0.0)),
            rtpcs=self._parse_rtpcs(g),
            sounds=sounds,
            phase_offset=phase_offset,
        )

    def _parse_sound_emitter(self, event_name: str, sound_name: str, phase_offset: float = 0.0) -> EmitterGroup:
        s = self.am_root.find(f".//Sound[@Name='{sound_name}']")
        if s is None:
            raise KeyError(f'Sound {sound_name} not found in {self.am_path}')
        ovp = _prop_bool(s, 'OverridePositioning', False)
        s_att = self._att_ref_name(s) if ovp else None
        s_3d = int(float(_prop_text(s, '3DSpatialization', 0))) if ovp else 0
        wav_name = s.findtext('.//AudioFile')
        node = SoundNode(
            name=sound_name,
            wav_name=wav_name,
            wav_path=self._resolve_wav(wav_name),
            base_vol=float(_prop_text(s, 'Volume', 0.0)),
            base_pitch=float(_prop_text(s, 'Pitch', 0.0)),
            base_lpf=float(_prop_text(s, 'Lowpass', 0.0)),
            rtpcs=self._parse_rtpcs(s),
            attenuation_name=s_att,
            spatial_3d=s_3d,
        )
        return EmitterGroup(
            event_name=event_name,
            object_name=sound_name,
            position=self.positions.get(event_name),
            base_vol=0.0,
            base_pitch=0.0,
            base_lpf=0.0,
            rtpcs=[],
            sounds=[node],
            phase_offset=phase_offset,
        )

    def _build_emitters(self) -> dict[str, EmitterGroup]:
        em = {}
        for i in (1, 2, 3):
            em[f'e{i}'] = self._parse_blend_emitter(
                f'e{i}_inside_continuous', f'd30_e{i}_inside_continuous', ENGINE_PHASE_OFFSET[i]
            )
        em['apu'] = self._parse_sound_emitter('apu_inside_rpm', 'd30_apu_run_inside_rpm', 0.17 * FS)
        em['gpu'] = self._parse_blend_emitter('gpu_v4_inside', 'd30_gpu_v4_inside', 0.0)
        return em

    def read_wav(self, path: Path) -> np.ndarray:
        """Read 48 kHz mono or stereo PCM16 WAV as float64 (N,) or (N, 2)."""
        if path in self._wav_cache:
            return self._wav_cache[path]
        with wave.open(str(path), 'rb') as wf:
            sr = wf.getframerate()
            sw = wf.getsampwidth()
            ch = wf.getnchannels()
            n = wf.getnframes()
            if sr != FS or sw != 2 or ch not in (1, 2):
                raise ValueError(f'Unsupported WAV format {path}: {sr}Hz {ch}ch {sw*8}bit')
            raw = np.frombuffer(wf.readframes(n), '<i2').astype(np.float64) / 32768.0
            pcm = raw if ch == 1 else raw.reshape(-1, 2)
        self._wav_cache[path] = pcm
        return pcm

    def filter_rtpc(self, gp_name: str, raw_ctrl: np.ndarray, dt: float) -> np.ndarray:
        gp = self.game_params.get(gp_name)
        arr = np.asarray(raw_ctrl, dtype=np.float64)
        if gp is None:
            return arr.copy()
        clamped = np.clip(arr, gp.min_val, gp.max_val)
        if gp.ramping == 0 or len(clamped) <= 1:
            return clamped
        out = np.empty_like(clamped)
        cur = float(clamped[0])
        out[0] = cur
        if gp.ramping == 2:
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
        return clamped

    @staticmethod
    def _eval_curves(rtpcs: list[RtpcCurve], prop: str, vals: dict[str, np.ndarray], n_ctrl: int) -> np.ndarray:
        total = np.zeros(n_ctrl, dtype=np.float64)
        for c in rtpcs:
            if c.prop != prop:
                continue
            total += np.interp(vals[c.gp_name], c.xp, c.yp)
        return total

    def render_emitter(
        self,
        key: str,
        listener_xyz_ctrl: np.ndarray,
        rtpc_raw_ctrl: dict[str, np.ndarray],
        n_samples: int,
        ctrl_t: np.ndarray,
        apply_ramping: bool = True,
    ) -> np.ndarray:
        """Render one emitter (engines/APU/GPU) to stereo (n_samples, 2) along listener_xyz_ctrl."""
        em = self.emitters[key]
        n_ctrl = len(ctrl_t)
        dt = float(ctrl_t[1] - ctrl_t[0]) if n_ctrl > 1 else (CTRL_HOP / FS)
        sample_t = np.arange(n_samples, dtype=np.float64) / FS

        needed_gps = {c.gp_name for c in em.rtpcs}
        for s in em.sounds:
            for c in s.rtpcs:
                needed_gps.add(c.gp_name)
        vals = {}
        for gp_name in needed_gps:
            raw = np.broadcast_to(np.asarray(rtpc_raw_ctrl[gp_name], dtype=np.float64), (n_ctrl,))
            vals[gp_name] = self.filter_rtpc(gp_name, raw, dt) if apply_ramping else raw.copy()

        c_vol = em.base_vol + self._eval_curves(em.rtpcs, 'Volume', vals, n_ctrl)
        c_pitch = em.base_pitch + self._eval_curves(em.rtpcs, 'Pitch', vals, n_ctrl)
        c_lpf = em.base_lpf + self._eval_curves(em.rtpcs, 'Lowpass', vals, n_ctrl)

        # Geometry: distance & horizontal azimuth sine from forward-facing (+Z) listener
        if em.position is not None:
            delta = em.position[None, :] - listener_xyz_ctrl  # (n_ctrl, 3)
            dist_ctrl = np.linalg.norm(delta, axis=1)
            horiz = np.hypot(delta[:, 0], delta[:, 2])
            sin_az = np.where(horiz > 1e-6, delta[:, 0] / horiz, 0.0)
        else:
            dist_ctrl = np.zeros(n_ctrl, dtype=np.float64)
            sin_az = np.zeros(n_ctrl, dtype=np.float64)

        stereo_out = np.zeros((n_samples, 2), dtype=np.float64)

        for s in em.sounds:
            att = self.attenuations.get(s.attenuation_name) if (s.spatial_3d == 2 and s.attenuation_name) else None
            att_vol = att.eval_vol_db(dist_ctrl) if (att is not None and em.position is not None) else 0.0
            att_lpf = att.eval_lpf_pct(dist_ctrl) if (att is not None and em.position is not None) else 0.0
            att_spread = att.eval_spread_pct(dist_ctrl) if (att is not None and em.position is not None) else None

            vol_db = c_vol + s.base_vol + self._eval_curves(s.rtpcs, 'Volume', vals, n_ctrl) + att_vol
            if float(np.max(vol_db)) <= -120.0:
                continue
            pitch_cents = c_pitch + s.base_pitch + self._eval_curves(s.rtpcs, 'Pitch', vals, n_ctrl)
            lpf_pct = np.clip(c_lpf + s.base_lpf + self._eval_curves(s.rtpcs, 'Lowpass', vals, n_ctrl) + att_lpf,
                              0.0, 100.0)

            gain_ctrl = np.where(vol_db <= -190.0, 0.0, 10.0 ** (vol_db / 20.0))
            speed_ctrl = 2.0 ** (pitch_cents / 1200.0)
            gain = np.interp(sample_t, ctrl_t, gain_ctrl)
            speed = np.interp(sample_t, ctrl_t, speed_ctrl)

            pcm = self.read_wav(s.wav_path)
            L = pcm.shape[0]
            phase = (em.phase_offset + np.cumsum(speed)) % L
            j = phase.astype(np.int64)
            x = phase - j
            # 4-point Catmull-Rom periodic interpolation (handles mono or stereo)
            if pcm.ndim == 1:
                a, b, c, d = pcm[(j - 1) % L], pcm[j], pcm[(j + 1) % L], pcm[(j + 2) % L]
                y = b + 0.5 * x * (c - a + x * (2.0 * a - 5.0 * b + 4.0 * c - d + x * (3.0 * (b - c) + d - a)))
            else:
                x2 = x[:, None]
                a, b, c, d = pcm[(j - 1) % L], pcm[j], pcm[(j + 1) % L], pcm[(j + 2) % L]
                y = b + 0.5 * x2 * (c - a + x2 * (2.0 * a - 5.0 * b + 4.0 * c - d + x2 * (3.0 * (b - c) + d - a)))

            # Apply Wwise 2nd-order Butterworth LPF (combined voice + attenuation LPF%)
            y = apply_time_varying_lpf(y, lpf_pct, hop=CTRL_HOP)

            # Spatial panning + Spread (Wwise 0..100%)
            if s.spatial_3d == 2 and em.position is not None:
                sp_frac = (att_spread / 100.0) if att_spread is not None else np.zeros(n_ctrl, dtype=np.float64)
                eff_pan_ctrl = np.clip(sin_az * (1.0 - sp_frac), -1.0, 1.0)
                theta_ctrl = (eff_pan_ctrl + 1.0) * (math.pi / 4.0)
                gL = np.interp(sample_t, ctrl_t, np.cos(theta_ctrl))
                gR = np.interp(sample_t, ctrl_t, np.sin(theta_ctrl))
                if y.ndim == 1:
                    stereo_out[:, 0] += y * gain * gL
                    stereo_out[:, 1] += y * gain * gR
                else:
                    # Stereo source with 3D Spread: high Spread preserves native stereo width;
                    # lower Spread collapses toward directional point source at (gL, gR).
                    w_st = np.interp(sample_t, ctrl_t, sp_frac)
                    mono = 0.70710678 * (y[:, 0] + y[:, 1])
                    stereo_out[:, 0] += gain * (w_st * y[:, 0] + (1.0 - w_st) * mono * gL)
                    stereo_out[:, 1] += gain * (w_st * y[:, 1] + (1.0 - w_st) * mono * gR)
            else:
                # 2D / non-positioned sound
                if y.ndim == 1:
                    stereo_out[:, 0] += y * gain * 0.70710678
                    stereo_out[:, 1] += y * gain * 0.70710678
                else:
                    stereo_out += y * gain[:, None]

        return stereo_out


def make_ctrl_grid(duration_s: float):
    n_samples = int(round(duration_s * FS))
    n_ctrl = int(math.ceil(n_samples / CTRL_HOP)) + 1
    ctrl_t = np.arange(n_ctrl, dtype=np.float64) * (CTRL_HOP / FS)
    return n_samples, ctrl_t


def smoothstep(u):
    u = np.clip(u, 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def walk_z_trajectory(ctrl_t: np.ndarray) -> np.ndarray:
    """18 s cabin walk: FE (+18.19m, 2s) -> Rear (-11.5m, 6s) -> Hold (3s) -> FE (5.5s) -> Hold (1.5s)."""
    z = np.full_like(ctrl_t, Z_FE)
    # 2.0 .. 8.0 s: walk aft +18.19 -> -11.5
    m1 = (ctrl_t >= 2.0) & (ctrl_t < 8.0)
    z[m1] = Z_FE + (Z_REAR - Z_FE) * smoothstep((ctrl_t[m1] - 2.0) / 6.0)
    # 8.0 .. 11.0 s: hold at Rear Cabin
    m2 = (ctrl_t >= 8.0) & (ctrl_t < 11.0)
    z[m2] = Z_REAR
    # 11.0 .. 16.5 s: walk forward -11.5 -> +18.19
    m3 = (ctrl_t >= 11.0) & (ctrl_t < 16.5)
    z[m3] = Z_REAR + (Z_FE - Z_REAR) * smoothstep((ctrl_t[m3] - 11.0) / 5.5)
    return z


def make_gpu_apu_rtpcs(n_ctrl: int) -> dict[str, np.ndarray]:
    return {
        'D30KU_T154SND_MASTER_CUT': np.zeros(n_ctrl),
        'D30KU_DEV_GPU_ATTEN_PCT': np.zeros(n_ctrl),
        'D30KU_GPU_IDLE_GAIN': np.zeros(n_ctrl),
        'D30KU_GPU_RUN_GAIN': np.ones(n_ctrl),
        'D30KU_GPU_LOAD': np.full(n_ctrl, 0.5),
        'D30KU_GPU_DIP': np.zeros(n_ctrl),
        'D30KU_APU_RPM': np.full(n_ctrl, 100.0),
    }


def make_engines_rtpcs(n_ctrl: int) -> dict[str, np.ndarray]:
    # Climbing / mid power N2~82%, N1~60% with slight natural 3-engine spread
    return {
        'D30KU_T154SND_MASTER_CUT': np.zeros(n_ctrl),
        'SIMVAR_TURB_ENG_N2_1': np.full(n_ctrl, 81.5),
        'SIMVAR_TURB_ENG_N1_1': np.full(n_ctrl, 58.5),
        'D30KU_T154SND_E1_INT_G': np.full(n_ctrl, 0.85),
        'SIMVAR_TURB_ENG_N2_2': np.full(n_ctrl, 82.5),
        'SIMVAR_TURB_ENG_N1_2': np.full(n_ctrl, 60.5),
        'D30KU_T154SND_E2_INT_G': np.full(n_ctrl, 0.85),
        'SIMVAR_TURB_ENG_N2_3': np.full(n_ctrl, 82.0),
        'SIMVAR_TURB_ENG_N1_3': np.full(n_ctrl, 59.5),
        'D30KU_T154SND_E3_INT_G': np.full(n_ctrl, 0.85),
    }


def fade_edges(stereo: np.ndarray, fade_s: float = 0.14) -> np.ndarray:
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
    return dict(
        path=str(path),
        bytes=path.stat().st_size,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        duration_s=round(len(decoded) / FS, 3),
        lufs=round(measure_lufs(decoded), 2),
        peak_dbfs=round(peak_db(decoded), 2),
        rms_dbfs=round(rms_db(decoded), 2),
    )


def band_rms_db(stereo: np.ndarray, f0: float, f1: float) -> float:
    mono = stereo.mean(axis=1) if stereo.ndim == 2 else stereo
    f, pxx = signal.welch(mono, FS, nperseg=min(8192, len(mono)))
    sel = (f >= f0) & (f <= f1)
    return float(10.0 * np.log10(np.maximum(1e-20, pxx[sel].sum() * (f[1] - f[0]))))


def render_seat_mix(proj: SpatialWwiseProject, z_m: float, mode: str, dur_s: float = 3.0):
    n_s, ct = make_ctrl_grid(dur_s)
    xyz = np.tile(np.array([0.0, Y_CABIN, z_m]), (len(ct), 1))
    if mode == 'gpu_apu':
        rt = make_gpu_apu_rtpcs(len(ct))
        gpu = proj.render_emitter('gpu', xyz, rt, n_s, ct, apply_ramping=False)
        apu = proj.render_emitter('apu', xyz, rt, n_s, ct, apply_ramping=False)
        return gpu + apu, {'gpu': gpu, 'apu': apu}
    elif mode == 'engines':
        rt = make_engines_rtpcs(len(ct))
        e1 = proj.render_emitter('e1', xyz, rt, n_s, ct, apply_ramping=False)
        e2 = proj.render_emitter('e2', xyz, rt, n_s, ct, apply_ramping=False)
        e3 = proj.render_emitter('e3', xyz, rt, n_s, ct, apply_ramping=False)
        return e1 + e2 + e3, {'e1': e1, 'e2': e2, 'e3': e3}
    raise ValueError(mode)


def render_walk_outputs(base: SpatialWwiseProject, sp: SpatialWwiseProject, out_dir: Path):
    """Render SPACE-02-cabin-walk.wav and SPACE-02-AB-seats.wav + collect walk analysis."""
    # 1. SPACE-02-cabin-walk.wav: Segment 1 (0-18s GPU+APU) + 1s pause + Segment 2 (19-37s 3 Engines)
    n_w, ct_w = make_ctrl_grid(18.0)
    z_w = walk_z_trajectory(ct_w)
    xyz_w = np.stack((np.zeros_like(z_w), np.full_like(z_w, Y_CABIN), z_w), axis=1)

    rt_ga = make_gpu_apu_rtpcs(len(ct_w))
    seg1_gpu = sp.render_emitter('gpu', xyz_w, rt_ga, n_w, ct_w, apply_ramping=False)
    seg1_apu = sp.render_emitter('apu', xyz_w, rt_ga, n_w, ct_w, apply_ramping=False)
    seg1 = fade_edges(seg1_gpu + seg1_apu, 0.16)

    rt_en = make_engines_rtpcs(len(ct_w))
    seg2_e1 = sp.render_emitter('e1', xyz_w, rt_en, n_w, ct_w, apply_ramping=False)
    seg2_e2 = sp.render_emitter('e2', xyz_w, rt_en, n_w, ct_w, apply_ramping=False)
    seg2_e3 = sp.render_emitter('e3', xyz_w, rt_en, n_w, ct_w, apply_ramping=False)
    seg2 = fade_edges(seg2_e1 + seg2_e2 + seg2_e3, 0.16)

    # Apply ONE common gain inside each walk (no dynamic compression!), matching the two
    # independent scenarios (GPU+APU vs 3 Engines) to the same comfortable listening level
    # ONLY if their natural levels differ by > 8 dB; check raw LUFS first!
    lufs1_raw = measure_lufs(seg1)
    lufs2_raw = measure_lufs(seg2)
    # Use one single common gain for the entire file if within 8 dB, otherwise match each
    # self-contained walk segment (still ZERO gain changes inside a walk!).
    if abs(lufs1_raw - lufs2_raw) <= 8.0:
        walk_raw = np.concatenate([seg1, np.zeros((FS, 2)), seg2], axis=0)
        g = min(10.0 ** ((TARGET_LUFS - measure_lufs(walk_raw)) / 20.0), PEAK_CEIL / float(np.max(np.abs(walk_raw))))
        seg1_out, seg2_out = seg1 * g, seg2 * g
        walk_norm_mode = 'single_file_gain'
    else:
        g1 = 10.0 ** ((TARGET_LUFS - lufs1_raw) / 20.0)
        g2 = 10.0 ** ((TARGET_LUFS - lufs2_raw) / 20.0)
        comb_pk = max(float(np.max(np.abs(seg1 * g1))), float(np.max(np.abs(seg2 * g2))))
        ceil_s = min(1.0, PEAK_CEIL / comb_pk)
        seg1_out, seg2_out = seg1 * (g1 * ceil_s), seg2 * (g2 * ceil_s)
        walk_norm_mode = 'per_scenario_constant_gain'

    walk_audio = np.concatenate([seg1_out, np.zeros((FS, 2)), seg2_out], axis=0)
    walk_stat = save_stereo_wav(out_dir / 'SPACE-02-cabin-walk.wav', walk_audio)
    walk_stat['seg1_gpu_apu_lufs'] = round(measure_lufs(seg1_out), 2)
    walk_stat['seg2_engines_lufs'] = round(measure_lufs(seg2_out), 2)
    walk_stat['norm_mode'] = walk_norm_mode

    # 2. SPACE-02-AB-seats.wav: ACCEL-02 (flat) vs SPACE-02 at FE -> Mid -> Rear, GPU+APU then 3 Engines
    seats = [('FE', Z_FE), ('Mid', Z_MID), ('Rear', Z_REAR)]
    gap_ab = np.zeros((int(0.4 * FS), 2))
    gap_seat = np.zeros((int(0.8 * FS), 2))
    gap_part = np.zeros((int(1.5 * FS), 2))

    ab_parts = {}
    for mode in ('gpu_apu', 'engines'):
        clips = []
        raw_clips = []
        for idx, (_, z_m) in enumerate(seats):
            a, _ = render_seat_mix(base, z_m, mode, dur_s=3.0)
            b, _ = render_seat_mix(sp, z_m, mode, dur_s=3.0)
            a, b = fade_edges(a, 0.10), fade_edges(b, 0.10)
            raw_clips.extend([a, b])
            clips.extend([a, gap_ab, b])
            if idx < len(seats) - 1:
                clips.append(gap_seat)
        part_raw = np.concatenate(clips, axis=0)
        # ONE common gain across all 6 clips (3 seats x A/B) of this scenario so seat progression & FE A/B are exact!
        lufs_p = measure_lufs(np.concatenate(raw_clips, axis=0))
        gp = 10.0 ** ((TARGET_LUFS - lufs_p) / 20.0)
        ab_parts[mode] = part_raw * gp

    ab_audio = np.concatenate([ab_parts['gpu_apu'], gap_part, ab_parts['engines']], axis=0)
    ab_scale = min(1.0, PEAK_CEIL / float(np.max(np.abs(ab_audio))))
    ab_audio *= ab_scale
    ab_stat = save_stereo_wav(out_dir / 'SPACE-02-AB-seats.wav', ab_audio)

    walk_data = dict(
        audio=walk_audio,
        seg1_raw=seg1,
        seg2_raw=seg2,
        ctrl_t=ct_w,
        z_walk=z_w,
    )
    return {'SPACE-02-cabin-walk.wav': walk_stat, 'SPACE-02-AB-seats.wav': ab_stat}, walk_data


def compute_objective_metrics(base: SpatialWwiseProject, sp: SpatialWwiseProject):
    """Compute exact FE calibration deltas & cockpit->tail progression metrics."""
    # Render steady 4 s slices at FE (+18.19), Mid (+3.0), Rear (-11.5) for both baseline and SPACE-02
    results = {}
    for seat_name, z_m in [('FE', Z_FE), ('Mid', Z_MID), ('Rear', Z_REAR)]:
        ga_b, ga_b_d = render_seat_mix(base, z_m, 'gpu_apu', dur_s=4.0)
        ga_s, ga_s_d = render_seat_mix(sp, z_m, 'gpu_apu', dur_s=4.0)
        en_b, en_b_d = render_seat_mix(base, z_m, 'engines', dur_s=4.0)
        en_s, en_s_d = render_seat_mix(sp, z_m, 'engines', dur_s=4.0)

        def _pack(st):
            hf = band_rms_db(st, 1500.0, 5000.0)
            lf = band_rms_db(st, 20.0, 250.0)
            return dict(rms=rms_db(st), peak=peak_db(st), hf=hf, lf=lf, hf_lf=hf - lf)

        results[seat_name] = dict(
            base_gpu=_pack(ga_b_d['gpu']), sp_gpu=_pack(ga_s_d['gpu']),
            base_apu=_pack(ga_b_d['apu']), sp_apu=_pack(ga_s_d['apu']),
            base_ga=_pack(ga_b), sp_ga=_pack(ga_s),
            base_e1=_pack(en_b_d['e1']), sp_e1=_pack(en_s_d['e1']),
            base_e2=_pack(en_b_d['e2']), sp_e2=_pack(en_s_d['e2']),
            base_e3=_pack(en_b_d['e3']), sp_e3=_pack(en_s_d['e3']),
            base_eng=_pack(en_b), sp_eng=_pack(en_s),
        )
    return results


def _find_sharesets(sp: SpatialWwiseProject):
    """Discover the 4 SPACE-02 ShareSets dynamically from the Actor-Mixer hierarchy."""
    found = {}
    # Engine air & body from e1_inside_continuous children
    e1 = sp.emitters['e1']
    for s in e1.sounds:
        if not s.attenuation_name:
            continue
        if ('tone' in s.name or 'whine' in s.name) and 'eng_air' not in found:
            found['eng_air'] = (s.attenuation_name, e1.position)
        elif ('body' in s.name or 'bed' in s.name) and 'eng_body' not in found:
            found['eng_body'] = (s.attenuation_name, e1.position)
    # APU
    apu = sp.emitters['apu']
    if apu.sounds and apu.sounds[0].attenuation_name:
        found['apu'] = (apu.sounds[0].attenuation_name, apu.position)
    # GPU
    gpu = sp.emitters['gpu']
    for s in gpu.sounds:
        if s.attenuation_name:
            found['gpu'] = (s.attenuation_name, gpu.position)
            break
    return found


def _window_rms_and_hflf(stereo: np.ndarray, win_s: float = 0.50, hop_s: float = 0.20):
    w = int(round(win_s * FS))
    h = int(round(hop_s * FS))
    t_list, rms_list, hflf_list = [], [], []
    for s0 in range(0, len(stereo) - w + 1, h):
        seg = stereo[s0:s0 + w]
        t_list.append((s0 + 0.5 * w) / FS)
        rms_list.append(rms_db(seg))
        hf = band_rms_db(seg, 1500.0, 5000.0)
        lf = band_rms_db(seg, 20.0, 250.0)
        hflf_list.append(hf - lf)
    return np.array(t_list), np.array(rms_list), np.array(hflf_list)


def plot_space02(sp: SpatialWwiseProject, walk_data: dict, metrics: dict, out_path: Path):
    """Generate clean dark-theme 3-panel Russian diagnostic figure for SPACE-02."""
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

    ss_map = _find_sharesets(sp)
    z_grid = np.linspace(Z_CAPTAIN, Z_TAIL_END, 260)
    xyz_grid = np.stack((np.zeros_like(z_grid), np.full_like(z_grid, Y_CABIN), z_grid), axis=1)
    xyz_fe = np.array([0.0, Y_CABIN, Z_FE])

    series = [
        ('eng_air', 'Дв. 1/3 свист (air)', '#38bdf8', '-'),
        ('eng_body', 'Дв. 1/3 корпус (body)', '#60a5fa', '--'),
        ('apu', 'ВСУ (хвост)', '#fbbf24', '-.'),
        ('gpu', 'АПА / GPU (нос)', '#fb7185', '-'),
    ]

    fig = plt.figure(figsize=(13.5, 10.8), facecolor=bg_fig)
    gs = GridSpec(3, 1, figure=fig, height_ratios=[1.08, 1.02, 1.08],
                  left=0.075, right=0.915, top=0.885, bottom=0.065, hspace=0.38)

    fig.text(0.075, 0.955, 'Ту-154М   /   SPACE-02: пространственная модель салона (кабина → хвост)',
             fontsize=17, color='white', weight='bold')
    fig.text(0.075, 0.922,
             'Wwise Attenuation ShareSets (45 м)  •  Калибровка 0 дБ на месте БИ (Z = +18.19 м)  •  Двигатели, ВСУ и АПА',
             fontsize=10.5, color=fg_sub)

    # --- Panel 1: VolumeDry (dB) relative to FE across Z (+19.4m nose -> -13m tail) ---
    ax1 = fig.add_subplot(gs[0])
    ax1.set_facecolor(bg_ax)
    for key, label, col, ls in series:
        if key not in ss_map:
            continue
        ss_name, pos = ss_map[key]
        att = sp.attenuations[ss_name]
        d_z = np.linalg.norm(pos[None, :] - xyz_grid, axis=1)
        d_fe = float(np.linalg.norm(pos - xyz_fe))
        rel_vol = att.eval_vol_db(d_z) - float(att.eval_vol_db(d_fe))
        ax1.plot(z_grid, rel_vol, color=col, ls=ls, lw=2.3, label=f'{label} ({ss_name})')

    ax1.axhline(0.0, color='#94a3b8', lw=0.9, ls=':', alpha=0.65)
    for zm, lbl, ha, dx in [
        (Z_FE, 'БИ (+18.2м)', 'left', -0.35),
        (Z_MID, 'Центр (+3м)', 'left', -0.35),
        (Z_REAR, 'Хвост (−11.5м)', 'right', +0.35),
    ]:
        ax1.axvline(zm, color='#94a3b8', lw=0.85, ls='--', alpha=0.5)
        ax1.text(zm + dx, 11.4, lbl, color='#cbd5e1', fontsize=8.4, va='top', ha=ha)
    ax1.axvline(Z_CAPTAIN, color='#94a3b8', lw=0.7, ls=':', alpha=0.4)

    ax1.set_xlim(Z_CAPTAIN + 0.5, Z_TAIL_END)  # Inverted: Nose (+19.4) on left -> Tail (-13.0) on right
    ax1.set_ylim(-15.5, 12.5)
    ax1.set_title('1. Относительное изменение громкости VolumeDry (дБ к месту БИ) по оси салона Z',
                  loc='left', color='white', fontsize=11.5, pad=8)
    ax1.set_xlabel('Координата Z по длине фюзеляжа, м  (нос слева → хвост справа)', color=fg_tick, fontsize=9.2, labelpad=4)
    ax1.set_ylabel('Δ VolumeDry, дБ', color=fg_tick, fontsize=9.5)
    ax1.xaxis.set_major_locator(MultipleLocator(4))
    ax1.yaxis.set_major_locator(MultipleLocator(4))
    ax1.grid(True, color=grid_col, ls='--', lw=0.7, alpha=0.6)
    ax1.tick_params(colors=fg_tick, labelsize=9, length=0, pad=5)
    for spn in ax1.spines.values():
        spn.set_visible(False)
    leg1 = ax1.legend(loc='lower left', ncol=2, fontsize=8.0, frameon=True,
                      facecolor='#0f172a', edgecolor='#334155', labelcolor='#e2e8f0')
    leg1.get_frame().set_alpha(0.92)

    # --- Panel 2: Distance LowPassFilter (kHz) and Spread (%) along cabin Z ---
    ax2 = fig.add_subplot(gs[1])
    ax2.set_facecolor(bg_ax)
    ax2r = ax2.twinx()

    for key, label, col, _ in series:
        if key not in ss_map:
            continue
        ss_name, pos = ss_map[key]
        att = sp.attenuations[ss_name]
        d_z = np.linalg.norm(pos[None, :] - xyz_grid, axis=1)
        lpf_khz = wwise_lpf_pct_to_hz(att.eval_lpf_pct(d_z)) / 1000.0
        spr_pct = att.eval_spread_pct(d_z)
        ax2.plot(z_grid, lpf_khz, color=col, ls='-', lw=2.2, label=f'{label}: ФНЧ (кГц)')
        ax2r.plot(z_grid, spr_pct, color=col, ls=':', lw=1.6, alpha=0.85, label=f'{label}: Spread (%)')

    for zm in (Z_FE, Z_MID, Z_REAR):
        ax2.axvline(zm, color='#94a3b8', lw=0.85, ls='--', alpha=0.45)

    ax2.set_xlim(Z_CAPTAIN + 0.5, Z_TAIL_END)
    ax2.set_ylim(2.0, 21.8)
    ax2r.set_ylim(0.0, 105.0)
    ax2.set_title('2. Дистанционный ФНЧ (сплошные, кГц) и стерео-размытие Spread (пунктир, %) вдоль салона',
                  loc='left', color='white', fontsize=11.5, pad=8)
    ax2.set_xlabel('Координата Z, м  (нос → хвост)', color=fg_tick, fontsize=9.2, labelpad=4)
    ax2.set_ylabel('Частота среза ФНЧ, кГц', color=fg_tick, fontsize=9.3)
    ax2r.set_ylabel('Wwise Spread, %', color='#94a3b8', fontsize=9.3, labelpad=8)
    ax2.xaxis.set_major_locator(MultipleLocator(4))
    ax2.yaxis.set_major_locator(MultipleLocator(4))
    ax2r.yaxis.set_major_locator(MultipleLocator(25))
    ax2.grid(True, color=grid_col, ls='--', lw=0.7, alpha=0.6)
    ax2.tick_params(colors=fg_tick, labelsize=9, length=0, pad=5)
    ax2r.tick_params(colors='#94a3b8', labelsize=8.8, length=0, pad=5)
    for spn in list(ax2.spines.values()) + list(ax2r.spines.values()):
        spn.set_visible(False)
    h1, l1 = ax2.get_legend_handles_labels()
    leg2 = ax2.legend(h1, [x.replace(': ФНЧ (кГц)', '') for x in l1],
                      loc='lower center', ncol=4, fontsize=8.2, frameon=True,
                      facecolor='#0f172a', edgecolor='#334155', labelcolor='#e2e8f0',
                      title='Сплошная = ФНЧ (кГц, лев. ось)  |  Пунктир = Spread (%, прав. ось)',
                      title_fontsize=7.8)
    leg2.get_title().set_color('#cbd5e1')
    leg2.get_frame().set_alpha(0.92)

    # --- Panel 3: Simulated cabin-walk RMS & HF/LF ratio along SPACE-02-cabin-walk.wav ---
    ax3 = fig.add_subplot(gs[2])
    ax3.set_facecolor(bg_ax)
    ax3r = ax3.twinx()

    t1, rms1, hflf1 = _window_rms_and_hflf(walk_data['seg1_raw'], win_s=0.50, hop_s=0.20)
    t2, rms2, hflf2 = _window_rms_and_hflf(walk_data['seg2_raw'], win_s=0.50, hop_s=0.20)
    t2 = t2 + 19.0

    # Plot unnormalized internal RMS and HF/LF shift for both walks on 0..37s timeline
    ax3.plot(t1, rms1, color='#fbbf24', lw=2.3, label='АПА + ВСУ: RMS (dBFS)')
    ax3.plot(t2, rms2, color='#38bdf8', lw=2.3, label='3 Двигателя: RMS (dBFS)')
    ax3r.plot(t1, hflf1, color='#fb7185', lw=1.7, ls='--', alpha=0.92, label='АПА + ВСУ: ВЧ/НЧ (дБ)')
    ax3r.plot(t2, hflf2, color='#34d399', lw=1.7, ls='--', alpha=0.92, label='3 Двигателя: ВЧ/НЧ (дБ)')

    ax3.axvspan(18.0, 19.0, color='#0f172a', alpha=0.85)
    for sec, txt in [(2.0, 'БИ→Хвост'), (8.0, 'Хвост'), (11.0, 'Хвост→БИ'),
                     (21.0, 'БИ→Хвост'), (27.0, 'Хвост'), (30.0, 'Хвост→БИ')]:
        ax3.axvline(sec, color='#94a3b8', lw=0.8, ls='--', alpha=0.45)
        ax3.text(sec + 0.18, 0.16, txt, transform=ax3.get_xaxis_transform(),
                 color='#cbd5e1', fontsize=7.8, va='bottom')

    ax3.text(9.0, 0.04, 'Сегмент 1: АПА + ВСУ (0–18 с)', transform=ax3.get_xaxis_transform(),
             color='#fde68a', fontsize=8.5, ha='center', weight='bold',
             bbox=dict(boxstyle='round,pad=0.22', fc='#1e293b', ec='#fbbf24', lw=0.7, alpha=0.90))
    ax3.text(28.0, 0.04, 'Сегмент 2: 3 Двигателя N2≈82% (19–37 с)', transform=ax3.get_xaxis_transform(),
             color='#bae6fd', fontsize=8.5, ha='center', weight='bold',
             bbox=dict(boxstyle='round,pad=0.22', fc='#1e293b', ec='#38bdf8', lw=0.7, alpha=0.90))

    r_lo = min(float(np.min(rms1)), float(np.min(rms2))) - 6.5
    r_hi = max(float(np.max(rms1)), float(np.max(rms2))) + 9.0
    h_lo = min(float(np.min(hflf1)), float(np.min(hflf2))) - 6.5
    h_hi = max(float(np.max(hflf1)), float(np.max(hflf2))) + 9.0
    ax3.set_xlim(0.0, 37.0)
    ax3.set_ylim(r_lo, r_hi)
    ax3r.set_ylim(h_lo, h_hi)

    ax3.set_title('3. Проход по салону (SPACE-02-cabin-walk.wav): суммарный RMS (сплошные) и баланс 1.5–5 кГц / 20–250 Гц (пунктир)',
                  loc='left', color='white', fontsize=11.0, pad=8)
    ax3.set_xlabel('Время аудиофайла SPACE-02-cabin-walk.wav, с', color=fg_tick, fontsize=9.2, labelpad=5)
    ax3.set_ylabel('Внутр. RMS, dBFS', color=fg_tick, fontsize=9.3)
    ax3r.set_ylabel('ВЧ/НЧ (1.5–5 кГц / 20–250 Гц), дБ', color='#94a3b8', fontsize=9.0, labelpad=8)
    ax3.xaxis.set_major_locator(MultipleLocator(3))
    ax3.grid(True, color=grid_col, ls='--', lw=0.7, alpha=0.6)
    ax3.tick_params(colors=fg_tick, labelsize=9, length=0, pad=5)
    ax3r.tick_params(colors='#94a3b8', labelsize=8.8, length=0, pad=5)
    for spn in list(ax3.spines.values()) + list(ax3r.spines.values()):
        spn.set_visible(False)

    h3a, l3a = ax3.get_legend_handles_labels()
    h3b, l3b = ax3r.get_legend_handles_labels()
    leg3 = ax3.legend(h3a + h3b, l3a + l3b, loc='upper center', bbox_to_anchor=(0.5, 0.98),
                      ncol=4, fontsize=8.0, frameon=True,
                      facecolor='#0f172a', edgecolor='#334155', labelcolor='#e2e8f0', columnspacing=1.0)
    leg3.get_frame().set_alpha(0.92)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=135, facecolor=bg_fig)
    plt.close(fig)


def print_report(sp: SpatialWwiseProject, metrics: dict, wav_stats: dict, plot_path: Path):
    print('=' * 78)
    print(f'SPACE-02 OFFLINE 3D CABIN SPATIALIZATION REPORT  |  project: {sp.proj_dir}')
    print('=' * 78)

    print('\n[1] Parsed Emitter Positions (Stage/sound.xml) & Attenuation ShareSets:')
    for k in ('e1', 'e2', 'e3', 'apu', 'gpu'):
        em = sp.emitters[k]
        atts = sorted({s.attenuation_name for s in em.sounds if s.attenuation_name})
        pos_s = f'({em.position[0]:+.2f}, {em.position[1]:+.2f}, {em.position[2]:+.2f})' if em.position is not None else 'None (2D)'
        print(f'  {em.event_name:24s} pos={pos_s:24s} att={atts}')

    print('\n[2] Flight Engineer Seat (Z=+18.19m) Calibration Delta (SPACE-02 minus ACCEL-02):')
    fe = metrics['FE']
    for label, bk, sk in [
        ('GPU', 'base_gpu', 'sp_gpu'),
        ('APU', 'base_apu', 'sp_apu'),
        ('E1 (N2=81.5%)', 'base_e1', 'sp_e1'),
        ('E2 (N2=82.5%)', 'base_e2', 'sp_e2'),
        ('E3 (N2=82.0%)', 'base_e3', 'sp_e3'),
        ('3-Eng Sum', 'base_eng', 'sp_eng'),
    ]:
        d_rms = fe[sk]['rms'] - fe[bk]['rms']
        d_hf = fe[sk]['hf_lf'] - fe[bk]['hf_lf']
        print(f"  {label:15s}  ACCEL-02={fe[bk]['rms']:7.2f} dBFS  SPACE-02={fe[sk]['rms']:7.2f} dBFS  "
              f"ΔRMS={d_rms:+6.2f} dB  Δ(HF/LF)={d_hf:+5.2f} dB")

    print('\n[3] Cockpit FE (+18.19m) -> Mid (+3.0m) -> Rear Cabin (-11.5m) Progression (SPACE-02):')
    for label, sk in [
        ('GPU (nose)', 'sp_gpu'),
        ('APU (tail)', 'sp_apu'),
        ('GPU + APU', 'sp_ga'),
        ('E1 (left)', 'sp_e1'),
        ('E2 (center)', 'sp_e2'),
        ('E3 (right)', 'sp_e3'),
        ('3-Eng Sum', 'sp_eng'),
    ]:
        r_fe, r_mid, r_rear = metrics['FE'][sk]['rms'], metrics['Mid'][sk]['rms'], metrics['Rear'][sk]['rms']
        hl_fe, hl_rear = metrics['FE'][sk]['hf_lf'], metrics['Rear'][sk]['hf_lf']
        print(f"  {label:13s}  FE={r_fe:6.2f} -> Mid={r_mid:6.2f} ({r_mid-r_fe:+5.2f}) -> "
              f"Rear={r_rear:6.2f} ({r_rear-r_fe:+5.2f} dB)  |  HF/LF shift={hl_rear-hl_fe:+5.2f} dB")

    print('\n[4] Rendered Spatial Audition WAVs (48 kHz stereo PCM16):')
    for name, st in wav_stats.items():
        extra = ''
        if 'seg1_gpu_apu_lufs' in st:
            extra = f" | Seg1(GPU+APU)={st['seg1_gpu_apu_lufs']:.2f}, Seg2(3Eng)={st['seg2_engines_lufs']:.2f} LUFS [{st['norm_mode']}]"
        print(f"  {name:28s} {st['duration_s']:5.1f}s  LUFS={st['lufs']:6.2f}  Peak={st['peak_dbfs']:6.2f} dBFS{extra}")
        print(f"    SHA256: {st['sha256']} ({st['bytes']} B)")

    p_sha = hashlib.sha256(plot_path.read_bytes()).hexdigest()
    print(f'\n[5] Diagnostic Plot: {plot_path} ({plot_path.stat().st_size} B)')
    print(f'    SHA256: {p_sha}')
    print('=' * 78)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--promoted', type=Path, default=DEFAULT_PROMOTED, help='Promoted SPACE-02 Wwise project dir')
    parser.add_argument('--baseline', type=Path, default=DEFAULT_BASELINE, help='Pre-SPACE-02 ACCEL-02 baseline dir')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT, help='Output directory for SPACE-02 WAVs and PNG')
    args = parser.parse_args()

    sp = SpatialWwiseProject(
        args.promoted,
        fallback_sfx_dir=args.promoted / 'Originals' / 'SFX',
        fallback_att_dir=args.promoted / 'Attenuations',
        label='SPACE-02',
    )
    base = SpatialWwiseProject(
        args.baseline,
        fallback_sfx_dir=args.promoted / 'Originals' / 'SFX',
        fallback_att_dir=args.promoted / 'Attenuations',
        label='ACCEL-02',
    )

    metrics = compute_objective_metrics(base, sp)
    wav_stats, walk_data = render_walk_outputs(base, sp, args.out)
    plot_path = args.out / 'SPACE-02-graph.png'
    plot_space02(sp, walk_data, metrics, plot_path)
    print_report(sp, metrics, wav_stats, plot_path)


if __name__ == '__main__':
    main()
