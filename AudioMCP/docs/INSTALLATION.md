# Installation and recovery

Scope: Windows x64, project root F:\D30KU_TOOLS. Tested on 2026-12-21 MSK with Python 3.13.15 and pip 26.2.1 on PATH. The Python launcher did not list installations, so INSTALL.cmd uses python. Only CPython 3.13 is pinned for this build. The local virtual environment is independent of global packages. FFmpeg with libmp3lame is required only for the MP3 export. FFprobe is useful for independent inspection.

1. From AudioMCP run `INSTALL.cmd`. It creates or reuses .venv, installs [pinned packages](../requirements.txt), checks dependencies and runs a real STDIO session before adding a project entry. Installation may access the Python package index. Repeating installation on the same checkout preserves the working entry. Avoid replacing a running environment during a render.
2. Run `STATUS.cmd` for executable, package, manifest, provider and project checks. Run `DIAG.cmd` for a fresh handshake, three structured calls, negative cases and shutdown. Its sanitized report is reports/diagnostics.json. Run `TEST.cmd` for numerical and protocol tests, reports/pytest.txt and reports/calls.json. Generated fixtures are reproducible via `.venv\Scripts\python.exe -I scripts\fixtures.py`. Existing fixture files are retained.
3. From the project root run `opencode2.exe mcp list`. Check the status of tu154_audio. Run the example in README.md in BB. START.cmd is for STDIO clients. An idle console is expected when no messages arrive.
4. To reproduce the GPU V3 report run `.venv\Scripts\python.exe -I scripts\validate_gpu.py` from AudioMCP. It checks the archive digest and reads four exact members into a new reports/GPU-V3-* directory. Retain the accompanying source credits.

## Files and limits

Copy config/example.json to config/local.json only if overriding paths. Inputs resolve relative to the project, output relative to AudioMCP. An absolute local directory is also supported. Use a dedicated output folder. The output folder is also readable for chained processing. Defaults allow project audio and write under AudioMCP/output. Only trusted operators should edit these files. Existing local workers finish with their initial settings.

Audio suffixes: WAV, WAVE, FLAC, MP3, OGG, OPUS, AIF and AIFF, subject to libsndfile support. Files up to 2 GiB, 8–192 kHz, one to eight channels. audio_info streams 65,536 frames per block. General loads are limited to 16 million channel samples before channel selection. Trim by interval when necessary. Large comparisons, previews, filters and cloud submissions have additional limits. Request JSON limit 128 KiB. No automatic deletion of recordings, artifacts or cache entries. Check free disk space when generating many previews.

## Recovery

- Run `UNREGISTER.cmd` only to detach this server. It validates the exact entry, backs up the config under AudioMCP/backups and removes only tu154_audio, deleting the project JSON if it becomes empty. No other servers, generated files or samples are removed. A second run is harmless. INSTALL.cmd restores the entry.
- Original state: project opencode.json absent, marked in backups/1797870097633979700. The backups/20261221-192414-catalog and backups/20261221-193036-protocol folders hold intermediate JSON before subsequent changes. Prefer the targeted unregister script over restoring a whole file. Keep backups private.
- A different tu154_audio entry, symlink or an existing opencode.jsonc blocks automatic editing. Inspect the active configuration and merge only the intended entry, preserving comments. Unsupported JSON causes an error before writing. If the root moves, update absolute paths and rebuild the virtual environment before registering.
- The accepted GPU CSV is optional. Its digest is checked by the seat renderer. Do not edit the CSV to silence a mismatch. For missing dependencies rerun INSTALL.cmd. For oversized files request a shorter interval. See the BB guide for stale sessions. Recovery tested on disposable configs, including an unrelated server.
