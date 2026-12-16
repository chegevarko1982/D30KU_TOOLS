"""Offline CAP-07 C routing candidate. Never writes to the simulator or SDK."""
from xml.sax.saxutils import escape
import xml.etree.ElementTree as ET
import numpy as np
from scipy.io import wavfile
from door01_check import ROOT, META_REL, ORIG_REL, PCK_NAME, sha256_file
from window_check import unpack

BASE = ROOT / 'Wwise03-MOTOR06'
OUT = ROOT / '.astra/panel02'
MODEL = 'TU154M_2024_ext.xml'
CLK = 'T154SND_clk_cap'
P = 'D30KU_CAP_'
EVENTS = ('open_motion', 'open_stop', 'close_motion', 'close_stop')
# Paired raw writers and animation readers from the installed interior XML.
NAMES = """
buttons_console_absu_arrest_cap
switchers_airbleed_emerg_decompress_cap
switchers_airbleed_heat_close_cap
switchers_airbleed_psvp_left_on_cap
switchers_airbleed_psvp_right_on_cap
switchers_console_absu_smooth_on_cap
switchers_console_absu_speed_off_cap
switchers_console_absu_speed_prepare_cap
switchers_eng_fire_buzzer_cap
switchers_eng_gauges_on_1_cap
switchers_eng_gauges_on_2_cap
switchers_eng_gauges_on_3_cap
switchers_eng_hydro_circuit_auto_man_cap
switchers_eng_hydro_long_control_cap
switchers_eng_sard_disable_cap
switchers_fuel_fire_valve_1_cap
switchers_fuel_fire_valve_2_cap
switchers_fuel_fire_valve_3_cap
switchers_fuel_fuel_flow_on_cap
switchers_fuel_fuel_porc_cap
switchers_fuel_fuel_trans_cap
switchers_ovhd_bkk_contr_cap
switchers_ovhd_bkk_on_cap
switchers_ovhd_mgv_contr_cap
switchers_ovhd_pkp_left_cap
switchers_ovhd_pkp_right_cap
switchers_ovhd_sau_stu_cap
""".split()

# Additional XML candidates. Only the original 27 have a verified rows binding.
NAMES += """
buttons_ovhd_transponder_emerg_cap
switchers_console_emerg_elev_trimm_cap
controll_contr_force_cap
controll_stab_man_cap
switchers_gears_ext_3GS_cap
switchers_gears_retr_lock_cap
switchers_flaps_sel_cap
switchers_slat_man_cap
switchers_nosewheel_turn_cap
switchers_eng_hydro_trimm_rud_1_cap
switchers_eng_starter_cap
switchers_airbleed_skv_faster_work_cap_eng
switchers_airbleed_ground_cond_on_cap_eng
switchers_hydro_connect2to1_cap
switchers_eng_bus27_connect_cap
switchers_eng_pts250_on_cap
switchers_eng_pts250_mode_cap
switchers_eng_emerg_inv115_cap
switchers_eng_fuel_buzzer_cap
switchers_eng_srd_buzzer_cap
uns_nav_src_cap
lights_landing_light_off_cap
""".split()

def pair(name):
    return 'T154_'+name, 'T154X_swanim_tu154b2_custom_'+name


def tick(name):
    var = P+name.upper()
    return f'(L:{var}, number) 1 + (>L:{var}, number)'


LANDING = 'lights_landing_light_off_cap'


