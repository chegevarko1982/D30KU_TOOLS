# Changes

## 1.0.0 · 2026-12-21 19:34 MSK

- Added the local Python environment, pinned packages, six Windows scripts and 20 tools under AudioMCP. Offline first, no external listener. Registered one native project server in ../opencode.json. The global BB and OpenCode configs were not edited by the installer.
- Added deterministic fixtures and numerical tests, GPU V3 profile reuse, offline validation and optional direct audio adapters. Added per-call authorization for potentially billable synthetic probes.
- Verified 48 tests, registration and actual OpenCode calls from BB. No live cloud inference or simulator verification. Source package and archive unchanged.
- Recovery: UNREGISTER.cmd, see docs/INSTALLATION.md. Pre-change marker, intermediate configs and the local version snapshot are under backups. Do not copy account data into this directory.
