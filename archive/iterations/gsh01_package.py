"""Build and validate a private Community folder without mounting or changing SDK Packages."""
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from tablet01_volume import ORIGINAL, FIXED
from gsh01_build import root, source, out, digest, bank

sdk = root/'Tu154M-v0.5.5-Full/SDK-Dev/SDKProject'
name = 'zz-tu154m-d30ku-sound-dev'
release = out.parent/'release'
dest = release/name
pck = bank+'.PC.PCK'
model = 'TU154M_2024_ext.xml'
sys.path.insert(0,str(sdk.parents[1]))
from build import entry, writej, readj, references

def inputs(updated=False, panel=False):
    assert __debug__
    project = source
    pair = None
    extra = 0
    if panel:
        import panel07 as overlay
        updated = True
        extra = overlay.N
        tags = ('panel07-first','panel07-repeat')
    elif updated:
        import elec05 as overlay
        tags = ('elec05-first','elec05-repeat')
    else:
        tags = ('first','repeat')
    for tag in tags:
        folder = out/tag
        binary = folder/'GeneratedSoundBanks/Windows'/(bank+'.bnk')
        if updated:
            overlay.verify(folder)
            project = folder
            actual = digest(folder/'GeneratedPCK'/pck), digest(binary)
            assert pair is None or pair==actual
            pair = actual
            assert binary.read_bytes() in (folder/'GeneratedPCK'/pck).read_bytes()
        else:
            assert digest(folder/'GeneratedPCK'/pck)=='ca9b399653745abe874001f593edbedc83c68c71e3740215dc543aa69ddddc57'
            assert digest(binary)=='e49cdeebc7c6c6e17c0fd6ef6b15e207cd36bb7d4cd700d6d0db5e5d7cb2a870'
        sb = ET.parse(binary.with_suffix('.xml')).find('.//SoundBank')
        assert [len(sb.find(k)) for k in ('Media','Events','GameParameters')]==[289+extra,287+extra if updated else 284,44]
        assert [e.get('LibName') for e in sb.iter('Plugin')]==['Wwise Parametric EQ']
        assert sb.find(".//GameParameter[@Name='D30KU_GSH_MODE']") is not None
    files = {}
    groups = ET.parse(sdk/'PackageDefinitions'/(name+'.xml')).findall('.//AssetGroup')
    assert len(groups)==5
    for group in groups:
        base = sdk/group.findtext('AssetDir')
        rel = Path(group.findtext('OutputDir'))
        assert base.resolve().is_relative_to(sdk) and not rel.anchor and '..' not in rel.parts
        for f in base.rglob('*'):
            if not f.is_file(): continue
            k = rel/f.relative_to(base)
            assert k not in files and f.resolve().is_relative_to(sdk)
            files[k] = f
        if base.name=='Audio':
            audio = rel
            for f in (project/'Stage').iterdir():
                assert f.name=='sound.xml' or digest(files[rel/f.name])==digest(f)
                files[rel/f.name]=f
            files[rel/pck]=folder/'GeneratedPCK'/pck
        if base.name=='Model':
            files[rel/model]=project/model
    xml = files[audio/'sound.xml']
    if not updated:
        assert digest(xml)==FIXED and digest(source/model).startswith('cfe797b929a7')
    ET.parse(project/model)
    refs = references(xml.read_bytes())
    assert len(refs)==948-extra and all(audio/n in files for n in refs)
    if panel:
        loose = references((source/'Stage/sound.xml').read_bytes())
        moved = set(loose)-set(refs)
        assert len(moved)==extra
        for n in moved:
            assert digest(files[audio/n])==digest(project/'Originals/SFX'/n)
            files.pop(audio/n)
        for event in sb.findall('./Events/Event'):
            if event.get('Name').startswith('Play_D30KU_Tu154M_panel'):
                assert float(event.attrib['MaxAttenuation'])==4,event.attrib
    # Omit the untracked AIR experiment. It is not referenced by this Stage.
    assert 'd30_air_inside_c.wav' not in refs
    files.pop(audio/'d30_air_inside_c.wav',None)
    stage = ET.parse(xml)
    assert len(stage.findall(".//WwiseRTPC[@RTPCName='D30KU_GSH_MODE']"))==45
    events = {e.get('Name') for e in sb.findall('./Events/Event')}
    routed = set()
    for sound in stage.findall(".//Sound[@WwiseData='true']"):
        key = sound.attrib['WwiseEvent']
        if key=='NonCombustion':
            key = 'eng'+sound.attrib['EngineIndex']+'_non_combustion'
        elif key=='Combustion':
            key = 'eng'+sound.attrib['EngineIndex']+'_combustion_'+sound.attrib['CustomSuffix']
        routed.add('Play_D30KU_Tu154M_'+key)
    assert not routed-events and events-routed=={'Play_D30KU_Tu154M_elec03_inverters_lp'}
    plan = root/'.astra/voice01/fo_new/selected/plan.json'
    assert digest(plan).startswith('e091c4323afe')
    for item in readj(plan):
        assert item['file'] in refs and digest(files[audio/item['file']])==item['sha']
    return files

