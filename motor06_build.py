"""MOTOR-06 C2 and RPM-triggered VSU start/stop for the licensed Windows project."""
import copy
import json
import shutil
import xml.etree.ElementTree as ET
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt
from motor_build import b, d, db, current, PREFIX
import motor06_pcm as c2
import apu_cycle as cycle
import bank_index

BASE = d.ROOT/'Wwise03-MOTOR05'
PROJECT = d.ROOT/'Wwise03-MOTOR06'
FS = c2.FS
MODEL = d.DEV_EXT_XML.name
OLD_MODEL = 'af3caacdfcd4c3d6b7d5ebf62c85010ae5bcba89a0b83838ba1a93233b8bbf64'
MASTER = 'D30KU_T154SND_MASTER_CUT'
DOOR = 'D30KU_COCKPIT_DOOR'
SOURCES = {
    'start': ('46383-367','df190b8dd1fb6ea06504a263c4c1abafdfae7b44694476c593d5dd4a54079ee4'),
    'stop': ('46383-366','8254850383b72cf54d95fc08b4cf4960570648ca37ca5ad12a6afc934780ae7f'),
}
COUNT = 199-2+9+4


def apu_samples():
    from motor_preview import read
    result = {}
    for mode,(key,digest) in SOURCES.items():
        row, = [v for v in bank_index.catalog()['files'] if v['id']==key]
        assert d.sha256_file(bank_index.extract(row)) == digest
        src = read(key)
        start = mode=='start'
        x = src[round(6.6*FS):round(33.6*FS)] if start else src
        for view,cutoff,target in [('inside',3800,-18),('outside',12000,-19)]:
            y = sosfilt(butter(3,[45,cutoff],fs=FS,btype='bandpass',output='sos'),x)
            ref = y[-3*FS:] if start else y[:FS]
            y *= 10**(target/20)/ref.std()
            n = round(.025*FS)
            fade = np.sin(np.linspace(0,np.pi/2,n))**2
            y[:n] *= fade
            y[-n:] *= fade[::-1]
            print(mode,view,'peak',round(float(max(abs(y))),3))
            assert np.max(abs(y)) < .98
            result[f'm6_apu_{mode}_{view}.wav'] = np.rint(y*32768).astype('<i2')
    return result


