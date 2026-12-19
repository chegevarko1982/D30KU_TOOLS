# AGENTS.md — F:\D30KU_TOOLS

- Default role for local models (`ollama/qwen3.5:9b`): execute small diagnostics, run scripts, and apply narrow patches with backups.
- Never edit `DevMode/Packages/` or `archive/` directly.
- Before modifying `.wwu` or `sound.xml`, copy to `.wwise-backups/<timestamp>-<tag>/`, validate XML after editing, rebuild via `python -B tools/build_bank.py`, update `DevMode/unified.sha256.json` for changed artifacts, and run `python -B astra.py check QUICK`.
- Do not run `check FULL` unless explicitly requested.
- Output concise facts: changed paths, SHA-256 prefixes, and PASS/FAIL. Escalate to cloud models for multi-subsystem design or Wwise ID/contract changes.
