"""Offline Wwise-faithful renderer & acoustic diagnostic for DOOR-01 (cockpit bulkhead door).

Dynamically parses Wwise Events, recursive BlendContainer/Sound hierarchies
(dual-path Closed/Open branches with additive Volume/Pitch/Lowpass inheritance
and nearest-override 3D Positioning/Attenuation), Attenuation ShareSets,
Game Parameters (including D30KU_COCKPIT_DOOR RTPCRamping=2), Stage/sound.xml,
and Originals/SFX WAVs (falling back to active SPACE-02 Originals/SFX).

Outputs (in EngineAcousticV2 by default):
  - DOOR-01-cockpit-FE.wav        : FE seat (+18.19m) handle dead-zone + open/close (GPU+APU, 3-Eng)
  - DOOR-01-cabin-check.wav       : Two-sided barrier check: Fwd Cabin (+15m GPU+APU) & Rear (-11.5m 3-Eng+APU)
  - DOOR-01-walk-through-door.wav : Walk FE -> Fwd -> Mid -> Rear: Door CLOSED vs Door OPEN
  - DOOR-01-graph.png             : Dark-theme 3-panel Russian diagnostic figure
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
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parent
DEFAULT_SPACE02 = ROOT / 'Wwise03-R1B-Long2x'
DEFAULT_CANDIDATE = Path(r'C:\Users\chege\.bb\thread-storage\thr_kiad35ezth\DOOR-01-candidate')
DEFAULT_OUT = ROOT / 'EngineAcousticV2'

FS = 48000
CTRL_HOP = 128  # 2.667 ms Wwise-like audio frame
LN_005 = -math.log(0.005)

TARGET_LUFS = -22.0
PEAK_CEIL = 10.0 ** (-1.55 / 20.0)  # strictly <= -1.5 dBFS

Z_CAPTAIN = 19.38
Z_FE = 18.19
Z_DOOR = 17.59
Z_FWD = 15.0
Z_MID = 3.0
Z_REAR = -11.5
Z_TAIL_END = -12.0
Y_CABIN = 0.76

ENGINE_PHASE_OFFSET = {1: 0.0, 2: 0.3217 * FS, 3: 0.6434 * FS}


def db(x):
    return 20.0 * np.log10(np.maximum(1e-12, x))


def rms_db(x):
    return float(db(np.sqrt(np.mean(np.square(x, dtype=np.float64)))))


def peak_db(x):
    return float(db(np.max(np.abs(x))))


def wwise_lpf_pct_to_hz(lpf_pct):
    """Exact Audiokinetic Wwise LPF (0..100%) -> cutoff Hz curve."""
    arr = np.clip(np.asarray(lpf_pct, dtype=np.float64), 0.0, 100.0)
    hz = np.where(
        arr <= 30.0,
        20000.0 - (13000.0 / 30.0) * arr,
        np.maximum(20.0, 7000.0 * (0.65 ** ((arr - 30.0) / 5.0))),
    )
    return float(hz) if np.ndim(lpf_pct) == 0 else hz


def _butter2_lpf_coeffs(fc: float, fs: float = FS):
    fc = max(20.0, min(fc, 0.48 * fs))
    w0 = 2.0 * math.pi * fc / fs
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / math.sqrt(2.0)
    b0 = (1.0 - cw) * 0.5
    b1 = 1.0 - cw
    b2 = b0
    a0 = 1.0 + alpha
    a1 = -2.0 * cw
    a2 = 1.0 - alpha
    return (b0 / a0, b1 / a0, b2 / a0), (1.0, a1 / a0, a2 / a0)


def apply_time_varying_lpf(audio: np.ndarray, lpf_pct_ctrl: np.ndarray, hop: int = CTRL_HOP) -> np.ndarray:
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
        fc = 20000.0 if pct <= 0.05 else wwise_lpf_pct_to_hz(pct)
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
class ResolvedSoundLeaf:
    """Flattened leaf Sound with complete inherited Volume/Pitch/Lowpass RTPCs & Positioning."""
    name: str
    wav_name: str
    wav_path: Path
    base_vol: float
    base_pitch: float
    base_lpf: float
    rtpcs: list  # all ancestor + self RTPCs (additive per property)
    attenuation_name: str | None
    spatial_3d: int


@dataclass
class EmitterDef:
    event_name: str
    root_name: str
    position: np.ndarray | None
    leaves: list
    phase_offset: float


class DoorWwiseProject:
    """Recursive Wwise parser supporting arbitrarily nested dual-path BlendContainers."""

    def __init__(self, proj_dir: Path, fallback_proj_dir: Path | None = None, label: str = ''):
        self.proj_dir = Path(proj_dir)
        self.fallback_dir = Path(fallback_proj_dir) if fallback_proj_dir else None
        self.label = label or self.proj_dir.name

        am_matches = list((self.proj_dir / 'Actor-Mixer Hierarchy').rglob('D30KU_Tu154M.wwu'))
        if not am_matches:
            raise FileNotFoundError(f'D30KU_Tu154M.wwu not found under {self.proj_dir / "Actor-Mixer Hierarchy"}')
        self.am_path = am_matches[0]
        self.gp_path = self.proj_dir / 'Game Parameters' / 'D30KU_Tu154M.wwu'
        self.sxml_path = self.proj_dir / 'Stage' / 'sound.xml'

        self.game_params = self._parse_game_params()
        self.attenuations = self._parse_attenuations()
        self.positions = self._parse_sound_xml_positions()
        self.event_targets = self._parse_event_targets()
        self.am_root = ET.parse(self.am_path).getroot()
        self._id_map = {el.get('ID'): el for el in self.am_root.iter() if el.get('ID')}
        self._wav_cache: dict[Path, np.ndarray] = {}

        self.emitters: dict[str, EmitterDef] = self._build_emitters()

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
        pts = [(float(pt.findtext('XPos')), float(pt.findtext('YPos'))) for pt in usage.findall('.//PointList/Point')]
        if not pts:
            return None, None
        pts.sort(key=lambda p: p[0])
        return np.array([p[0] for p in pts], dtype=np.float64), np.array([p[1] for p in pts], dtype=np.float64)

    def _parse_attenuations(self) -> dict[str, AttenuationShareSet]:
        out: dict[str, AttenuationShareSet] = {}
        dirs = []
        if self.fallback_dir is not None and (self.fallback_dir / 'Attenuations').is_dir():
            dirs.append(self.fallback_dir / 'Attenuations')
        if (self.proj_dir / 'Attenuations').is_dir() and (self.proj_dir / 'Attenuations') not in dirs:
            dirs.append(self.proj_dir / 'Attenuations')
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
                    sx, sy = self._parse_att_curve(att, 'SpreadUsage')
                    out[name] = AttenuationShareSet(
                        name=name, radius_max=rmax,
                        vol_xp=vx, vol_yp=vy,
                        lpf_xp=lx, lpf_yp=ly,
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

    def _parse_event_targets(self) -> dict[str, tuple[str | None, str | None]]:
        """Map Play_D30KU_Tu154M_<event> -> (target_name, target_id)."""
        ev_dirs = []
        if self.fallback_dir is not None and (self.fallback_dir / 'Events').is_dir():
            ev_dirs.append(self.fallback_dir / 'Events')
        if (self.proj_dir / 'Events').is_dir() and (self.proj_dir / 'Events') not in ev_dirs:
            ev_dirs.append(self.proj_dir / 'Events')
        targets = {}
        for d in ev_dirs:
            for wwu in sorted(d.rglob('*.wwu')):
                tree = ET.parse(wwu)
                for ev in tree.iter('Event'):
                    nm = ev.get('Name') or ''
                    act = ev.find('.//Action')
                    ref = act.find("./ReferenceList/Reference[@Name='Target']/ObjectRef") if act is not None else None
                    if ref is not None:
                        targets[nm] = (ref.get('Name'), ref.get('ID'))
        return targets

    def _parse_rtpcs(self, obj) -> list[RtpcCurve]:
        curves = []
        # Direct ObjectLists/ObjectList[@Name='RTPC']/Local/RTPC or ObjectLists//RTPC on THIS element only
        ol = obj.find('./ObjectLists')
        if ol is None:
            return curves
        for rt in ol.findall('.//RTPC'):
            prop_el = rt.find("./PropertyList/Property[@Name='PropertyName']")
            if prop_el is None:
                prop_el = rt.find('.//Property')
            prop = prop_el.get('Value')
            ref = rt.find("./ReferenceList/Reference[@Name='ControlInput']/ObjectRef")
            if ref is None:
                ref = rt.find('.//ObjectRef')
            gp_name = ref.get('Name')
            pts = [(float(pt.findtext('XPos')), float(pt.findtext('YPos'))) for pt in rt.findall('.//PointList/Point')]
            pts.sort(key=lambda pair: pair[0])
            curves.append(RtpcCurve(
                prop=prop, gp_name=gp_name,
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
        if self.fallback_dir is not None:
            fb = self.fallback_dir / 'Originals' / 'SFX' / wav_name
            if fb.is_file():
                return fb
        raise FileNotFoundError(f'WAV not found in {self.proj_dir} or fallback: {wav_name}')

    def _collect_leaves(
        self,
        el: ET.Element,
        acc_vol: float,
        acc_pitch: float,
        acc_lpf: float,
        acc_rtpcs: list[RtpcCurve],
        inh_att: str | None,
        inh_3d: int,
        out_leaves: list[ResolvedSoundLeaf],
    ):
        vol = acc_vol + float(_prop_text(el, 'Volume', 0.0))
        pitch = acc_pitch + float(_prop_text(el, 'Pitch', 0.0))
        lpf = acc_lpf + float(_prop_text(el, 'Lowpass', 0.0))
        rtpcs = acc_rtpcs + self._parse_rtpcs(el)

        if _prop_bool(el, 'OverridePositioning', False):
            eff_att = self._att_ref_name(el)
            eff_3d = int(float(_prop_text(el, '3DSpatialization', 0)))
        else:
            eff_att = inh_att
            eff_3d = inh_3d

        if el.tag == 'Sound':
            wav_name = el.findtext('.//AudioFile')
            if wav_name:
                out_leaves.append(ResolvedSoundLeaf(
                    name=el.get('Name') or wav_name,
                    wav_name=wav_name,
                    wav_path=self._resolve_wav(wav_name),
                    base_vol=vol,
                    base_pitch=pitch,
                    base_lpf=lpf,
                    rtpcs=rtpcs,
                    attenuation_name=eff_att,
                    spatial_3d=eff_3d,
                ))
            return

        cl = el.find('./ChildrenList')
        if cl is not None:
            for child in cl:
                if child.tag in ('BlendContainer', 'ActorMixer', 'RandomSequenceContainer', 'SwitchContainer', 'Sound'):
                    self._collect_leaves(child, vol, pitch, lpf, rtpcs, eff_att, eff_3d, out_leaves)

    def _find_event_root(self, event_name: str, fallback_names: tuple[str, ...]) -> ET.Element:
        ev_key = f'Play_D30KU_Tu154M_{event_name}'
        if ev_key in self.event_targets:
            tname, tid = self.event_targets[ev_key]
            if tid and tid in self._id_map:
                return self._id_map[tid]
            if tname:
                for tag in ('BlendContainer', 'Sound', 'ActorMixer'):
                    el = self.am_root.find(f".//{tag}[@Name='{tname}']")
                    if el is not None:
                        return el
        for nm in fallback_names:
            for tag in ('BlendContainer', 'Sound'):
                el = self.am_root.find(f".//{tag}[@Name='{nm}']")
                if el is not None:
                    return el
        raise KeyError(f'Could not resolve Actor-Mixer target for event {event_name}')

    def _build_emitters(self) -> dict[str, EmitterDef]:
        specs = [
            ('e1', 'e1_inside_continuous', ('d30_e1_inside_continuous',), ENGINE_PHASE_OFFSET[1]),
            ('e2', 'e2_inside_continuous', ('d30_e2_inside_continuous',), ENGINE_PHASE_OFFSET[2]),
            ('e3', 'e3_inside_continuous', ('d30_e3_inside_continuous',), ENGINE_PHASE_OFFSET[3]),
            ('apu', 'apu_inside_rpm', ('d30_apu_run_inside_rpm', 'd30_apu_inside_rpm'), 0.17 * FS),
            ('gpu', 'gpu_v4_inside', ('d30_gpu_v4_inside',), 0.0),
        ]
        emitters = {}
        for key, ev_name, fb_names, phase_off in specs:
            root_el = self._find_event_root(ev_name, fb_names)
            leaves: list[ResolvedSoundLeaf] = []
            self._collect_leaves(root_el, 0.0, 0.0, 0.0, [], None, 0, leaves)
            emitters[key] = EmitterDef(
                event_name=ev_name,
                root_name=root_el.get('Name') or ev_name,
                position=self.positions.get(ev_name),
                leaves=leaves,
                phase_offset=phase_off,
            )
        return emitters

    def read_wav(self, path: Path) -> np.ndarray:
        if path in self._wav_cache:
            return self._wav_cache[path]
        with wave.open(str(path), 'rb') as wf:
            sr, sw, ch, n = wf.getframerate(), wf.getsampwidth(), wf.getnchannels(), wf.getnframes()
            if sr != FS or sw != 2 or ch not in (1, 2):
                raise ValueError(f'Unsupported WAV {path}: {sr}Hz {ch}ch {sw*8}bit')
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
        em = self.emitters[key]
        n_ctrl = len(ctrl_t)
        dt = float(ctrl_t[1] - ctrl_t[0]) if n_ctrl > 1 else (CTRL_HOP / FS)
        sample_t = np.arange(n_samples, dtype=np.float64) / FS

        needed_gps = {c.gp_name for lf in em.leaves for c in lf.rtpcs}
        vals = {}
        for gp_name in needed_gps:
            raw = np.broadcast_to(np.asarray(rtpc_raw_ctrl[gp_name], dtype=np.float64), (n_ctrl,))
            vals[gp_name] = self.filter_rtpc(gp_name, raw, dt) if apply_ramping else raw.copy()

        if em.position is not None:
            delta = em.position[None, :] - listener_xyz_ctrl
            dist_ctrl = np.linalg.norm(delta, axis=1)
            horiz = np.hypot(delta[:, 0], delta[:, 2])
            sin_az = np.where(horiz > 1e-6, delta[:, 0] / horiz, 0.0)
        else:
            dist_ctrl = np.zeros(n_ctrl, dtype=np.float64)
            sin_az = np.zeros(n_ctrl, dtype=np.float64)

        stereo_out = np.zeros((n_samples, 2), dtype=np.float64)

        for lf in em.leaves:
            att = self.attenuations.get(lf.attenuation_name) if (lf.spatial_3d == 2 and lf.attenuation_name) else None
            att_vol = att.eval_vol_db(dist_ctrl) if (att is not None and em.position is not None) else 0.0
            att_lpf = att.eval_lpf_pct(dist_ctrl) if (att is not None and em.position is not None) else 0.0
            att_spread = att.eval_spread_pct(dist_ctrl) if (att is not None and em.position is not None) else None

            vol_db = lf.base_vol + self._eval_curves(lf.rtpcs, 'Volume', vals, n_ctrl) + att_vol
            if float(np.max(vol_db)) <= -120.0:
                continue
            pitch_cents = lf.base_pitch + self._eval_curves(lf.rtpcs, 'Pitch', vals, n_ctrl)
            lpf_pct = np.clip(lf.base_lpf + self._eval_curves(lf.rtpcs, 'Lowpass', vals, n_ctrl) + att_lpf, 0.0, 100.0)

            gain_ctrl = np.where(vol_db <= -190.0, 0.0, 10.0 ** (vol_db / 20.0))
            speed_ctrl = 2.0 ** (pitch_cents / 1200.0)
            gain = np.interp(sample_t, ctrl_t, gain_ctrl)
            speed = np.interp(sample_t, ctrl_t, speed_ctrl)

            pcm = self.read_wav(lf.wav_path)
            L = pcm.shape[0]
            phase = (em.phase_offset + np.cumsum(speed)) % L
            j = phase.astype(np.int64)
            x = phase - j
            if pcm.ndim == 1:
                a, b, c, d = pcm[(j - 1) % L], pcm[j], pcm[(j + 1) % L], pcm[(j + 2) % L]
                y = b + 0.5 * x * (c - a + x * (2.0 * a - 5.0 * b + 4.0 * c - d + x * (3.0 * (b - c) + d - a)))
            else:
                x2 = x[:, None]
                a, b, c, d = pcm[(j - 1) % L], pcm[j], pcm[(j + 1) % L], pcm[(j + 2) % L]
                y = b + 0.5 * x2 * (c - a + x2 * (2.0 * a - 5.0 * b + 4.0 * c - d + x2 * (3.0 * (b - c) + d - a)))

            y = apply_time_varying_lpf(y, lpf_pct, hop=CTRL_HOP)

            if lf.spatial_3d == 2 and em.position is not None:
                sp_frac = (att_spread / 100.0) if att_spread is not None else np.zeros(n_ctrl, dtype=np.float64)
                eff_pan_ctrl = np.clip(sin_az * (1.0 - sp_frac), -1.0, 1.0)
                theta_ctrl = (eff_pan_ctrl + 1.0) * (math.pi / 4.0)
                gL = np.interp(sample_t, ctrl_t, np.cos(theta_ctrl))
                gR = np.interp(sample_t, ctrl_t, np.sin(theta_ctrl))
                if y.ndim == 1:
                    stereo_out[:, 0] += y * gain * gL
                    stereo_out[:, 1] += y * gain * gR
                else:
                    w_st = np.interp(sample_t, ctrl_t, sp_frac)
                    mono = 0.70710678 * (y[:, 0] + y[:, 1])
                    stereo_out[:, 0] += gain * (w_st * y[:, 0] + (1.0 - w_st) * mono * gL)
                    stereo_out[:, 1] += gain * (w_st * y[:, 1] + (1.0 - w_st) * mono * gR)
            else:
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


def door_fe_trajectory(ctrl_t: np.ndarray) -> np.ndarray:
    """16 s FE door demo: -0.8 (0-2.5) -> +0.1 dead-zone (2.5-4.5) -> +1.0 open (4.5-6.0)
    -> hold open (6.0-10.5) -> +0.1 close (10.5-12.0) -> -0.8 lock (12.0-13.5) -> hold closed (13.5-16.0)."""
    x = np.full_like(ctrl_t, -0.80)
    m1 = (ctrl_t >= 2.5) & (ctrl_t < 4.5)
    x[m1] = -0.80 + 0.90 * smoothstep((ctrl_t[m1] - 2.5) / 2.0)
    m2 = (ctrl_t >= 4.5) & (ctrl_t < 6.0)
    x[m2] = 0.10 + 0.90 * smoothstep((ctrl_t[m2] - 4.5) / 1.5)
    m3 = (ctrl_t >= 6.0) & (ctrl_t < 10.5)
    x[m3] = 1.00
    m4 = (ctrl_t >= 10.5) & (ctrl_t < 12.0)
    x[m4] = 1.00 - 0.90 * smoothstep((ctrl_t[m4] - 10.5) / 1.5)
    m5 = (ctrl_t >= 12.0) & (ctrl_t < 13.5)
    x[m5] = 0.10 - 0.90 * smoothstep((ctrl_t[m5] - 12.0) / 1.5)
    return x


def door_cabin_toggle_trajectory(ctrl_t: np.ndarray) -> np.ndarray:
    """13 s cabin check: closed (-0.8, 0-2.5) -> open (+1.0, 2.5-4.0) -> hold (4.0-8.5)
    -> close (-0.8, 8.5-10.0) -> hold (10.0-13.0)."""
    x = np.full_like(ctrl_t, -0.80)
    m1 = (ctrl_t >= 2.5) & (ctrl_t < 4.0)
    x[m1] = -0.80 + 1.80 * smoothstep((ctrl_t[m1] - 2.5) / 1.5)
    m2 = (ctrl_t >= 4.0) & (ctrl_t < 8.5)
    x[m2] = 1.00
    m3 = (ctrl_t >= 8.5) & (ctrl_t < 10.0)
    x[m3] = 1.00 - 1.80 * smoothstep((ctrl_t[m3] - 8.5) / 1.5)
    return x


def walk_through_door_z(ctrl_t: np.ndarray) -> np.ndarray:
    """14 s walk: FE (+18.19, 0-2.0) -> Fwd (+15.0, 2.0-4.5 crossing doorway +17.59 @~2.6s)
    -> Rear (-11.5, 4.5-11.5) -> Hold Rear (11.5-14.0)."""
    z = np.full_like(ctrl_t, Z_FE)
    m1 = (ctrl_t >= 2.0) & (ctrl_t < 4.5)
    z[m1] = Z_FE + (Z_FWD - Z_FE) * smoothstep((ctrl_t[m1] - 2.0) / 2.5)
    m2 = (ctrl_t >= 4.5) & (ctrl_t < 11.5)
    z[m2] = Z_FWD + (Z_REAR - Z_FWD) * smoothstep((ctrl_t[m2] - 4.5) / 7.0)
    m3 = ctrl_t >= 11.5
    z[m3] = Z_REAR
    return z


def make_rtpcs(n_ctrl: int, door_val, eng_mode: str = 'mid') -> dict[str, np.ndarray]:
    if eng_mode == 'mid':
        n2_1, n1_1, n2_2, n1_2, n2_3, n1_3, ig = 81.5, 58.5, 82.5, 60.5, 82.0, 59.5, 0.85
    else:  # idle_low for walk-through-door with GPU+APU+Engines all audible
        n2_1, n1_1, n2_2, n1_2, n2_3, n1_3, ig = 68.0, 32.0, 68.5, 32.8, 68.2, 32.4, 0.76
    return {
        'D30KU_T154SND_MASTER_CUT': np.zeros(n_ctrl),
        'D30KU_DEV_GPU_ATTEN_PCT': np.zeros(n_ctrl),
        'D30KU_GPU_IDLE_GAIN': np.zeros(n_ctrl),
        'D30KU_GPU_RUN_GAIN': np.ones(n_ctrl),
        'D30KU_GPU_LOAD': np.full(n_ctrl, 0.5),
        'D30KU_GPU_DIP': np.zeros(n_ctrl),
        'D30KU_APU_RPM': np.full(n_ctrl, 100.0),
        'D30KU_COCKPIT_DOOR': np.broadcast_to(np.asarray(door_val, dtype=np.float64), (n_ctrl,)),
        'SIMVAR_TURB_ENG_N2_1': np.full(n_ctrl, n2_1),
        'SIMVAR_TURB_ENG_N1_1': np.full(n_ctrl, n1_1),
        'D30KU_T154SND_E1_INT_G': np.full(n_ctrl, ig),
        'SIMVAR_TURB_ENG_N2_2': np.full(n_ctrl, n2_2),
        'SIMVAR_TURB_ENG_N1_2': np.full(n_ctrl, n1_2),
        'D30KU_T154SND_E2_INT_G': np.full(n_ctrl, ig),
        'SIMVAR_TURB_ENG_N2_3': np.full(n_ctrl, n2_3),
        'SIMVAR_TURB_ENG_N1_3': np.full(n_ctrl, n1_3),
        'D30KU_T154SND_E3_INT_G': np.full(n_ctrl, ig),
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


def master_two_scenarios(seg1: np.ndarray, seg2: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Keep constant gain inside each scenario; match both scenarios around -22 LUFS."""
    g1 = 10.0 ** ((TARGET_LUFS - measure_lufs(seg1)) / 20.0)
    g2 = 10.0 ** ((TARGET_LUFS - measure_lufs(seg2)) / 20.0)
    s1, s2 = seg1 * g1, seg2 * g2
    pk = max(float(np.max(np.abs(s1))), float(np.max(np.abs(s2))))
    ceil = min(1.0, PEAK_CEIL / pk)
    s1, s2 = s1 * ceil, s2 * ceil
    out = np.concatenate([s1, np.zeros((FS, 2)), s2], axis=0)
    return out, measure_lufs(s1), measure_lufs(s2)