def author(dst, samples):
    am,ev,gp = [ET.parse(BASE/r).getroot() for r in (d.AM_REL,d.EV_REL,d.GP_REL)]
    mixer = am.find('.//ActorMixer/ChildrenList')
    events = ev.find('.//ChildrenList')
    ids = ET.parse(BASE/'FlightSim.mediaid')
    lang = ids.find(".//MediaIDs/Language[@Name='SFX']")
    xml = ET.parse(BASE/'Stage/sound.xml').getroot()
    sim = xml.find('SimVarSounds')
    used = {e.get('ShortID') for root in (am,ev,gp) for e in root.iter()}
    used.update(e.get('ID') for e in ids.iter('MediaID'))
    for f in ('structureIDs.txt','mediaIDs.txt'):
        used.update((BASE/f).read_text().split())
    alloc = b.IdAllocator(used)
    alloc.next_short = 136000001
    short = alloc.alloc_short_id
    for i,name in enumerate((cycle.START_MIX,cycle.STOP_MIX,cycle.CYCLE_MIX)):
        param=ET.SubElement(gp.find('.//ChildrenList'),'GameParameter',Name=name,ID=b.guid_seq(0xD600,i+1))
        for k,v in [('Min','0'),('Max','1'),('InitialValue','0')]:
            db.set_property(param,k,'Real64',v)
    gps = {e.get('Name'):e.get('ID') for e in gp.iter('GameParameter')}
    files = {}
    def sound(name):
        node, = am.findall(f".//Sound[@Name='{name}']")
        return node

    def attach(node,filename):
        src = node.find('.//AudioFileSource')
        if filename not in files:
            files[filename] = (ET.SubElement(lang,'File',Name=filename),short())
            wavfile.write(dst/d.ORIG_REL/filename,FS,samples[filename])
        file,mid = files[filename]
        ET.SubElement(ET.SubElement(file,'WObject',ID=src.get('ID')),'MediaID',ID=mid)
        src.find('AudioFile').text = filename
        for obj in [src,node.find('ActiveSourceList/ActiveSource')]:
            obj.set('Name',filename[:-4])

    def bind(node,control,local=None):
        ET.SubElement(node,'WwiseRTPC',LocalVar=local or control,RTPCName=control)

    def action(event,node,prefix):
        evt = events.find(f"Event[@Name='{PREFIX+event}']")
        if evt is None:
            evt = ET.SubElement(events,'Event',Name=PREFIX+event,ID=b.guid_seq(prefix,40))
            ET.SubElement(evt,'ChildrenList')
        act = copy.deepcopy(events.find(f"Event[@Name='{PREFIX}motor_e1_outside_starter']/ChildrenList/Action"))
        act.attrib.update(ID=b.guid_seq(prefix,41),ShortID=short())
        db.set_property(act,'FadeTime','Real64','0')
        act.find(".//Reference[@Name='Target']/ObjectRef").attrib.update(Name=node.get('Name'),ID=node.get('ID'))
        evt.find('ChildrenList').append(act)

    def voice(prefix,name,filename,template,level,curves,event,loop=None):
        ref = sound(template)
        route = ref.find("./ReferenceList/Reference[@Name='OutputBus']/ObjectRef")
        bus = tuple(route.get(k) for k in ('Name','ID','WorkUnitID'))
        specs = [('Volume',k,gps[k],pts) for k,pts in curves]
        node = b.make_sound_element(alloc,name,filename,b.guid_seq(prefix,1),short(),b.guid_seq(prefix,2),
                                    level,bus,loop is not None,specs,prefix)
        for key in ('Attenuation','Conversion'):
            path = f"./ReferenceList/Reference[@Name='{key}']/ObjectRef"
            orig = ref if key=='Attenuation' else sound('motor_e1_outside_starter')
            node.find(path).attrib.update(orig.find(path).attrib)
        db.set_virtual_voice(node)
        if loop:
            src=node.find('.//AudioFileSource')
            db.set_property(src,'OverrideWavLoop','bool','True')
            for k,v in zip(('LoopBegin','LoopEnd'),loop):
                db.set_property(src,k,'Real64',str(v/FS))
        attach(node,filename)
        mixer.append(node)
        action(event,node,prefix)

    for old in ('motor_c_starter.wav','motor_c_lightoff.wav'):
        obj, = lang.findall(f"File[@Name='{old}']")
        assert len(obj.findall('WObject'))==3
        lang.remove(obj)
    mute = (MASTER,[(0,0),(1,-200)])
    for i in (1,2,3):
        for suffix,role in [('starter','starter'),('ignition','burn')]:
            node = sound(f'motor_e{i}_outside_{suffix}')
            attach(node,f'm6_e{i}_{role}.wav')
            node.find("./PropertyList/Property[@Name='Volume']/ValueList/Value").text = str(c2.GAIN_COMPENSATION_DB)
        n2 = f'SIMVAR_TURB_ENG_N2_{i}'
        exhaust = xml.find(f"./EngineSoundPresets/Sound[@EngineIndex='{i}'][@CustomSuffix='motor_exhaust']")
        bind(exhaust,MASTER,'T154SND_master_cut')
        voice(0xD610+i,f'm6_e{i}_body',f'm6_e{i}_body.wav',f'motor_e{i}_outside_ignition',
              c2.GAIN_COMPENSATION_DB,[mute,(n2,c2.BODY_VOLUME)],f'eng{i}_combustion_motor_exhaust',c2.body_loop(i))

    # Hold the steady loop down while the recorded RPM sweep plays.
    sim.find("Sound[@FileName='d30_apu_run_outside_rpm']/VolumeCurve").set('LocalVar',cycle.RUN_RPM)
    for event in ('apu_inside_rpm','window_left','window_right'):
        bind(sim.find(f"Sound[@WwiseEvent='{event}']"),cycle.CYCLE_MIX)
    duck = [(v,20*np.log10(1-.96*v*v)) for v in np.linspace(0,1,21)]
    for i,name in enumerate(('d30_apu_run_inside_rpm_closed','d30_apu_run_inside_rpm_open',
                             'win01_left_d30_apu_run_outside_rpm','win01_right_d30_apu_run_outside_rpm')):
        local=ET.SubElement(ET.SubElement(sound(name).find("./ObjectLists/ObjectList[@Name='RTPC']"),'Reference'),'Local')
        local.append(b.make_rtpc_element(b.guid_seq(0xD620+i,1),short(),'Volume',cycle.CYCLE_MIX,
                     gps[cycle.CYCLE_MIX],b.guid_seq(0xD620+i,2),duck))
    for j,mode in enumerate(('start','stop')):
        control = getattr(cycle,mode.upper()+'_MIX')
        trig = getattr(cycle,mode.upper()+'_TRIG')
        ramp = [(0,-70),(.01,-40),(.05,-26),(.1,-20),(.25,-12),(.5,-6),(.75,-2.5),(1,0)]
        for view,z in [('inside','-19.5'),('outside','-13.65')]:
            event = f'm6_apu_{mode}_{view}'
            node=ET.SubElement(sim,'Sound',WwiseData='true',WwiseEvent=event,LocalVar=trig,
                               Continuous='false',ViewPoint=view.title(),PositionX='0',PositionY='0',PositionZ=z)
            ET.SubElement(node,'Range',LowerBound='0.5',UpperBound='1.5')
            bind(node,control)
            bind(node,MASTER,'T154SND_master_cut')
            prefix = 0xD630+j*4
            if view=='outside':
                voice(prefix,event,event+'.wav','gpu_v3_out_ramp_up',20*np.log10(.4260091486),[mute,(control,ramp)],event)
            else:
                bind(node,DOOR,'T154_anim_cockpit_door')
                for k,door in enumerate(('closed','open')):
                    template = 'd30_apu_run_inside_rpm_'+door
                    curve, = [r for r in sound(template).iter('RTPC') if
                              r.find(".//Reference[@Name='ControlInput']/ObjectRef").get('Name')==DOOR]
                    points=[(float(pt.findtext('XPos')),float(pt.findtext('YPos'))) for pt in curve.iter('Point')]
                    voice(prefix+1+k,event+'_'+door,event+'.wav',template,-12.39+3*k,
                          [mute,(control,ramp),(DOOR,points)],event)
    assert set(files)==set(samples)
    for rel,root in ((d.AM_REL,am),(d.EV_REL,ev),(d.GP_REL,gp)):
        b.write_wwise_xml(dst/rel,root)
    ET.indent(ids,space='  ')
    ids.write(dst/'FlightSim.mediaid',encoding='utf-8',xml_declaration=True)
    ET.indent(xml,space='  ')
    (dst/'Stage/sound.xml').write_bytes(ET.tostring(xml,encoding='utf-8',xml_declaration=True).replace(b'\n',b'\r\n')+b'\r\n')
    b.EXPECTED_EVENTS=[e.get('Name') for e in events]
    b.EXPECTED_GPS=list(gps)


