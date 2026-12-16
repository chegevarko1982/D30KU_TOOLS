"""Reproducible source overlay for the next GSH bank. No package or bank generation."""
import copy
import csv
import hashlib
import json
import re
import shutil
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

import panel06_rpn as panel
from cal03 import adjust as balance_cockpit
from tablet01_volume import FIXED

ROOT = Path(__file__).resolve().parent
BASE = ROOT / 'Wwise03-GSH01'
WORK = ROOT / '.astra/elec05'
MAP = ROOT / '.astra/panel06/map.csv'
UNIT = 'AIRCRAFTS/AIRCRAFT_WWISEDATA/AIRCRAFT_PLAYER/D30KU_Tu154M.wwu'
AM = Path('Actor-Mixer Hierarchy') / UNIT
EV = Path('Events') / UNIT
ATT = Path('Attenuations/D30KU_Tu154M.wwu')
XML = Path('Stage/sound.xml')
MODEL = Path('TU154M_2024_ext.xml')
PRE = {
    AM: 'bb86f5e25e0393baeda510846f150c6b2335377c252952f8d75a4465608b9aaf',
    EV: '5e7d9491fc5d91ca0b4cae344ca9d7e490ee7c65e4e3f6740f2515f11976c746',
    ATT: '36b59fc4fb1b0ebd197cdd6fed219cab46e2cf67eff361d15d4addcb30e40a0c',
    XML: FIXED,
    MODEL: 'cfe797b929a73d8d190731e46a0b156ac76bc46ba271f256f3be9d78c74a5d8b',
}
PREFIX = 'Play_D30KU_Tu154M_'
CLICK = 'elec03_bat_click'
# Each pair shares one junction box. Model coordinates are estimates in metres.
POS = {1:(1.1,-0.85,-11.4), 2:(1.1,-0.85,-11.4), 3:(0,-0.95,19.1), 4:(0,-0.95,19.1)}
EVENT = {i: CLICK if i == 3 else f'elec05_bat_{i}' for i in POS}
GAIN = [(0,0),(1.6,0),(1.8,-0.25),(2.2,-2.35),(3,-4.5),(5,-9),
        (10,-13),(20,-16),(30,-19),(34,-21),(42,-48),(48,-200)]
