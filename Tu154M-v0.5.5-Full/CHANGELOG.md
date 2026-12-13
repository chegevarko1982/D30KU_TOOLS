# 0.5.5 Full
- 2026-12-13 13:12 MSK · Added LIVE.cmd and live_panel.py. GPU run level verified at 0/50/100%, including camera changes, removal and reconnection at 50%. Profile round trip and reset tested against SimConnect. Rollback in master runbook §11.
- 2026-12-13 13:02 MSK · LIVE-01 DEV prototype. Added live_gpu.py, live_xml.py, TEST_LIVE.py and a probe guard. GPU run event only. SimConnect readback and offline rollback passed. Build, VFS and playback pending. Baseline 3bc24f0.
- 2026-12-13 12:56 MSK · DEV-01 complete. Baseline restored in source, SDK output and VFS. Disk check passed (1073 WAV references). User confirmed GPU operation after aircraft reload. Stable release unchanged.
- 2026-12-13 12:53 MSK · DEV-01. Aircraft reload applied the verified GPU mute after EFB cycling alone failed. Restored source XML to baseline. Final rebuild and playback check pending.
- 2026-12-13 12:24 MSK · DEV-01c. Refresh the XML timestamp before restore to avoid reusing the muted SDK Copy timestamp. TEST_DEV passed the equal-timestamp regression. Live rebuild pending.
- 2026-12-13 12:17 MSK · DEV-01a/b. Rebuilt manifest confirmed CUSTOM_SIMOBJECTS_PATCH. Disk check passed (1073 WAV references). Projected XML matched DEV SHA256 with all three GPU events muted. Playback and reload tests pending.
- 2026-12-13 12:14 MSK · DEV-01b. Changed DEV PackageOrderHint to CUSTOM_SIMOBJECTS_PATCH after observing stock XML in VFS. Updated dev_project.py and TEST_DEV.py. Synthetic tests passed. Rebuild and VFS checks pending. Rollback reference 1b7fdf3. Stable release unchanged.
- Unified cumulative release 0.5.4 + SDK tools 0.5.5 + diagnostics 0.5.3.
- SETUP.cmd builds the release from original aircraft and imports it automatically.
- No changes to acoustic configuration or WAV content. Wwise deferred.

# 0.5.4 — 2026-12-13
- GPU: gate from verified presence, gain default 0.25, 1.5 s fade; stock bypass and adjustable gain.
- APU: two native view gates, one loop each; custom RPM curves, native constant-pitch fallback. No new audio assets.
- All other systems retained from v0.5.2. Wwise deferred. RUNBOOK updated with telemetry evidence and acceptance gates.
- Test: 94 active new WAVs, synthetic package and actual logged stock event excerpt. No live MSFS testing.
