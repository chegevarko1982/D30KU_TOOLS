"""Tu154M v0.5.3 diagnostics. Read-only SimConnect client; no aircraft writes."""
import argparse, csv, ctypes as C, datetime as dt, hashlib, json, math, os, platform, struct, sys, time, zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
LIB=Path(r'F:\MSFS2024_ADDONS')
# Each datum gets a separate definition and request: a rejected datum cannot block others.
VARS=[
 ('gpu_present','L:T154_anim_gpu_present','number'),
 ('gpu_work','L:T154_anim_gpu_work','number'),
 ('gpu_loop','L:T154SND_gpu_run_LP','number'),
 ('gpu_start','L:T154SND_gpu_start','number'),
 ('gpu_stop','L:T154SND_gpu_stop','number'),
 ('gpu_switch','L:T154_switchers_eng_gpu_on','number'),
 ('apu_int','L:T154SND_apu_int_LP','number'),
 ('apu_ext','L:T154SND_apu_ext_LP','number'),
 ('apu_rpm_custom','L:T154X_sim_custom_gauges_eng_apu_rpm_new','number'),
 ('apu_button_start','L:T154_buttons_eng_apu_start','number'),
 ('apu_button_stop','L:T154_buttons_eng_apu_stop','number'),
 ('apu_door','L:T154_anim_apu_doors','number'),
 ('master_cut','L:T154SND_master_cut','number'),
 ('eng_mix','L:T154SND_eng_mix','number'),
 ('inverter','L:T154SND_inverters_LP','number'),
 ('inverter_res','L:T154SND_inverters_res_LP','number'),
 ('air_cond','L:T154SND_air_cond_LP','number'),
 ('starter_cutout_int','L:T154SND_starter_cutout_int','number'),
 ('starter_cutout_ext','L:T154SND_starter_cutout_ext','number'),
 ('apu_rpm_sim','APU PCT RPM','percent'),
 ('external_available','EXTERNAL POWER AVAILABLE:1','bool'),
 ('external_on','EXTERNAL POWER ON:1','bool'),
 ('battery','ELECTRICAL MASTER BATTERY:1','bool'),
 ('camera','CAMERA STATE','Enum'),
]+[(f'n2_{i}',f'TURB ENG N2:{i}','percent') for i in range(1,4)]+[(f'combustion_{i}',f'GENERAL ENG COMBUSTION:{i}','bool') for i in range(1,4)]
MARKS={'1':'COLD_DARK','2':'GPU_ADDED_EFB','3':'GPU_REMOVED_EFB','4':'GPU_STILL_AUDIBLE','5':'APU_START','6':'APU_RUNNING','7':'APU_STOP','8':'APU_SILENT_OR_ABSENT','9':'ENGINE_START','0':'ENGINE_SHARP_SOUND','i':'INSIDE_CAMERA','o':'OUTSIDE_CAMERA','s':'SOUND_AUDIBLE','n':'SOUND_NOT_AUDIBLE'}

def find_dll(explicit=None):
    if explicit:
        p=Path(explicit).expanduser()
        if p.is_file():return p.resolve()
        raise FileNotFoundError(f'DLL not found: {p}')
    candidates=[HERE/'SimConnect.dll']
    if os.getenv('SIMCONNECT_DLL'):candidates.append(Path(os.environ['SIMCONNECT_DLL']))
    roots=[Path(f'{d}:/{name}') for d in 'CDEF' for name in ('MSFS 2024 SDK','MSFS2024 SDK','MSFS SDK')]
    for key in ('MSFS2024_SDK','MSFS_SDK','MSFS_SDK_ROOT'):
        if os.getenv(key):roots.insert(0,Path(os.environ[key]))
    for root in roots:
        candidates.extend([root/'SimConnect SDK/lib/SimConnect.dll',root/'SimConnect SDK/lib/static/SimConnect.dll'])
    for p in candidates:
        if p.is_file():return p.resolve()
    raise FileNotFoundError('SimConnect.dll not found. Install MSFS 2024 SDK or use --dll "C:\\...\\SimConnect.dll". See README_RU.md.')

def decode(data):
    if len(data)<12:raise ValueError('short header')
    size,version,kind=struct.unpack_from('<III',data)
    if size<12 or size>len(data):raise ValueError('bad packet size')
    if kind==8: # SIMCONNECT_RECV_ID_SIMOBJECT_DATA
        if size<48:raise ValueError('short object packet')
        req,obj,definition,flags,entry,total,count=struct.unpack_from('<7I',data,12)
        if count!=1 or flags!=0 or req!=definition:raise ValueError('unexpected definition/flags')
        return ('value',req,struct.unpack_from('<d',data,40)[0])
    if kind==1:
        if size<24:raise ValueError('short exception packet')
        return ('exception',*struct.unpack_from('<III',data,12))
    if kind==2:return ('open',)
    if kind==3:return ('quit',)
    return ('other',kind)

