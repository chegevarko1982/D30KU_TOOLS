from pathlib import Path
import hashlib
import json
import sys

P = Path("Wwise03-DOOR02")
O = Path(".astra/wwise01")
D = Path(".astra/cal01/D")
B = Path(
    "Tu154M-v0.5.5-Full/SDK-Dev/SDKProject/PackageSources/Audio/D30KU_Tu154M.PC.PCK"
)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def snapshot():
    paths = [
        B,
        *P.rglob("*"),
        *D.rglob("*"),
        *Path(".").glob("*.py"),
        *Path(".astra/cal01/mix").glob("*.wav"),
    ]
    return {
        str(p): digest(p)
        for p in paths
        if p.is_file()
        and not p.name.startswith(
            ("wwise01_snapshot", "wwise01_map", "test_wwise01_map")
        )
    }


if __name__ == "__main__":
    data = snapshot()
    before = O / "before.json"
    if sys.argv[1] == "before":
        with before.open("x") as f:
            json.dump(data, f, indent=1)
    else:
        old = json.loads(before.read_text())
        diff = [k for k in old.keys() | data.keys() if old.get(k) != data.get(k)]
        (O / "after.json").write_text(json.dumps(data, indent=1))
        print(diff[:15])
        assert not diff
    print(len(data), data[str(B)])