def match_pulses():
    # Two FIFO slots. Positive = command, negative = native pulse, 0 = free.
    # Tag denotes landing for commands or a single increment for pulses.
    shift = 'l9 sp8 l15 sp14 0 sp9 0 sp15'
    flush = f"l8 0 < if{{ {tick('legacy')} }} {shift}"
    expire = f"l8 0 != l13 l8 0 l8 - max - 0.08 > and if{{ {flush} }}"
    def push(value, tag):
        return f"""l8 0 == if{{ {value} sp8 {tag} sp14 }} els{{
            l9 0 != if{{ {flush} }}
            {value} sp9 {tag} sp15
        }}"""
    # Match ordinary commands first. A second adjacent +1 may be a duplicate
    # only after the landing cover itself has matched a single increment.
    command = f"""l7 0 > if{{
        l7 1 == l12 and sp16
        l8 0 < if{{
            l16 l14 and if{{ 0 l8 - sp17 }}
            {shift}
        }} els{{ {push('l13', 'l16')} }}
        l7 1 - sp7
    }}"""
    return f"""
(L:{P}QUEUE1, number) sp8 (L:{P}QUEUE2, number) sp9
(L:{P}TAG1, bool) sp14 (L:{P}TAG2, bool) sp15
(L:{P}EXTRA, number) sp17
l0 1 + sp13
l1 ! if{{ 0 sp8 0 sp9 0 sp14 0 sp15 0 sp17 }} els{{
    {expire}
    {expire}
    {command}
    {command}
    (L:{CLK}, number) (L:{P}LAST, number) - sp18
    l18 0 != if{{
        l8 0 > if{{
            l14 l18 1 == and if{{ l13 sp17 }}
            {shift}
        }} els{{ {push('0 l13 -', 'l18 1 ==')} }}
    }}
    l17 0 > l8 0 < and if{{
        l14 0 l8 - l17 - 0.051 <= and if{{ {shift} }}
        0 sp17
    }}
    l13 l17 - 0.051 > if{{ 0 sp17 }}
}}
l8 (>L:{P}QUEUE1, number) l9 (>L:{P}QUEUE2, number)
l14 (>L:{P}TAG1, bool) l15 (>L:{P}TAG2, bool)
l17 (>L:{P}EXTRA, number)
(L:{CLK}, number) (>L:{P}LAST, number)
(L:T154_HOST_READY, bool) (>L:{P}READY, bool)
l0 (>L:{P}TIME, seconds)
"""


def logic():
    # 0 time, 1 ready, 2 raw, 3 previous raw, 4 pending since, 5 position,
    # 6 observed travel, 7 command count, 12 landing command.
    parts = [f"""
(E:SIMULATION TIME, seconds) sp0
(L:T154_HOST_READY, bool) (L:{P}READY, bool) and
l0 (L:{P}TIME, seconds) - 0 >= and
l0 (L:{P}TIME, seconds) - 0.5 <= and sp1
0 sp7 0 sp12
"""]
    for i,name in enumerate(NAMES):
        raw,anim = pair(name)
        key = P+str(i)
        # Negative sentinel avoids treating a click at simulation time zero as idle.
        parts.append(f"""
(L:{raw}, number) 0.5 >= sp2
(L:{key}_RAW, number) sp3
(L:{key}_AT, seconds) sp4
(L:{key}_TRAVEL, bool) sp6
l1 ! if{{ -1 sp4 0 sp6 }} els{{
    l2 l3 != if{{
        l7 1 + sp7 {'1 sp12' if name == LANDING else ''} l0 sp4 0 sp6
        l2 if{{ {tick('open_motion')} }} els{{ {tick('close_motion')} }}
    }}
    l4 0 >= if{{
        (L:{anim}, number) sp5
        l5 0.04 > l5 0.96 < and if{{ 1 sp6 }}
        l2 if{{ l5 0.95 >= }} els{{ l5 0.06 <= }} sp10
        l0 l4 - sp11
        l6 if{{ l10 l11 0.08 >= and }} els{{
            l11 l2 if{{ 0.38 }} els{{ 0.313333 }} >=
        }} if{{
            l2 if{{ {tick('open_stop')} }} els{{ {tick('close_stop')} }}
            -1 sp4 0 sp6
        }}
        l11 1.5 > if{{ -1 sp4 0 sp6 }}
    }}
}}
l2 (>L:{key}_RAW, number)
l4 (>L:{key}_AT, seconds)
l6 (>L:{key}_TRAVEL, bool)
""")
    parts.append(match_pulses())
    return ''.join(parts)