def render_static_seat(proj: DoorWwiseProject, z_m: float, door_val: float, dur_s: float = 3.0):
    n_s, ct = make_ctrl_grid(dur_s)
    xyz = np.tile(np.array([0.0, Y_CABIN, z_m]), (len(ct), 1))
    rt = make_rtpcs(len(ct), door_val, eng_mode='mid')
    out = {}
    for k in ('gpu', 'apu', 'e1', 'e2', 'e3'):
        st = proj.render_emitter(k, xyz, rt, n_s, ct, apply_ramping=False)
        out[k] = st
    out['eng3'] = out['e1'] + out['e2'] + out['e3']
    out['ga'] = out['gpu'] + out['apu']
    return out


def compute_metrics(sp02: DoorWwiseProject, door: DoorWwiseProject):
    """Run all objective numeric verification metrics for DOOR-01."""
    def _stats(st):
        hf = band_rms_db(st, 1500.0, 5000.0)
        lf = band_rms_db(st, 20.0, 250.0)
        return dict(rms=rms_db(st), hf=hf, lf=lf, hf_lf=hf - lf)

    # 1. FE seat closed (x=0.0) vs SPACE-02 baseline
    sp_fe = render_static_seat(sp02, Z_FE, 0.0)
    d_fe_cl = render_static_seat(door, Z_FE, 0.0)
    d_fe_op = render_static_seat(door, Z_FE, 1.0)
    d_fe_lk = render_static_seat(door, Z_FE, -0.8)
    d_fe_dz = render_static_seat(door, Z_FE, 0.10)

    # 2. Forward cabin (Z=+15.0m) closed vs open
    d_fwd_cl = render_static_seat(door, Z_FWD, 0.0)
    d_fwd_op = render_static_seat(door, Z_FWD, 1.0)

    # 3. Rear cabin (Z=-11.5m) closed vs open
    d_rear_cl = render_static_seat(door, Z_REAR, 0.0)
    d_rear_op = render_static_seat(door, Z_REAR, 1.0)

    keys = ('gpu', 'apu', 'e1', 'e2', 'e3', 'eng3')
    m = dict(
        fe_closed_vs_space02={k: (_stats(sp_fe[k]), _stats(d_fe_cl[k])) for k in keys},
        fe_open_vs_closed={k: (_stats(d_fe_cl[k]), _stats(d_fe_op[k])) for k in keys},
        fe_deadzone_max_diff={k: float(np.max(np.abs(d_fe_lk[k] - d_fe_dz[k]))) for k in keys},
        fe_deadzone_rms_delta={k: round(rms_db(d_fe_dz[k]) - rms_db(d_fe_lk[k]), 4) for k in keys},
        fwd_open_vs_closed={k: (_stats(d_fwd_cl[k]), _stats(d_fwd_op[k])) for k in keys},
        rear_open_vs_closed={k: (_stats(d_rear_cl[k]), _stats(d_rear_op[k])) for k in keys},
        rear_max_abs_diff={k: float(np.max(np.abs(d_rear_op[k] - d_rear_cl[k]))) for k in keys},
    )
    return m


