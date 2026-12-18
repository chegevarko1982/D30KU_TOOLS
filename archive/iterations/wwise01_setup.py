#!/usr/bin/env python3
"""Set up F:\\D30KU_TOOLS\\WwiseProject from MSFS 2024 SDK WwiseSampleProject_MFS2024
for the WWISE-01 pilot (E1 Inside Starter only).

Read-only toward C:\\MSFS 2024 SDK\\... and F:\\D30KU_TOOLS\\Tu154M-v0.5.5-Full\\...
"""

from __future__ import annotations

import hashlib
import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(r"F:\D30KU_TOOLS")
SDK_SAMPLE = Path(r"C:\MSFS 2024 SDK\Samples\WWise\WwiseSampleProject_MFS2024")
DEST = ROOT / "WwiseProject"
WAV_SRC = (
    ROOT
    / "Tu154M-v0.5.5-Full"
    / "SDK-Dev"
    / "SDKProject"
    / "PackageSources"
    / "Audio"
    / "d30_e1_left_inside_starter.wav"
)
E1_JSON = ROOT / "WWISE-01-E1.json"

SHARED_DIRS = [
    "Master-Mixer Hierarchy",
    "Attenuations",
    "Audio Devices",
    "Control Surface Sessions",
    "Conversion Settings",
    "Dynamic Dialogue",
    "Effects",
    "Game Parameters",
    "Interactive Music Hierarchy",
    "Metadata",
    "Mixing Sessions",
    "Modulators",
    "Presets",
    "Soundcaster Sessions",
    "States",
    "Switches",
    "Triggers",
    "Virtual Acoustics",
]