class Client:
    def __init__(self,path):
        self.dll=C.WinDLL(str(path)); self.h=C.c_void_p(); self.packets={};self.errors=[]
        H=C.c_void_p; U=C.c_uint32; S=C.c_char_p
        def bind(name,params):
            f=getattr(self.dll,'SimConnect_'+name); f.argtypes=params; f.restype=C.c_long; return f
        self.open=bind('Open',[C.POINTER(H),S,H,U,H,U]);self.close=bind('Close',[H]);self.add=bind('AddToDataDefinition',[H,U,S,S,U,C.c_float,U]); self.request=bind('RequestDataOnSimObject',[H,U,U,U,U,U,U,U,U]);self.get=bind('GetNextDispatch',[H,C.POINTER(H),C.POINTER(U)])
        self.last=bind('GetLastSentPacketID',[H,C.POINTER(U)])
    def connect(self):
        hr=self.open(C.byref(self.h),b'Tu154M Audio Diagnostics 0.5.3',None,0,None,0)
        if hr<0:raise RuntimeError(f'SimConnect_Open failed: 0x{hr & 0xffffffff:08X}; load a Tu154M flight first.')
    def track(self,hr,label):
        if hr<0:self.errors.append(f'{label}: HRESULT 0x{hr & 0xffffffff:08X}');return False
        p=C.c_uint32()
        if self.last(self.h,C.byref(p))>=0:self.packets[p.value]=label
        return True
    def subscribe(self):
        for idx,(key,name,unit) in enumerate(VARS,1):
            if self.track(self.add(self.h,idx,name.encode('ascii'),unit.encode('ascii'),4,0.0,0xffffffff),'ADD '+key): # FLOAT64=4
                self.track(self.request(self.h,idx,idx,0,4,0,0,0,0),'REQUEST '+key) # USER=0, SECOND=4
    def drain(self):
        for _ in range(1000):
            p=C.c_void_p(); n=C.c_uint32();hr=self.get(self.h,C.byref(p),C.byref(n))
            if hr<0 or not p.value or not n.value:break
            if n.value>1000000:raise RuntimeError('Unexpected packet size')
            try:
                event=decode(C.string_at(p,n.value))
                if event==('other',0):break # queue empty
                yield event
            except ValueError as ex:self.errors.append(str(ex))
    def disconnect(self):
        if self.h.value:self.close(self.h);self.h=C.c_void_p()

def snapshot(pkg,output,label):
    info={'path':str(pkg),'exists':pkg.is_dir()}
    try:
        manifest=json.loads((pkg/'manifest.json').read_text(encoding='utf-8-sig'))
        info['manifest']={k:manifest.get(k) for k in ('title','package_version','dependencies','package_order_hint')}
        p=pkg/'SimObjects/Airplanes/TU154M_NATIVE/common/sound/sound.xml'
        if not p.is_file():
            paths=list((pkg/'SimObjects').glob('Airplanes/*/common/sound/sound.xml'))
            if len(paths)!=1:raise RuntimeError(f'Cannot identify sound.xml: {paths}')
            p=paths[0]
        b=p.read_bytes();info['sound_sha256']=hashlib.sha256(b).hexdigest();info['sound_xml']=str(p)
        root=ET.fromstring(b)
        out=ET.Element('DiagnosticSoundEvents')
        for section in root:
            for e in section.findall('Sound'):
                hay=ET.tostring(e,encoding='unicode').lower()
                if any(k in hay for k in ('apu','gpu','inverters','starter','combustion_start')):
                    dest=ET.SubElement(out,'OriginalSection',name=section.tag);dest.append(e)
        ET.indent(out); (output/f'{label}_events.xml').write_bytes(ET.tostring(out,encoding='utf-8',xml_declaration=True))
        info['matching_events']=len(out)
    except Exception as e:info['error']=str(e)
    return info

def fresh(values,now):
    return {key:(f'{values[key][0]:.6g}' if key in values and now-values[key][1]<=3.5 and math.isfinite(values[key][0]) else '') for key,_,_ in VARS}

