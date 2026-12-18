"""Content-addressed, offline summaries for the Astra CLI."""

import hashlib
import io
import json
import math
import os
import struct
import sys
import tempfile
import time
import warnings
import xml.etree.ElementTree as ET
from collections import Counter
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


_ANALYZER = _sha256(Path(__file__).read_bytes())
_SUFFIXES = {".xml", ".wwu", ".json", ".gltf", ".glb", ".wav"}


def analyze(path: Path, cache_dir: Path, spectrum: bool = False) -> tuple[dict, bool]:
    """Return a JSON-compatible summary and whether it was read from the cache."""
    suffix = path.suffix.lower()
    if suffix not in _SUFFIXES:
        raise ValueError(f"Unsupported analysis input: {suffix or '(no extension)'}")
    if spectrum and suffix != ".wav":
        raise ValueError("Spectrum analysis requires a WAV file")

    # Hash and parse the same snapshot, including when a tool replaces the input.
    data = path.read_bytes()
    digest = _sha256(data)
    dependencies = {}
    if suffix == ".wav":
        try:
            dependencies = {name: version(name) for name in ("numpy", "scipy")}
        except PackageNotFoundError as exc:
            raise ValueError("WAV analysis requires the project's NumPy and SciPy") from exc

    key = _sha256(_canonical({
        "sha256": digest,
        "analyzer": _ANALYZER,
        "python": sys.version,
        "suffix": suffix,
        "spectrum": spectrum,
        "dependencies": dependencies,
    }))
    cache_file = cache_dir / f"{key}.json"
    cached = _read_cache(cache_file, key, digest, len(data))
    if cached is not None:
        return cached, True

    try:
        if suffix in (".xml", ".wwu"):
            details = _xml_summary(data, suffix)
        elif suffix == ".wav":
            details = _wav_summary(data, spectrum)
        else:
            details = _json_summary(data, suffix)
        result = {"sha256": digest, "size_bytes": len(data), **details}
        result_hash = _sha256(_canonical(result))
    except (ValueError, ET.ParseError, EOFError, struct.error, ArithmeticError, RecursionError) as exc:
        raise ValueError(f"Unable to analyze {path.name}: {exc}") from exc

    _write_cache(cache_file, {"key": key, "result_sha256": result_hash, "result": result})
    return result, False


def _read_cache(path, key, digest, size):
    try:
        record = json.loads(path.read_bytes())
        result = record["result"]
        if (record["key"] == key and result["sha256"] == digest
                and result["size_bytes"] == size
                and isinstance(result["format"], str)
                and record["result_sha256"] == _sha256(_canonical(result))):
            return result
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        pass
    return None