# Direct 0/1 toggle writers in the native interior XML. Excludes guards,
# selectors, dedicated ARK controls and the 147 existing metal/metal2 inputs.
EXTRA = """
T154_lights_azs_panel_flood_set
T154_lights_cabinl_flood_set
T154_lights_cargo_light_1_set
T154_lights_cargo_light_2_set
T154_lights_day_night_set
T154_lights_gear_nacelle_light_set
T154_lights_landing_ext_set_L
T154_lights_landing_ext_set_R
T154_lights_landing_light_off
T154_lights_light_signal_set
T154_lights_nav_lights_set
T154_lights_strobe_set
T154_lights_tail_light_set
T154_lights_wing_light_left_set
T154_lights_wing_light_right_set
T154_switchers_ZK_select
T154_switchers_airbleed_ground_cond_on
T154_switchers_airbleed_skv_faster_work
T154_switchers_console_absu_zpu_sel
T154_switchers_console_buster_on_1
T154_switchers_console_buster_on_2
T154_switchers_console_buster_on_3
T154_switchers_console_nvu_calc_on
T154_switchers_console_nvu_corr_on
T154_switchers_console_nvu_power_on
T154_switchers_console_rls_on
T154_switchers_eng_apu_gen_on
T154_switchers_eng_bat1_on
T154_switchers_eng_bat2_on
T154_switchers_eng_bat3_on
T154_switchers_eng_bat4_on
T154_switchers_eng_bus27_connect
T154_switchers_eng_bus27_vu1
T154_switchers_eng_bus27_vu2
T154_switchers_eng_bus36_tr_left_to_right
T154_switchers_eng_bus36_tr_right_to_left
T154_switchers_eng_emerg_gen_on_1
T154_switchers_eng_emerg_gen_on_2
T154_switchers_eng_emerg_gen_on_3
T154_switchers_eng_emerg_inv115
T154_switchers_eng_fuel_buzzer
T154_switchers_eng_galley_heat
T154_switchers_eng_gauges_on_1
T154_switchers_eng_gauges_on_2
T154_switchers_eng_gauges_on_3
T154_switchers_eng_gear_fan
T154_switchers_eng_gen_1_on
T154_switchers_eng_gen_2_on
T154_switchers_eng_gen_3_on
T154_switchers_eng_gpu_on
T154_switchers_eng_lavatory_heat
T154_switchers_eng_pts250_mode
T154_switchers_eng_pts250_on
T154_switchers_eng_pts250_sel
T154_switchers_eng_srd_buzzer
T154_switchers_eng_tail_temp_heat
T154_switchers_eng_vibro_sel_1
T154_switchers_eng_vibro_sel_2
T154_switchers_eng_vibro_sel_3
T154_switchers_eng_water_compressor_1
T154_switchers_eng_water_compressor_2
T154_switchers_eng_water_meter
T154_switchers_eng_wing_light
T154_switchers_flaps_sel
T154_switchers_gears_ext_3GS
T154_switchers_gears_retr_lock
T154_switchers_hydro_connect2to1
T154_switchers_hydro_pump_2
T154_switchers_hydro_pump_3
T154_switchers_nav_1_man_auto
T154_switchers_nav_1_mile_km
T154_switchers_nav_1_mode
T154_switchers_nav_2_man_auto
T154_switchers_nav_2_mile_km
T154_switchers_nav_2_mode
T154_switchers_nav_select
T154_switchers_nosewheel_turn_enable
T154_switchers_nosewheel_turn_sel
T154_switchers_ovhd_sign_belts
T154_switchers_ovhd_sign_exit
T154_switchers_ovhd_sign_nosmoke
T154_switchers_ovhd_sp50_dme_rsbn
T154_switchers_ovhd_sp50_night_day
T154_switchers_ovhd_vent_1
T154_switchers_slat_man
T154_switchers_spu_2_power
T154_switchers_spu_3_power
""".split()


def sha(b):
    return hashlib.sha256(b).hexdigest()


def rows():
    assert sha(MAP.read_bytes()) == '327bcc05048c16fb5464bc36b508ebdcae7d07dcdccfdbb871b948d9991651bc'
    with MAP.open(encoding='utf-8-sig') as f:
        return [r for r in csv.DictReader(f) if r['family'] in panel.FAMILIES]


def battery_code():
    lines = ['(E:SIMULATION TIME, seconds) sp0',
             '(L:T154_HOST_READY, bool) (L:T154SND_master_cut, bool) ! and if{',
             'l0 (L:D30KU_E05_TIME, number) - sp1',
             '(L:D30KU_E05_ACTIVE, number) l1 0 >= and l1 0.5 <= and sp2']
    for i in POS:
        prev = f'D30KU_E05_PREV_{i}'
        counter = f'D30KU_E05_BAT_{i}'
        lines += [f'(L:T154_switchers_eng_bat{i}_on, number) 1 == sp3',
                  f'l2 l3 and (L:{prev}, number) ! and if{{ {panel._increment(counter)} }}',
                  f'l3 (>L:{prev}, number)']
    return '\n'.join(lines + ['l0 (>L:D30KU_E05_TIME, number) 1 (>L:D30KU_E05_ACTIVE, number)',
                             '} els{ 0 (>L:D30KU_E05_ACTIVE, number) }'])