def run(args):
    if os.name!='nt':raise RuntimeError('Windows only. Use --self-test to test parser elsewhere.')
    import msvcrt
    dll=find_dll(args.dll);print('DLL:',dll)
    stamp=dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f');out=HERE/'logs'/f'{stamp}_{args.mode}';out.mkdir(parents=True)
    meta={'mode_user_selected':args.mode,'python':sys.version,'platform':platform.platform(),'dll':str(dll),'sample_period':'1 second (SimConnect SECOND)','variables':VARS,'stock':snapshot(Path(args.library)/'tu154m-fs-native',out,'stock'),'mod':snapshot(Path(args.library)/'zz-tu154m-d30ku-sound-overhaul',out,'mod'),'warning':'Disk package presence does not establish active VFS precedence; mode is operator label. A constant zero does not prove a variable exists.'}
    (out/'metadata.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding='utf-8')
    c=None; values={}; start=time.monotonic(); last_row=-1; last_received=start; rows=0; reason='normal'; pending=''; stop=False
    try:
        c=Client(dll);c.connect();c.subscribe()
        print('Recording. Alt-Tab to this window to mark each action. Q = stop and ZIP.')
        print(' '.join(f'{k}={v}' for k,v in MARKS.items()))
        with (out/'telemetry.csv').open('w',newline='',encoding='utf-8-sig') as f, (out/'markers.csv').open('w',newline='',encoding='utf-8-sig') as m:
            w=csv.writer(f);w.writerow(['elapsed_s','local_time','marker']+[v[0] for v in VARS]); mw=csv.writer(m);mw.writerow(['elapsed_s','local_time','marker'])
            while not stop:
                now=time.monotonic()
                for event in c.drain():
                    if event[0]=='value' and 1<=event[1]<=len(VARS):values[VARS[event[1]-1][0]]=(event[2],now);last_received=now
                    elif event[0]=='exception':c.errors.append(f'SimConnect exception {event[1]} packet={event[2]} index={event[3]} {c.packets.get(event[2],"unknown request")}')
                    elif event[0]=='quit':reason='simulator quit';stop=True
                while msvcrt.kbhit():
                    k=msvcrt.getwch().lower()
                    if k in ('\x00','\xe0'):
                        if msvcrt.kbhit():msvcrt.getwch()
                        continue
                    if k=='q':stop=True;break
                    if k in MARKS:
                        mark=MARKS[k];pending=(pending+';'+mark).strip(';');mw.writerow([round(now-start,3),dt.datetime.now().isoformat(timespec='milliseconds'),mark]);m.flush();print('\nMARK:',mark)
                if now-last_row>=1 or pending or stop:
                    row=fresh(values,now);w.writerow([round(now-start,3),dt.datetime.now().isoformat(timespec='milliseconds'),pending]+[row[v[0]] for v in VARS]);f.flush();last_row=now;pending='';rows+=1
                    print(f'{now-start:6.1f}s GPU present/work/loop={row["gpu_present"] or "?"}/{row["gpu_work"] or "?"}/{row["gpu_loop"] or "?"} | APU rpm/int/ext={row["apu_rpm_custom"] or "?"}/{row["apu_int"] or "?"}/{row["apu_ext"] or "?"} | N2 #2={row["n2_2"] or "?"}',flush=True)
                if now-last_received>15:reason='No fresh SimConnect data for 15 seconds';break
                time.sleep(.05)
    except KeyboardInterrupt:reason='Ctrl+C'
    except Exception as exc:reason=f'ERROR: {type(exc).__name__}: {exc}';print(reason)
    finally:
        if c:c.disconnect()
        (out/'connection.txt').write_text(f'End: {reason}\nRows: {rows}\nVariables seen: {len(values)}/{len(VARS)}\nMissing: '+', '.join(k for k,_,_ in VARS if k not in values)+'\n'+'\n'.join(c.errors if c else []),encoding='utf-8')
        dest=out.with_suffix('.zip')
        with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
            for p in out.iterdir():
                if p.is_file():z.write(p,p.name)
        print('\nSEND THIS ZIP:',dest)
    return 0 if rows and values else 1

def selftest():
    packet=struct.pack('<10Id',48,1,8,2,1,2,0,1,1,1,91.25)
    assert decode(packet)==('value',2,91.25)
    assert decode(struct.pack('<6I',24,1,1,7,9,0))==('exception',7,9,0)
    assert decode(struct.pack('<3I',12,1,3))==('quit',)
    for b in (b'',packet[:30]):
        try:decode(b)
        except ValueError:pass
        else:raise AssertionError('malformed packet accepted')
    assert fresh({'gpu_loop':(0,10)},11)['gpu_loop']=='0'
    assert fresh({'gpu_loop':(1,10)},15)['gpu_loop']==''
    assert len({k for k,_,_ in VARS})==len(VARS)
    print('PASS: packet parser, stale/missing values, unique keys. No live SimConnect test.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dll');p.add_argument('--library',default=str(LIB));p.add_argument('--mode',choices=['mod','stock'],default='mod');p.add_argument('--self-test',action='store_true');a=p.parse_args()
    try:
        if a.self_test:selftest()
        else:sys.exit(run(a))
    except Exception as e:print('ERROR:',e);sys.exit(1)