def _write_cache(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _canonical(record) + b"\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(payload)
            handle.close()
            _publish_cache(temporary, path, payload)
        finally:
            handle.close()
            temporary.unlink(missing_ok=True)


def _publish_cache(temporary, path, payload):
    for delay in (0.005, 0.01, 0.02, 0.04):
        try:
            os.replace(temporary, path)
            return
        except PermissionError as exc:
            # Windows can reject replacement during a concurrent cache read.
            if getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            try:
                if path.read_bytes() == payload:
                    return
            except OSError:
                pass
            time.sleep(delay)
    os.replace(temporary, path)


def _xml_summary(data, suffix):
    root = ET.fromstring(data)
    for element in root.iter():
        element.tag = element.tag.rsplit("}", 1)[-1]

    wwise = suffix == ".wwu" or root.tag == "WwiseDocument"
    result = {
        "format": "wwise-xml" if wwise else "sdk-xml",
        "root": root.tag,
        "element_counts": dict(sorted(Counter(element.tag for element in root.iter()).items())),
    }
    if wwise:
        result.update(_wwise_summary(root))
        result["wav_references"] = sorted({node.text.strip() for node in root.iter("AudioFile")
                                           if node.text and node.text.lower().strip().endswith(".wav")})
    sounds = list(root.iter("Sound"))
    if sounds and not wwise:
        result["sounds_by_viewpoint"] = dict(sorted(Counter(
            sound.get("ViewPoint", "unspecified") for sound in sounds
        ).items()))
        result["wav_references"] = sorted({sound.get("FileName") for sound in sounds if sound.get("FileName")})
        result["wwise_events"] = sorted({sound.get("WwiseEvent") for sound in sounds if sound.get("WwiseEvent")})
    bindings = [dict(element.attrib) for element in root.iter("WwiseRTPC")]
    if bindings:
        result["wwise_rtpc_bindings"] = bindings
    lods = [dict(element.attrib) for element in root.iter("LOD")]
    if lods:
        result["lods"] = lods
    if root.tag == "AssetPackage":
        result["package_version"] = root.get("Version")
        result["package_order_hint"] = root.findtext("PackageOrderHint")
        result["asset_groups"] = [
            {"name": group.get("Name"), "type": group.findtext("Type"),
             "asset_dir": group.findtext("AssetDir"), "output_dir": group.findtext("OutputDir")}
            for group in root.iter("AssetGroup")
        ]
    return result


def _wwise_summary(root):
    parameters = []
    for parameter in root.iter("GameParameter"):
        properties = {prop.get("Name"): prop.get("Value") for prop in parameter.findall("PropertyList/Property")}
        parameters.append({
            "name": parameter.get("Name"),
            "min": properties.get("Min"),
            "max": properties.get("Max"),
            "initial_value": properties.get("InitialValue"),
        })

    rtpcs = []
    for rtpc in root.iter("RTPC"):
        target = rtpc.find("PropertyList/Property[@Name='PropertyName']")
        control = rtpc.find("ReferenceList/Reference[@Name='ControlInput']/ObjectRef")
        rtpcs.append({
            "name": rtpc.get("Name"),
            "control_input": control.get("Name") if control is not None else None,
            "property": target.get("Value") if target is not None else None,
            "points": [{"x": point.findtext("XPos"), "y": point.findtext("YPos"),
                        "segment_shape": point.findtext("SegmentShape")} for point in rtpc.iter("Point")],
        })
    return {"schema_version": root.get("SchemaVersion"), "game_parameters": parameters, "rtpcs": rtpcs}


def _load_glb_json(data):
    magic, glb_version, declared_size = struct.unpack_from("<4sII", data)
    if magic != b"glTF" or glb_version != 2 or declared_size != len(data):
        raise ValueError("Invalid GLB 2.0 header or size")
    offset = 12
    json_chunk = None
    while offset < len(data):
        chunk_size, chunk_type = struct.unpack_from("<I4s", data, offset)
        start = offset + 8
        end = start + chunk_size
        if end > len(data) or chunk_size % 4:
            raise ValueError("Invalid GLB chunk size")
        if offset == 12 and chunk_type == b"JSON":
            json_chunk = data[start:end]
        offset = end
    if json_chunk is None:
        raise ValueError("GLB must start with a JSON chunk")
    return json.loads(json_chunk)


def _json_array(document, key, item_type):
    items = document.get(key, [])
    if not isinstance(items, list) or any(not isinstance(item, item_type) for item in items):
        raise ValueError(f"Invalid JSON array: {key}")
    return items


def _json_summary(data, suffix):
    document = _load_glb_json(data) if suffix == ".glb" else json.loads(data)
    if suffix == ".json" and isinstance(document, list):
        return {"format": "json-array", "entries": len(document)}
    if not isinstance(document, dict):
        raise ValueError("Expected a JSON object")
    if suffix in (".gltf", ".glb"):
        asset = document.get("asset")
        if not isinstance(asset, dict) or not isinstance(asset.get("version"), str):
            raise ValueError("glTF asset.version is required")
        collections = {
            key: _json_array(document, key, dict)
            for key in ("scenes", "nodes", "meshes", "materials", "textures", "images",
                        "animations", "buffers", "bufferViews", "accessors", "skins", "cameras")
        }
        return {
            "format": suffix[1:],
            "asset_version": asset["version"],
            "counts": {key: len(items) for key, items in collections.items()},
            "mesh_primitives": sum(len(_json_array(mesh, "primitives", dict)) for mesh in collections["meshes"]),
            "animations": [
                {"name": animation.get("name"), "channels": len(_json_array(animation, "channels", dict))}
                for animation in collections["animations"]
            ],
            "extensions_used": sorted(_json_array(document, "extensionsUsed", str)),
            "extensions_required": sorted(_json_array(document, "extensionsRequired", str)),
        }
    result = {"format": "json", "keys": sorted(document)}
    fields = ("title", "package_version", "content_type", "minimum_game_version",
              "package_order_hint", "total_package_size", "dependencies")
    if any(field in document for field in ("package_version", "content_type", "package_order_hint")):
        result.update({field: document[field] for field in fields if field in document})
        result["format"] = "sdk-manifest"
    if "content" in document:
        result["layout_entries"] = len(_json_array(document, "content", dict))
    return result


def _dbfs(power):
    return 10 * math.log10(power) if power > 0 else None


def _wav_summary(data, spectrum):
    import numpy as np
    from scipy.io import wavfile

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", wavfile.WavFileWarning)
        rate, samples = wavfile.read(io.BytesIO(data))
    for warning in caught:
        if isinstance(warning.message, wavfile.WavFileWarning) and "premature" in str(warning.message).lower():
            raise ValueError(str(warning.message))
    frames = len(samples)
    channels = samples.shape[1] if samples.ndim == 2 else 1
    if rate <= 0 or channels <= 0:
        raise ValueError("WAV must have a positive sample rate and channel count")
    max_value = 0.0
    squared_sum = 0.0
    for start in range(0, frames, 65536):
        block = _float_samples(samples[start:start + 65536])
        if not np.isfinite(block).all():
            raise ValueError("WAV contains non-finite samples")
        max_value = max(max_value, float(np.max(np.abs(block))))
        squared_sum += float(np.sum(block * block))
    result = {
        "format": "wav",
        "sample_rate_hz": rate,
        "sample_dtype": samples.dtype.name,
        "frames": frames,
        "channels": channels,
        "duration_seconds": frames / rate,
        "peak_dbfs": 20 * math.log10(max_value) if max_value else None,
        "rms_dbfs": _dbfs(squared_sum / samples.size) if frames else None,
    }
    if spectrum:
        result["spectrum"] = _spectrum_summary(samples.reshape(frames, channels), rate)
    return result


def _float_samples(samples):
    normalized = samples.astype("float64")
    if samples.dtype.kind == "u":
        normalized -= 128
    if samples.dtype.kind in ("i", "u"):
        # SciPy left-justifies PCM bits in its integer output dtype.
        normalized /= 2 ** (8 * samples.dtype.itemsize - 1)
    return normalized


def _spectrum_summary(samples, rate):
    import numpy as np

    frames = len(samples)
    segment_size = min(4096, frames)
    windows = min(16, frames // segment_size) if segment_size >= 2 else 0
    result = {"window_frames": segment_size, "windows": windows, "dominant_hz": None, "octave_band_dbfs": {}}
    if not windows:
        return result

    window = np.hanning(segment_size) if segment_size >= 4 else np.ones(segment_size)
    power = np.zeros(segment_size // 2 + 1)
    for start in np.linspace(0, frames - segment_size, windows, dtype=int):
        block = _float_samples(samples[start:start + segment_size])
        block -= block.mean(axis=0)
        transform = np.fft.rfft(block * window[:, None], axis=0)
        power += (np.abs(transform) ** 2).mean(axis=1)
    power /= windows * segment_size * np.sum(window ** 2)
    power[1:(-1 if segment_size % 2 == 0 else None)] *= 2
    frequencies = np.fft.rfftfreq(segment_size, 1 / rate)
    if np.any(power[1:] > 0):
        result["dominant_hz"] = float(frequencies[1 + np.argmax(power[1:])])
    for center in (31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000):
        band = (frequencies >= center / math.sqrt(2)) & (frequencies < center * math.sqrt(2))
        result["octave_band_dbfs"][str(center)] = _dbfs(float(power[band].sum()))
    return result
