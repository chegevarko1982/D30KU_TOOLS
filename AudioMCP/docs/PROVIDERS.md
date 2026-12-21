# Audio interpretation providers

## Access and consent

Local DSP, including `audio_stereo`, works offline. `audio_provider_status()` reads local configuration and history only. The history in `AudioMCP/logs/{provider}_audio.json` contains the last successful response timestamp (UTC), requested model and optional synthetic probe outcome. This history can predate a key change. Credential presence does not establish access.

For cloud analysis, supply environment variables to the process launching this MCP server. Use your secret manager. Avoid keys in prompts, source, MCP arguments, CLI history and project settings. No credentials are inherited from OpenCode's account store. A service started before environment changes may need a fresh launch.

1. Opt in with `TU154_AUDIO_NETWORK=1`. Omit or unset it to disable all requests.
2. Select exactly one provider and configure its variables below.
3. Before any billable test, obtain permission for the chosen model. Before any upload, obtain specific permission covering the recordings, intervals, provider and context. Only then pass `authorize_upload=true` to listening or comparison. The flag is a client assertion of consent. The server cannot verify who granted it. Use a trusted client.
4. Send short excerpts. The provider receives audio and the supplied question/context. Paths, local DSP results and original file metadata are excluded from the generated prompt. Treat model responses as untrusted observations.

| Provider | Required settings | Default model | Capability checks |
|---|---|---|---|
| gemini | `GEMINI_API_KEY` | `gemini-3.8-flash` | Reviewed audio ID only. GET model checks generateContent before inline submission. Google combines channels into mono. |
| openrouter | `OPENROUTER_API_KEY` | `google/gemini-3.8-flash` | Each submission checks the public catalog for audio input and text output. Select any matching explicit ID, e.g. `qwen/qwen3.8-omni-flash`. |
| qwen | `DASHSCOPE_API_KEY`, `DASHSCOPE_WORKSPACE_ID` | `qwen3.8-omni-flash` | Reviewed native Alibaba ID only. Uses the Singapore workspace endpoint. Two channels mean stereo. Four require FOA in WYZX order. |

Native Qwen sets top-level `use_multichannel=true` for two or four channels. Confirm the input channel convention before using FOA. OpenRouter uses Chat Completions with a WAV `input_audio` part, provider fallback disabled and required parameter support. To pin an upstream provider slug set `TU154_OPENROUTER_ROUTE`. Without it OpenRouter selects the upstream for each request. Catalog entries describe model-level capabilities. Specific endpoints can still reject the request. The adapter does not assume OpenRouter forwards the native flag.

## Operation

- `audio_provider_status(refresh=true)` makes one public OpenRouter metadata GET with no key or audio. A large catalog may be in the JSON report. The tools and multichannel_flag fields reflect advertised parameters.
- With authorization, `audio_provider_status(probe_provider="qwen", authorize_probe=true)` makes **one potentially billable** inference on generated two-second stereo WAV. The model receives no expected frequencies or orientation. Each second has 440 and 880 Hz, with left/right swapped at one second in a randomized order. All four estimates must match within 5% for positive evidence. Failure may reflect pitch-estimation limitations. One match cannot prove channel preservation. For a routed test select `probe_provider="openrouter", model="qwen/qwen3.8-omni-flash"`. Do not infer native flag forwarding from a successful probe.
- `audio_listen(path="example.wav", objective="Locate changes in idle speed", provider="gemini", start=1, end=4, channel=0, authorize_upload=true)` sends only the selected channel and interval. Omit channel to retain the channel layout in the WAV. The provider may resample or downmix it. Use local measurements for spectral or spatial conclusions.
- `audio_ai_compare(paths=["a.wav","b.wav"], objective="Compare compressor whine", provider="qwen", end=3, authorize_upload=true)` makes one call for 2–6 compatible excerpts. All use the same interval and optional zero-based channel. Rates and selected channel counts must match. A 250 ms gap separates excerpts. The clips map gives offsets in the submitted WAV. Ask for timestamps relative to each excerpt.
- The model is asked for observations, events, tones, regime changes, artifacts, confidence and uncertainty. Missing fields are null. Confidence is self-reported. Independent local measurements include per-channel peak and RMS in dBFS, a Hann-windowed FFT dominant bin over at most the first two seconds and RMS differences from clip one. Silence uses the shared dB floor. Use `audio_compare` for detailed DSP comparison.
- Request size limits are 3.25 million channel samples total including gaps and 9 MB serialized JSON. This gives about 33 seconds at 48 kHz stereo. Original rate retained, PCM16 WAV quantization, no automatic gain. Google documents 20 MB inline and Alibaba requires base64 below 10 MB. No single OpenRouter maximum for every upstream was established. Shorten on HTTP 413.
- Output budget is 128–4096 tokens. Usage and cost are returned when supplied. If JSON is invalid or truncated, check model support or adjust the output budget. Requests use fixed HTTPS targets without redirects, automatic retries or ambient proxy credentials. HTTP connection timeout is 8 s and read timeout 50 s. Verify keys on HTTP 401, access on 403 and quota on 429. Cancellation after submission cannot undo a charge or recall data.

## Verification and sources

On 2026-12-21 the public OpenRouter catalog returned 60 matching IDs. The two examples above advertised audio and tools. Neither advertised `use_multichannel`. The catalog result is a metadata check only. No live inference, billing or spatial behavior verified. Offline tests mock HTTP, isolate history and use generated tones.

- [Google audio input](https://ai.google.dev/gemini-api/docs/audio), [Gemini 3.8 Flash](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash), [generateContent](https://ai.google.dev/api/generate-content)
- [OpenRouter audio](https://openrouter.ai/docs/guides/overview/multimodal/audio), [model catalog](https://openrouter.ai/api/v1/models?input_modalities=audio), [provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)
- [Alibaba Qwen Omni audio, spatial input and JSON mode](https://www.alibabacloud.com/help/en/model-studio/qwen-omni)
