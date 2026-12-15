"""Inventory of local Tu-154 ZIPs. No third-party audio in the index."""
import copy
import csv
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import struct
import sys
import subprocess
import tempfile
import zipfile
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "Исходники"
OUT = ROOT / ".astra/banks"
INDEX = OUT / "index.json"
BANKS = ("46383", "56076")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inputs():
    files = []
    for key in BANKS:
        matches = sorted(SOURCE.glob(key + "-*.zip"))
        if len(matches) != 1:
            raise ValueError(f"{key}: expected one ZIP in {SOURCE}, found {len(matches)}")
        files.extend(matches)
    return files


def fingerprint(files):
    return {"files": [[f.name, f.stat().st_size, f.stat().st_mtime_ns] for f in files],
            "code": [file_sha(Path(__file__)), file_sha(ROOT / "bank_tags.py"), file_sha(ROOT / "astra_analysis.py")]}


def member(z, info):
    # 46383 has ASCII aliases in the directory and UTF-8 local names without bit 11.
    # Accept only this known prefix mismatch. ZipFile still validates CRC and bounds.
    entry = copy.copy(info)
    alias = "Die Gerausche fur Tupolev-154M V4/"
    prefix = "Die Geräusche für Tupolev-154M V4/"
    display = entry.orig_filename
    if display.startswith(alias):
        z.fp.seek(entry.header_offset)
        header = z.fp.read(30)
        raw = z.fp.read(int.from_bytes(header[26:28], "little"))
        if raw != display.encode("ascii"):
            display = prefix + display[len(alias):]
            if raw != display.encode("utf-8"):
                raise ValueError(f"Unexpected ZIP alias: {entry.filename}")
            entry.orig_filename = raw.decode("cp437")
    data = z.read(entry)
    if len(data) != info.file_size:
        raise ValueError(f"Size mismatch: {display}")
    return display, data


def wav_info(data):
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("Invalid RIFF/WAVE")
    offset, chunks = 12, {}
    while offset + 8 <= len(data):
        tag, size = struct.unpack_from("<4sI", data, offset)
        offset += 8
        if offset + size > len(data):
            raise ValueError(f"Truncated WAV chunk {tag!r}")
        chunks[tag] = memoryview(data)[offset:offset+size]
        offset += size + (size & 1)
    fmt, channels, hz, _, align, bits = struct.unpack_from("<HHIIHH", chunks[b"fmt "])
    frames = len(chunks[b"data"]) // align
    if fmt == 2:
        frames = struct.unpack_from("<I", chunks[b"fact"])[0]
    return dict(codec={1:"PCM", 2:"MS ADPCM", 7:"mu-law"}[fmt], channels=channels,
                hz=hz, bits=bits, seconds=round(frames / hz, 5))


def bindings(text):
    for block in re.split(r"(?m)^[ \t]*\[", text)[1:]:
        section, sep, body = block.partition("]")
        if not sep:
            continue
        params = {}
        for line in body.splitlines():
            key, eq, value = line.split("//")[0].split(";")[0].partition("=")
            if eq:
                params[key.strip().lower()] = value.strip()
        for stem in params.get("filename", "").split(","):
            if stem.strip():
                yield stem.strip().strip('"').lower().removesuffix(".wav"), dict(section=section.strip(), params=params)


def measurements(data, codec):
    from astra_analysis import _wav_summary
    if codec != "PCM":
        data = subprocess.run(["ffmpeg", "-v", "error", "-f", "wav", "-i", "pipe:0",
                               "-c:a", "pcm_s16le", "-f", "wav", "pipe:1"],
                              input=data, capture_output=True, check=True).stdout
        # A non-seekable output stream uses sentinel sizes in its RIFF header.
        index = data.index(b"data") + 4
        data = (data[:4] + struct.pack("<I", len(data)-8) + data[8:index]
                + struct.pack("<I", len(data)-index-4) + data[index+4:])
    result = _wav_summary(data, True)
    metrics = {k:result[k] for k in ("peak_dbfs", "rms_dbfs")}
    metrics["dominant_hz"] = result["spectrum"]["dominant_hz"]
    return {key:round(value, 2) if value is not None else None for key,value in metrics.items()}


def scan(path, cache):
    rows, refs = [], defaultdict(list)
    bank = path.name.split("-")[0]
    with zipfile.ZipFile(path) as z:
        for index, info in enumerate(z.infolist()):
            if info.is_dir():
                continue
            name, data = member(z, info)
            p = PurePosixPath(name)
            row = dict(id=f"{bank}-{index:03}", bank=bank, name=p.name, path=name,
                       zip_name=info.filename, size=len(data), sha256=sha(data))
            if p.suffix.lower() == ".wav":
                row.update(wav_info(data))
                key = row["sha256"]
                if key not in cache:
                    cache[key] = measurements(data, row["codec"])
                row.update(cache[key])
            if p.name.lower() == "sound.cfg":
                for stem, binding in bindings(data.decode("cp1251", "replace")):
                    refs[str(p.parent / (stem + ".wav")).casefold()].append(binding)
            rows.append(row)
    for row in rows:
        row["cfg"] = refs.pop(row["path"].casefold(), [])
        row["sections"] = list(dict.fromkeys(ref["section"] for ref in row["cfg"]))
        row["viewpoint"] = sorted({ref["params"]["viewpoint"] for ref in row["cfg"] if "viewpoint" in ref["params"]})
        row["flags"] = sorted({ref["params"]["flags"] for ref in row["cfg"] if "flags" in ref["params"]})
    return rows, refs


