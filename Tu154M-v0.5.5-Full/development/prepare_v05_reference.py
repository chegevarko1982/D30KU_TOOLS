# Historical preparation script (Linux/ffmpeg/scipy); not needed for installation. Paths reflect the development workspace.
import pathlib,shutil,zipfile,glob,subprocess,re,json,configparser,csv
import numpy as np
from scipy.signal import butter,sosfiltfilt
from scipy.io import wavfile
P=pathlib.Path; root=P('/mnt/data'); dst=root/'d30work'/'Tu154M-Immersive-Sound-Overhaul-v0.5';shutil.copytree(root/'d30work/community-v04',dst,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
with zipfile.ZipFile(next(root.glob('*ACL-Hotfix.zip'))) as z:z.extractall(dst)
arc=next(root.glob('46383*')); cfg=configparser.ConfigParser(interpolation=None,strict=False,comment_prefixes=(';','#','//'));cfg.read('/tmp/new_sound.cfg',encoding='latin1');plan=json.loads((dst/'layers.json').read_text()); records=[]
def audio(src,name,loop=False,band=None,peak=-3,rms=-24,trim=None):
    p=subprocess.run(['unzip','-p',str(arc),'*/'+src],capture_output=True); assert p.stdout[:4]==b'RIFF',(src,p.stderr)
    q=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i','pipe:0','-ac','1','-ar','48000','-f','f32le','pipe:1'],input=p.stdout,capture_output=True,check=True)
    x=np.frombuffer(q.stdout,dtype='<f4').astype(float); assert len(x)>100
    if trim: x=x[int(trim[0]*48000):int(trim[1]*48000)]
    x=sosfiltfilt(butter(2,25,fs=48000,btype='highpass',output='sos'),x)
    if band:x=sosfiltfilt(butter(2,band,fs=48000,btype='bandpass',output='sos'),x)
    if loop:
        k=min(int(.075*48000),len(x)//8); w=np.linspace(0,1,k); x=np.concatenate((x[k:-k], x[-k:]*(1-w)+x[:k]*w))
    else:
        k=min(int(.008*48000),len(x)//10); x[:k]*=np.linspace(0,1,k); k=min(int((.8 if 'apu_start' in name else .03)*48000),len(x)//8);x[-k:]*=np.linspace(1,0,k)
    gain=min(10**(rms/20)/max(np.sqrt(np.mean(x*x)),1e-10),10**(peak/20)/max(np.max(np.abs(x)),1e-10));x*=gain
    wavfile.write(dst/'samples'/('d30_'+name+'.wav'),48000,np.round(x*32767).astype('<i2'))
    records.append({'source':src,'sample':'d30_'+name+'.wav','seconds':round(len(x)/48000,3),'rms_dbfs':round(20*np.log10(max(np.sqrt(np.mean(x*x)),1e-10)),2),'peak_dbfs':round(20*np.log10(max(np.max(np.abs(x)),1e-10)),2),'loop':loop,'band':band})
for i,(prefix,side) in enumerate(zip(['BAN','BBN','BCN'],['left','center','right']),1):
    for suffix,desc,g,band in [('13','structure_resonance_mid',.30,(30,260)),('14','structure_resonance_high',.18,(30,260)),('25','engine_texture_high',.18,None),('26','compressor_harmonics_mid',.23,(450,8500)),('28','structure_resonance_takeoff',.24,(30,1200))]:
        src=prefix+suffix; sec=next(s for s in cfg.sections() if cfg[s].get('filename','').upper()==('BBN'+suffix if i==3 else src)); a=cfg[sec];name=f'e{i}_{side}_inside_{desc}';audio(src+'.wav',name,True,band,rms=-24)
        plan.append(dict(engine=i,kind='combustion',source=name,view='Inside',flags=0,pitch=a['rparams'],volume=a['vparams'],original_source=src.lower(),route='inside_tone' if suffix=='26' else 'inside_body',layer_gain=g))
(dst/'layers.json').write_text(json.dumps(plan,indent=2))
for src,name,loop,rms,trim in [('VSU_Strt.wav','apu_start_inside',False,-25,(0,16)),('VSU_Act.wav','apu_run_inside',True,-26,None),('VSU_Shut.wav','apu_stop_inside',False,-26,None),('154_GearDown_l.wav','gear_extend_inside',True,-24,None),('154_GearUp_l.wav','gear_retract_inside',True,-24,None),('SCV.wav','cabin_air_conditioning',True,-28,None),('Tumb_fix.wav','cockpit_toggle_latching',False,-23,None),('Tumb_no_fix.wav','cockpit_toggle_momentary',False,-23,None),('Galetn.wav','cockpit_rotary_selector',False,-23,None),('SMALL_SWITCH.wav','cockpit_small_switch',False,-24,None),('Kolp.wav','cockpit_guard_cover',False,-23,None)]:audio(src,name,loop,rms=rms,trim=trim)
(dst/'audio_report_v05.json').write_text(json.dumps(records,indent=2));
with (dst/'FILE_MAP.csv').open('a',encoding='utf-8',newline='') as f:
    w=csv.writer(f,delimiter=';');
    for r in records:w.writerow([r['source'],r['sample'],'','v05', '',r['rms_dbfs'],r['peak_dbfs']])
(dst/'sound_reference_v4.cfg').write_bytes(P('/tmp/new_sound.cfg').read_bytes())
print(dst,len(records),len(plan))
