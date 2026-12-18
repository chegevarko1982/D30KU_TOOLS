"""Reproduce the ACCEL-02 authoring delta from Long2x + GPU V4 (3e3b200).

Run on the unmodified V4 project, with the private passenger MP3. Only a
scratch copy is built. No edits to SDK sources, Packages or live authoring.
"""
import argparse
import csv
import json
import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import engine_accel as dsp
from wwise_current import active, p

b = p.b
GP = Path('Game Parameters/D30KU_Tu154M.wwu')
META = Path('GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
AM = p.actor(active).relative_to(active)
ORIG = Path('Originals/SFX')
V4 = {
    AM: 'cb675c97b22e573dd1a5d0ceb758eda20ac555b79051ca8fcfbea147a54bccd3',
    GP: '3b98891a9872e0d54f4fe69ec0e918007a14850b847a757d5d9b2257df168b6b',
    'FlightSim.mediaid': '2d795afb739c3e18559df5d1140726eda350788e58d86fc43100860c0bbb7861',
    'Stage/sound.xml': 'a878738e04abb647f219b5033f3bd7b5ac0403d006e6f17c0143bd20a2a36db6',
    'Stage/'+p.pck: '2c3a1b89d61d1a1fc311e01dc88b194b08881ed0af0f7b1e2129e9e797e1238f',
}
# The reference has no tachometer. Only the idle endpoints are backed by
# ENG01. Retune these knots against a logged power sweep, not elapsed time.
BODY_HZ = [859,995,1150,1332,1575,1922,2315]
BODY_N2 = [60.6,67,73,79,85,93,100]
TONE_HZ = np.array([859,1075,1332,1575,1727,1922,2213,2315])
TONE_N1 = 23.6+(TONE_HZ-859)*(100-23.6)/(2315-859)
# Timbral inertia on LP fan N1 (RTPCRamping=2): clearly perceptible lag on
# rapid throttle trims while tracking cockpit gauges; N2 stays unramped.
UP, DOWN = 0.25, 0.42
# Base level at idle (N2=60.6%) + smooth monotonic loudness growth to takeoff.
# Matches Long2x idle (~-15.8 dBFS/eng at int_G=0.76) with +8.3 dB rise to N2=100%
# (and ~+10.7 dB in-sim when int_G rises 0.76 -> 1.0), keeping 3-eng bus headroom.
IDLE_BASE_DB = -13.6
BODY_GROWTH_DB = 8.0
TONE_GROWTH_DB = 10.0
LEGACY_HIGH_SUFFIXES = (
    'engine_body_low', 'engine_body_mid', 'engine_body_high', 'engine_body_takeoff',
    'compressor_harmonics_mid', 'compressor_harmonics_high', 'compressor_harmonics_takeoff',
    'structure_resonance_mid', 'structure_resonance_high', 'structure_resonance_takeoff',
    'engine_texture_high',
)
# V4 has 61 media; removing 33 legacy high-power Sound objects removes 30 exclusive
# legacy WAVs (3 compressor_harmonics_mid WAVs remain used by startup_idle), leaving
# 31 preserved V4 media + 45 new ACCEL-02 media = 76 total (<= 200 Wwise Trial limit).
V4_KEPT_MEDIA = 31
ADDED_MEDIA = 3*(len(BODY_HZ)+len(TONE_HZ))
COUNT = V4_KEPT_MEDIA+ADDED_MEDIA


def db(gain):
    return 20*np.log10(np.maximum(1e-10,gain))


def frequency(n1):
    return np.interp(n1,[0,23.6,100,110,120],[859,859,2315,2505,2505])


def body_growth_db(n2):
    u = np.clip((n2-60.6)/(100.0-60.6),0.0,1.0)
    return BODY_GROWTH_DB*(u**0.9)


def tone_growth_db(n1):
    u = np.clip((n1-23.6)/(100.0-23.6),0.0,1.0)
    return TONE_GROWTH_DB*(u**0.95)


def weights(grid,knots,j,tonal):
    u = np.interp(grid,knots,np.arange(len(knots)))
    dist = np.abs(u-j)
    w = np.where(dist<1,np.cos(dist*np.pi/2),0)
    # Equal power for independent noise. Tonal cores are phase aligned.
    return w**2 if tonal else w


def fade(n2):
    return np.clip((n2-60.6)/7.4,0,1)*np.pi/2


def points(x,y):
    # Retain sharp edges near the logarithmic floor, thin linear sections.
    out = []
    for a,v in zip(x,y):
        out.append((float(a),round(float(v),4)))
        if len(out)>=3 and out[-3][1]==out[-2][1]==out[-1][1]:
            out.pop(-2)
    return out


def replace_volume_points(obj,pts):
    rt = next(r for r in obj.findall('./ObjectLists//RTPC')
              if r.find('.//Property').get('Value')=='Volume')
    crv = rt.find('.//Curve')
    ref = rt.find('.//ObjectRef')
    repl = b.make_rtpc_element(rt.get('ID'),rt.get('ShortID'),'Volume',ref.get('Name'),
                               ref.get('ID'),crv.get('ID'),pts)
    crv.remove(crv.find('PointList'))
    crv.append(repl.find('.//PointList'))


def bridge_idle(group,i):
    obj = group.find(f"./ChildrenList/Sound[@Name='e{i}_in_engine_body_idle']")
    rt = next(r for r in obj.findall('./ObjectLists//RTPC')
              if r.find('.//Property').get('Value')=='Volume')
    crv = rt.find('.//Curve')
    old = [(float(pt.findtext('XPos')),float(pt.findtext('YPos')))
           for pt in crv.iter('Point') if float(pt.findtext('XPos'))<=60.6]
    assert old[-1][0]==60.6
    x = np.r_[np.arange(60.8,68,.2),67.9,67.95,67.98,68.,120.]
    x = np.unique(x.round(3))
    pts = old+points(x,np.maximum(-200,old[-1][1]+db(np.cos(fade(x)))))
    replace_volume_points(obj,pts)

    # Preserve Long2x startup/idle whine 100% identically for N2 <= 62.0%,
    # and silence its old 62..72% legacy bridge hump so it does not clash with ACCEL-02.
    whine = group.find(f"./ChildrenList/Sound[@Name='e{i}_in_compressor_whine_startup_idle']")
    wrt = next(r for r in whine.findall('./ObjectLists//RTPC')
               if r.find('.//Property').get('Value')=='Volume')
    wcrv = wrt.find('.//Curve')
    wold = [(float(pt.findtext('XPos')),float(pt.findtext('YPos')))
            for pt in wcrv.iter('Point') if float(pt.findtext('XPos'))<=62.0]
    assert wold[-1][0]==62.0 and wold[-1][1]==-200.0
    replace_volume_points(whine,wold+[(120.0,-200.0)])


def strip_legacy_high(group,i):
    cl = group.find('ChildrenList')
    removed_wobjs = set()
    removed_names = []
    for suf in LEGACY_HIGH_SUFFIXES:
        name = f'e{i}_in_{suf}'
        obj = cl.find(f"./Sound[@Name='{name}']")
        assert obj is not None, f'Missing expected legacy Sound {name}'
        afs = obj.find('./ChildrenList/AudioFileSource')
        removed_wobjs.add(afs.get('ID'))
        removed_names.append(name)
        cl.remove(obj)
    return removed_names, removed_wobjs


def mono_loop(pair,i,fc,tonal,transfer,tail):
    # Resynthesize separately per engine. No stereo passenger mix is copied
    # onto a 3D emitter. Preserve measured ratios within each anchor pair.
    body,tone = pair
    x = (tone if tonal else body).mean(axis=1)
    x = x/np.sqrt(np.mean(body.mean(axis=1)**2))
    # Keep one phase origin per engine across all pitch-following nodes.
    x = np.roll(x,[0,97337,211019][i-1])
    f = np.fft.rfftfreq(len(x),1/dsp.FS)*(fc/dsp.BASE if tonal else 1.)
    hz,air,structure = transfer
    delta = np.interp(f,hz,air if tonal else structure)
    # Smooth, provisional passenger-to-cockpit tilt. The differential curve
    # already includes the centre S-duct and early room response.
    delta += np.interp(f,[0,400,1200,2400,5000,11000],[0,0,-1,-2,-3,-5])
    # Keep sub-380 Hz structural rumble strictly on body (avoids double-counting
    # low-frequency boom in tone and preserves E2 S-duct whine attenuation >= 400 Hz).
    hpf = 1.0/np.sqrt(1.0+(380.0/np.maximum(f,1e-3))**8) if tonal else 1.0
    ir = np.fft.rfft(tail,len(x))
    response = np.interp(f,np.fft.rfftfreq(len(x),1/dsp.FS),ir,right=0)
    y = np.fft.irfft(np.fft.rfft(x)*10**(delta/20)*hpf*response,n=len(x))
    scale = .74/np.max(abs(y))
    pcm = np.clip(np.rint(y*scale*32768),-32768,32767).astype('<i2')
    assert np.isfinite(y).all() and abs(y[0]-y[-1])<7*np.std(np.diff(y))
    peak_dbfs = float(db(np.max(np.abs(pcm.astype(float)))/32768.0))
    assert peak_dbfs <= -2.0, f'Peak exceeds -2 dBFS: {peak_dbfs:.2f}'
    return pcm,float(-db(scale))


def add_n1(params,i):
    name = f'SIMVAR_TURB_ENG_N1_{i}'
    param = ET.SubElement(params,'GameParameter',Name=name,ID=b.guid_seq(0xA200,i))
    ET.SubElement(param,'Comment').text = f'TURB ENG N1:{i} Percent, ACCEL-02'
    props = ET.SubElement(param,'PropertyList')
    for key,value in [('FilterTimeDown',DOWN),('FilterTimeUp',UP),('InitialValue',0),
                      ('Max',120),('Min',0),('RTPCRamping',2)]:
        ET.SubElement(props,'Property',Name=key,Value=str(value),
                      Type='int16' if key=='RTPCRamping' else 'Real64')
    return name,param.get('ID')


def update_mediaid(path,removed_wobjs,new_entries):
    tree = ET.parse(path)
    root = tree.getroot()
    sfx_langs = [el for el in root.findall('.//MediaIDs/Language')
                 if el.get('ID')=='393239870' and el.get('Name')=='SFX']
    assert len(sfx_langs)==1, f'Expected 1 SFX Language block, got {len(sfx_langs)}'
    sfx = sfx_langs[0]
    removed_files = 0
    for f_el in list(sfx.findall('File')):
        for wo in list(f_el.findall('WObject')):
            if wo.get('ID') in removed_wobjs:
                f_el.remove(wo)
        if not f_el.findall('WObject'):
            sfx.remove(f_el)
            removed_files += 1
    assert removed_files == 61 - V4_KEPT_MEDIA, f'Expected {61-V4_KEPT_MEDIA} removed media files, got {removed_files}'
    for fname,source_id,mid in new_entries:
        f_el = ET.SubElement(sfx,'File',Name=fname)
        wo = ET.SubElement(f_el,'WObject',ID=source_id)
        ET.SubElement(wo,'MediaID',ID=str(mid))
    assert len(sfx.findall('File')) == COUNT, f'Expected {COUNT} SFX files in FlightSim.mediaid, got {len(sfx.findall("File"))}'
    ET.indent(root,space='  ')
    tree.write(path,encoding='utf-8',xml_declaration=True)


def author(dst,mp3):
    am = ET.parse(dst/AM).getroot()
    gp = ET.parse(dst/GP).getroot()
    params = gp.find('.//ChildrenList')
    text = (active/'Stage/sound.xml').read_bytes()
    ids = set((dst/'structureIDs.txt').read_text().split()+(dst/'mediaIDs.txt').read_text().split())
    ids.update(x.get('ShortID') for x in am.iter())
    alloc = b.IdAllocator(ids)
    alloc.next_short = 106000001
    media = (dst/'FlightSim.mediaid').read_bytes()
    ids.update(x.get('ID') for x in ET.fromstring(media).iter('MediaID'))
    new_media_entries = []
    removed_legacy_sounds = []
    removed_wobjs = set()
    spectra = dict(zip(dsp.NODES,dsp.analyze(dsp.decode(mp3))))
    with (dsp.OUT/'relative.csv').open() as stream:
        rows = list(csv.DictReader(stream))
    sr,tail = wavfile.read(dsp.OUT/'BI-tail-only.wav')
    assert sr==dsp.FS and abs(np.linalg.norm(tail)-10**(-25/20))<1e-6
    tail = tail.astype(float)
    tail[0] += 1
    records = []
    for i in [1,2,3]:
        group = am.find(f".//BlendContainer[@Name='d30_e{i}_inside_continuous']")
        rem_names, rem_ids = strip_legacy_high(group,i)
        removed_legacy_sounds.extend(rem_names)
        removed_wobjs.update(rem_ids)
        bridge_idle(group,i)
        n1 = add_n1(params,i)
        n2name = f'SIMVAR_TURB_ENG_N2_{i}'
        n2 = n2name,params.find(f"GameParameter[@Name='{n2name}']").get('ID')
        marker = f'WwiseEvent="e{i}_inside_continuous"'.encode()
        assert text.count(marker)==1
        at = text.index(b'<WwiseRTPC SimVar="TURB ENG N2"',text.index(marker))
        end = text.index(b'/>',at)+2
        eol = b'\r\n' if b'\r\n' in text[:at] else b'\n'
        text = text[:end]+eol+b'      '+text[at:end].replace(b'N2',b'N1')+text[end:]
        rng = np.random.default_rng(202612150+i)
        transfer = np.array([[float(r[k]) for k in ('Hz','air_with_duct_and_room_dB',
                             'structure_with_room_dB')] for r in rows
                             if r['seat']=='Flight_Engineer' and int(r['engine'])==i]).T
        pairs = {fc:(dsp.periodic(hz,body,rng,False),dsp.periodic(hz,tone,rng,True))
                 for fc,(hz,body,tone) in spectra.items() if fc in BODY_HZ or fc in TONE_HZ}
        for tonal,anchors,knots in [(False,BODY_HZ,BODY_N2),(True,TONE_HZ,TONE_N1)]:
            for j,fc in enumerate(anchors):
                name = f'e{i}_in_accel_{"tone" if tonal else "body"}_{fc}'
                pcm,restore = mono_loop(pairs[fc],i,fc,tonal,transfer,tail)
                path = dst/ORIG/(name+'.wav')
                wavfile.write(path,dsp.FS,pcm)
                # Verify written WAV format & peak ceiling
                sr_chk,chk = wavfile.read(path)
                assert sr_chk==dsp.FS and chk.ndim==1 and chk.dtype==np.dtype('<i2')
                assert np.array_equal(chk,pcm)
                # Base IDLE_BASE_DB plus existing int_G (-2.4 at idle) matches
                # approved Long2x idle; growth curves add realistic takeoff dynamics.
                base = restore+IDLE_BASE_DB
                if tonal:
                    x = np.unique(np.r_[0,np.arange(20,101,.5),knots,110,120].round(4))
                    gain = weights(x,knots,j,True)
                    vol = np.where(gain<=1e-10,-200.0,np.maximum(-200.0,db(gain)+tone_growth_db(x)))
                    pitch = 1200*np.log2(frequency(x)/dsp.BASE)
                    gate = np.unique(np.r_[0,60.6,60.62,60.65,60.7,np.arange(60.8,68.0,.2),68.0,120.0].round(4))
                    gate_db = np.where(gate<=60.6,-200.0,np.maximum(-200.0,db(np.sin(fade(gate)))))
                    specs = [('Volume',*n1,points(x,vol)),
                             ('Pitch',*n1,points(x,pitch)),
                             ('Volume',*n2,points(gate,gate_db))]
                else:
                    x = np.unique(np.r_[0,60.6,60.62,60.65,60.7,np.arange(60.8,68.0,.2),
                                        np.arange(68.0,101.0,.5),knots,110,120].round(4))
                    gain = weights(x,knots,j,False)*np.sin(fade(x))
                    vol = np.where((x<=60.6)|(gain<=1e-10),-200.0,
                                   np.maximum(-200.0,db(gain)+body_growth_db(x)))
                    specs = [('Volume',*n2,points(x,vol))]
                prefix = 0xA210+len(records)
                source_id = b.guid_seq(prefix,2)
                sound = b.make_sound_element(alloc,name,path.name,b.guid_seq(prefix,1),
                          alloc.alloc_short_id(),source_id,base,
                          b.BUS_JETWHINE if tonal else b.BUS_COMBUSTION,True,
                          specs,prefix,override_positioning=False,override_conversion=False)
                group.find('ChildrenList').append(sound)
                mid = alloc.alloc_short_id()
                new_media_entries.append((path.name,source_id,mid))
                records.append(dict(name=name,media_id=int(mid),sha256=p.sha(path),
                                    peak_dbfs=round(float(db(np.max(np.abs(pcm.astype(float)))/32768.0)),3),
                                    rms_dbfs=round(float(db(np.sqrt(np.mean((pcm.astype(float)/32768.0)**2)))),3)))
        del pairs
    assert len(records)==ADDED_MEDIA
    update_mediaid(dst/'FlightSim.mediaid',removed_wobjs,new_media_entries)
    b.write_wwise_xml(dst/AM,am)
    b.write_wwise_xml(dst/GP,gp)
    (dst/'Stage').mkdir()
    (dst/'Stage/sound.xml').write_bytes(text)
    meta_doc = dict(
        source=dsp.REF,
        bank_media_count=COUNT,
        preserved_v4_media_count=V4_KEPT_MEDIA,
        removed_legacy_media_count=61-V4_KEPT_MEDIA,
        added_media_count=ADDED_MEDIA,
        filter_time_up=UP,
        filter_time_down=DOWN,
        idle_base_db=IDLE_BASE_DB,
        body_growth_db=BODY_GROWTH_DB,
        tone_growth_db=TONE_GROWTH_DB,
        removed_legacy_sounds=removed_legacy_sounds,
        media=records,
    )
    (dst/'ACCEL-02.json').write_text(json.dumps(meta_doc,indent=2))
    return records


def build(mp3,out,force=False):
    p.guard(active,V4)
    out = out.resolve()
    forbidden_roots = [active.resolve(), (p.root/'Long2x-Rollback').resolve(),
                       (p.root/'Tu154M-v0.5.5-Full').resolve()]
    for fr in forbidden_roots:
        if out == fr or out.is_relative_to(fr):
            raise ValueError(f'Refusing to write inside protected path: {out}')
    if out.exists():
        if not force:
            raise FileExistsError(out)
        shutil.rmtree(out)
    with tempfile.TemporaryDirectory(dir=p.root) as td:
        dst = Path(td)/active.name
        shutil.copytree(active,dst,ignore=shutil.ignore_patterns('.cache*','*.prof','*.wsettings',
            '*.validationcache','GeneratedPCK','GeneratedSoundBanks','Stage','Stage.json'))
        records = author(dst,mp3)
        xml = ET.parse(active/META)
        b.EXPECTED_EVENTS = [e.get('Name') for e in xml.findall('.//Events/Event')]
        b.EXPECTED_GPS = [e.get('Name') for e in xml.findall('.//GameParameters/GameParameter')]
        b.EXPECTED_GPS += [f'SIMVAR_TURB_ENG_N1_{i}' for i in (1,2,3)]
        b.WWISE_PROJECT = dst
        bank = b.generate_bank_and_pck(COUNT)
        new_ids = {f.findtext('ShortName'):int(f.get('Id')) for f in ET.parse(dst/META).findall('.//Media/File')}
        assert len(new_ids)==COUNT
        for r in records:
            assert new_ids[r['name']+'.wav']==r['media_id']
        shutil.copyfile(bank,dst/'Stage'/p.pck)
        hashes = {name:p.sha(dst/'Stage'/name) for name in ('sound.xml',p.pck)}
        (dst/'Stage.json').write_text(json.dumps(hashes,indent=2))
        files = [AM,GP,META,'FlightSim.mediaid','Stage.json','ACCEL-02.json','Stage/sound.xml',
                 'Stage/'+p.pck]+[ORIG/(r['name']+'.wav') for r in records]
        for f in files:
            (out/f).parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(dst/f,out/f)
        print('ACCEL-02',COUNT,hashes)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mp3',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--force',action='store_true',help='Overwrite existing output directory')
    args = parser.parse_args()
    build(args.mp3,args.out,force=args.force)
