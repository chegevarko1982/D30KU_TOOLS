# Processing and loops

All tools read from the configured audio roots and create unique files. The
returned `path` can be used as input to another tool. Levels refer to digital
samples. Render reports describe the float signal before quantization or
lossy encoding. Quantization, dither and codec overshoot can change the
decoded peaks. Use `audio_analyze` on delivery files. A sample-peak limiter
does not guarantee a true-peak ceiling.

## Chain reference

`audio_process` takes `path`, ordered `chain` (0–32 objects), `fmt` and
`dither`. The processing rate stays at the source rate unless changed by
an explicit step. The example uses a high-pass, a narrow cut and a limiter.

```json
{
  "path": "ENGINE-C1.wav",
  "chain": [
    {"op":"highpass","hz":24,"order":2},
    {"op":"eq","hz":400,"q":8,"db":-2},
    {"op":"limit","ceiling_db":-1}
  ]
}
```

| op | Parameters and behavior |
|---|---|
| gain | `db` from −120 to +60 |
| peak | `db` sample-peak target up to 0 dBFS, all channels linked |
| loudness | `lufs` integrated target, pyloudnorm BS.1770 meter, mono/stereo ≥400 ms above gate. Check headroom. |
| lowpass, highpass | `hz`, optional `order` 1–12, default 4. Causal Butterworth SOS filters. |
| bandpass, bandstop | `hz` as [low,high] Hz, same order option, resulting order doubled |
| eq, low_shelf, high_shelf | `hz`, `db` ±36, `q` 0.1–100, default 1. RBJ biquads, causal, high Q can introduce ringing. |
| notch | `hz`, `q` 1–500 (default 20) |
| dc_remove | Subtract each channel mean |
| fade | `fade_in_ms`, `fade_out_ms`, linear, default zero. Overlapping ramps multiply. |
| crossfade | Append `path`, overlap by `ms`, `curve` linear or equal_power. Second clip is resampled if needed. Channel counts must match. |
| compress | `threshold_db` −18, `ratio` 4, `attack_ms` 10, `release_ms` 100 by default. Smooth the linked maximum channel power with an exponential attack, then apply hard-knee reduction with a slower exponential hold. No makeup gain. |
| limit | `ceiling_db` −1 and `lookahead_ms` 5 by default. Smooth the local minimum linked gain with a centered boxcar, capped at instantaneous safe gain. |
| denoise | `reduction_db` 0–36, default 9. STFT (1024/512) shared spectral mask subtracts estimated 10th percentile power, smoothed in time and frequency. Requires ≥2048 frames and ≤6M scalar samples. May suppress persistent mechanical tones. Audition carefully. |
| resample | Integer `sample_rate` 8000–192000 Hz, polyphase FIR. Upsampling cannot restore lost detail. |
| channels | `count` 1 or 2. Mono duplicates to stereo, stereo averages to mono. Check for phase cancellation. |

Use the `op` names exactly as listed. Causal filters can change phase
and introduce startup transients. For a stable loop, process a longer
recording first, then select an interior region. Most operations load
the selected clip into RAM. The chain and mix cap intermediate renders
at 24 million scalar samples in addition to the shared input limit.

## Trim, mix, export

- `audio_trim` selects `[start,end)` in `seconds`, `milliseconds` or
  `samples` (zero-based integer frame index, shared across channels).
  Boundaries default to the file limits. Only the selected interval and
  optional edge search regions are decoded. With `zero_crossing=true`
  each interior cut searches ±5 ms around the requested frame for
  the nearest sign change of the locally strongest channel. Other channels
  may still click. Check `start_frame` and `end_frame` and consider
  `fade_in_ms` and `fade_out_ms`.
- `audio_layer` accepts 1–16 layer objects with `path` and optional
  `chain`, `offset_ms` (nonnegative), `gain_db`, `mute`, `invert`,
  `phase_deg`, `fade_in_ms`, `fade_out_ms`. The chain runs before
  conversion to the mix `sample_rate` (default 48000). Channel layouts
  must match. Phase rotates each analytic signal using an FFT Hilbert
  transform (≤4M scalar samples), which can have finite-record edge effects.
  Use `invert` for exact polarity reversal. Muted layers are skipped. The
  report contains active layer levels, offsets, final levels and
  `mix_gain_db`. The mix is attenuated only if needed to leave
  `headroom_db` (default 1 dB).
- `audio_export` accepts `path`, `sample_rate` (default 48000), `fmt` and
  `dither`. Format choices for renders are `wav24` (default), `wav16`,
  `float` (32-bit WAV), `flac` (24-bit), `mp3` (FFmpeg 320 kbps at 32,
  44.1 or 48 kHz mono/stereo). Apply optional TPDF dither when reducing
  precision for final PCM or FLAC output. Over-range samples require an
  explicit gain reduction, limiter or float export.

## Finding and validating a loop

Example request for `audio_loop` on a sufficiently long idle recording

```json
{"path":"ENGINE-C1.wav","duration":2,"crossfade_ms":80,"curve":"linear","candidates":3,"repeats":3}
```

Use `start` and `end` in seconds for one exact source interval. The
overlap folds its tail into its beginning, shortening the period by
`crossfade_ms` (default 50). To specify the rendered period, supply
`duration` instead of `end`. The input must contain the period plus
overlap. For an integer-period hard loop use zero overlap. Linear weights
favor coherent tones. Equal-power weights (`equal_power`) favor unrelated
layers and can boost identical signals by 3.01 dB.

Automatic search tests up to 32 starts. The unconstrained span is about
two thirds of the clip, capped at a four-second period plus overlap.
When both end and duration are free, normalized correlation refines
the end within ±15 ms. The dimensionless ranking cost penalizes poor
waveform similarity, edge level, spectrum and phase changes, curvature
outliers, envelope variation and drift of up to six strong partials over
five windows. These are engineering heuristics. The drift estimate can
confuse nearby lines and cannot establish shaft speed. At most eight
candidates are saved, subject to a 32M scalar sample total. The preferred
candidate and its repeated preview have top-level paths. Over-range loops
are saved as float with their peak level reported.

`audio_loop_validate` accepts `path` and `repeats` (2–8, default 3).
It treats the entire file as one period and returns a float WAV preview
(≤24M scalar samples). Validation compares both edges over up to 100 ms,
8192 frames or half the period, whichever is shortest. The minimum length
is 64 frames. The numerical `pass_boundary` flag requires all these checks.

- Seam step ≤5 times local first-difference RMS and change in slope
  ≤6 times local second-difference RMS, tested per channel with a
  1e-5 reference floor.
- Absolute aggregate edge RMS difference ≤3 dB and Hann magnitude
  cosine distance ≤0.35. Both edges silent is inconclusive and fails.
- When a narrow peak dominates, the phase projected to the seam
  from each side must agree within 60 degrees. The reported frequency
  uses a three-bin log-parabolic estimate on the strongest channel.

The periodic envelope uses 4–512 RMS bins per period (target 25 ms).
The modulation rate is the strongest non-DC line of the repeated log-RMS
contour. Depth above 3 dB raises a separate pumping warning. Short loops,
low frequencies and window beating can bias this estimate. Listen to the
preview for repeated transients, apparent speed changes and tonal shifts.
Passing the numerical checks cannot establish perceptual seamlessness.
