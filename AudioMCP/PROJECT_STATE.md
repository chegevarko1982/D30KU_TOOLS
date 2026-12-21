# AudioMCP project state

2026-12-21 19:34 MSK, version 1.0.0. Working project: F:\D30KU_TOOLS. See [runtime audit](docs/BB_APP_INTEGRATION.md), [results](docs/TEST_REPORT.md), [rollback](docs/INSTALLATION.md).

| Phase | Verified checkpoint | Open items |
|---|---|---|
| 1 | Isolated Python and pinned Windows dependencies, CLI and model audit | No direct cloud credentials |
| 2 | Three-tool STDIO client test. Early code in backups/phase2.zip | Initial PNG assertion corrected |
| 3 | Project registration, BB audio_info and general delegate audio_analyze | No restart required |
| 4 | Processing, exports and loops, 21 tests | Listen to renders before adoption |
| 5 | Comparison, stereo, propagation, V3 response, 7 tests | Physical calibration unavailable |
| 6 | Three adapters, 12 mocked tests, public OpenRouter metadata | No live audio or multichannel proof |
| 7 | All 20 tools exercised via STDIO, 48 tests in total including lifecycle | No live provider dependency |
| 8 | Four GPU V3 WAVs, reports/GPU-V3-20261221-192740 | No actual load measurement |
| 9 | Locked installation, documentation, diagnostic and BB retests | Paid models and uploads require separate consent |

The checkpoint backups/AudioMCP-1.0.0.zip contains source, pinned requirements, scripts, schemas and documentation only. Restore into AudioMCP and run INSTALL.cmd to rebuild the environment. The original source dataset is external to this snapshot. Earlier edits to DevMode, Wwise and other project paths predated this task. Do not roll back those files.

Do not attempt live inference without appropriate authorization. When approval and direct credentials are available, use the synthetic probe in docs/PROVIDERS.md before considering uploads. Report free agent quota errors. Test the BB agent path separately from a standalone Python client.