def write_atomic(path, writer, encoding="utf-8"):
    with tempfile.NamedTemporaryFile("w", dir=OUT, encoding=encoding, newline="", delete=False) as f:
        tmp = Path(f.name)
        try:
            writer(f)
        except BaseException:
            f.close()
            tmp.unlink()
            raise
    os.replace(tmp, path)


def build(files, stamp):
    from bank_tags import classify
    rows, missing, hashes, cache = [], {}, {}, {}
    for path in files:
        hashes[path.name] = file_sha(path)
        batch, gaps = scan(path, cache)
        rows.extend(batch)
        missing[path.name] = dict(gaps)
    groups = defaultdict(list)
    for row in rows:
        groups[row["sha256"]].append(row["id"])
    for row in rows:
        row["category"], row["tags"] = classify(row["path"], row["sections"])
        if "8" in row["flags"] and row["category"] == "Двигатели":
            row["tags"] += " кандидат реверс reverse"
        row["same"] = [i for i in groups[row["sha256"]] if i != row["id"]]
    result = dict(stamp=stamp, archives=hashes, unresolved=missing, files=rows)
    if stamp != fingerprint(files):
        raise ValueError("Archives or indexer changed during scan")
    fields = "id bank name category tags sections viewpoint flags seconds hz channels bits codec peak_dbfs rms_dbfs dominant_hz same size sha256 path zip_name".split()
    def table(f):
        writer = csv.DictWriter(f, fieldnames=fields, delimiter=";")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: " | ".join(v) if isinstance(v, list) else v for k,v in row.items() if k in fields})
    OUT.mkdir(parents=True, exist_ok=True)
    write_atomic(OUT / "files.csv", table, "utf-8-sig")
    write_atomic(INDEX, lambda f: json.dump(result, f, ensure_ascii=False, indent=2))
    return result


def catalog(refresh=False):
    files = inputs()
    stamp = fingerprint(files)
    if not refresh and INDEX.exists() and (OUT / "files.csv").exists():
        data = json.loads(INDEX.read_text(encoding="utf-8"))
        if data.get("stamp") == stamp:
            return data
    return build(files, stamp)


def extract(row):
    if "codec" not in row:
        raise ValueError("Only WAV extraction is supported")
    archive = next(f for f in inputs() if f.name.startswith(row["bank"] + "-"))
    with zipfile.ZipFile(archive) as z:
        info = z.infolist()[int(row["id"].split("-")[1])]
        name, data = member(z, info)
    if name != row["path"] or sha(data) != row["sha256"]:
        raise ValueError("Source changed, rebuild with banks --refresh")
    dst = OUT / "wav" / (row["id"] + "-" + row["sha256"][:12] + ".wav")
    dst.parent.mkdir(exist_ok=True)
    if not dst.exists():
        with dst.open("xb") as f:
            f.write(data)
    if file_sha(dst) != row["sha256"]:
        raise ValueError(f"Local WAV differs: {dst}")
    return dst


def configure(commands):
    p = commands.add_parser("banks", help="Search the two local Tu-154 sound archives")
    p.add_argument("query", nargs="*", help="Words, filename, section, ID or SHA256 prefix")
    p.add_argument("--bank", choices=BANKS)
    p.add_argument("--unique", action="store_true", help="One result per SHA256")
    p.add_argument("--duplicates", action="store_true")
    p.add_argument("--limit", type=int, default=12)
    p.add_argument("--json", action="store_true")
    p.add_argument("--refresh", action="store_true", help="Re-read both ZIPs and verify CRCs")
    p.add_argument("--extract", metavar="ID", help="Verified local WAV copy in .astra/banks/wav")


def search(data, args):
    terms = " ".join(args.query).casefold().split()
    seen = set()
    for row in data["files"]:
        if args.bank and args.bank != row["bank"] or args.duplicates and not row["same"]:
            continue
        text = " ".join([row[k] for k in ("id","path","zip_name","category","tags","sha256")]
                        + row["sections"]).casefold()
        if args.unique and row["sha256"] in seen:
            continue
        if all(word in text for word in terms):
            seen.add(row["sha256"])
            yield row


def main(args):
    if not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    data = catalog(args.refresh)
    if args.extract:
        row = next((r for r in data["files"] if r["id"] == args.extract), None)
        if not row or args.bank and row["bank"] != args.bank:
            raise ValueError("Unknown ID")
        print(extract(row))
        return
    rows = list(search(data, args))
    if args.limit < 1:
        raise ValueError("Expected --limit >= 1")
    if args.json:
        print(json.dumps(dict(total=len(rows), files=rows[:args.limit]), ensure_ascii=False))
    elif not args.query and not args.duplicates and not args.unique:
        wavs = [x for x in rows if "codec" in x]
        print(f"Files {len(rows)}, WAV {len(wavs)}, unique WAV {len({x['sha256'] for x in wavs})}")
        for key, n in Counter(x["category"] for x in rows).most_common():
            print(f"{key}: {n}")
        print(INDEX)
    else:
        print(f"Matches: {len(rows)}")
        for r in rows[:args.limit]:
            length = str(r.get("seconds",""))
            print(r["id"], r["name"], r["category"], length, ",".join(r["sections"][:3]) or "—",
                  r["sha256"][:12], " ".join(r["same"][:3]))
