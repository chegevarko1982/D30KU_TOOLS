"""ELEC-06. Route RC-40 overhead and flight engineer switches directly from their physical state."""
from pathlib import Path
import xml.etree.ElementTree as ET
import elec05 as e

WORK=e.ROOT/'.astra/elec06'
COMMON=Path('SimObjects/Airplanes/TU154M_NATIVE/common')
AIRCRAFT=Path('F:/MSFS2024_ADDONS/tu154m-fs-native')/COMMON
MODEL=AIRCRAFT/'model/TU154M_2024_interior.xml'
BASE=e.ROOT/'.astra/motor08/release/zz-tu154m-d30ku-sound-dev'/COMMON
XML=BASE/'sound/sound.xml'


def engineer(key):
    return key.startswith(('T154_switchers_eng_','T154_switchers_airbleed_',
                           'T154_switchers_fuel_','T154_switchers_hydro_',
                           'T154X_sim_custom_b2_azs_fireext'))

def engineer_routes(commands):
    direct={}
    for row in e.rows():
        k=row['lvar']
        if not engineer(k) or row['family']!='metal' or int(row['mode']): continue
        codes=[s for s in commands if f'(>L:{k}, number)' in s]
        assert len(codes)==(3 if k.endswith('_starter_eng_select') else 1),k
        for code in codes:
            assert any(f'(L:{k}, number) {i} == if{{ {j} }} els{{ {i} }} (>L:{k}, number)' in code
                       for i,j in [(0,1),(1,0),(-1,0),(0,-1),(1,2),(2,0),(3,0)]),k
        direct[e.panel.output(row)]=k
    assert len(direct)==60
    return direct

def model(data):
    '''Keep the original native-clock consumers. Give the 42 shared inputs
    a separate physical edge count and replay them without the 35 ms timeout.'''
    from xml.sax.saxutils import escape
    import re
    legacy=e.cabin_code(e.rows())
    code=legacy
    def replace(old,new):
        nonlocal code
        assert code.count(old)==1,old
        code=code.replace(old,new)
    # RC-40's electrical clock counts a sum, which loses opposing edges.
    files=(e.ROOT/'.astra/gsh02/rc40/native/src/sys/electric').glob('*.cpp')
    group,=[s for f in files for s in re.findall(r'static const D kSw\[\] = \{(.*?)\};',f.read_text('utf-8-sig'),re.S)]
    electric={'T154_'+k for k in re.findall(r'D_(switchers_\w+)',group)}
    keys={i:k for i,k in enumerate(e.EXTRA) if engineer(k)}
    assert len(keys)==42 and len(electric)==18 and electric<=set(keys.values())
    clear=e.panel.EDGE_INVALID
    window=e.panel.EDGE_WINDOW
    # r21: physical edges, r22: expected electrical pulse, r23: consumed
    # pulse, r24: pending mechanical clicks, r25: shared output busy.
    replace('0 sp19','0 sp19 0 sp21 0 sp22 0 sp23 0 sp25')
    for i,k in keys.items():
        prev=f'D30KU_CAB_RAW_{i}'
        old=f'(L:{k}, number) s4 (L:{prev}, number) != if{{ l19 1 + sp19 l4 (>L:{prev}, number) }}'
        new='l21 1 + sp21'+(' 1 sp22' if k in electric else '')
        replace(old,old.replace('l19 1 + sp19',new))
    pulse=e.panel._increment(e.panel.fallback('metal'))
    early='D30KU_CAB_EARLY_METAL'
    until='D30KU_FE_EXPECT_UNTIL'
    pending='D30KU_FE_QUEUE'
    original=pulse+f'\nl8 0 == if{{ l0 (>L:{early}, number) }}'
    replace(original,'\n'.join([
        f'l8 0 == l21 0 == and l0 (L:{until}, number) <= and if{{',
        f'{clear} (>L:{until}, number)',
        '} els{',original,'1 sp25','}']))
    # A pulse already played for this switch covers exactly one edge.
    lines=[f'(L:{pending}, number) sp24']
    for clock in (early,'D30KU_CAB_EARLY_METAL2','D30KU_CAB_EARLY_PLASTIC'):
        lines.append(f'l21 0 > l0 (L:{clock}, number) - {window} <= and if{{ l21 1 - sp21 {clear} (>L:{clock}, number) 1 sp23 }}')
    lines.extend([
        f'l22 l23 ! and if{{ l0 {window} + (>L:{until}, number) }}',
        'l24 l21 + sp24',
        'l24 0 > l25 ! and if{',pulse,'l24 1 - sp24','}',
        f'l24 (>L:{pending}, number)'])
    # Run after the original non-engineer queue, retaining one output per tick.
    last='l20 (>L:D30KU_CAB_PENDING, number)'
    replace(pulse+'\nl20 1 - sp20',pulse+'\n1 sp25 l20 1 - sp20')
    # Consume matched pulses before other queued controls can borrow them.
    begin='(L:D30KU_CAB_PENDING, number) sp20'
    replace(begin,'\n'.join(lines[:4]+[begin]))
    replace(last,'\n'.join([last]+lines[4:]))
    prime='0 (>L:D30KU_CAB_PENDING, number) '+clear+' (>L:D30KU_CAB_EARLY_PLASTIC, number)'
    init=[f'0 (>L:{pending}, number) {clear} (>L:{until}, number)']
    for name in sorted({e.panel.fallback('metal')}|{e.panel.output(r) for r in e.rows()
            if engineer(r['lvar']) and (r['family']=='metal2' or int(r['mode']))}):
        init.append(f'(L:{name}, number) (>L:{name}, number)')
    replace(prime,'\n'.join(init+[prime]))
    encode=lambda s:escape(s).replace('\n','\r\n').encode()
    assert data.count(encode(legacy))==1
    out=data.replace(encode(legacy),encode(code))
    ET.fromstring(out)
    return out