def render_audition_wavs(door: DoorWwiseProject, out_dir: Path):
    """Render all 3 DOOR-01 audition WAVs and return time-series traces for plotting."""
    wav_stats = {}

    # 1. DOOR-01-cockpit-FE.wav (33 s: 16s GPU+APU + 1s + 16s 3-Eng)
    n16, ct16 = make_ctrl_grid(16.0)
    xyz_fe = np.tile(np.array([0.0, Y_CABIN, Z_FE]), (len(ct16), 1))
    door_fe = door_fe_trajectory(ct16)
    rt_fe = make_rtpcs(len(ct16), door_fe, eng_mode='mid')

    fe_seg1_raw = (
        door.render_emitter('gpu', xyz_fe, rt_fe, n16, ct16, apply_ramping=True)
        + door.render_emitter('apu', xyz_fe, rt_fe, n16, ct16, apply_ramping=True)
    )
    fe_seg2_raw = (
        door.render_emitter('e1', xyz_fe, rt_fe, n16, ct16, apply_ramping=True)
        + door.render_emitter('e2', xyz_fe, rt_fe, n16, ct16, apply_ramping=True)
        + door.render_emitter('e3', xyz_fe, rt_fe, n16, ct16, apply_ramping=True)
    )
    fe_audio, fe_l1, fe_l2 = master_two_scenarios(fade_edges(fe_seg1_raw), fade_edges(fe_seg2_raw))
    st1 = save_stereo_wav(out_dir / 'DOOR-01-cockpit-FE.wav', fe_audio)
    st1['seg1_lufs'] = round(fe_l1, 2)
    st1['seg2_lufs'] = round(fe_l2, 2)
    wav_stats['DOOR-01-cockpit-FE.wav'] = st1

    # 2. DOOR-01-cabin-check.wav (27 s: 13s Fwd +15m GPU+APU + 1s + 13s Rear -11.5m 3-Eng+APU)
    n13, ct13 = make_ctrl_grid(13.0)
    door_cb = door_cabin_toggle_trajectory(ct13)
    rt_cb = make_rtpcs(len(ct13), door_cb, eng_mode='mid')

    xyz_fwd = np.tile(np.array([0.0, Y_CABIN, Z_FWD]), (len(ct13), 1))
    cb_seg1_raw = (
        door.render_emitter('gpu', xyz_fwd, rt_cb, n13, ct13, apply_ramping=True)
        + door.render_emitter('apu', xyz_fwd, rt_cb, n13, ct13, apply_ramping=True)
    )
    xyz_rear = np.tile(np.array([0.0, Y_CABIN, Z_REAR]), (len(ct13), 1))
    cb_seg2_raw = (
        door.render_emitter('e1', xyz_rear, rt_cb, n13, ct13, apply_ramping=True)
        + door.render_emitter('e2', xyz_rear, rt_cb, n13, ct13, apply_ramping=True)
        + door.render_emitter('e3', xyz_rear, rt_cb, n13, ct13, apply_ramping=True)
        + door.render_emitter('apu', xyz_rear, rt_cb, n13, ct13, apply_ramping=True)
    )
    cb_audio, cb_l1, cb_l2 = master_two_scenarios(fade_edges(cb_seg1_raw), fade_edges(cb_seg2_raw))
    st2 = save_stereo_wav(out_dir / 'DOOR-01-cabin-check.wav', cb_audio)
    st2['seg1_fwd_lufs'] = round(cb_l1, 2)
    st2['seg2_rear_lufs'] = round(cb_l2, 2)
    wav_stats['DOOR-01-cabin-check.wav'] = st2

    # 3. DOOR-01-walk-through-door.wav (29 s: 14s Door CLOSED + 1s + 14s Door OPEN, ONE common gain!)
    n14, ct14 = make_ctrl_grid(14.0)
    z14 = walk_through_door_z(ct14)
    xyz14 = np.stack((np.zeros_like(z14), np.full_like(z14, Y_CABIN), z14), axis=1)

    def _render_walk(door_val):
        rt = make_rtpcs(len(ct14), door_val, eng_mode='idle_low')
        acc = np.zeros((n14, 2), dtype=np.float64)
        for k in ('gpu', 'apu', 'e1', 'e2', 'e3'):
            acc += door.render_emitter(k, xyz14, rt, n14, ct14, apply_ramping=False)
        return fade_edges(acc)

    w_closed = _render_walk(0.0)
    w_open = _render_walk(1.0)
    w_raw = np.concatenate([w_closed, np.zeros((FS, 2)), w_open], axis=0)
    g_w = min(
        10.0 ** ((TARGET_LUFS - measure_lufs(np.concatenate([w_closed, w_open], axis=0))) / 20.0),
        PEAK_CEIL / float(np.max(np.abs(w_raw))),
    )
    w_audio = w_raw * g_w
    st3 = save_stereo_wav(out_dir / 'DOOR-01-walk-through-door.wav', w_audio)
    st3['closed_pass_lufs'] = round(measure_lufs(w_closed * g_w), 2)
    st3['open_pass_lufs'] = round(measure_lufs(w_open * g_w), 2)
    wav_stats['DOOR-01-walk-through-door.wav'] = st3

    # Also render exact phase-locked CLOSED reference trajectories (16s) for clean door-delta Panel 3
    rt_fe_closed = make_rtpcs(len(ct16), -0.80, eng_mode='mid')
    fe_apu_mov = door.render_emitter('apu', xyz_fe, rt_fe, n16, ct16, apply_ramping=True)
    fe_apu_cl = door.render_emitter('apu', xyz_fe, rt_fe_closed, n16, ct16, apply_ramping=False)
    fe_eng_cl = (
        door.render_emitter('e1', xyz_fe, rt_fe_closed, n16, ct16, apply_ramping=False)
        + door.render_emitter('e2', xyz_fe, rt_fe_closed, n16, ct16, apply_ramping=False)
        + door.render_emitter('e3', xyz_fe, rt_fe_closed, n16, ct16, apply_ramping=False)
    )
    xyz_rear16 = np.tile(np.array([0.0, Y_CABIN, Z_REAR]), (len(ct16), 1))
    rear16_mov = (
        door.render_emitter('e1', xyz_rear16, rt_fe, n16, ct16, apply_ramping=True)
        + door.render_emitter('e2', xyz_rear16, rt_fe, n16, ct16, apply_ramping=True)
        + door.render_emitter('e3', xyz_rear16, rt_fe, n16, ct16, apply_ramping=True)
    )
    rear16_cl = (
        door.render_emitter('e1', xyz_rear16, rt_fe_closed, n16, ct16, apply_ramping=False)
        + door.render_emitter('e2', xyz_rear16, rt_fe_closed, n16, ct16, apply_ramping=False)
        + door.render_emitter('e3', xyz_rear16, rt_fe_closed, n16, ct16, apply_ramping=False)
    )

    plot_traces = dict(
        ct16=ct16,
        door_fe=door_fe,
        fe_apu_mov=fe_apu_mov,
        fe_apu_cl=fe_apu_cl,
        fe_eng_mov=fe_seg2_raw,
        fe_eng_cl=fe_eng_cl,
        rear16_mov=rear16_mov,
        rear16_cl=rear16_cl,
    )
    return wav_stats, plot_traces


