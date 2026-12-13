"""Synthetic package regression test, does not require the simulator."""
import tempfile, pathlib, xml.etree.ElementTree as ET, json, subprocess, sys, hashlib, wave
from pathlib import Path
HERE=Path(__file__).resolve().parent
SOUND=Path('SimObjects/Airplanes/TU154M_NATIVE/common/sound')
with tempfile.TemporaryDirectory() as td:
    base=Path(td)/'MSFS2024_ADDONS'/'tu154m-fs-native';snd=base/SOUND;snd.mkdir(parents=True)
    root=ET.Element('SoundInfo',Version='1.0'); pre=ET.SubElement(root,'EngineSoundPresets'); tr=ET.SubElement(root,'EngineSoundTransitions'); sim=ET.SubElement(root,'SimVarSounds')
    def curve(e,lvar):
        c=ET.SubElement(e,'VolumeCurve',LocalVar=lvar)
        for a,b in [('0','0'),('1','100')]:ET.SubElement(c,'Point',SimValue=a,Output=b)
    for i in range(1,4):
        for role,lv in [('out_idle','ext'),('out_behind','beh')]:
            e=ET.SubElement(pre,'Sound',WwiseData='false',WwiseEvent='Combustion',FileName='t154_ce_'+role+'_l',EngineIndex=str(i),Continuous='true',ViewPoint='Outside');curve(e,f'T154SND_e{i}_{lv}_G');ET.SubElement(e,'PitchCurve',SimVar=f'TURB ENG N2:{i}',Units='percent')
        for vp in ('Inside','Outside'):ET.SubElement(pre,'Sound',WwiseData='false',WwiseEvent='Starter',FileName='stock_starter',EngineIndex=str(i),ViewPoint=vp)
        for k in ('combustion_start','shutdown'):ET.SubElement(tr,'Sound',WwiseData='false',WwiseEvent=f'eng{i}_{k}',FileName='stock_transition',EngineIndex=str(i))
        e=ET.SubElement(sim,'Sound',WwiseData='false',WwiseEvent=f'custom_rain_sound_{i+9}',FileName='t154_ce_inn_middle_l',LocalVar=f'T154SND_e{i}_int_G',Continuous='true',ViewPoint='Inside',PositionZ='17.9');curve(e,f'T154SND_e{i}_int_G');ET.SubElement(e,'Range',LowerBound='0.0005',UpperBound='10')
    for vp,local,fn in [('Inside','int','t154_s_engines_inn_apu_left'),('Outside','ext','t154_f_out_apu_left')]:
        e=ET.SubElement(sim,'Sound',WwiseData='false',WwiseEvent='custom_misc_sound_03' if vp=='Inside' else 'custom_misc_sound_01',FileName=fn,LocalVar=f'T154SND_apu_{local}_LP',Continuous='true',ViewPoint=vp);curve(e,'T154SND_master_cut');ET.SubElement(e,'Range',LowerBound='0.5',UpperBound='1.5')
    for lv,event,cont in [('T154SND_gpu_run_LP','09',True),('T154SND_gpu_start','10',False),('T154SND_gpu_stop','11',False)]:
        e=ET.SubElement(sim,'Sound',WwiseData='false',WwiseEvent='custom_misc_sound_'+event,FileName='stock_'+lv,LocalVar=lv,Continuous=str(cont).lower());c=ET.SubElement(e,'VolumeCurve',LocalVar='T154SND_master_cut');ET.SubElement(c,'Point',SimValue='0',Output='100');ET.SubElement(c,'Point',SimValue='1',Output='0')
        if cont:ET.SubElement(e,'Range',LowerBound='0.5',UpperBound='1.5')
    for lv in ['T154SND_clk_metal','T154SND_clk_metal2','T154SND_clk_rot','T154SND_clk_plastic','T154SND_clk_cap','T154SND_air_cond_LP','T154SND_gear_noise_LP']:
        e=ET.SubElement(sim,'Sound',WwiseData='false',WwiseEvent='custom_misc_sound_03',FileName='stock_'+lv,LocalVar=lv,Continuous='true' if lv.endswith('_LP') else 'false',ViewPoint='Inside');curve(e,'T154SND_master_cut')
    ET.SubElement(sim,'Sound',WwiseData='false',WwiseEvent='custom_warning_headset_sound_11',FileName='original_voice',LocalVar='T154VO_A',Continuous='false')
    ET.ElementTree(root).write(snd/'sound.xml',encoding='utf-8',xml_declaration=True)
    for e in root.iter('Sound'):
        f=snd/(e.get('FileName')+'.wav')
        if f.exists():continue
        with wave.open(str(f),'wb') as w:w.setparams((1,2,48000,0,'NONE','not compressed'));w.writeframes(b'\0\0'*480)
    (base/'manifest.json').write_text('{"package_version":"0.10.0"}');(base/'layout.json').write_text(json.dumps({'content':[{'path':(SOUND/'sound.xml').as_posix(),'size':(snd/'sound.xml').stat().st_size,'date':0}]}))
    def snapshot():return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in base.rglob('*') if p.is_file()}
    before=snapshot()
    def run(*a,ok=True):
        r=subprocess.run([sys.executable,str(HERE/'build.py'),'--package',str(base),*a],capture_output=True,text=True);print(r.stdout,r.stderr);assert (r.returncode==0)==ok;assert before==snapshot()
    run('--check')
    workspace=Path(td)/'tools'/'SDKProject'
    setup=[sys.executable,str(HERE/'setup_full.py'),'--package',str(base),'--workspace',str(workspace)]
    r=subprocess.run(setup,capture_output=True,text=True);print(r.stdout,r.stderr);assert r.returncode==0;assert before==snapshot()
    release=base.parent/'zz-tu154m-d30ku-sound-overhaul'
    assert (workspace/'Tu154M-Audio-Dev.xml').is_file()
    audio=workspace/'PackageSources'/'Audio'
    assert (audio/'sound.xml').read_bytes()==(release/SOUND/'sound.xml').read_bytes()
    assert all(hashlib.sha256(p.read_bytes()).digest()==hashlib.sha256((release/SOUND/p.name).read_bytes()).digest() for p in audio.iterdir())
    ws_hash=hashlib.sha256((audio/'sound.xml').read_bytes()).hexdigest()
    r=subprocess.run(setup,capture_output=True,text=True);assert r.returncode!=0 and 'Workspace already exists' in r.stderr
    assert ws_hash==hashlib.sha256((audio/'sound.xml').read_bytes()).hexdigest() and before==snapshot()
    print('PASS: complete setup from stock aircraft only; release and SDK audio identical; existing workspace protected.')
    run('--replace')
    out=base.parent/'zz-tu154m-d30ku-sound-overhaul';assert out.is_dir();sound=out/SOUND
    tree=ET.parse(sound/'sound.xml');new=[e for e in tree.iter('Sound') if e.get('FileName','').startswith('d30_')];assert len(new)==94
    interior=[e for e in tree.find('SimVarSounds').findall('Sound') if e.get('FileName','').startswith('d30_e') and e.get('ViewPoint')=='Inside' and e.get('Continuous')=='true'];assert len(interior)==38
    for e in interior:
        assert e.get('LocalVar') in tuple(f'T154SND_e{i}_int_G' for i in range(1,4)) and float(e.get('FullScaleDistance'))>0
        assert e.find('Range').get('LowerBound')=='0.0005'
        assert e.find('Requires/Range').get('LowerBound')=='15'
        with wave.open(str(sound/(e.get('FileName')+'.wav'))) as w:assert w.getnchannels()==1
    rasps=[e for e in new if e.get('FileName','').endswith('turbulent_rasp')];assert len(rasps)==3 and all(e.get('ConeHeading')=='180' and e.get('OutsideConeVolume')=='700' for e in rasps)
    engine_loops=[e for e in new if e.get('FileName','').startswith('d30_e') and e.get('Continuous')=='true']
    assert len(engine_loops)==67
    for e in engine_loops:
        curves=e.findall('VolumeCurve'); assert len(curves)==1
        pts=[(float(x.get('SimValue')),float(x.get('Output'))) for x in curves[0].findall('Point')]
        assert pts[:2]==[(0,0),(15,0)]
        assert all(y==0 for x,y in pts if x<=15)
    apus=[e for e in tree.iter('Sound') if e.get('FileName','').startswith('d30_apu_')]
    assert len(apus)==2 and {e.get('LocalVar') for e in apus}=={'T154SND_apu_int_LP','T154SND_apu_ext_LP'}
    assert all(len(e.findall('VolumeCurve'))==1 and e.find('VolumeCurve').get('LocalVar')=='T154X_sim_custom_gauges_eng_apu_rpm_new' and e.find('PitchCurve') is not None and e.find('Range').get('LowerBound')=='0.5' and e.get('CustomSuffix') is None for e in apus)
    assert {e.get('ViewPoint') for e in apus}=={'Inside','Outside'}
    gpu=next(e for e in tree.iter('Sound') if e.get('WwiseEvent')=='custom_misc_sound_09');assert gpu.get('LocalVar')=='T154_anim_gpu_present' and gpu.find('VolumeCurve/Point').get('Output')=='25' and gpu.get('FadeOutTime')=='1.5'
    assert len([e for e in tree.iter('Sound') if e.get('FileName')=='original_voice'])==1
    transitions=[e for e in new if e.get('FileName','').endswith(('_starter','_ignition','_shutdown'))];assert len(transitions)==18
    for e in transitions:
        assert e.get('EngineIndex') in ('1','2','3') and float(e.get('FullScaleDistance'))>0
        with wave.open(str(sound/(e.get('FileName')+'.wav'))) as w:
            assert w.getnchannels()==1
            if e.get('FileName').endswith('_ignition'):assert w.getnframes()/w.getframerate()<=7
    assert len([e for e in new if e.get('FileName','').startswith('d30_gear_')])==2
    assert not any(e.get('FileName')=='d30_cabin_air_conditioning' for e in new)
    assert json.loads((out/'manifest.json').read_text())['package_version']=='0.5.4'
    for x in json.loads((out/'layout.json').read_text())['content']:assert (out/x['path']).stat().st_size==x['size']
    run('--install','--replace','--apu-native','--stock-engines','--stock-gear','--stock-cockpit')
    apus=[e for e in ET.parse(sound/'sound.xml').iter('Sound') if e.get('FileName','').startswith('d30_apu_')];assert len(apus)==2 and all(e.find('PitchCurve') is None and e.find('VolumeCurve').get('LocalVar')=='T154SND_master_cut' for e in apus)
    run('--install','--replace','--stock-engines','--stock-gear','--stock-cockpit')
    assert len([e for e in ET.parse(sound/'sound.xml').iter('Sound') if e.get('FileName','').startswith('d30_')])==2
    run('--install','--replace','--stock-engines','--stock-apu','--stock-gear','--stock-cockpit','--stock-gpu')
    assert not any(e.get('FileName','').startswith('d30_') for e in ET.parse(sound/'sound.xml').iter('Sound'))
    assert any(e.get('LocalVar')=='T154SND_gpu_run_LP' for e in ET.parse(sound/'sound.xml').iter('Sound'))
    run('--check','--apu-rpm','--stock-apu',ok=False)
    # Explicit --output and symlink protection (when symlinks are supported).
    alternate=Path(td)/'alternate';run('--output',str(alternate),'--replace');assert (alternate/out.name/'manifest.json').is_file()
    linkroot=Path(td)/'linkroot';linkroot.mkdir();link=linkroot/out.name
    try: link.symlink_to(out,target_is_directory=True)
    except OSError: pass
    else: run('--output',str(linkroot),'--replace',ok=False);assert link.is_symlink()
    assert not (HERE/'Output').exists()
    if sys.platform != 'win32':
        assert out.stat().st_mode & 0o055, 'Stage must not be restricted to owner only'
    assert not list(base.parent.glob('.d30ku-stage-*'))
    print('PASS: 94 active new WAV; 67 engine cycles unchanged by this patch; two native-gated APU events; GPU presence gate; native APU fallback and stock GPU; source hashes unchanged. Synthetic regression, not runtime.')
