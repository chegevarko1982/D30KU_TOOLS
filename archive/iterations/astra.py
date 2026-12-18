"""Tu154M offline iteration and deployment checks. Run with python -B astra.py --help."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import door01_check as door

ROOT = door.ROOT
LOCAL = ROOT / ".astra"
FORMATS = {".xml", ".wwu", ".json", ".gltf", ".glb", ".wav"}


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT).decode("utf-8").rstrip("\n")


def changed_files():
    # Include the index, unstaged edits and new, non-ignored files.
    names = git("diff", "--name-only", "-z", "HEAD", "--")
    names += git("ls-files", "-z", "--others", "--exclude-standard")
    return [ROOT / name for name in sorted(set(names.split("\0"))) if name]


def analyze_files(paths, spectrum=False, verbose=False, details=False):
    from astra_analysis import analyze
    hits = 0
    for path in paths:
        result, hit = analyze(path, LOCAL / "cache", spectrum=spectrum and path.suffix.lower() == ".wav")
        hits += hit
        if verbose:
            if not details:
                result = {k: len(v) if isinstance(v, list) else v for k, v in result.items()}
            print(path, json.dumps(result, ensure_ascii=False))
    print(f"Analysis: {len(paths)} files, {hits} cache hits")


def source_checks():
    files = changed_files()
    inputs = {door.ACTIVE_DIR / rel for rel in (door.AM_REL, door.GP_REL, door.ATT_REL, door.META_REL)}
    inputs.update([door.DEV_EXT_XML, door.DEV_AUDIO_DIR / "sound.xml"])
    for path in files:
        if not path.is_file():
            continue
        if path.suffix.lower() == ".py":
            compile(path.read_bytes(), str(path), "exec")
        elif path.suffix.lower() in FORMATS:
            inputs.add(path)
    print(f"Git: {len(files)} changed paths")
    analyze_files(sorted(inputs))


def quick():
    source_checks()
    report = door.CheckReport()
    door.check_bank_files(door.ACTIVE_DIR / "Stage", "Stage", report)
    from wwise_current import active, projects
    door.check_bank_files(projects["All"] / "Stage", "PANEL-02", report, current=True)
    door.check_bank_files(door.DEV_AUDIO_DIR, "DEV", report, current=True)
    import switch_build
    switch_build.verify(projects["PANEL"])
    import mech_build
    mech_build.verify(projects["MECH"])
    import air02_build
    air02_build.verify(projects["AIR02"])
    import window02_build
    window02_build.verify(projects["WINDOW02"])
    import cabin02_build
    cabin02_build.verify(projects["CABIN02"])
    import start20_build
    start20_build.verify(projects["START20"])
    import motor_check
    motor_check.verify(projects["MOTOR01"])
    import apu03_build
    apu03_build.verify(projects["APU03"])
    import motor02_build
    motor02_build.verify(projects["MOTOR02"])
    import motor03_check
    motor03_check.verify(projects["MOTOR03"])
    import motor04_check
    motor04_check.verify(projects["MOTOR04"])
    import apu06_build
    apu06_build.verify(projects["APU06"])
    import motor05_check
    motor05_check.verify(projects["MOTOR05"])
    import motor06_check
    motor06_check.verify(active)
    run("-m", "unittest", "-q", "test_panel02", "test_panel02_sources")
    run("-m", "unittest", "-q", "test_apu_cycle")
    run("motor_start_check.py", projects["MOTOR05"])
    run("start20_check.py", active)
    run("window02_check.py", projects["AIR02"], active)
    door.check_sound_xml(door.ROLLBACK_SPACE02, door.ACTIVE_DIR, report)
    for rel in (door.AM_REL, door.GP_REL, door.ATT_REL, door.META_REL):
        if door.sha256_file(door.ACTIVE_DIR / rel) != door.PROMOTED_DOOR01_HASHES[rel.as_posix()]:
            report.errors.append(f"Changed active Wwise input: {rel}")
    if door.sha256_file(door.DEV_EXT_XML) != door.DEV_EXT_XML_SHA256:
        report.errors.append("Changed DEV model XML")
    if report.errors:
        raise ValueError("\n".join(report.errors))
    print("Stage / DEV All, Wwise inputs, door and window RTPCs verified")


def status():
    import wwise_current as current
    print("HEAD", git("rev-parse", "--short", "HEAD"))
    locations = {"Stage": current.projects["All"] / "Stage", "DEV": door.DEV_AUDIO_DIR,
                 "Packages": door.PACKAGES_SOUND_DIR}
    if os.getenv("APPDATA"):
        locations["VFS"] = (Path(os.environ["APPDATA"]) / "Microsoft Flight Simulator 2024"
                            / "VFSProjection" / door.COMMON / "sound")
    for label, folder in locations.items():
        try:
            pair = tuple(door.sha256_file(folder / f) for f in (door.PCK_NAME, "sound.xml"))
            bank = next((name for name, hashes in current.banks.items() if hashes == pair), "UNKNOWN")
            if any(not (folder/n).is_file() or door.sha256_file(folder/n) != sha
                                     for n,sha in current.loose_media(bank).items()):
                bank = "INCOMPLETE-" + bank
            print(label, bank, "PCK", pair[0][:12], "XML", pair[1][:12])
        except OSError as exc:
            print(label, "UNAVAILABLE", exc.strerror)
    print("Playback NOT TESTED")


def run(*args):
    if str(args[0]).endswith('.py'):
        script = Path(args[0])
        args = (next(d/script for d in (ROOT/'tools', ROOT/'archive/iterations', ROOT/'tests') if (d/script).is_file()), *args[1:])
    cmd = [sys.executable, "-B", *map(str, args)]
    result = subprocess.run(cmd, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace",
                            env={**os.environ, "PYTHONUTF8": "1"})
    output = (result.stdout + result.stderr).strip()
    if result.returncode:
        raise RuntimeError(f"{args[0]} (exit {result.returncode})\n{output}")
    for line in output.splitlines():
        if "[WARN]" in line or "WARNING:" in line:
            print(line)
    print(args[0], output.splitlines()[-1] if output else "OK")


def full():
    quick()
    run("-m", "unittest", "-q", "test_astra", "test_astra_analysis", "test_bank_index", "test_door01_deployment", "test_window01")
    run("test_gpu_v4_rpn.py")
    run("door01_check.py", "--promoted", "--rebuild-test", "--check-audition")
    run("door_filter_preview.py", "--verify")
    run("motor_cont.py")
    from wwise_current import active, projects
    run("motor02_check.py", projects["MOTOR03"])
    with tempfile.TemporaryDirectory(dir=LOCAL) as tmp:
        run("window_listen.py", projects["MOTOR01"], Path(tmp) / "comparison")
    run("mech_listen.py", projects["MECH"])
    run("air_check.py", projects["AIR01"] / "Stage")
    run("air02_check.py", active)
    run("cabin02_check.py", projects["MOTOR01"])
    run("apu03_check.py")


def live():
    print("LIVE checks files and process presence only. Playback NOT TESTED.")
    processes = subprocess.check_output(
        ["tasklist", "/FI", "IMAGENAME eq FlightSimulator2024.exe", "/FO", "CSV", "/NH"]
    )
    running = b'"flightsimulator2024.exe",' in processes.lower()
    print("MSFS 2024 process:", "present" if running else "absent")
    run("door01_check.py", "--deployed")
    if not running:
        raise RuntimeError("MSFS 2024 process not detected")


def rollback(label):
    import wwise_current as current
    if label not in current.projects:
        raise ValueError("Choose " + ", ".join(current.projects))
    previous = current.identify(door.DEV_AUDIO_DIR)
    current.switch(door.DEV_AUDIO_DIR, label)
    if current.identify(door.DEV_AUDIO_DIR) != label:
        raise RuntimeError("DEV pair verification failed")
    print(f"DEV source {previous} -> {label}. Rebuild and mount in DevMode after switching.")


def report():
    print("Last recorded checks (historical results only, playback NOT TESTED)")
    for mode in ("QUICK", "FULL", "LIVE"):
        path = LOCAL / (mode + ".txt")
        if path.is_file():
            print(path.read_text(encoding="utf-8").splitlines()[0])
        else:
            print(mode, "NOT RUN")


def check(mode):
    LOCAL.mkdir(exist_ok=True)
    path = LOCAL / (mode + ".txt")
    start = time.monotonic()
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    header = f"{stamp} {mode} HEAD {git('rev-parse', '--short', 'HEAD')}"
    path.write_text(header + " INCOMPLETE\n", encoding="utf-8")
    try:
        {"QUICK": quick, "FULL": full, "LIVE": live}[mode]()
    except Exception as exc:
        path.write_text(header + f" FAIL\n{exc}\n", encoding="utf-8")
        raise RuntimeError(f"{mode} FAIL ({path})\n{str(exc)[-900:]}") from exc
    summary = header + f" PASS ({time.monotonic() - start:.2f}s)"
    path.write_text(summary + "\n", encoding="utf-8")
    print(summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="Identify current XML/PCK pairs by SHA256")
    checks = commands.add_parser("check", help="QUICK offline, FULL rebuild and PCM, LIVE deployment")
    checks.add_argument("mode", type=str.upper, choices=("QUICK", "FULL", "LIVE"), nargs="?", default="QUICK")
    preview = commands.add_parser("preview", help="Render local DOOR-01 or WINDOW-01 listening copies")
    scene = preview.add_mutually_exclusive_group()
    scene.add_argument("--lpf", nargs=3, type=int, metavar=("ENGINE", "APU", "GPU"))
    scene.add_argument("--windows", action="store_true", help="Captain seat, independent left/right windows, A/B")
    commands.add_parser("build", help="Isolated Wwise rebuild and PCK comparison, no SDK deployment")
    switch = commands.add_parser("rollback", help="Switch DEV source XML/PCK to a known bank, All restores current")
    switch.add_argument("bank", help="Bank name from wwise_current.py, e.g. PATH, DOOR01 or All")
    commands.add_parser("report", help="Last local check per mode")
    analysis = commands.add_parser("analyze", help="Cached static analysis of XML/WWU/JSON/glTF/GLB/WAV")
    analysis.add_argument("files", nargs="+", type=Path)
    analysis.add_argument("--spectrum", action="store_true", help="Include WAV spectral analysis")
    analysis.add_argument("--details", action="store_true", help="Expand lists such as RTPC bindings")
    import bank_index
    bank_index.configure(commands)
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions required")
    if args.command == "banks":
        bank_index.main(args)
    elif args.command == "check":
        check(args.mode)
    elif args.command == "build":
        run("wwise_current.py", "rebuild-test")
    elif args.command == "rollback":
        rollback(args.bank)
    elif args.command == "preview":
        variant = "LPF-" + "-".join(map(str, args.lpf)) if args.lpf else "approved"
        if args.windows:
            variant = "WINDOW-01"
        out = LOCAL / "previews" / (datetime.now().strftime("%Y%m%d-%H%M%S-%f-") + variant)
        if args.windows:
            run("window01.py", out)
        else:
            levels = ["--lpf", *args.lpf] if args.lpf else []
            run("door_filter_preview.py", "--out", out, *levels)
        print(out)
    elif args.command == "analyze":
        analyze_files(args.files, args.spectrum, verbose=True, details=args.details)
    elif args.command == "status":
        status()
    else:
        report()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, SyntaxError) as error:
        sys.exit(str(error))
