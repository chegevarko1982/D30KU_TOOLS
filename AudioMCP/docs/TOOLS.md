# Agent reference

All 20 tools return an object. Use [the manifest](../config/tools.json) for exact input types, defaults and required keys, or call tools/list. Unknown top-level fields are rejected. Set `output_mode` to `summary` (default), `detailed` or `artifact_only`. Large objects are saved to JSON and the return value contains a subset plus its location. CSV and PNG artifacts are local. File positions are seconds with exclusive end unless a trim unit is supplied. Channels are zero-based. Retain the returned path rather than guessing a generated name.

| Tool | Main inputs | Result |
|---|---|---|
| audio_info | path | Container, codec, channel levels, duration and frame count |
| audio_analyze | path, start, end, channel | Levels, LUFS, spectral energy, warnings |
| audio_fft | path, interval, channel, size, window, low, high, scale, average, peak_count | Amplitude spectrum, CSV, PNG |
| audio_spectrogram | path, interval, channel, size, overlap, low, high, scale, dynamic_db | STFT PNG |
| audio_harmonics | path, interval, channel, size, hop_s, low, high, relative_floor_db | Peaks, harmonic hypotheses, tracking CSV and PNG |
| audio_compare | path, other, align, match_loudness, max_delay_ms | Level, spectral, temporal and stereo deltas |
| audio_difference | same as compare | Difference report, residual where supported |
| audio_process | path, chain, fmt, dither | Ordered render |
| audio_layer | layers, sample_rate, headroom_db, fmt | Mix and layer statistics |
| audio_trim | path, start, end, unit, zero_crossing, fade_in_ms, fade_out_ms, fmt | Selection and frame bounds |
| audio_export | path, fmt, sample_rate, dither | Delivery or preview |
| audio_loop | path, duration or start/end, crossfade_ms, curve, candidates, repeats | Ranked WAVs and repeat preview |
| audio_loop_validate | path, repeats | Boundary flags and repeated preview |
| audio_stereo | path, interval, max_delay_ms | L/R and mid/side, cancellation and lag |
| audio_spatial_compare | path, other, window_s | Trajectories and spatial metrics |
| audio_acoustic_transfer | distance_m, reference_m, frequencies_hz, model | Predicted relative transfer |
| audio_cabin_simulate | path, distance_m, reference_m, model, ir_path or gpu_v3 | Approximate render and optional stems |
| audio_listen | path, objective, provider, model, interval, channel, context, max_tokens, authorize_upload | Consent-gated observations and local measurements |
| audio_ai_compare | paths and listening options | Multi-clip observations and level deltas |
| audio_provider_status | refresh, probe_provider, model, authorize_probe | Offline state by default |

“Interval” means separate `start` and `end` arguments. See [DSP](DSP_METHODS.md), [chain and layer syntax](PROCESSING.md), [model fields](ACOUSTICS.md) and [cloud authorization](PROVIDERS.md).

## Example requests for an OpenCode agent

Substitute actual file paths for descriptive filenames. The 440 Hz example in the README and the electrical fixture below are ready locally.

1. Inspect D-30KU idle.wav with audio_info and audio_analyze. Track stable families over seconds 2–10 via audio_harmonics. Mark unknown shaft relationships.
2. Generate three four-second candidates from engine.wav with a 60 ms linear crossfade. Validate the best with audio_loop_validate and return the preview for listening.
3. Compare real.wav against simulator.wav with audio_compare, without matching levels. Only render an audio_difference residual if alignment is unambiguous.
4. Inspect the GPU idle–load–idle preview. Mark transitions on the spectrogram. Compare the separate exterior Idle and Run WAV loops without assuming the actual electrical load.
5. On AudioMCP/fixtures/electrical.wav use audio_fft with size 48000, low 350 and high 1350. Check the 400 Hz line and its multiples with audio_harmonics.
6. Approximate a cockpit view from an exterior GPU loop via audio_cabin_simulate with gpu_v3 Captain. Keep attribution and avoid additional distance attenuation.
7. For captain-start.wav and engineer-start.wav report audio_spatial_compare with window_s 0.25. Flag ambiguous delays instead of assigning 3D coordinates.
8. Check acceleration.wav for near-full-scale samples, intersample overload and unwanted pitch modulation. Compare the harmonic CSV with audio_spectrogram and distinguish intended spool changes.