def candidate():
    model = (BASE/MODEL).read_bytes()
    sound = (BASE/'Stage/sound.xml').read_bytes()
    assert sha256_file(BASE/MODEL).startswith('61817677b476')
    assert sha256_file(BASE/'Stage/sound.xml').startswith('7c2393a8ce54')
    assert model.count(b'</Behaviors>')==1 and sound.count(CLK.encode())==1
    code = escape(logic()).replace('\n','\r\n')
    comp = ('<Component ID="D30KU_PANEL02"><UseTemplate Name="ASOBO_GT_Update">'
            '<FREQUENCY>60</FREQUENCY><UPDATE_CODE>'+code+
            '</UPDATE_CODE></UseTemplate></Component>\r\n\t')
    model = model.replace(b'</Behaviors>',comp.encode()+b'</Behaviors>')
    sound = sound.replace(CLK.encode(),(P+'LEGACY').encode())
    before = sound.index(b'<Sound ',sound.index(b'LocalVar="D30KU_CAP_LEGACY"'))
    nodes = []
    for key in EVENTS:
        n = ET.Element('Sound', WwiseData='true',WwiseEvent='panel_cap_'+key,
                       LocalVar=P+key.upper(),Continuous='false',ViewPoint='Inside')
        ET.SubElement(n,'WwiseRTPC',LocalVar='T154SND_master_cut',RTPCName='D30KU_T154SND_MASTER_CUT')
        ET.indent(n,space='  ',level=2)
        nodes.append(ET.tostring(n,encoding='utf-8').replace(b'\n',b'\r\n')+b'\r\n    ')
    sound = sound[:before]+b''.join(nodes)+sound[before:]
    return model,sound


def approved():
    meta = ET.parse(BASE/META_REL)
    media,_ = unpack(BASE/'Stage'/PCK_NAME)
    ref,_ = unpack(ROOT/'Wwise03-PANEL01'/'Stage'/PCK_NAME)
    original = ROOT/'.astra/previews/CAP-07/CAP-07-C.wav'
    assert sha256_file(original)=='5fefd74c98459a91782bb61a7301a24252cc24d7e4deac7b9a84ce05b14d8f62'
    fs,track = wavfile.read(original)
    assert fs==48000
    rebuilt = np.zeros_like(track)
    sounds = {}
    for key,offset in zip(EVENTS,[35200,53440,204800,219840],strict=True):
        name='panel_cap_'+key
        file=name+'.wav'
        event,=meta.findall(f".//Events/Event[@Name='Play_D30KU_Tu154M_{name}']")
        obj,=event.findall('MediaRefs/MediaRef')
        id_=int(obj.get('Id'))
        assert ref[id_]==media[id_]
        assert meta.find(f".//Media/File[@Id='{id_}']").findtext('ShortName')==file
        rate,x=wavfile.read(BASE/ORIG_REL/file)
        assert rate==fs
        sounds[key]=x
        rebuilt[offset:offset+len(x)]=x
    assert np.array_equal(rebuilt,track)
    return sounds


if __name__=='__main__':
    OUT.mkdir(exist_ok=True,parents=True)
    approved()
    model,sound=candidate()
    for name,data in ((MODEL,model),('sound.xml',sound)):
        ET.fromstring(data)
        (OUT/name).write_bytes(data)
    # Stage only the unchanged media needed by the profile switcher.
    import shutil
    stage=OUT/'Stage'
    stage.mkdir(exist_ok=True)
    for src in (BASE/'Stage').iterdir():
        if src.name=='sound.xml':
            (stage/src.name).write_bytes(sound)
        elif not (stage/src.name).exists():
            shutil.copyfile(src,stage/src.name)
        else:
            assert sha256_file(stage/src.name)==sha256_file(src)
    print('Offline XML only:',len(NAMES),'pairs, CAP-07 C PCM exact')
