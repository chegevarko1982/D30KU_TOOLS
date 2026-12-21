# Tu-154M Audio MCP · 1.0.0

A local Windows STDIO server for Tu-154M sound design. On a fresh checkout, run `AudioMCP\INSTALL.cmd` and `AudioMCP\DIAG.cmd` from the repository root with CPython 3.13 on PATH. OpenCode starts the server on demand in this project. For a first check ask a BB OpenCode agent to run `tu154_audio.audio_info` on `AudioMCP/fixtures/440 Гц.wav`, then `audio_fft` with `size=48000`. Expect 440 Hz at −6.0206 dBFS.

- [Install, diagnose and roll back](docs/INSTALLATION.md)
- [OpenCode registration](docs/OPENCode_INTEGRATION.md) · [BB runtime and model audit](docs/BB_APP_INTEGRATION.md)
- [Tool catalog and eight agent examples](docs/TOOLS.md) · [JSON Schemas](config/tools.json)
- [Analysis methods](docs/DSP_METHODS.md) · [Processing and loops](docs/PROCESSING.md) · [Acoustics](docs/ACOUSTICS.md)
- [Optional cloud providers](docs/PROVIDERS.md) · [Test report](docs/TEST_REPORT.md) · [Project state](PROJECT_STATE.md) · [Changes](CHANGELOG.md)

## Architecture

The official Python MCP SDK handles negotiation, tool discovery, schema validation and cancellation. The low-level Server API reads a manifest built from typed functions with Pydantic. A catalog request does not load NumPy, plotting or provider libraries. Each call runs an isolated interpreter with a known working directory and JSON pipes. A two-worker semaphore limits concurrency per server. A worker exceeding 120 seconds is stopped. Cancellation requests terminate the active worker. Interrupted renders may leave an incomplete, uniquely named output. Check results before use. No HTTP listener, scheduled task, admin rights, GPU, Wwise or simulator process is required.

Paths are absolute or relative to the project root. See [installation](docs/INSTALLATION.md) for directory controls. Outputs use fresh names. Keep 48 kHz PCM24 WAV for delivery where appropriate. Preserve original rates for measurements. GPU V3 includes propagation and requires attribution. Reassess acoustic processing at the simulator boundary.

Network audio is disabled by default. Local analysis never needs an AI credential. Keep cloud keys in a secure environment. Obtain separate agreement for paid usage and permission covering the actual recording before sending audio. Logs and generated artifacts are local and excluded from Git.
