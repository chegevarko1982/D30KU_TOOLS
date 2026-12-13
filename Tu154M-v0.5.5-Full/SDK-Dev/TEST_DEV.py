"""Synthetic test of import, reversible probe and SDK output checker; no SDK runtime."""
from pathlib import Path
import tempfile, json, shutil, wave, hashlib, xml.etree.ElementTree as ET
from dev_project import init, probe, check, SOUND, DEV, digest

def fail(fn,*args):
    try:fn(*args)
    except (ValueError,OSError):return
    raise AssertionError('Expected failure')
with tempfile.TemporaryDirectory() as t:
    root=Path(t);src=root/'MSFS2024_ADDONS'/'zz-tu154m-d30ku-sound-overhaul';sound=src/SOUND;sound.mkdir(parents=True)
    m={'title':'Tu154M D-30KU Sound Overhaul','creator':'D30KU Personal Sound Mod','package_version':'0.5.4','package_order_hint':'SIMOBJECTS_PATCH','dependencies':[{'name':'tu154m-fs-native'}]}
    (src/'manifest.json').write_text(json.dumps(m));x=ET.Element('SoundInfo');s=ET.SubElement(x,'SimVarSounds')
    for i,name in [('09','gpu_run'),('10','gpu_start'),('11','gpu_stop'),('12','unrelated')]:
        e=ET.SubElement(s,'Sound',WwiseData='false',WwiseEvent='custom_misc_sound_'+i,FileName=name);v=ET.SubElement(e,'VolumeCurve');ET.SubElement(v,'Point',SimValue='0',Output='25');ET.SubElement(v,'Point',SimValue='1',Output='0')
        with wave.open(str(sound/(name+'.wav')),'wb') as w:w.setparams((1,2,48000,0,'NONE','not compressed'));w.writeframes(b'\0\0'*480)
    ET.ElementTree(x).write(sound/'sound.xml');layout={'content':[{'path':p.relative_to(src).as_posix(),'size':p.stat().st_size} for p in sound.iterdir()]};(src/'layout.json').write_text(json.dumps(layout))
    snap=lambda:{p.relative_to(src):digest(p) for p in src.rglob('*') if p.is_file()};before=snap()
    dst=root/'tools'/'SDKProject';init(src,dst);assert snap()==before
    a=dst/'PackageSources'/'Audio';assert digest(a/'sound.xml')==digest(sound/'sound.xml')
    assert ET.parse(dst/'Tu154M-Audio-Dev.xml').getroot().findtext('Packages/Package').endswith(DEV+'.xml')
    package=ET.parse(dst/'PackageDefinitions'/f'{DEV}.xml').getroot();assert package.findtext('PackageOrderHint')=='CUSTOM_SIMOBJECTS_PATCH';assert package.findtext("AssetGroups/AssetGroup[@Name='Tu154MAudioCopy']/Type")=='Copy'
    assert (dst/'PackageDefinitions'/DEV/'ContentInfo'/'Thumbnail.jpg').is_file()
    fail(init,src,dst);fail(init,src,src.parent/'bad')
    probe(dst,'mute');z=ET.parse(a/'sound.xml');assert all(float(p.get('Output'))==0 for e in z.iter('Sound') if 'gpu' in e.get('FileName','') for p in e.findall('VolumeCurve/Point'));assert z.find(".//Sound[@FileName='unrelated']/VolumeCurve/Point").get('Output')=='25';fail(probe,dst,'mute')
    # Reproduce a cached SDK timestamp identical for backup and muted XML.
    import os
    stamp=1700000000
    for f in (a/'sound.xml',dst/'Baseline'/'before_gpu_probe.xml'):
        os.utime(f,(stamp,stamp))
    probe(dst,'restore')
    assert int((a/'sound.xml').stat().st_mtime)>stamp
    assert digest(a/'sound.xml')==digest(sound/'sound.xml');fail(probe,dst,'restore')
    out=dst/'Packages'/DEV;shutil.copytree(src,out)
    fail(check,dst)  # Old release hint must not pass as DEV output.
    m['package_order_hint']='CUSTOM_SIMOBJECTS_PATCH'
    (out/'manifest.json').write_text(json.dumps(m))
    check(dst);probe(dst,'mute');fail(check,dst);probe(dst,'restore');check(dst)
    (a/'gpu_run.wav').unlink();fail(check,dst);assert snap()==before
    print('PASS: import, source integrity, XML definitions, reversible probe, overwrite guard, library guard, mock output check, stale/missing assets rejected.')
