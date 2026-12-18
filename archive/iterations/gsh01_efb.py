import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from gsh01_author import ROOT, SDK, I, P, load, save, sha

before = I / "before"
defn = SDK / "PackageDefinitions/zz-tu154m-d30ku-sound-dev.xml"
check = SDK.parent / "dev_project.py"
native = Path(
    "F:/MSFS2024_ADDONS/tu154m-fs-native/SimObjects/Airplanes/TU154M_NATIVE/common/panel/panel.cfg"
)
src = SDK / "PackageSources"
panel = src / "Panel/panel.cfg"
html = src / "GshMode/GshMode.html"
js = html.with_suffix(".js")
groups = {
    "Panel": r"SimObjects\Airplanes\TU154M_NATIVE\common\panel",
    "GshMode": r"html_ui\Pages\VCockpit\Instruments\D30KU\GshMode",
}


def expected():
    assert (
        sha(native)
        == "b9be3e06cdf8b4d8f975d0ab8112c552654c35dd0c841c2d76f0e8764ea5cb77"
    )
    base = native.read_bytes()
    nl = b"\r\n" if b"\r\n" in base else b"\n"
    anchor = b"wasm_gauge=tu154_efb, 0,0,1536,1536" + nl
    assert base.count(anchor) == 1 and b"htmlgauge01" not in base
    cfg = base.replace(
        anchor,
        anchor + b"htmlgauge01 = D30KU/GshMode/GshMode.html, 688,940,160,52" + nl,
    )
    orig = (before / defn.name).read_bytes()
    nl = b"\r\n" if b"\r\n" in orig else b"\n"
    assert orig.count(b"  </AssetGroups>") == 1
    assert len(ET.fromstring(orig).findall("./AssetGroups/AssetGroup")) == 3
    new = b""
    for folder, target in groups.items():
        g = ET.Element("AssetGroup", Name="Tu154M" + folder + "Copy")
        ET.SubElement(g, "Type").text = "Copy"
        ET.SubElement(ET.SubElement(g, "Flags"), "FSXCompatibility").text = "false"
        ET.SubElement(g, "AssetDir").text = "PackageSources\\" + folder + "\\"
        ET.SubElement(g, "OutputDir").text = target + "\\"
        ET.indent(g, space="  ", level=2)
        new += b"    " + ET.tostring(g).replace(b"\n", nl) + nl
    candidate = orig.replace(b"  </AssetGroups>", new + b"  </AssetGroups>")
    assert len(ET.fromstring(candidate).findall("./AssetGroups/AssetGroup")) == 5
    code = (before / check.name).read_bytes()
    needle = b"    extra_groups = ["
    assert code.count(needle) == 1
    addition = b""
    for folder, target in groups.items():
        exts = "{'.cfg'}" if folder == "Panel" else "{'.html', '.js'}"
        addition += (
            "\n        (dest/'PackageSources'/'"
            + folder
            + "', Path('"
            + target.replace("\\", "/")
            + "'), "
            + exts
            + "),"
        ).encode()
    if b"\r\n" in code:
        addition = addition.replace(b"\n", b"\r\n")
    code = code.replace(needle, needle + addition)
    compile(code, str(check), "exec")
    return {
        panel: cfg,
        html: (I / html.name).read_bytes(),
        js: (I / js.name).read_bytes(),
        check: code,
        defn: candidate,
    }


def verify():
    e = expected()
    for f, b in e.items():
        assert f.read_bytes() == b, f
    assert sorted(p.name for p in js.parent.iterdir()) == ["GshMode.html", "GshMode.js"]
    assert list(panel.parent.iterdir()) == [panel]
    assert html.read_text(encoding="utf-8-sig").count("<button ") == 1
    assert (
        'import-script="/Pages/VCockpit/Instruments/D30KU/GshMode/GshMode.js"'
        in html.read_text(encoding="utf-8-sig")
    )
    v = js.read_text(encoding="utf-8-sig")
    assert re.findall('SetSimVarValue\\("([^"]+)', v) == ["L:D30KU_GSH_MODE"]
    assert (
        len(
            ET.parse(P / "Stage/sound.xml").findall(
                ".//WwiseRTPC[@LocalVar='D30KU_GSH_MODE']"
            )
        )
        == 45
    )
    assert (
        sha(P / "Stage/sound.xml") == load(I / "author.json")["sha"]["Stage\\sound.xml"]
    )
    for name in ("Panel", "GshMode"):
        g = ET.parse(defn).find(f"./AssetGroups/AssetGroup[@Name='Tu154M{name}Copy']")
        assert (
            g.findtext("OutputDir") == groups[name] + "\\"
            and g.findtext("Type") == "Copy"
        )
    out = {str(p.relative_to(ROOT)): sha(p) for p in e}
    if (I / "sdk.json").exists():
        assert load(I / "sdk.json") == out
    else:
        save(I / "sdk.json", out)
    print(
        "PASS native unchanged, EFB JS/HTML and panel.cfg, copy groups, LVar -> 45 Stage routes"
    )


def install():
    changes = expected()
    for p in [panel.parent, js.parent]:
        assert not p.exists(), p
    for p in [defn, check]:
        assert p.read_bytes() == (before / p.name).read_bytes()
    for p, b in changes.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        if p in (defn, check):
            assert p.read_bytes() == (before / p.name).read_bytes()
            tmp = p.with_name(p.name + ".gsh-new")
            with tmp.open("xb") as f:
                f.write(b)
            os.replace(tmp, p)
        else:
            with p.open("xb") as f:
                f.write(b)
    verify()


if __name__ == "__main__":
    assert __debug__ and Path.cwd() == ROOT and ROOT == Path("F:/D30KU_TOOLS")
    {"install": install, "verify": verify}[sys.argv[1]]()