def cabin_code(routes):
    """Keep native dispatch, recovering unconsumed toggle edges across the cockpit."""
    code = panel._code(routes)
    sample, recover, prime = [], [], []
    prefix = panel.PREFIX
    clear = panel.EDGE_INVALID
    def insert(marker, lines):
        nonlocal code
        assert code.count(marker) == 1
        code = code.replace(marker, '\n'.join(lines+[marker]))

    # A native clock can precede its switch update. Only unmatched fallback
    # pulses may consume one following edge. Never borrow a positioned click.
    recent = {}
    for family in ('metal','metal2'):
        late = f'D30KU_CAB_EARLY_{family.upper()}'
        recent[family] = late
        prime.append(f'{clear} (>L:{late}, number)')
        pulse = panel._increment(panel.fallback(family))
        assert code.count(pulse)==1
        code = code.replace(pulse, pulse + f'\nl{panel.COUNT[family]} 0 == if{{ l0 (>L:{late}, number) }}')

    def consume(stamp, family, condition=''):
        late = recent[family]
        return (f'(L:{stamp}, number) l0 == l0 (L:{late}, number) - {panel.EDGE_WINDOW} <= and '
                f'{condition}if{{ {clear} (>L:{stamp}, number) {clear} (>L:{late}, number) }}')

    # Do not scan every expiry timer at 60 Hz while the panels are idle.
    deadline = 'D30KU_CAB_UNTIL'
    prime.append(f'{clear} (>L:{deadline}, number)')
    recover.append(f'(L:{prefix}_TIME, number) (L:{deadline}, number) <= if{{')
    for i,(name,choices) in enumerate(panel._route_map(routes),1):
        if not choices.keys() <= recent.keys():
            continue
        stamp = f'{prefix}_EDGE_{i}'
        mode = f'{prefix}_MODE_{i}'
        # A late native tick still wins on the first frame past the deadline.
        original = f'l0 (L:{stamp}, number) - {panel.EDGE_WINDOW} <='
        # A family dispatch produces only one sound. Leave any further changes
        # pending for a subsequent clock or recovery, rather than clearing all.
        original_collect = '\n'.join(panel._collect(i,choices,stamp,mode))
        adjusted = original_collect.replace(original, f'(L:{prefix}_TIME, number) (L:{stamp}, number) - {panel.EDGE_WINDOW} <=')
        limited = adjusted
        for family,kind in choices.items():
            cond = panel._condition(family,kind,mode)
            limited = limited.replace(cond,cond+f' l{panel.COUNT[family]} 0 == and')
        assert code.count(original_collect)==1 and limited!=adjusted
        code = code.replace(original_collect,limited)
        after = [f'l0 {panel.EDGE_WINDOW} + (>L:{deadline}, number)']
        for family,kind in choices.items():
            condition = f'(L:{mode}, number) {kind} == and ' if kind else ''
            after.append(consume(stamp,family,condition))
        clicks = []
        for family,kind in choices.items():
            target = panel.output(dict(lvar=name,family=family))
            click = panel._increment(target)
            if kind:
                click = f'(L:{mode}, number) {kind} == if{{ {click} }}'
            clicks.append(click)
        # A fast reversal must not erase the still-pending first movement.
        capture = panel._capture(name,stamp,f'{prefix}_RAW_{i}',mode,any(choices.values()))
        original_capture = '\n'.join(capture)
        assert code.count(original_capture)==1
        capture[2:2] = [f'(L:{stamp}, number) {clear} != if{{',*clicks,'}']
        capture[-1:-1] = after
        code = code.replace(original_capture,'\n'.join(capture))
        recover += [f'(L:{stamp}, number) {clear} != l0 (L:{stamp}, number) - {panel.EDGE_WINDOW} > and if{{',
                    *clicks,f'{clear} (>L:{stamp}, number)', '}']
    recover.append('}')
    # Direct binary writers without a positioned event share a single pending
    # queue. Only a genuinely unmatched clock may acknowledge an extra toggle.
    pending = 'D30KU_CAB_PENDING'
    since = 'D30KU_CAB_SINCE'
    plastic = 'D30KU_CAB_LAST_PLASTIC'
    pulse = 'D30KU_CAB_EARLY_PLASTIC'
    prime += [f'0 (>L:{pending}, number) {clear} (>L:{pulse}, number)',
              f'(L:T154SND_clk_plastic, number) (>L:{plastic}, number)']
    sample += ['0 sp19',f'(L:T154SND_clk_plastic, number) s4 (L:{plastic}, number) != if{{ l0 (>L:{pulse}, number) l4 (>L:{plastic}, number) }}']
    for i,name in enumerate(EXTRA):
        prev = f'D30KU_CAB_RAW_{i}'
        prime.append(f'(L:{name}, number) (>L:{prev}, number)')
        sample.append(f'(L:{name}, number) s4 (L:{prev}, number) != if{{ l19 1 + sp19 l4 (>L:{prev}, number) }}')
    recover += [f'(L:{pending}, number) sp20',
                f'l19 0 > l20 0 == and if{{ l0 (>L:{since}, number) }}',
                'l20 l19 + sp20']
    for late in [*recent.values(),pulse]:
        recover.append(f'l20 0 > l0 (L:{late}, number) - {panel.EDGE_WINDOW} <= and if{{ l20 1 - sp20 {clear} (>L:{late}, number) }}')
    recover += [f'l20 0 > l0 (L:{since}, number) - {panel.EDGE_WINDOW} > and if{{',
                panel._increment(panel.fallback('metal')),
                f'l20 1 - sp20 l0 (>L:{since}, number) }}',
                f'l20 (>L:{pending}, number)']
    insert('l1 0 != l2 0 != or l3 0 != or if{',sample)
    insert('} els{\n'+panel._read(panel._route_map(routes)[0][0])+' '+panel._write(prefix+'_RAW_1'),recover)
    insert('1 '+panel._write(prefix+'_ACTIVE','bool'),prime)
    return code


