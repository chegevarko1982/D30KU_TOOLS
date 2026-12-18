"""Prepare a separate, optional RC-40 build with the original LIVE-01 moving clock emitter."""
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET
import dev_project as dev


def main():
    dev.sources()
    dst = dev.ROOT / '.astra/clock-rc40'
    if dst.exists():
        raise SystemExit(f'Keep existing project or move it first: {dst}')
    ref = dev.read(dev.PROJECT/'LIVE-01.sha256.json')
    model = dev.PROJECT/'PackageSources/Model'
    files = ['TU154M_2024_interior.xml', 'x0_TU154M_2024_interior.bin', 'x0_TU154M_2024_interior.gltf']
    for name in files:
        dev.require(dev.sha(model/name) == ref[dev.COMMON+'model/'+name], name)
    dst.mkdir(parents=True)
    shutil.copy2(dev.PROJECT/dev.FILE, dst/dev.FILE)
    for name in ('PackageDefinitions', 'PackageSources/Audio', 'PackageSources/Panel',
                 'PackageSources/modules', 'PackageSources/EFB'):
        shutil.copytree(dev.PROJECT/name, dst/name)
    interior = dst/'PackageSources/ClockInterior'
    interior.mkdir()
    for name in files:
        shutil.copy2(model/name, interior/name)
    doc = ET.parse(dst/dev.DEF)
    group = ET.SubElement(doc.find('AssetGroups'), 'AssetGroup', Name='ClockInteriorRC40')
    ET.SubElement(group,'Type').text = 'Copy'
    ET.SubElement(ET.SubElement(group,'Flags'),'FSXCompatibility').text = 'false'
    ET.SubElement(group,'AssetDir').text = 'PackageSources\\ClockInterior\\'
    ET.SubElement(group,'OutputDir').text = (dev.COMMON+'model/').replace('/','\\')
    doc.write(dst/dev.DEF, encoding='utf-8', xml_declaration=True)
    sound = dst/'PackageSources/Audio/sound.xml'
    tree = ET.parse(sound)
    tick, = tree.findall(".//Sound[@LocalVar='T154SND_clock_tick_LP']")
    tick.set('NodeName','D30KU_CLOCK_EMITTER')
    tree.write(sound, encoding='utf-8', xml_declaration=True)
    print('RC-40 clock project ready for SDK build:', dst/dev.FILE)


if __name__ == '__main__':
    main()