def _discover_door_sharesets(door: DoorWwiseProject):
    """Discover Closed and Open Attenuation ShareSets for Eng1/3 Air, Eng1/3 Body, APU, GPU."""
    def _pick(em_key, pred):
        em = door.emitters[em_key]
        names = sorted({lf.attenuation_name for lf in em.leaves if lf.attenuation_name and pred(lf)})
        cl = next((n for n in names if 'closed' in n.lower()), None)
        op = next((n for n in names if 'open' in n.lower()), None)
        return cl, op, em.position

    return dict(
        eng_air=_pick('e1', lambda lf: 'tone' in lf.name or 'whine' in lf.name),
        eng_body=_pick('e1', lambda lf: 'body' in lf.name or 'bed' in lf.name),
        apu=_pick('apu', lambda lf: True),
        gpu=_pick('gpu', lambda lf: True),
    )


def _window_rms_and_hflf(stereo: np.ndarray, win_s: float = 0.45, hop_s: float = 0.15):
    w, h = int(round(win_s * FS)), int(round(hop_s * FS))
    ts, rmss, hflfs = [], [], []
    for s0 in range(0, len(stereo) - w + 1, h):
        seg = stereo[s0:s0 + w]
        ts.append((s0 + 0.5 * w) / FS)
        rmss.append(rms_db(seg))
        hflfs.append(band_rms_db(seg, 1500.0, 5000.0) - band_rms_db(seg, 20.0, 250.0))
    return np.array(ts), np.array(rmss), np.array(hflfs)