def model(raw):
    routes = rows()
    def encode(s):
        return escape(s).replace('\n','\r\n').encode()
    before = encode(panel._code(routes))
    assert raw.count(before)==1
    patch = b'<Component ID="D30KU_ELEC05"><UseTemplate Name="ASOBO_GT_Update"><FREQUENCY>60</FREQUENCY><UPDATE_CODE>'
    patch += encode(battery_code()) + b'</UPDATE_CODE></UseTemplate></Component>\r\n'
    assert raw.count(b'</Behaviors>')==1
    return raw.replace(before,encode(cabin_code(routes))).replace(b'</Behaviors>',patch+b'</Behaviors>')


def stage(raw):
    block, = re.findall(rb'    <Sound [^>]+LocalVar="T154SND_bat_click".*?</Sound>', raw, re.S)
    items = []
    for i,(x,y,z) in POS.items():
        s = block.replace(CLICK.encode(),EVENT[i].encode()).replace(b'T154SND_bat_click',f'D30KU_E05_BAT_{i}'.encode())
        items.append(s.replace(b'PositionX="0" PositionY="-0.6" PositionZ="18.0"',
                               f'PositionX="{x}" PositionY="{y}" PositionZ="{z}"'.encode()))
    return raw.replace(block,b'\r\n'.join(items))


def guid(name):
    return '{'+str(uuid.uuid5(uuid.NAMESPACE_URL,'D30KU/elec05/'+name)).upper()+'}'


def append(raw, nodes):
    end = b'\t\t\t</ChildrenList>\r\n\t\t</WorkUnit>'
    assert raw.count(end)==1
    data = b''
    for node in nodes:
        ET.indent(node,space='\t',level=4)
        data += b'\t'*4 + ET.tostring(node,encoding='utf-8').rstrip().replace(b'\n',b'\r\n')+b'\r\n'
    return raw.replace(end,data+end)


