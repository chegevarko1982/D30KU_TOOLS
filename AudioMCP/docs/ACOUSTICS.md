# Propagation and comparative listening

## Transfer

`audio_acoustic_transfer` returns calculated pressure gain in dB relative to a free-field microphone at `reference_m`. An ideal point source at twice the reference distance gives −6.0206 dB. All positions are metres in a common right-handed or left-handed frame with Y up. Supply both `source_m` and `listener_m` to replace scalar `distance_m` by their Euclidean distance. Frequency-dependent quantities accept numbers or ordered arrays of [Hz, value] pairs. The model interpolates values linearly in log frequency, holding endpoints flat. Curves can contain at most 256 points.

Example arguments for an illustrative, uncalibrated source

```json
{
  "reference_m": 2,
  "frequencies_hz": [125, 1000, 4000],
  "model": {
    "source_m": [0, 1, 0],
    "listener_m": [3, 2, 0],
    "speed_m_s": 343,
    "ground_y_m": 0,
    "ground_rho": [[125, 0.8], [4000, 0.4]],
    "extra_paths": [{"length_m": 7, "rho": -0.15}],
    "air_db_m": [[125, 0.001], [4000, 0.03]],
    "shielding_db": 2,
    "directivity_db": -1,
    "fuselage_db": [[125, 8], [4000, 30]],
    "window_fraction": 0.2,
    "window_db": 12,
    "door_fraction": 0.1,
    "door_db": 16,
    "structural_fraction": 0.03,
    "structural_db": [[125, 4], [4000, 45]],
    "eq_db": 0,
    "include_delay": true,
    "coherent": true,
    "provenance": "estimated"
  }
}
```

For each path of length d and reference distance r the pressure factor is

```text
(r/d) * rho * sqrt(T) * 10^((directivity + EQ - shielding - air*(d-r))/20)
```

- Signed reflection coefficients range from −1 to +1. Direct pressure has coefficient 1. Ground reflection mirrors the source about the selected plane. Up to six additional paths may specify their own length and coefficient. Each shares the selected source directivity gain, air absorption, screening and cabin loss. Use direction-specific curves from the source polar diagram for different listeners. Atmospheric coefficients must be provided for the actual conditions.
- T is a sum of effective power fractions multiplied by 10^(-loss/10). The remainder is fuselage. This treats structural coupling, door and window transmission as independent energy shares. No structural resonances or aircraft-specific losses are assumed. All gains and losses default to 0 dB. Fractions default to zero. Set `eq_db` for artistic changes. Set `provenance` to estimated, measured, documented or artistic according to the supplied parameters. A label records caller provenance only.
- By default pressures add coherently with absolute source travel time d/c and phase −2πfd/c. With `include_delay=false` the phase term vanishes. Set `coherent=false` for a summed-energy calculation with undefined total phase. Phase at a null should be ignored. This is a static path model. It excludes Doppler, diffraction simulation and moving reflectors.

## Cabin audio

Use `audio_cabin_simulate` with `path`, `reference_m` and `model` from the preceding example, omitting `frequencies_hz`. Direct and reflected WAV stems accompany multipath renders. Coherent mode uses an 8193-tap Hann-windowed FIR per path, compensates the FIR centre delay and rounds travel time to the nearest sample. Allow for edge effects, pre-ringing and smoothing of narrow features. The optional `ir_path` is a mono or matching channel impulse response up to three seconds long at the source sample rate. It applies after transmission to every path. Avoid including reflections twice. Output preserves input frame count, sample rate and channel layout, truncating reverb tails. Above full scale the renderer chooses float WAV to preserve peaks. Other final mixes use 24-bit PCM. The renderer does not normalize.

### Existing GPU V3 project profile

Use `{"path":"external.wav","gpu_v3":"Captain"}` with **exterior** recordings. Other seats are `First_Officer` and `Flight_Engineer`. This exclusive option reads the [accepted transfer table](../../Tu154M-v0.5.5-Full/Research/GPU-Acoustic/GPU_V3_transfer.csv), SHA-256 prefix 341e96fcd8f0, originally computed by [gpu_acoustic_v3.py](../../Tu154M-v0.5.5-Full/Research/GPU-Acoustic/gpu_acoustic_v3.py). The script is never executed by the tool. A missing or changed table disables this preset. Geometry, 2 m reference assumption, Monte Carlo image-source calculation and underlying V2 structural hypothesis are documented in the [project notes](../../Tu154M-v0.5.5-Full/Research/GPU-Acoustic/README.md).

The preset interpolates the published octave totals, applies the V3 12 Hz high-pass response, minimum-phase cepstral synthesis (32768-point FFT, 8192 taps, 1024-sample taper) and 0.22 stereo side gain. The rounded octave table approximates the original dense curves. Distance, structural transmission and ground contribution are inseparable. Do not feed cockpit renders through this profile or duplicate its attenuation or reflections in MSFS. No in-simulator verification or calibrated SPL data are implied. Keep attribution on derivatives of the original GPU recording by alex36917, [Freesound #615556](https://freesound.org/people/alex36917/sounds/615556/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), and describe modifications.

## Stereo and A/B diagnostics

- `audio_stereo` reports L/R levels, right minus left differences, zero-lag Pearson phase correlation, candidate right delay, M=(L+R)/2, S=(L−R)/2, S²/(M²+S²) energy share and mono RMS change relative to pooled input. A drop exceeding 6 dB flags cancellation risk. Distinct dominant peaks are classified only for strong lines and unresolved delay. Channel differences alone cannot establish physical location.
- `audio_spatial_compare` exports independent trajectories as CSV, including right delay in samples. No clock alignment is assumed. The default window is one second. Use smaller windows for moving cameras.
- `audio_compare` and `audio_difference` compare matched mono or stereo layouts. B (`other`) is polyphase resampled to A's rate when necessary. Measurements cover the common overlap. Deltas are B minus A. Matching is opt-in via `match_loudness`, applying the gated integrated LUFS difference with no peak limiting. Gated silence or clips shorter than 400 ms can give undefined LUFS.
- Peak, RMS and spectral power pool channels without waveform summation. Welch estimates use Hann windows of up to 32768 samples with 50% overlap. Band energy integrates the PSD over the indicated Hz intervals. Spectral envelopes use Gaussian smoothing of linear power with 50 Hz standard deviation. PSD plots use a −180 dB floor. Harmonic candidates are approximate bin centres with integer multiple matches within one bin. They do not identify shaft speed. Temporal envelopes use 50 ms RMS. Full reports are JSON with CSV spectra and a three-panel PNG.
- Positive lag indicates delayed B or delayed right. The estimate maximizes absolute normalized cross-correlation after removing DC on at most ten seconds near high energy. Search is bounded by the requested delay and one third of the excerpt. A peak below 0.6, a boundary peak or another peak within 2% flags ambiguity. Alignment trims leading samples from the later signal and requires consistent reliable channel estimates. A/B comparison leaves alignment off by default. Difference enables it and writes float B−A only when each channel has the exact selected unique delay and absolute overlap correlation at least 0.9. Delays are integer samples. Clock drift, low-frequency periodicity and unrelated sources may invalidate cancellation. Inspect results by ear.