ROOT_FILES = [
    "FlightSim.wproj",
    "FlightSim.mediaid",
    "GenerateSoundBank.bat",
    "MediaIDCheck.exe",
    "mediaIDs.txt",
    "structureIDs.txt",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_starter_wav() -> str:
    if not WAV_SRC.is_file():
        raise FileNotFoundError(f"Source WAV missing: {WAV_SRC}")
    if not E1_JSON.is_file():
        raise FileNotFoundError(f"Audit manifest missing: {E1_JSON}")
    meta = json.loads(E1_JSON.read_text(encoding="utf-8"))
    expected = None
    for s in meta.get("sounds", []):
        if s.get("file", "").endswith("/d30_e1_left_inside_starter.wav"):
            expected = s.get("sha256")
            break
    if not expected:
        raise ValueError("d30_e1_left_inside_starter.wav entry not found in WWISE-01-E1.json")
    actual = sha256_file(WAV_SRC)
    if actual.lower() != expected.lower():
        raise ValueError(f"WAV SHA256 mismatch: got {actual}, expected {expected}")
    return actual


def copy_project_skeleton() -> None:
    if not SDK_SAMPLE.is_dir():
        raise FileNotFoundError(f"SDK sample folder missing: {SDK_SAMPLE}")

    if DEST.exists():
        # Preserve safety: only recreate if it's our generated WwiseProject
        if not (DEST / "FlightSim.wproj").is_file():
            raise RuntimeError(f"Refusing to overwrite unexpected directory: {DEST}")
        shutil.rmtree(DEST)
    DEST.mkdir(parents=True)

    for d in SHARED_DIRS:
        shutil.copytree(SDK_SAMPLE / d, DEST / d)

    plugins_src = SDK_SAMPLE / "Originals" / "Plugins"
    if plugins_src.is_dir():
        shutil.copytree(plugins_src, DEST / "Originals" / "Plugins")
    (DEST / "Originals" / "SFX").mkdir(parents=True, exist_ok=True)

    # Copy only Default Work Units and folder hierarchy (omit sample aircraft .wwu)
    for top in ("Actor-Mixer Hierarchy", "Events", "SoundBanks"):
        (DEST / top).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(
            SDK_SAMPLE / top / "Default Work Unit.wwu",
            DEST / top / "Default Work Unit.wwu",
        )
    for rel in (
        Path("Actor-Mixer Hierarchy") / "AIRCRAFTS" / "AIRCRAFT_WWISEDATA" / "AIRCRAFT_PLAYER",
        Path("Actor-Mixer Hierarchy") / "AIRCRAFTS" / "AIRCRAFT_WWISEDATA" / "AIRCRAFT_AI",
        Path("Events") / "AIRCRAFTS" / "AIRCRAFT_WWISEDATA" / "AIRCRAFT_PLAYER",
        Path("Events") / "AIRCRAFTS" / "AIRCRAFT_WWISEDATA" / "AIRCRAFT_AI",
    ):
        (DEST / rel).mkdir(parents=True, exist_ok=True)

    for fn in ROOT_FILES:
        shutil.copyfile(SDK_SAMPLE / fn, DEST / fn)

    (DEST / "GeneratedPCK").mkdir(parents=True, exist_ok=True)


def write_utf8(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\r\n")


def patch_flightsim_wproj() -> None:
    wproj_path = DEST / "FlightSim.wproj"
    text = wproj_path.read_text(encoding="utf-8")
    old = '"$(WwiseExePath)\\tools\\FilePackager.App.exe" -generate "$(WwiseProjectPath)\\PCK_PC.wfpproj"'
    new = '"$(WwiseExePath)\\tools\\FilePackager.Console.exe" -generate "$(WwiseProjectPath)\\PCK_PC.wfpproj"'
    if old not in text:
        raise ValueError("Expected FilePackager.App.exe post-gen command not found in FlightSim.wproj")
    text = text.replace(old, new, 1)
    # Verify XML well-formedness
    ET.fromstring(text)
    wproj_path.write_text(text, encoding="utf-8")


def write_pilot_wwu_files() -> None:
    # Ensure our custom ShortIDs do not collide with Asobo's structureIDs/mediaIDs
    used_ids = set((DEST / "structureIDs.txt").read_text(encoding="utf-8").split())
    used_ids |= set((DEST / "mediaIDs.txt").read_text(encoding="utf-8").split())
    our_short_ids = ["100000011", "100000012", "100000014", "100000015", "100000022"]
    for sid in our_short_ids:
        if sid in used_ids:
            raise ValueError(f"ShortID {sid} collides with Asobo structureIDs/mediaIDs")

    # 1. Replace Queries\Default Work Unit.wwu (removes dangling ref to Asobo_Cabri_G2)
    write_utf8(
        DEST / "Queries" / "Default Work Unit.wwu",
        """<?xml version="1.0" encoding="utf-8"?>
<WwiseDocument Type="WorkUnit" ID="{F8DED8C8-8446-4F8B-A52F-14041463B92D}" SchemaVersion="110">
\t<Queries>
\t\t<WorkUnit Name="Default Work Unit" ID="{F8DED8C8-8446-4F8B-A52F-14041463B92D}" PersistMode="Standalone"/>
\t</Queries>
</WwiseDocument>
""",
    )

    # 2. Game Parameters\D30KU_Tu154M.wwu
    write_utf8(
        DEST / "Game Parameters" / "D30KU_Tu154M.wwu",
        """<?xml version="1.0" encoding="utf-8"?>
<WwiseDocument Type="WorkUnit" ID="{B1E10001-304B-4154-8001-000000000001}" SchemaVersion="110">
\t<GameParameters>
\t\t<WorkUnit Name="D30KU_Tu154M" ID="{B1E10001-304B-4154-8001-000000000001}" PersistMode="Standalone">
\t\t\t<ChildrenList>
\t\t\t\t<GameParameter Name="D30KU_T154SND_ENG_MIX" ID="{B1E10002-304B-4154-8001-000000000002}">
\t\t\t\t\t<Comment>LocalVar T154SND_eng_mix (0..1)</Comment>
\t\t\t\t\t<PropertyList>
\t\t\t\t\t\t<Property Name="InitialValue" Type="Real64" Value="0"/>
\t\t\t\t\t\t<Property Name="Max" Type="Real64" Value="1"/>
\t\t\t\t\t\t<Property Name="Min" Type="Real64" Value="0"/>
\t\t\t\t\t</PropertyList>
\t\t\t\t</GameParameter>
\t\t\t\t<GameParameter Name="SIMVAR_TURB_ENG_N2_1" ID="{B1E10003-304B-4154-8001-000000000003}">
\t\t\t\t\t<Comment>TURB ENG N2:1 Percent (0..120) diagnostic RTPC</Comment>
\t\t\t\t\t<PropertyList>
\t\t\t\t\t\t<Property Name="InitialValue" Type="Real64" Value="0"/>
\t\t\t\t\t\t<Property Name="Max" Type="Real64" Value="120"/>
\t\t\t\t\t\t<Property Name="Min" Type="Real64" Value="0"/>
\t\t\t\t\t</PropertyList>
\t\t\t\t</GameParameter>
\t\t\t</ChildrenList>
\t\t</WorkUnit>
\t</GameParameters>
</WwiseDocument>
""",
    )

    # 3. Actor-Mixer Hierarchy\AIRCRAFTS\AIRCRAFT_WWISEDATA\AIRCRAFT_PLAYER\D30KU_Tu154M.wwu
    write_utf8(
        DEST / "Actor-Mixer Hierarchy" / "AIRCRAFTS" / "AIRCRAFT_WWISEDATA" / "AIRCRAFT_PLAYER" / "D30KU_Tu154M.wwu",
        """<?xml version="1.0" encoding="utf-8"?>
<WwiseDocument Type="WorkUnit" ID="{B1E10010-304B-4154-8001-000000000010}" SchemaVersion="110">
\t<AudioObjects>
\t\t<WorkUnit Name="D30KU_Tu154M" ID="{B1E10010-304B-4154-8001-000000000010}" PersistMode="Standalone">
\t\t\t<ChildrenList>
\t\t\t\t<ActorMixer Name="D30KU_Tu154M" ID="{B1E10011-304B-4154-8001-000000000011}" ShortID="100000011">
\t\t\t\t\t<PropertyList>
\t\t\t\t\t\t<Property Name="OverrideConversion" Type="bool" Value="True"/>
\t\t\t\t\t\t<Property Name="OverrideOutput" Type="bool" Value="True"/>
\t\t\t\t\t</PropertyList>
\t\t\t\t\t<ReferenceList>
\t\t\t\t\t\t<Reference Name="Conversion">
\t\t\t\t\t\t\t<ObjectRef Name="Default Conversion Settings" ID="{6D1B890C-9826-4384-BF07-C15223E9FB56}" WorkUnitID="{72C899CE-308C-4CA7-87C0-8E1504B1D757}"/>
\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t<Reference Name="OutputBus">
\t\t\t\t\t\t\t<ObjectRef Name="aircraft_wwisedata_player" ID="{F4F38FB6-3CC3-4EE9-9F11-8CD46992EA96}" WorkUnitID="{D8341C40-AF31-4D5B-9D65-E60D709F4609}"/>
\t\t\t\t\t\t</Reference>
\t\t\t\t\t</ReferenceList>
\t\t\t\t\t<ChildrenList>
\t\t\t\t\t\t<Sound Name="d30_e1_left_inside_starter" ID="{B1E10012-304B-4154-8001-000000000012}" ShortID="100000012">
\t\t\t\t\t\t\t<PropertyList>
\t\t\t\t\t\t\t\t<Property Name="3DSpatialization" Type="int16" Value="2"/>
\t\t\t\t\t\t\t\t<Property Name="IsLoopingEnabled" Type="bool" Value="False"/>
\t\t\t\t\t\t\t\t<Property Name="OverrideConversion" Type="bool" Value="True"/>
\t\t\t\t\t\t\t\t<Property Name="OverrideOutput" Type="bool" Value="True"/>
\t\t\t\t\t\t\t\t<Property Name="OverridePositioning" Type="bool" Value="True"/>
\t\t\t\t\t\t\t\t<Property Name="Volume" Type="Real64">
\t\t\t\t\t\t\t\t\t<ValueList>
\t\t\t\t\t\t\t\t\t\t<Value>-5</Value>
\t\t\t\t\t\t\t\t\t</ValueList>
\t\t\t\t\t\t\t\t</Property>
\t\t\t\t\t\t\t</PropertyList>
\t\t\t\t\t\t\t<ReferenceList>
\t\t\t\t\t\t\t\t<Reference Name="Attenuation">
\t\t\t\t\t\t\t\t\t<ObjectRef Name="aircraft_player_inside_3m_spread50_focus70" ID="{BD98E1C4-52E7-4533-9E03-BF95457226AC}" WorkUnitID="{60292DF5-73DF-4CD4-B755-61C8D02B90BD}"/>
\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t\t<Reference Name="Conversion">
\t\t\t\t\t\t\t\t\t<ObjectRef Name="Default Conversion Settings" ID="{6D1B890C-9826-4384-BF07-C15223E9FB56}" WorkUnitID="{72C899CE-308C-4CA7-87C0-8E1504B1D757}"/>
\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t\t<Reference Name="OutputBus">
\t\t\t\t\t\t\t\t\t<ObjectRef Name="jetwhine_inside_generic" ID="{5BB4ECC9-B3A0-4D98-9482-4067DE3E3006}" WorkUnitID="{D8341C40-AF31-4D5B-9D65-E60D709F4609}"/>
\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t</ReferenceList>
\t\t\t\t\t\t\t<ChildrenList>
\t\t\t\t\t\t\t\t<AudioFileSource Name="d30_e1_left_inside_starter" ID="{B1E10013-304B-4154-8001-000000000013}">
\t\t\t\t\t\t\t\t\t<Language>SFX</Language>
\t\t\t\t\t\t\t\t\t<AudioFile>d30_e1_left_inside_starter.wav</AudioFile>
\t\t\t\t\t\t\t\t</AudioFileSource>
\t\t\t\t\t\t\t</ChildrenList>
\t\t\t\t\t\t\t<ObjectLists>
\t\t\t\t\t\t\t\t<ObjectList Name="RTPC">
\t\t\t\t\t\t\t\t\t<Reference>
\t\t\t\t\t\t\t\t\t\t<Local>
\t\t\t\t\t\t\t\t\t\t\t<RTPC Name="" ID="{B1E10014-304B-4154-8001-000000000014}" ShortID="100000014">
\t\t\t\t\t\t\t\t\t\t\t\t<PropertyList>
\t\t\t\t\t\t\t\t\t\t\t\t\t<Property Name="PropertyName" Type="string" Value="Volume"/>
\t\t\t\t\t\t\t\t\t\t\t\t</PropertyList>
\t\t\t\t\t\t\t\t\t\t\t\t<ReferenceList>
\t\t\t\t\t\t\t\t\t\t\t\t\t<Reference Name="ControlInput">
\t\t\t\t\t\t\t\t\t\t\t\t\t\t<ObjectRef Name="D30KU_T154SND_ENG_MIX" ID="{B1E10002-304B-4154-8001-000000000002}" WorkUnitID="{B1E10001-304B-4154-8001-000000000001}"/>
\t\t\t\t\t\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t\t\t\t\t\t\t<Reference Name="Curve">
\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Custom>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Curve Name="" ID="{B1E10016-304B-4154-8001-000000000016}">
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<PropertyList>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Property Name="Flags" Type="int32" Value="3"/>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</PropertyList>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<PointList>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Point>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<XPos>0</XPos>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<YPos>-200</YPos>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Flags>5</Flags>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<SegmentShape>Linear</SegmentShape>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</Point>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Point>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<XPos>1</XPos>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<YPos>0</YPos>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Flags>37</Flags>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</Point>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</PointList>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</Curve>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t</Custom>
\t\t\t\t\t\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t\t\t\t\t\t</ReferenceList>
\t\t\t\t\t\t\t\t\t\t\t</RTPC>
\t\t\t\t\t\t\t\t\t\t</Local>
\t\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t\t\t<Reference>
\t\t\t\t\t\t\t\t\t\t<Local>
\t\t\t\t\t\t\t\t\t\t\t<RTPC Name="" ID="{B1E10015-304B-4154-8001-000000000015}" ShortID="100000015">
\t\t\t\t\t\t\t\t\t\t\t\t<PropertyList>
\t\t\t\t\t\t\t\t\t\t\t\t\t<Property Name="PropertyName" Type="string" Value="Volume"/>
\t\t\t\t\t\t\t\t\t\t\t\t</PropertyList>
\t\t\t\t\t\t\t\t\t\t\t\t<ReferenceList>
\t\t\t\t\t\t\t\t\t\t\t\t\t<Reference Name="ControlInput">
\t\t\t\t\t\t\t\t\t\t\t\t\t\t<ObjectRef Name="SIMVAR_TURB_ENG_N2_1" ID="{B1E10003-304B-4154-8001-000000000003}" WorkUnitID="{B1E10001-304B-4154-8001-000000000001}"/>
\t\t\t\t\t\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t\t\t\t\t\t\t<Reference Name="Curve">
\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Custom>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Curve Name="" ID="{B1E10017-304B-4154-8001-000000000017}">
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<PropertyList>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Property Name="Flags" Type="int32" Value="3"/>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</PropertyList>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<PointList>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Point>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<XPos>0</XPos>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<YPos>0</YPos>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Flags>5</Flags>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<SegmentShape>Linear</SegmentShape>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</Point>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Point>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<XPos>120</XPos>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<YPos>0</YPos>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t<Flags>37</Flags>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</Point>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</PointList>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t\t</Curve>
\t\t\t\t\t\t\t\t\t\t\t\t\t\t</Custom>
\t\t\t\t\t\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t\t\t\t\t\t</ReferenceList>
\t\t\t\t\t\t\t\t\t\t\t</RTPC>
\t\t\t\t\t\t\t\t\t\t</Local>
\t\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t\t</ObjectList>
\t\t\t\t\t\t\t</ObjectLists>
\t\t\t\t\t\t\t<ActiveSourceList>
\t\t\t\t\t\t\t\t<ActiveSource Name="d30_e1_left_inside_starter" ID="{B1E10013-304B-4154-8001-000000000013}" Platform="Linked"/>
\t\t\t\t\t\t\t</ActiveSourceList>
\t\t\t\t\t\t</Sound>
\t\t\t\t\t</ChildrenList>
\t\t\t\t</ActorMixer>
\t\t\t</ChildrenList>
\t\t</WorkUnit>
\t</AudioObjects>
</WwiseDocument>
""",
    )

    # 4. Events\AIRCRAFTS\AIRCRAFT_WWISEDATA\AIRCRAFT_PLAYER\D30KU_Tu154M.wwu
    write_utf8(
        DEST / "Events" / "AIRCRAFTS" / "AIRCRAFT_WWISEDATA" / "AIRCRAFT_PLAYER" / "D30KU_Tu154M.wwu",
        """<?xml version="1.0" encoding="utf-8"?>
<WwiseDocument Type="WorkUnit" ID="{B1E10020-304B-4154-8001-000000000020}" SchemaVersion="110">
\t<Events>
\t\t<WorkUnit Name="D30KU_Tu154M" ID="{B1E10020-304B-4154-8001-000000000020}" PersistMode="Standalone">
\t\t\t<ChildrenList>
\t\t\t\t<Event Name="Play_D30KU_Tu154M_eng1_starter_inside" ID="{B1E10021-304B-4154-8001-000000000021}">
\t\t\t\t\t<ChildrenList>
\t\t\t\t\t\t<Action Name="" ID="{B1E10022-304B-4154-8001-000000000022}" ShortID="100000022">
\t\t\t\t\t\t\t<PropertyList>
\t\t\t\t\t\t\t\t<Property Name="ActionType" Type="int16" Value="1"/>
\t\t\t\t\t\t\t\t<Property Name="FadeInCurve" Type="int16" Value="1"/>
\t\t\t\t\t\t\t\t<Property Name="FadeTime" Type="Real64" Value="0.05"/>
\t\t\t\t\t\t\t</PropertyList>
\t\t\t\t\t\t\t<ReferenceList>
\t\t\t\t\t\t\t\t<Reference Name="Target">
\t\t\t\t\t\t\t\t\t<ObjectRef Name="d30_e1_left_inside_starter" ID="{B1E10012-304B-4154-8001-000000000012}" WorkUnitID="{B1E10010-304B-4154-8001-000000000010}"/>
\t\t\t\t\t\t\t\t</Reference>
\t\t\t\t\t\t\t</ReferenceList>
\t\t\t\t\t\t</Action>
\t\t\t\t\t</ChildrenList>
\t\t\t\t</Event>
\t\t\t</ChildrenList>
\t\t</WorkUnit>
\t</Events>
</WwiseDocument>
""",
    )

    # 5. SoundBanks\D30KU_Tu154M.wwu
    write_utf8(
        DEST / "SoundBanks" / "D30KU_Tu154M.wwu",
        """<?xml version="1.0" encoding="utf-8"?>
<WwiseDocument Type="WorkUnit" ID="{B1E10030-304B-4154-8001-000000000030}" SchemaVersion="110">
\t<SoundBanks>
\t\t<WorkUnit Name="D30KU_Tu154M" ID="{B1E10030-304B-4154-8001-000000000030}" PersistMode="Standalone">
\t\t\t<ChildrenList>
\t\t\t\t<SoundBank Name="D30KU_Tu154M" ID="{B1E10031-304B-4154-8001-000000000031}">
\t\t\t\t\t<ObjectInclusionList>
\t\t\t\t\t\t<ObjectRef Name="D30KU_Tu154M" ID="{B1E10020-304B-4154-8001-000000000020}" WorkUnitID="{B1E10020-304B-4154-8001-000000000020}" Origin="Manual" Filter="7"/>
\t\t\t\t\t</ObjectInclusionList>
\t\t\t\t\t<ObjectExclusionList/>
\t\t\t\t\t<GameSyncExclusionList/>
\t\t\t\t</SoundBank>
\t\t\t</ChildrenList>
\t\t</WorkUnit>
\t</SoundBanks>
</WwiseDocument>
""",
    )

    # 6. PCK_PC.wfpproj
    write_utf8(
        DEST / "PCK_PC.wfpproj",
        """<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<Project Version="7" InfoFilePath="GeneratedSoundBanks\\Windows\\SoundbanksInfo.xml" OutputDirectory="..\\..\\GeneratedPCK\\">
  <ManualPackagingInfo BlockSize="1" UnassignedBanksPackageId="00000000-0000-0000-0000-000000000000" UnassignedStreamsPackageId="00000000-0000-0000-0000-000000000000" UnassignedExternalsPackageId="00000000-0000-0000-0000-000000000000" UnassignedLooseMediaPackageId="00000000-0000-0000-0000-000000000000">
    <Packages>
      <Package Id="b1e10040-304b-4154-8001-000000000040" Name="D30KU_Tu154M.PC.PCK">
        <Items>
          <PackageContentItem Id="3291513147" Language="SFX" FileName="D30KU_Tu154M" InclusionMode="BankAndStreamsAndLooseMedia" />
        </Items>
        <LayoutItems>
          <ContentItemBase Id="0" Language="" FileName="" />
        </LayoutItems>
      </Package>
    </Packages>
    <DefaultLanguagePackageIds>
      <LanguagePackageIds Language="SFX" BankPackageId="00000000-0000-0000-0000-000000000000" StreamPackageId="00000000-0000-0000-0000-000000000000" LooseMediaPackageId="00000000-0000-0000-0000-000000000000" />
    </DefaultLanguagePackageIds>
  </ManualPackagingInfo>
</Project>
""",
    )


def main() -> int:
    wav_sha = verify_starter_wav()
    copy_project_skeleton()
    shutil.copyfile(WAV_SRC, DEST / "Originals" / "SFX" / "d30_e1_left_inside_starter.wav")
    if sha256_file(DEST / "Originals" / "SFX" / "d30_e1_left_inside_starter.wav") != wav_sha:
        raise RuntimeError("Copied WAV SHA256 verification failed")
    patch_flightsim_wproj()
    write_pilot_wwu_files()
    # Parse-check all generated XML files
    for p in [
        DEST / "Queries" / "Default Work Unit.wwu",
        DEST / "Game Parameters" / "D30KU_Tu154M.wwu",
        DEST / "Actor-Mixer Hierarchy" / "AIRCRAFTS" / "AIRCRAFT_WWISEDATA" / "AIRCRAFT_PLAYER" / "D30KU_Tu154M.wwu",
        DEST / "Events" / "AIRCRAFTS" / "AIRCRAFT_WWISEDATA" / "AIRCRAFT_PLAYER" / "D30KU_Tu154M.wwu",
        DEST / "SoundBanks" / "D30KU_Tu154M.wwu",
        DEST / "PCK_PC.wfpproj",
    ]:
        ET.parse(p)
    print(f"PASS: WwiseProject initialized at {DEST}")
    print(f"      Starter WAV SHA256={wav_sha}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
