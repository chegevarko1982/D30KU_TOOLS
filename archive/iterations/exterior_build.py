"""EXT-02 D: stage the approved rear pass without changing the PANEL-01 bank."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
import xml.etree.ElementTree as ET

import numpy as np
from scipy.io import wavfile

import exterior_pass as ext
from exterior_rear import bodies
from switch_build import PROJECT
from door01_check import PCK_NAME, sha256_file

BASE = PROJECT / "Stage"
DEST = PROJECT / "EXT-02-D"
SOURCE = "24e703e46a0b11a790b3eb1df02ffb831ae2546085712819c5d4d0854ded72bc"
PCK = "f3d08b7982146366daa2f8f8f3f89acff60d39a6ac3ddd3fc9ae7104e1a38b42"


def body_node(roar):
    node = copy.deepcopy(roar)
    idx = node.get("EngineIndex")
    name = f"d30_e{idx}_outside_exhaust_body_d"
    node.attrib.update(FileName=name, CustomSuffix=name, ConeHeading="180",
                       FullScaleDistance="74", InsideConeAngle="112",
                       OutsideConeAngle="176", OutsideConeVolume="0")
    # Keep C through 72% N2. Blend in gradually toward the approved 100% pass.
    curve = node.find("VolumeCurve")
    curve[:] = [ET.Element("Point",SimValue=str(x),Output=str(y))
                for x,y in [(0,0),(72,0),(80,8),(90,27),(100,42)]]
    return node


def serialize(node, newline):
    node.tail = None
    ET.indent(node,space="  ",level=2)
    return ET.tostring(node,encoding="utf-8").replace(b"\n",newline)


def render_xml():
    raw = (BASE/"sound.xml").read_bytes()
    assert hashlib.sha256(raw).hexdigest()==SOURCE
    newline = b"\r\n" if b"\r\n" in raw[:500] else b"\n"
    nodes = ext.layers(ext.candidate(ET.fromstring(raw),"C"))
    for node in nodes:
        key = re.escape(node.get("FileName").encode())
        match, = re.finditer(rb'<Sound [^>]*FileName="'+key+rb'"[^>]*>.*?</Sound>',raw,re.S)
        replacement = serialize(node,newline)
        if node.get("FileName").endswith("_exhaust_roar_high"):
            replacement += newline + b"    " + serialize(body_node(node),newline)
        raw = raw[:match.start()]+replacement+raw[match.end():]
    assert len(ext.layers(ET.fromstring(raw)))==32
    return raw


def build(dst):
    dst=dst.resolve()
    if not __debug__ or dst.exists() or not (dst==DEST or dst.is_relative_to(ext.ROOT/".astra")):
        raise ValueError("Choose a fresh EXT-02-D or .astra folder")
    assert sha256_file(BASE/PCK_NAME)==PCK
    raw=render_xml()
    stage=dst/"Stage"
    stage.mkdir(parents=True)
    (stage/"sound.xml").write_bytes(raw)
    shutil.copyfile(BASE/PCK_NAME,stage/PCK_NAME)
    nodes=ext.layers(ET.fromstring(raw))
    for idx in (1,2,3):
        mode, pcm = next(bodies(nodes,idx))
        assert mode=="D"
        # Bake precisely one 20 ms wrap from the approved offline loop reader.
        period=ext._loop(pcm.astype(float),np.arange(len(pcm)-960),1.,0.)
        x=np.rint(period).astype("<i2")
        delta=abs(int(x[0])-int(x[-1]))
        assert delta < 5*np.std(np.diff(x.astype(float)))
        name=f"d30_e{idx}_outside_exhaust_body_d.wav"
        wavfile.write(stage/name,ext.FS,x)
        print(name,len(x),"wrap step",delta)
    hashes={p.name:sha256_file(p) for p in sorted(stage.iterdir())}
    (dst/"Stage.json").write_text(json.dumps(hashes,indent=2))
    print(hashes)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("out",type=Path)
    build(parser.parse_args().out)
