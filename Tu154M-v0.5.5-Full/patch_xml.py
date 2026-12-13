"""D-30KU sound XML transformation, from v0.1. No filesystem writes."""
import copy, json
from pathlib import Path
import xml.etree.ElementTree as ET
HERE=Path(__file__).resolve().parent
PLAN=json.loads((HERE/'layers.json').read_text(encoding='utf-8'))
def fmt(v): return f'{v:.6f}'.rstrip('0').rstrip('.') or '0'
def points(s):
    v=[float(x) for x in s.split(',')]; assert len(v)%2==0
    return sorted({round(v[i]*100,6):v[i+1] for i in range(0,len(v),2)}.items())
def addcurve(el,tag,pts,var,scale=1):
    e=ET.SubElement(el,tag,{'SimVar':var,'Units':'percent'})
    for x,y in pts: ET.SubElement(e,'Point',{'SimValue':fmt(x),'Output':fmt(min(100,y*scale) if tag=="VolumeCurve" else y*scale)})
def single(seq,label):
    if len(seq)!=1: raise RuntimeError(f'Unsupported sound.xml: {label}: found {len(seq)}, expected 1. No changes written.')
    return seq[0]
def patch_xml(data,args):
    parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)); root=ET.fromstring(data,parser=parser)
    if root.tag!='SoundInfo': raise RuntimeError('Unexpected sound.xml root')
    presets=root.find('EngineSoundPresets'); transitions=root.find('EngineSoundTransitions'); sim=root.find('SimVarSounds')
    if any(x is None for x in (presets,transitions,sim)): raise RuntimeError('Required XML sections missing')
    if any(e.get('FileName','').startswith('d30_') for e in root.iter('Sound')): raise RuntimeError('Already patched; uninstall before reinstalling')
    used=set(); removed=0; added=0
    def emit(parent,template,p,loops=False):
        nonlocal added
        e=copy.deepcopy(template); n=p['source']; e.set('FileName','d30_'+n); e.set('CustomSuffix','d30_'+n); e.set('ViewPoint',p['view']); e.set('Continuous','true' if loops else 'false')
        if loops:
            for ch in list(e):
                if ch.tag in ('PitchCurve','VolumeCurve'): e.remove(ch)
            rpm=args.whine_rpm if p.get('route')=='intake' else args.rpm
            var=f'TURB ENG {rpm.upper()}:{p["engine"]}'
            v=points(p['volume']); pitch=points(p['pitch'])
            # Legacy runtime uses a single RPM envelope; never allow audible idle at N2=0.
            v=[(0,0),(15,0)]+[(x,y) for x,y in v if x>15]
            if v[-1][0]<100: v.append((100,v[-1][1]))
            # One volume curve only. Internal event remains gated by the original native LVAR.
            gain=(args.inside_gain if p['view']=='Inside' else args.outside_gain)*p.get("layer_gain",1)
            if p.get("route")=="inside_tone": gain*=args.tone_gain
            if p.get("route") in ("exhaust","exhaust_rasp"): gain*=args.exhaust_gain
            if p.get("route")=="exhaust_rasp": gain*=args.rasp_gain
            if p['flags']==8: gain*=args.rumble_gain
            addcurve(e,'VolumeCurve',v,var,gain)
            if len(pitch)==1: pitch=[(0,pitch[0][1]),(100,pitch[0][1])]
            else:
                if pitch[0][0]>0: pitch.insert(0,(0,pitch[0][1]))
                if pitch[-1][0]<100: pitch.append((100,pitch[-1][1]))
            addcurve(e,'PitchCurve',pitch,var)
        parent.append(e);used.add(n);added+=1
    for i in ([] if args.stock_engines else range(1,4)):
        eng=str(i)
        ext=single([e for e in presets.findall('Sound') if e.get('EngineIndex')==eng and e.get('FileName','').startswith('t154_ce_out_idle_')],f'engine {i} idle')
        beh=single([e for e in presets.findall('Sound') if e.get('EngineIndex')==eng and e.get('FileName','').startswith('t154_ce_out_behind_')],f'engine {i} exhaust')
        inn=single([e for e in sim.findall('Sound') if e.get('LocalVar')==f'T154SND_e{i}_int_G' and e.get('FileName','').startswith('t154_ce_inn_middle_')],f'engine {i} interior')
        for p in [x for x in PLAN if x['engine']==i and x['kind'] in ('combustion','jet_whine')]:
            if p['view']=='Inside':
                # Return to the original SimVarSounds slot and native running-engine gate.
                # Preserve the stock source coordinates during the stabilization phase.
                t=copy.deepcopy(inn)
                distance=args.cabin_tone_distance if p['route']=='inside_tone' else (args.cabin_body_distance*1.5 if p['flags']==8 else args.cabin_body_distance)
                t.set('FullScaleDistance',fmt(distance))
                r=ET.SubElement(t,'Requires',SimVar=f'TURB ENG N2:{i}',Units='percent')
                ET.SubElement(r,'Range',LowerBound='15',UpperBound='120')
                emit(sim,t,p,True)
            elif p['route']=='intake':
                t=copy.deepcopy(ext); t.set('ConeHeading','0');t.set('InsideConeAngle','65');t.set('OutsideConeAngle','170');t.set('OutsideConeVolume','1200');t.set('FullScaleDistance','32'); emit(presets,t,p,True)
            else:
                t=copy.deepcopy(beh);t.set('ConeHeading','180');t.set('InsideConeAngle','75' if p['route']=='exhaust_rasp' else '105');t.set('OutsideConeAngle','160' if p['route']=='exhaust_rasp' else '210');t.set('OutsideConeVolume','700' if p['route']=='exhaust_rasp' else '2500');t.set('FullScaleDistance','35' if p['route']=='exhaust_rasp' else '50');emit(presets,t,p,True)
        presets.remove(ext);presets.remove(beh);sim.remove(inn);removed+=3
        if not args.keep_transitions:
            for kind,parent in [('starter',presets),('combustion_start',transitions),('shutdown',transitions)]:
                if kind=='starter': old=[e for e in parent.findall('Sound') if e.get('EngineIndex')==eng and e.get('WwiseEvent')=='Starter']
                else: old=[e for e in parent.findall('Sound') if e.get('EngineIndex')==eng and e.get('WwiseEvent')==f'eng{i}_{kind}']
                if len(old)!=(2 if kind=='starter' else 1): raise RuntimeError(f'Unsupported {kind} structure for engine {i}')
                for p in [x for x in PLAN if x['engine']==i and x['kind']==kind]:
                    t=next((e for e in old if e.get('ViewPoint')==p['view']),old[0]); t=copy.deepcopy(t)
                    if p['view']=='Outside': t.set('FullScaleDistance','60')
                    else: t.set('FullScaleDistance',fmt(args.start_distance))
                    # EngineIndex attaches the emitter to its engine; do not add arbitrary offsets.
                    # Keep native master/engine mix; reduce ignition overlap and retain short fades.
                    t.set('FadeOutType','2');t.set('FadeOutTime','1.2' if kind=='combustion_start' else '0.7')
                    for c in t.findall('VolumeCurve'):
                        for pt in c.findall('Point'):
                            scale=args.ignition_gain if kind=='combustion_start' else (.8 if kind=='starter' else .85)
                            pt.set('Output',fmt(float(pt.get('Output'))*scale))
                    emit(parent,t,p)
                for t in old: parent.remove(t);removed+=1
    # APU: restore known native gates by default. RPM-only mode is a separate A/B test.
    # v0.5: retain all stock logic; replace samples only where a known event exists.
    def swap(el,name):
        nonlocal added,removed
        el.set('FileName','d30_'+name); used.add(name); added+=1; removed+=1
    def find_local(lv):
        return single([e for e in sim.findall('Sound') if e.get('LocalVar')==lv],lv)
    def requires(e,lv,lo,hi):
        r=ET.SubElement(e,'Requires',LocalVar=lv);ET.SubElement(r,'Range',LowerBound=fmt(lo),UpperBound=fmt(hi))
    # 0.5.4: native view-specific gates were confirmed in the 2026-12-13 log.
    # One event per view, no CustomSuffix or RPM Range multiplexing.
    if not args.stock_apu:
        apu_var='T154X_sim_custom_gauges_eng_apu_rpm_new'
        for vp,local in (('Inside','T154SND_apu_int_LP'),('Outside','T154SND_apu_ext_LP')):
            apu=single([e for e in sim.findall('Sound') if e.get('LocalVar')==local and e.get('ViewPoint')==vp],f'APU {vp}')
            swap(apu,'apu_run_'+vp.lower()+'_rpm')
            for k in ('CustomSuffix','MuteOnVPChange','PositionX','PositionY','PositionZ','FullScaleDistance'):
                apu.attrib.pop(k,None)
            apu.set('FadeOutType','1');apu.set('FadeOutTime','0.5')
            for ch in list(apu):
                if ch.tag in ('PitchCurve','VolumeCurve','Requires'):apu.remove(ch)
            if args.apu_native:
                # Isolation mode: native gate + constant gain, no RPM curves.
                v=ET.SubElement(apu,'VolumeCurve',LocalVar='T154SND_master_cut')
                for x,y in [(0,100*args.apu_gain),(1,0)]:ET.SubElement(v,'Point',SimValue=fmt(x),Output=fmt(y))
            else:
                v=ET.SubElement(apu,'VolumeCurve',LocalVar=apu_var)
                for x,y in [(0,0),(3,0),(7,12),(18,28),(35,50),(55,68),(80,88),(98,100),(120,100)]:
                    ET.SubElement(v,'Point',SimValue=fmt(x),Output=fmt(y*args.apu_gain))
                pc=ET.SubElement(apu,'PitchCurve',LocalVar=apu_var)
                for x,y in [(0,.25),(7,.30),(18,.42),(35,.57),(55,.73),(80,.90),(98,1),(120,1.03)]:
                    ET.SubElement(pc,'Point',SimValue=fmt(x),Output=fmt(y))
    # The log shows presence 0 while work and loop stay 1 for 170 seconds.
    # Gate custom GPU sound directly by actual presence, not the stuck work signal.
    if not args.stock_gpu:
        gpu=find_local('T154SND_gpu_run_LP')
        gpu.set('LocalVar','T154_anim_gpu_present')
        gpu.set('FadeOutType','1');gpu.set('FadeOutTime','1.5')
        # Preserve event identity and master-cut curve. No extra WAV or guessed source position.
        for pt in gpu.findall('VolumeCurve/Point'):
            pt.set('Output',fmt(float(pt.get('Output'))*args.gpu_gain))
        for lv in ('T154SND_gpu_start','T154SND_gpu_stop'):
            event=find_local(lv)
            for pt in event.findall('VolumeCurve/Point'):
                pt.set('Output',fmt(float(pt.get('Output'))*args.gpu_gain))
    if not args.stock_cockpit:
        for lv,name in [('T154SND_clk_metal','cockpit_toggle_latching'),('T154SND_clk_metal2','cockpit_toggle_momentary'),('T154SND_clk_rot','cockpit_rotary_selector'),('T154SND_clk_plastic','cockpit_small_switch'),('T154SND_clk_cap','cockpit_guard_cover')]:
            swap(find_local(lv),name)
        if args.new_ac:
            swap(find_local('T154SND_air_cond_LP'),'cabin_air_conditioning')
    if not args.stock_gear:
        gear=find_local('T154SND_gear_noise_LP'); lever='T154_controll_gear_lever'
        # Actual gear-motion event gates the sound; lever selects direction.
        # Neutral retains original loop so moving gear does not go silent.
        for name,lo,hi in [('gear_extend_inside',.5,1.5),('gear_retract_inside',-1.5,-.5)]:
            e=copy.deepcopy(gear);e.set('FileName','d30_'+name);e.set('CustomSuffix','d30_'+name);requires(e,lever,lo,hi);sim.append(e);used.add(name);added+=1
        requires(gear,lever,-.499,.499)
    # Keep every other event, and all original WAV files.
    ET.indent(root,space='  ')
    return ET.tostring(root,encoding='utf-8',xml_declaration=True),used,added,removed