def plot_door01(door: DoorWwiseProject, traces: dict, metrics: dict, out_path: Path):
    """Generate clean dark-theme 3-panel Russian diagnostic figure for DOOR-01."""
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

    ss = _discover_door_sharesets(door)
    z_grid = np.linspace(Z_CAPTAIN, Z_TAIL_END, 500)
    xyz_grid = np.stack((np.zeros_like(z_grid), np.full_like(z_grid, Y_CABIN), z_grid), axis=1)
    xyz_fe = np.array([0.0, Y_CABIN, Z_FE])

    series = [
        ('eng_air', 'Дв. 1/3 свист (air)', '#38bdf8'),
        ('eng_body', 'Дв. 1/3 корпус (body)', '#60a5fa'),
        ('apu', 'ВСУ (хвост)', '#fbbf24'),
        ('gpu', 'АПА / GPU (нос)', '#fb7185'),
    ]

    gp_door = door.game_params.get('D30KU_COCKPIT_DOOR')
    ramp_txt = (
        f'RTPCRamping={gp_door.ramping} ({gp_door.filter_up:.2f}/{gp_door.filter_down:.2f} с)'
        if gp_door else ''
    )

    fig = plt.figure(figsize=(13.6, 11.2), facecolor=bg_fig)
    gs = GridSpec(3, 1, figure=fig, height_ratios=[1.10, 0.98, 1.12],
                  left=0.075, right=0.915, top=0.885, bottom=0.062, hspace=0.40)

    fig.text(0.075, 0.955, 'Ту-154М   /   DOOR-01: двухсторонняя акустика двери кабины (L:T154_anim_cockpit_door)',
             fontsize=16.5, color='white', weight='bold')
    fig.text(0.075, 0.922,
             f'Dual-Path Bulkhead Crossfade  •  Порог двери Z = +17.59 м  •  Якорь БИ закрыто = 0.00 дБ  •  {ramp_txt}',
             fontsize=10.3, color=fg_sub)

    # --- Panel 1: Open (solid) vs Closed (dashed) VolumeDry relative to FE Closed ---
    ax1 = fig.add_subplot(gs[0])
    ax1.set_facecolor(bg_ax)
    for key, label, col in series:
        cl_name, op_name, pos = ss[key]
        if not cl_name or not op_name or pos is None:
            continue
        att_cl, att_op = door.attenuations[cl_name], door.attenuations[op_name]
        d_z = np.linalg.norm(pos[None, :] - xyz_grid, axis=1)
        d_fe = float(np.linalg.norm(pos - xyz_fe))
        ref_fe_cl = float(att_cl.eval_vol_db(d_fe))
        ax1.plot(z_grid, att_op.eval_vol_db(d_z) - ref_fe_cl, color=col, ls='-', lw=2.3, label=f'{label}: открыта')
        ax1.plot(z_grid, att_cl.eval_vol_db(d_z) - ref_fe_cl, color=col, ls='--', lw=1.7, alpha=0.82, label=f'{label}: закрыта')

    ax1.axhline(0.0, color='#94a3b8', lw=0.85, ls=':', alpha=0.6)
    ax1.axvspan(Z_CAPTAIN + 0.5, Z_DOOR, color='#1e293b', alpha=0.42)
    ax1.axvline(Z_DOOR, color='#f8fafc', lw=1.3, ls='-', alpha=0.85)
    ax1.axvline(Z_FE, color='#94a3b8', lw=0.8, ls='--', alpha=0.55)
    ax1.axvline(Z_FWD, color='#94a3b8', lw=0.75, ls=':', alpha=0.5)
    ax1.axvline(Z_REAR, color='#94a3b8', lw=0.8, ls='--', alpha=0.5)

    ax1.text(Z_DOOR - 0.25, 11.7, 'Дверь +17.59м', color='#f8fafc', fontsize=8.4, weight='bold', va='top', ha='left')
    ax1.text(Z_FE + 0.2, 11.7, 'БИ', color='#cbd5e1', fontsize=8.3, va='top', ha='right')
    ax1.text(Z_FWD - 0.25, 0.6, 'Пер. салон +15м', color='#cbd5e1', fontsize=8.0, va='bottom', ha='left')
    ax1.text(Z_REAR + 0.3, 11.7, 'Хвост −11.5м', color='#cbd5e1', fontsize=8.3, va='top', ha='right')

    ax1.set_xlim(Z_CAPTAIN + 0.5, Z_TAIL_END)
    ax1.set_ylim(-15.0, 12.6)
    ax1.set_title('1. VolumeDry (дБ отн. «БИ, дверь закрыта»): сплошные — открыта, пунктир — закрыта',
                  loc='left', color='white', fontsize=11.3, pad=8)
    ax1.set_xlabel('Координата Z, м  (кабина слева → салон и хвост справа)', color=fg_tick, fontsize=9.1, labelpad=4)
    ax1.set_ylabel('Δ VolumeDry, дБ', color=fg_tick, fontsize=9.3)
    ax1.xaxis.set_major_locator(MultipleLocator(4))
    ax1.yaxis.set_major_locator(MultipleLocator(4))
    ax1.grid(True, color=grid_col, ls='--', lw=0.7, alpha=0.6)
    ax1.tick_params(colors=fg_tick, labelsize=9, length=0, pad=5)
    for spn in ax1.spines.values():
        spn.set_visible(False)
    leg1 = ax1.legend(loc='lower left', bbox_to_anchor=(0.01, 0.02), ncol=2, fontsize=7.6, frameon=True,
                      facecolor='#0f172a', edgecolor='#334155', labelcolor='#e2e8f0', columnspacing=1.0)
    leg1.get_frame().set_alpha(0.92)

    # --- Panel 2: Open vs Closed LPF (kHz) across cabin Z ---
    ax2 = fig.add_subplot(gs[1], sharex=ax1)
    ax2.set_facecolor(bg_ax)
    for key, label, col in series:
        cl_name, op_name, pos = ss[key]
        if not cl_name or not op_name or pos is None:
            continue
        att_cl, att_op = door.attenuations[cl_name], door.attenuations[op_name]
        d_z = np.linalg.norm(pos[None, :] - xyz_grid, axis=1)
        ax2.plot(z_grid, wwise_lpf_pct_to_hz(att_op.eval_lpf_pct(d_z)) / 1000.0, color=col, ls='-', lw=2.2, label=label)
        ax2.plot(z_grid, wwise_lpf_pct_to_hz(att_cl.eval_lpf_pct(d_z)) / 1000.0, color=col, ls='--', lw=1.6, alpha=0.82)

    ax2.axvspan(Z_CAPTAIN + 0.5, Z_DOOR, color='#1e293b', alpha=0.42)
    ax2.axvline(Z_DOOR, color='#f8fafc', lw=1.3, ls='-', alpha=0.85)
    ax2.axvline(Z_FE, color='#94a3b8', lw=0.8, ls='--', alpha=0.5)
    ax2.axvline(Z_REAR, color='#94a3b8', lw=0.8, ls='--', alpha=0.5)

    ax2.set_ylim(2.0, 21.8)
    ax2.set_title('2. Дистанционный ФНЧ (кГц) по оси Z: сплошные — дверь открыта, пунктир — закрыта',
                  loc='left', color='white', fontsize=11.3, pad=8)
    ax2.set_xlabel('Координата Z, м  (нос → хвост)', color=fg_tick, fontsize=9.1, labelpad=4)
    ax2.set_ylabel('ФНЧ, кГц', color=fg_tick, fontsize=9.3)
    ax2.yaxis.set_major_locator(MultipleLocator(4))
    ax2.grid(True, color=grid_col, ls='--', lw=0.7, alpha=0.6)
    ax2.tick_params(colors=fg_tick, labelsize=9, length=0, pad=5)
    for spn in ax2.spines.values():
        spn.set_visible(False)
    leg2 = ax2.legend(loc='lower left', ncol=4, fontsize=8.0, frameon=True,
                      facecolor='#0f172a', edgecolor='#334155', labelcolor='#e2e8f0')
    leg2.get_frame().set_alpha(0.92)

    # --- Panel 3: Exact door-induced ΔRMS & Δ(HF/LF) during DOOR-01-cockpit-FE.wav + Rear invariance ---
    ax3 = fig.add_subplot(gs[2])
    ax3.set_facecolor(bg_ax)
    ax3r = ax3.twinx()

    t_ap, rms_ap_m, _ = _window_rms_and_hflf(traces['fe_apu_mov'])
    _, rms_ap_c, _ = _window_rms_and_hflf(traces['fe_apu_cl'])
    t_en, rms_en_m, hf_en_m = _window_rms_and_hflf(traces['fe_eng_mov'])
    _, rms_en_c, hf_en_c = _window_rms_and_hflf(traces['fe_eng_cl'])
    t_re, rms_re_m, _ = _window_rms_and_hflf(traces['rear16_mov'])
    _, rms_re_c, _ = _window_rms_and_hflf(traces['rear16_cl'])

    d_apu = rms_ap_m - rms_ap_c
    d_eng_rms = rms_en_m - rms_en_c
    d_eng_hf = hf_en_m - hf_en_c
    d_rear = rms_re_m - rms_re_c

    ax3.axvspan(2.5, 4.5, color='#334155', alpha=0.38)
    ax3.axvspan(12.0, 13.5, color='#334155', alpha=0.38)
    ax3.plot(t_ap, d_apu, color='#fbbf24', lw=2.3, label='БИ ВСУ: ΔRMS (+5.5 дБ)')
    ax3.plot(t_en, d_eng_rms, color='#38bdf8', lw=2.3, label='БИ 3 Дв.: ΔRMS (+2.2 дБ)')
    ax3.plot(t_re, d_rear, color='#34d399', lw=2.0, ls='-.', label='Хвост (−11.5м) 3 Дв.: ΔRMS (0.00 дБ)')
    ax3r.plot(t_en, d_eng_hf, color='#fb7185', lw=1.8, ls='--', alpha=0.95, label='БИ 3 Дв.: Δ(ВЧ/НЧ) (+2.9 дБ)')

    ax3.axvline(2.5, color='#94a3b8', lw=0.85, ls='--', alpha=0.55)
    ax3.axvline(4.5, color='#94a3b8', lw=0.85, ls='--', alpha=0.55)
    ax3.axvline(10.5, color='#94a3b8', lw=0.85, ls='--', alpha=0.55)
    ax3.text(2.62, 0.96, 'Ручка −0.8→+0.1\n(мёртвая зона)', transform=ax3.get_xaxis_transform(),
             color='#cbd5e1', fontsize=7.8, va='top', ha='left')
    ax3.text(4.62, 0.96, 'Открытие\n+0.1→+1.0', transform=ax3.get_xaxis_transform(),
             color='#cbd5e1', fontsize=7.8, va='top', ha='left')
    ax3.text(10.35, 0.96, 'Закрытие\n+1.0→+0.1', transform=ax3.get_xaxis_transform(),
             color='#cbd5e1', fontsize=7.8, va='top', ha='right')

    ax3.set_xlim(0.0, 16.0)
    ax3.set_ylim(-0.7, 7.6)
    ax3r.set_ylim(-0.7, 7.6)
    ax3.set_title('3. Сценарий DOOR-01-cockpit-FE.wav: чистый отклик на дверь ΔRMS и Δ(ВЧ/НЧ) + инвариантность хвоста',
                  loc='left', color='white', fontsize=10.8, pad=8)
    ax3.set_xlabel('Время цикла открытия/закрытия двери, с', color=fg_tick, fontsize=9.1, labelpad=5)
    ax3.set_ylabel('Δ RMS отн. закрытой, дБ', color=fg_tick, fontsize=9.2)
    ax3r.set_ylabel('Δ (1.5–5 кГц / 20–250 Гц), дБ', color='#94a3b8', fontsize=9.0, labelpad=8)
    ax3.xaxis.set_major_locator(MultipleLocator(2))
    ax3.yaxis.set_major_locator(MultipleLocator(2))
    ax3r.yaxis.set_major_locator(MultipleLocator(2))
    ax3.grid(True, color=grid_col, ls='--', lw=0.7, alpha=0.6)
    ax3.tick_params(colors=fg_tick, labelsize=9, length=0, pad=5)
    ax3r.tick_params(colors='#94a3b8', labelsize=8.8, length=0, pad=5)
    for spn in list(ax3.spines.values()) + list(ax3r.spines.values()):
        spn.set_visible(False)

    h3a, l3a = ax3.get_legend_handles_labels()
    h3b, l3b = ax3r.get_legend_handles_labels()
    leg3 = ax3.legend(h3a + h3b, l3a + l3b, loc='upper right', bbox_to_anchor=(0.995, 0.97),
                      ncol=1, fontsize=7.8, frameon=True,
                      facecolor='#0f172a', edgecolor='#334155', labelcolor='#e2e8f0')
    leg3.get_frame().set_alpha(0.92)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=135, facecolor=bg_fig)
    plt.close(fig)