def manifest(rows):
    m = readj(sdk/'Packages'/name/'manifest.json')
    assert m['dependencies'][0]['name']=='tu154m-fs-native' and m['package_version']=='0.5.5'
    m.pop('builder',None)
    m['title']='Tu154M CAL-02 + GSH-01 + VOICE-01 (local)'
    m['total_package_size']=str(sum(x['size'] for x in rows))
    return m

def check(folder,files):
    # Validate the previously installed RU03 release against its own pinned Stage.
    # Staging always uses the current source, even if an old folder exists.
    if folder.parent.name != 'staging' and digest(folder/'layout.json') == '0bd7d0c084a180f03336b89ec3dc9ad0e7b5fd57ff6af24806c6ef0a717bd19e':
        key, = [k for k in files if k.name == 'sound.xml']
        previous = root/'.astra/tablet01/volume/sound.xml'
        assert digest(previous) == ORIGINAL
        files = files | {key: previous}
        print('Historical RU03 release without TABLET-01')
    hashes={p.as_posix():digest(f) for p,f in files.items()}
    assert {p.relative_to(folder) for p in folder.rglob('*') if p.is_file()}==set(files)|{Path('manifest.json'),Path('layout.json')}
    for k,h in hashes.items():
        assert digest(folder/k)==h,k
    rows=[entry(folder,folder/k) for k in sorted(files)]
    assert readj(folder/'layout.json')=={'content':rows}
    expected = manifest(rows)
    # The SDK now emits 1.9.37. Only the exact archived PANEL-07 and
    # MOTOR-10 manifests were built for 1.9.36. A new stage always uses the SDK.
    if folder.parent.name != 'staging' and digest(folder/'manifest.json') in {
        '25ab01062cf4316dbfed8e6344c9b1b58b1cdc840b13dfe6f26be8717e3ee86e',
        '893013b0baf05959876b3e5bb8b21466cf3889e51bbb2cfae4e726bf8e609924',
    }:
        expected['minimum_game_version'] = '1.9.36'
    assert readj(folder/'manifest.json') == expected
    print('PASS',len(rows),'assets',manifest(rows)['total_package_size'],'bytes',digest(folder/'layout.json'))
    return hashes

if __name__=='__main__':
    action, = sys.argv[1:]
    assert action in ('build','verify','verify-elec05','build-panel07','verify-panel07')
    panel = action.endswith('-panel07')
    if action!='verify':
        release=out.parent/('release-panel07' if panel else 'release-elec05')
        dest=release/name
    files=inputs(updated=action!='verify',panel=panel)
    if action in ('build','build-panel07'):
        assert not release.exists()
        temp=out/('staging-panel07' if panel else 'staging')/name
        temp.mkdir(parents=True)
        for k,f in files.items():
            (temp/k).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(f,temp/k)
        rows=[entry(temp,temp/k) for k in sorted(files)]
        writej(temp/'manifest.json',manifest(rows))
        writej(temp/'layout.json',{'content':rows})
        writej(temp.parent/'sha256.json',check(temp,files))
        temp.parent.rename(release)
    assert check(dest,files)==readj(release/'sha256.json')