def build():
    if not __debug__ or PROJECT.exists():
        raise ValueError('Fresh MOTOR06 project required')
    current.p.guard(BASE/'Stage',current.expected('MOTOR05' if 'MOTOR05' in current.projects else 'All'))
    original = d.DEV_EXT_XML if d.sha256_file(d.DEV_EXT_XML)==OLD_MODEL else d.ROOT/'.astra/motor06'/MODEL
    assert d.sha256_file(original)==OLD_MODEL
    samples = apu_samples() | c2.generate()
    shutil.copytree(BASE,PROJECT,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
        '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage.json','*.akd','motor_c_starter.wav','motor_c_lightoff.wav'))
    (PROJECT/MODEL).write_bytes(cycle.patch(original.read_bytes()))
    author(PROJECT,samples)
    b.WWISE_PROJECT=PROJECT
    stage=PROJECT/'Stage'
    shutil.copyfile(b.generate_bank_and_pck(COUNT),stage/d.PCK_NAME)
    hashes={p.name:d.sha256_file(p) for p in stage.iterdir()}
    (PROJECT/'Stage.json').write_text(json.dumps(hashes,indent=2))
    print(hashes[d.PCK_NAME],hashes['sound.xml'],d.sha256_file(PROJECT/MODEL))


if __name__=='__main__':
    build()