def generated():
    raw = {k:(BASE/k).read_bytes() for k in PRE}
    assert {k:sha(v) for k,v in raw.items()}==PRE
    raw[MODEL] = model(raw[MODEL])
    raw[XML] = stage(raw[XML])
    template = ET.fromstring(raw[EV]).find(f".//Event[@Name='{PREFIX+CLICK}']")
    events = []
    for i in (1,2,4):
        event = copy.deepcopy(template)
        event.attrib.update(Name=PREFIX+EVENT[i], ID=guid(EVENT[i]))
        event.find('.//Action').attrib.update(ID=guid('action'+str(i)),ShortID=str(159050000+i))
        events.append(event)
    raw[EV] = append(raw[EV],events)
    att = ET.fromstring(raw[ATT]).find(".//Attenuation[@Name='e04_floor']")
    ref = f'Name="e04_floor" ID="{att.get("ID")}"'.encode()
    att.attrib.update(Name='e05_battery',ID=guid('attenuation'),ShortID='159050010')
    att.find("./PropertyList/Property[@Name='RadiusMax']").set('Value','48')
    for key,points in [('VolumeDry',GAIN),('Spread',[(0,51),(48,51)])]:
        curve = att.find(f".//Curve[@Name='{key}']")
        curve.set('ID',guid(key))
        pl = curve.find('PointList')
        pl.clear()
        for i,(x,y) in enumerate(points):
            pt = ET.SubElement(pl,'Point')
            for tag,v in [('XPos',x),('YPos',y),('Flags',5 if not i else 37 if i==len(points)-1 else 0),('SegmentShape','Linear')]:
                ET.SubElement(pt,tag).text=str(v)
    raw[ATT] = append(raw[ATT],[att])
    a = raw[AM].index(b'<Sound Name="elec03_bat_click"')
    b = raw[AM].index(b'</Sound>',a)
    clip = raw[AM][a:b]
    assert clip.count(ref)==1
    raw[AM] = raw[AM][:a]+clip.replace(ref,f'Name="e05_battery" ID="{guid("attenuation")}"'.encode())+raw[AM][b:]
    raw[ATT] = balance_cockpit(raw[ATT],raw[AM])
    for data in raw.values():
        ET.fromstring(data)
    return raw


def author(p):
    """Apply to a fresh copy only. No changes to CAL-02, GSH-01 or shared floor attenuation."""
    assert __debug__ and p.resolve().is_relative_to(ROOT/'.astra')
    raw = generated()
    assert all((p/k).resolve().is_relative_to(p.resolve()) and sha((p/k).read_bytes())==PRE[k] for k in PRE)
    for k,data in raw.items():
        (p/k).write_bytes(data)
    return {k.as_posix():sha(v) for k,v in raw.items()}


def verify(p):
    raw = generated()
    assert all((p/k).read_bytes()==v for k,v in raw.items())
    stage,events,actors,att = [ET.fromstring(raw[k]) for k in (XML,EV,AM,ATT)]
    snd, = actors.findall(f".//Sound[@Name='{CLICK}']")
    assert snd.find(".//Reference[@Name='Attenuation']/ObjectRef").get('ID')==guid('attenuation')
    assert att.find(".//Attenuation[@Name='e05_battery']").get('ID')==guid('attenuation')
    assert len(list(events.iter('Event')))==287
    for i,name in EVENT.items():
        event, = events.findall(f".//Event[@Name='{PREFIX+name}']")
        assert event.find(".//Reference[@Name='Target']/ObjectRef").get('ID')==snd.get('ID')
        sound, = stage.findall(f".//Sound[@WwiseEvent='{name}']")
        assert sound.get('LocalVar')==f'D30KU_E05_BAT_{i}'
    return {k.as_posix():sha(v) for k,v in raw.items()}


if __name__=='__main__':
    from gsh01_author import listing, verifyconsole
    target=WORK/'author'
    assert __debug__ and ROOT==Path.cwd()
    if not target.exists():
        shutil.copytree(BASE,target,ignore=shutil.ignore_patterns(
            '.cache*','*.validationcache','*.prof','*.wsettings','GeneratedPCK','GeneratedSoundBanks'))
        author(target)
    hashes=verify(target)
    assert listing(target)==listing(BASE)|{str(Path(k)):v for k,v in hashes.items()}
    assert verifyconsole(BASE)==verifyconsole(target)
    (WORK/'verified.json').write_text(json.dumps(hashes,indent=2))
    print('PASS 4 battery events, 287 total, 5 changed source files, no new Wwise diagnostics')
