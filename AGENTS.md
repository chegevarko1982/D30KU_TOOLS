# AGENTS.md — F:\D30KU_TOOLS

- Default role for local models (`ollama/qwen3.5:9b`): execute small diagnostics, run scripts, and apply narrow patches with backups.
- Never edit `DevMode/Packages/` or `archive/` directly.
- Before modifying `.wwu` or `sound.xml`, copy to `.wwise-backups/<timestamp>-<tag>/`, validate XML after editing, rebuild via `python -B tools/build_bank.py`, update `DevMode/unified.sha256.json` for changed artifacts, and run `python -B astra.py check QUICK`.
- Do not run `check FULL` unless explicitly requested.
- Output concise facts: changed paths, SHA-256 prefixes, and PASS/FAIL. For multi-subsystem design or Wwise ID/contract changes, use a capable free cloud model first. Get explicit approval for paid models.

## Wwise and runtime audio

- Continue from [the current audio handoff](HANDOFF.md) for bank E, VU recording steps and local recovery paths.
- Read [the verified audio tool guide](docs/AUDIO-TOOLS.md) and [recent findings](CHANGELOG.md) before sound work. Record new tool capabilities, limitations, and measured outcomes in the journal. Keep private captures, local logs, credentials, downloaded executables and licensed projects out of Git.
- Wwise 2022.1.13.8454 supports WAAPI. GWwise v1.4.0 works over STDIO and WAMP. Use `tools/gwwise_probe.py` with the AudioMCP Python environment for a read-only check. Verify the actual project file path before editing. Check for truncated results, read curves in small batches and verify rollback by reading values back.
- Ask the owner to enable VFS Projector when unavailable. Compare source, package and VFS hashes separately. Do not equate projection with the sound bank loaded in memory.

## Audio MCP · tu154_audio

For audio work, discover the project STDIO server `tu154_audio` before writing custom DSP scripts. Start with `audio_info`, use short intervals and keep source recordings unchanged. See [tool arguments and examples](AudioMCP/docs/TOOLS.md) and [input schemas](AudioMCP/config/tools.json).

- **Inspect** — `audio_analyze`, `audio_info`, `audio_spectrogram`, `audio_fft`, `audio_harmonics`.
- **Edit and render** — `audio_export`, `audio_layer`, `audio_process`, `audio_trim`, `audio_loop`, `audio_loop_validate`.
- **Compare and model** — `audio_compare`, `audio_difference`, `audio_spatial_compare`, `audio_stereo`, `audio_acoustic_transfer`, `audio_cabin_simulate`.
- **Optional AI** — `audio_ai_compare`, `audio_listen`, `audio_provider_status`.

On a fresh Windows clone run `AudioMCP\INSTALL.cmd` from the root with CPython 3.13 on PATH. It generates the machine-specific OpenCode 2 registration. Check `AudioMCP\DIAG.cmd` and call `audio_info` on `AudioMCP/fixtures/440 Гц.wav`. Other STDIO clients can launch [START.cmd](AudioMCP/START.cmd). See [setup and recovery](AudioMCP/docs/INSTALLATION.md).

Use free agents first. Prefer visible BB tasks for authorized delegation and report exhausted free quotas. Obtain explicit agreement before paid agents, paid requests or any audio upload. Keep DSP offline by default.