def author_model(src):
    original=(BASE/'model'/e.MODEL).read_bytes()
    assert src.read_bytes()==original
    raw=model(original)
    f=WORK/'TU154M_2024_ext.xml'
    if not f.exists():f.write_bytes(raw)
    assert f.read_bytes()==raw
    return f

def routes():
    assert e.sha(MODEL.read_bytes())=='db6915ea392550d81972edd6af7d43c50f0b746678341725f2d7ac45c357d614'
    native=ET.parse(MODEL)
    commands=[s.text for s in native.iter('IMDefault') if s.text and 'LeftSingle' in s.text]
    rows=[r for r in e.rows() if '_ovhd_' in r['lvar'] and r['family']=='metal' and int(r['mode'])==0]
    assert len(rows)==len({r['lvar'] for r in rows})==58
    out={}
    three=set()
    for row in rows:
        key=row['lvar']
        codes=[s for s in commands if f'(>L:{key}, number)' in s]
        assert len(codes) in (1,2),key
        if len(codes)==2:three.add(key.rsplit('ovhd_',1)[1])
        for code in codes:
            assert any(f'(L:{key}, number) {i} == if{{ {j} }} els{{ {i} }} (>L:{key}, number)' in code
                       for i,j in [(0,1),(1,0),(-1,0),(0,-1),(1,2)]),key
        out[e.panel.output(row)]=key
    assert three=={'nvu_calc_set','tks_mode','window_heat_1','window_heat_2','window_heat_3'}
    out.update(engineer_routes(commands))
    return out

def patch(raw):
    assert __debug__ and raw==XML.read_bytes()
    mapping=routes()
    # Leave the clock consumer in the model so that a matched native pulse
    # cannot be replayed as a generic panel click. Disconnect its sound output.
    xml=ET.fromstring(raw)
    for old,key in mapping.items():
        s,=xml.findall(f".//SimVarSounds/Sound[@LocalVar='{old}']")
        assert not xml.findall(f".//Sound[@LocalVar='{key}']")
        assert s.get('Continuous')=='false' and s.get('WwiseData')=='true'
        assert s.find("WwiseRTPC[@LocalVar='T154SND_master_cut']") is not None
        a=raw.index(f'LocalVar="{old}"'.encode())
        end=raw.index(b'>',a)+1
        gate=b'\r\n      <Requires LocalVar="T154_HOST_READY"><Range LowerBound="0.5" /></Requires>'
        raw=raw[:a]+raw[a:end].replace(old.encode(),key.encode())+gate+raw[end:]
    new=ET.fromstring(raw)
    for s in new.iter('Sound'):
        assert s.get('LocalVar') not in mapping
    for old,key in mapping.items():
        s,=new.findall(f".//Sound[@LocalVar='{key}']")
        assert s.find("Requires[@LocalVar='T154_HOST_READY']/Range").get('LowerBound')=='0.5'
        assert s.get('WwiseEvent')==xml.find(f".//Sound[@LocalVar='{old}']").get('WwiseEvent')
    return raw

def author(src):
    assert src.read_bytes()==XML.read_bytes()
    raw=patch(src.read_bytes())
    WORK.mkdir(exist_ok=True)
    file=WORK/'sound-fe.xml'
    if not file.exists():file.write_bytes(raw)
    assert file.read_bytes()==raw
    print('PASS 118 direct bindings',e.sha(raw)[:12])
    return file

if __name__=='__main__':
    author(XML)
    author_model(BASE/'model'/e.MODEL)
