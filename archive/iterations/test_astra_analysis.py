import hashlib
import json
import math
import os
import struct
import tempfile
import unittest
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from astra_analysis import analyze


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cache = self.root / "cache"

    def write(self, name, data):
        path = self.root / name
        path.write_bytes(data)
        return path

    def test_sdk_xml_cache_reuses_content_and_invalidates_by_content_and_code(self):
        data = b'<SoundInfo xmlns="urn:test"><Sound FileName="gpu" ViewPoint="Inside"/></SoundInfo>'
        path = self.write("old.xml", data)
        result, hit = analyze(path, self.cache)
        self.assertFalse(hit)
        self.assertEqual(result["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(result["wav_references"], ["gpu"])
        self.assertEqual(result["sounds_by_viewpoint"], {"Inside": 1})
        self.assertEqual(analyze(self.write("same.XML", data), self.cache), (result, True))

        stat = path.stat()
        path.write_bytes(data.replace(b"gpu", b"apu"))
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        changed, hit = analyze(path, self.cache)
        self.assertFalse(hit)
        self.assertEqual(changed["wav_references"], ["apu"])
        with patch("astra_analysis._ANALYZER", "changed analyzer"):
            self.assertEqual(analyze(path, self.cache), (changed, False))
            self.assertEqual(analyze(path, self.cache), (changed, True))

    def test_corrupted_cache_is_rebuilt_and_concurrent_reads_agree(self):
        path = self.write("manifest.json", b'{"package_version":"0.5.5","dependencies":[]}')
        result, hit = analyze(path, self.cache)
        self.assertFalse(hit)
        self.assertEqual(result["format"], "sdk-manifest")
        cache_file, = self.cache.glob("*.json")
        record = json.loads(cache_file.read_bytes())
        record["result"]["package_version"] = "tampered"
        cache_file.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(analyze(path, self.cache), (result, False))
        cache_file.write_bytes(b"not JSON")
        with ThreadPoolExecutor(max_workers=8) as executor:
            observed = list(executor.map(lambda _: analyze(path, self.cache), range(8)))
        self.assertTrue(all(summary == result for summary, _ in observed))
        self.assertEqual(analyze(path, self.cache), (result, True))
        self.assertEqual(list(self.cache.iterdir()), [cache_file])

    def test_wwise_rtpc_and_sdk_bindings(self):
        work_unit = self.write("engine.wwu", b"""<WwiseDocument SchemaVersion="110">
            <Sound><AudioFile>engine.wav</AudioFile><AudioFile>engine.wav</AudioFile></Sound>
            <GameParameter Name="N2"><PropertyList><Property Name="Max" Value="120"/>
            </PropertyList></GameParameter>
            <RTPC><PropertyList><Property Name="PropertyName" Value="Volume"/></PropertyList>
                <ReferenceList><Reference Name="ControlInput"><ObjectRef Name="N2"/></Reference></ReferenceList>
                <Curve><Point><XPos>0</XPos><YPos>-200</YPos><SegmentShape>Linear</SegmentShape></Point></Curve>
            </RTPC></WwiseDocument>""")
        result, _ = analyze(work_unit, self.cache)
        self.assertEqual(result["wav_references"], ["engine.wav"])
        self.assertEqual(result["game_parameters"][0]["max"], "120")
        self.assertEqual(result["rtpcs"][0]["control_input"], "N2")
        self.assertEqual(result["rtpcs"][0]["property"], "Volume")
        self.assertEqual(result["rtpcs"][0]["points"][0]["y"], "-200")
        sound = self.write("sound.xml", b'<SoundInfo><Sound WwiseEvent="Starter">'
                           b'<WwiseRTPC RTPCName="N2" SimVar="TURB ENG N2"/></Sound></SoundInfo>')
        result, _ = analyze(sound, self.cache)
        self.assertEqual(result["wwise_events"], ["Starter"])
        self.assertEqual(result["wwise_rtpc_bindings"][0]["RTPCName"], "N2")

    def test_gltf_and_glb_json_summaries_do_not_require_external_buffers(self):
        data = b'{"asset":{"version":"2.0"},"meshes":[{"primitives":[{}]}],"buffers":[{"uri":"absent.bin"}]}'
        gltf, _ = analyze(self.write("model.gltf", data), self.cache)
        self.assertEqual(gltf["counts"]["buffers"], 1)
        self.assertEqual(gltf["mesh_primitives"], 1)
        padded = data + b" " * (-len(data) % 4)
        chunks = struct.pack("<I4s", len(padded), b"JSON") + padded + struct.pack("<I4s4s", 4, b"BIN\0", b"\0" * 4)
        data = struct.pack("<4sII", b"glTF", 2, 12 + len(chunks)) + chunks
        path = self.write("model.glb", data)
        glb, _ = analyze(path, self.cache)
        self.assertEqual(glb["format"], "glb")
        self.assertEqual(glb["counts"], gltf["counts"])
        self.assertEqual(analyze(path, self.cache), (glb, True))
        with self.assertRaises(ValueError):
            analyze(self.write("truncated.glb", data[:-1]), self.cache)

    def test_wav_peak_rms_and_spectrum_option(self):
        path = self.root / "tone.wav"
        samples = [round(16384 * math.sin(2 * math.pi * index / 8)) for index in range(8192)]
        with wave.open(str(path), "wb") as writer:
            writer.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            writer.writeframes(struct.pack(f"<{len(samples)}h", *samples))

        pcm, hit = analyze(path, self.cache)
        self.assertFalse(hit)
        self.assertAlmostEqual(pcm["peak_dbfs"], -6.0206, places=4)
        self.assertAlmostEqual(pcm["rms_dbfs"], -9.0309, places=3)
        self.assertNotIn("spectrum", pcm)
        result, hit = analyze(path, self.cache, spectrum=True)
        self.assertFalse(hit)
        self.assertEqual(result["spectrum"]["dominant_hz"], 1000)
        self.assertAlmostEqual(result["spectrum"]["octave_band_dbfs"]["1000"], -9.0309, places=3)
        self.assertEqual(analyze(path, self.cache, spectrum=True), (result, True))
        self.assertEqual(analyze(path, self.cache), (pcm, True))

    def test_media_list(self):
        result, _ = analyze(self.write("C1b.json", b'[{"name":"tone"}]'), self.cache)
        self.assertEqual(result["entries"], 1)

    def test_bad_input_is_never_cached(self):
        for name, contents in (("bad.xml", b"<junk"), ("bad.json", b"["), ("bad.wav", b"invalid"),
                               ("bad.gltf", b'{"asset":{"version":"2.0"},"meshes":{}}')):
            with self.subTest(name=name), self.assertRaises(ValueError):
                analyze(self.write(name, contents), self.cache)
        with self.assertRaises(ValueError):
            analyze(self.write("bad.txt", b"invalid"), self.cache)
        with self.assertRaises(OSError):
            analyze(self.root / "missing.xml", self.cache)
        self.assertFalse(self.cache.exists())


if __name__ == "__main__":
    unittest.main()