def print_report(door: DoorWwiseProject, metrics: dict, wav_stats: dict, plot_path: Path):
    print('=' * 78)
    print(f'DOOR-01 OFFLINE TWO-SIDED BULKHEAD DIAGNOSTIC  |  candidate: {door.proj_dir}')
    print('=' * 78)

    gp = door.game_params.get('D30KU_COCKPIT_DOOR')
    if gp:
        print(f'\n[1] D30KU_COCKPIT_DOOR: min={gp.min_val} max={gp.max_val} init={gp.initial} '
              f'ramping={gp.ramping} up={gp.filter_up:.2f}s down={gp.filter_down:.2f}s')

    print('\n[2] FE Seat (+18.19m) Door CLOSED (0.0) vs SPACE-02 Baseline (target 0.00 dB):')
    for k, (sb, sd) in metrics['fe_closed_vs_space02'].items():
        print(f"  {k:5s}  SPACE-02={sb['rms']:7.2f}  DOOR-01={sd['rms']:7.2f}  "
              f"ΔRMS={sd['rms']-sb['rms']:+6.3f} dB  Δ(HF/LF)={sd['hf_lf']-sb['hf_lf']:+6.3f} dB")

    print('\n[3] FE Seat (+18.19m) Door CLOSED (0.0) -> OPEN (+1.0) Acoustic Delta:')
    for k, (sc, so) in metrics['fe_open_vs_closed'].items():
        print(f"  {k:5s}  Closed={sc['rms']:7.2f} -> Open={so['rms']:7.2f}  "
              f"ΔRMS={so['rms']-sc['rms']:+6.2f} dB  Δ(HF/LF)={so['hf_lf']-sc['hf_lf']:+6.2f} dB")

    print('\n[4] Handle/Lock Dead-Zone (-0.80 vs +0.10 at FE, target 0.000000):')
    for k in ('gpu', 'apu', 'e1', 'e2', 'e3', 'eng3'):
        print(f"  {k:5s}  max|diff|={metrics['fe_deadzone_max_diff'][k]:.6f}  "
              f"ΔRMS={metrics['fe_deadzone_rms_delta'][k]:+.4f} dB")

    print('\n[5] Forward Cabin (+15.0m) Door CLOSED -> OPEN (GPU rises, Engines/APU unchanged):')
    for k, (sc, so) in metrics['fwd_open_vs_closed'].items():
        print(f"  {k:5s}  Closed={sc['rms']:7.2f} -> Open={so['rms']:7.2f}  "
              f"ΔRMS={so['rms']-sc['rms']:+6.2f} dB  Δ(HF/LF)={so['hf_lf']-sc['hf_lf']:+6.2f} dB")

    print('\n[6] Rear Cabin (-11.5m) Door CLOSED -> OPEN (Engines/APU 0.000 dB invariant):')
    for k, (sc, so) in metrics['rear_open_vs_closed'].items():
        print(f"  {k:5s}  Closed={sc['rms']:7.2f} -> Open={so['rms']:7.2f}  "
              f"ΔRMS={so['rms']-sc['rms']:+6.3f} dB  max|diff|={metrics['rear_max_abs_diff'][k]:.6f}")

    print('\n[7] Rendered Audition WAVs (48 kHz stereo PCM16):')
    for name, st in wav_stats.items():
        extra = ''
        if 'seg1_lufs' in st:
            extra = f" | Seg1={st['seg1_lufs']:.2f}, Seg2={st['seg2_lufs']:.2f} LUFS"
        elif 'seg1_fwd_lufs' in st:
            extra = f" | Fwd={st['seg1_fwd_lufs']:.2f}, Rear={st['seg2_rear_lufs']:.2f} LUFS"
        elif 'closed_pass_lufs' in st:
            extra = f" | Closed={st['closed_pass_lufs']:.2f}, Open={st['open_pass_lufs']:.2f} LUFS"
        print(f"  {name:32s} {st['duration_s']:5.1f}s  LUFS={st['lufs']:6.2f}  Peak={st['peak_dbfs']:6.2f} dBFS{extra}")
        print(f"    SHA256: {st['sha256']} ({st['bytes']} B)")

    p_sha = hashlib.sha256(plot_path.read_bytes()).hexdigest()
    print(f'\n[8] Diagnostic Plot: {plot_path} ({plot_path.stat().st_size} B)')
    print(f'    SHA256: {p_sha}')
    print('=' * 78)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--space02', type=Path, default=DEFAULT_SPACE02, help='Active SPACE-02 baseline project dir')
    parser.add_argument('--candidate', type=Path, default=DEFAULT_CANDIDATE, help='DOOR-01 candidate directory')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT, help='Output directory for DOOR-01 WAVs and PNG')
    args = parser.parse_args()

    sp02 = DoorWwiseProject(args.space02, fallback_proj_dir=args.space02, label='SPACE-02')
    door = DoorWwiseProject(args.candidate, fallback_proj_dir=args.space02, label='DOOR-01')

    metrics = compute_metrics(sp02, door)
    wav_stats, traces = render_audition_wavs(door, args.out)
    plot_path = args.out / 'DOOR-01-graph.png'
    plot_door01(door, traces, metrics, plot_path)
    print_report(door, metrics, wav_stats, plot_path)


if __name__ == '__main__':
    main()
