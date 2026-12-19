"""Offline PANEL-09 regression cases. Uses the same RPN interpreter as GPU tests."""
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

from test_gpu_v4_rpn import exec_rpn, tokenize_rpn

ROOT = Path(__file__).resolve().parents[1]
CONTROLS = {
    56: 'T154_switchers_eng_vibro_sel_1',
    57: 'T154_switchers_eng_vibro_sel_2',
    58: 'T154_switchers_eng_vibro_sel_3',
    67: 'T154_switchers_hydro_pump_2',
    68: 'T154_switchers_hydro_pump_3',
}
UNKNOWN = 'D30KU_P08_UNMATCHED'


def switch(index):
    return f'D30KU_P08_SWITCH_{index:03d}'


class Panel09(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        xml = ET.parse(ROOT / 'wasm/logic/D30KU_PANEL06.xml')
        cls.tokens = tokenize_rpn(xml.findtext('.//UPDATE_CODE'))

    def simulate(self, edges, clocks, extra=()):
        env = {'L:T154_HOST_READY': 1}
        timeline = sorted({0, *edges, *clocks, *extra, 220, 280, 350})
        for t in timeline:
            for k, v in edges.get(t, {}).items():
                env['L:' + k] = v
            env['L:T154SND_clk_metal'] = sum(t >= pulse for pulse in clocks)
            env['E:SIMULATION TIME'] = t / 1000
            exec_rpn(self.tokens, env)
        return {k[2:]: v for k, v in env.items() if v and (
            k.startswith('L:D30KU_P08_SWITCH_') or k == 'L:' + UNKNOWN)}

    def test_one_click_per_control(self):
        for i, key in CONTROLS.items():
            for delay in (-20, 0, 17, 40, 60, 75, None):
                with self.subTest(control=i, delay=delay):
                    clocks = [] if delay is None else [100 + delay]
                    self.assertEqual(self.simulate({100: {key: 1}}, clocks), {switch(i): 1})

    def test_native_stereo_pair(self):
        # RC-40 plays metal_switch_L and metal_switch_R in the same frame.
        # Both increment clk_metal. One physical switch must produce one sound.
        for i, key in CONTROLS.items():
            for delay in (0, 27, 55, 75):
                with self.subTest(control=i, delay=delay):
                    clocks = [100 + delay] * 2
                    self.assertEqual(self.simulate({100: {key: 1}}, clocks, [183]),
                                     {switch(i): 1})

    def test_stereo_match_is_local_and_single_use(self):
        a, b = CONTROLS[56], CONTROLS[67]
        self.assertEqual(self.simulate({100: {a: 1}, 125: {b: 1}}, [150, 150, 175, 175]),
                         {switch(56): 1, switch(67): 1})
        self.assertEqual(self.simulate({100: {a: 1}}, [127, 127, 154, 154]),
                         {switch(56): 1, UNKNOWN: 1})
        self.assertEqual(self.simulate({100: {b: 1}}, [180, 180]),
                         {switch(67): 1, UNKNOWN: 1})
        self.assertEqual(self.simulate({}, [100, 100]), {UNKNOWN: 1})
        self.assertEqual(self.simulate({100: {a: 1}}, [127] * 3),
                         {switch(56): 1, UNKNOWN: 1})

    def test_real_edges_win_and_clock_is_consumed_once(self):
        a, b = CONTROLS[67], CONTROLS[68]
        self.assertEqual(self.simulate({100: {a: 1}, 120: {b: 1}}, [140, 160]),
                         {switch(67): 1, switch(68): 1})
        self.assertEqual(self.simulate({100: {a: 1}, 120: {a: 0}}, [140, 160]),
                         {switch(67): 2})
        self.assertEqual(self.simulate({100: {a: 1}, 120: {b: 1}}, [120, 140]),
                         {switch(67): 1, switch(68): 1})
        self.assertEqual(self.simulate({100: {a: 1}}, [140, 160]),
                         {switch(67): 1, UNKNOWN: 1})

    def test_unrelated_and_expired_pulses(self):
        self.assertEqual(self.simulate({}, [100]), {UNKNOWN: 1})
        for clocks in ([176], [100, 140], [80, 145]):
            with self.subTest(clocks=clocks):
                self.assertEqual(self.simulate({100: {CONTROLS[56]: 1}}, clocks),
                                 {switch(56): 1, UNKNOWN: 1})

    def test_master_cut_resets_the_match(self):
        edges = {100: {CONTROLS[58]: 1}, 120: {'T154SND_master_cut': 1},
                 140: {'T154SND_master_cut': 0}}
        self.assertEqual(self.simulate(edges, [160]), {switch(58): 1, UNKNOWN: 1})

    def test_overhead_stereo_pair(self):
        # The metal selector uses source indices 5, 6 and 94..155 for the
        # overhead. Every matched source must already have an audible E07 route.
        import re
        code = (ROOT / 'wasm/logic/D30KU_PANEL06.xml').read_text(encoding='utf8')
        names = {int(i): key for key, i in re.findall(
            r'\(L:(T154\w+), number\) sp4 \(L:D30KU_PANEL06_RAW_(\d+), number\)', code)}
        metal = {int(i) for i in re.findall(
            r'l1 0 != l8 0 == and .*?PANEL06_EDGE_(\d+), number', code)}
        route = {int(i): var for var, i in re.findall(
            r'\(L:(D30KU_E07_\w+), number\) 1 \+ .*?\n\(L:D30KU_PANEL06_EDGE_(\d+), number\)', code)}
        audible = {s.get('LocalVar') for s in ET.parse(
            ROOT / 'DevMode/PackageSources/Audio/sound.xml').iter('Sound')}
        overhead = {i for i in metal if 'ovhd_' in names[i]}
        self.assertEqual(overhead, metal.intersection({5, 6, *range(94, 156)}))
        self.assertEqual(len(overhead), 58)
        for i in sorted(overhead):
            with self.subTest(control=names[i]):
                self.assertIn(route[i], audible)
                self.assertNotIn(route[i].replace('_E07_', '_PANEL06_METAL_'), audible)
                env = {'L:T154_HOST_READY': 1}
                for ms in (0, 100, 128, 155, 184, 260):
                    env.update({'E:SIMULATION TIME': ms / 1000, 'L:' + names[i]: int(ms >= 100),
                                'L:T154SND_clk_metal': 2 * int(ms >= 128)})
                    exec_rpn(self.tokens, env)
                    if ms == 0:
                        before = env['L:' + route[i]]
                self.assertEqual(env['L:' + route[i]], before + 1)
                self.assertEqual(env.get('L:' + UNKNOWN, 0), 0)

    def test_overhead_pair_requires_matching_edge(self):
        key = 'T154_switchers_ovhd_var_right'
        self.assertEqual(self.simulate({100: {key: 1}}, [128]), {})
        self.assertEqual(self.simulate({100: {key: 1}}, [128, 128, 190, 190]), {UNKNOWN: 1})
        self.assertEqual(self.simulate({100: {key: 1}}, [128] * 3), {UNKNOWN: 1})
        self.assertEqual(self.simulate({100: {key: 1}}, [190, 190], [150]), {UNKNOWN: 1})

    def test_ga_heat_first_click_and_transponder_position(self):
        heat = 'D30KU_E07_32872106FDA4'
        tree = ET.parse(ROOT / 'DevMode/PackageSources/Audio/sound.xml')
        node = tree.find(".//Sound[@WwiseEvent='panel06_metal_125']")
        self.assertEqual(node.get('LocalVar'), heat)
        self.assertEqual(tuple(float(node.get('Position' + axis)) for axis in 'XYZ'),
                         (0.318588, 1.127976, 19.446782))
        self.assertEqual(node.get('Continuous'), 'false')
        self.assertEqual(node.find('Requires').get('LocalVar'), heat)
        self.assertEqual(float(node.find('Requires/Range').get('LowerBound')), 1.5)
        self.assertIsNotNone(node.find("WwiseRTPC[@LocalVar='D30KU_SRC_T154SND_master_cut']"))
        transponder = tree.find(".//Sound[@WwiseEvent='panel06_metal_119']")
        self.assertEqual(transponder.get('LocalVar'), 'D30KU_E07_5ED1F25C5DB8')
        self.assertEqual(tuple(float(transponder.get('Position' + axis)) for axis in 'XYZ'),
                         (0.094856, 1.138589, 19.397283))
        self.assertEqual(tree.find(".//Sound[@WwiseEvent='panel06_metal_116']").get('NodeName'),
                         'cockpit_1_RUS_a0361')
        for initial in (0, 1):
            env = {'L:T154_HOST_READY': 1}
            for ms, flip, mute, expected in (
                (0, 0, 0, 0), (50, 0, 0, 0), (100, 1, 0, 1),
                (180, 0, 0, 2), (260, 1, 0, 3), (300, 1, 1, 3),
                (360, 0, 1, 3), (420, 0, 0, 3), (500, 1, 0, 4),
                (1300, 0, 0, 4), (1400, 1, 0, 5),
            ):
                env.update({'E:SIMULATION TIME': ms / 1000, 'L:T154SND_master_cut': mute,
                            'L:T154_switchers_ovhd_tks_heat': initial ^ flip})
                exec_rpn(self.tokens, env)
                self.assertEqual(env['L:' + heat], expected + 1, (initial, ms))

    def test_ga_two_stage_start_matches_tra_without_switching_aircraft(self):
        # TRA-67 moves during aircraft startup. Only prime the GA sound counter.
        for initial in (0, 1):
            env = {'L:T154_HOST_READY': 1}
            for ms, flip, expected in ((0, 0, 1), (250, 0, 1), (570, 0, 1),
                                       (600, 0, 2), (750, 0, 2), (900, 1, 3),
                                       (980, 0, 4), (1200, 0, 4)):
                env.update({'E:SIMULATION TIME': ms / 1000,
                            'L:T154_switchers_ovhd_tks_heat': initial ^ flip,
                            'L:T154_switchers_ovhd_tra_67_on': int(ms < 600) ^ flip})
                exec_rpn(self.tokens, env)
                self.assertEqual(env['L:D30KU_E07_32872106FDA4'], expected)
                self.assertEqual(env['L:D30KU_E07_5ED1F25C5DB8'], expected)
                self.assertEqual(env['L:T154_switchers_ovhd_tks_heat'], initial ^ flip)
                self.assertEqual(env['L:D30KU_PANEL06_RAW_135'], initial ^ flip)
                self.assertEqual(env.get('L:' + UNKNOWN, 0), 0)
                if ms < 900:
                    self.assertEqual(env.get('L:D30KU_PANEL06_METAL_32872106FDA4', 0), 0)
                    self.assertEqual(env['L:D30KU_PANEL06_EDGE_135'], -1000000000)

    def test_ga_real_edge_cancels_pending_start(self):
        for first in (100, 600):
            env = {'L:T154_HOST_READY': 1}
            for ms in (0, 100, 350, 600, 750, 900, 1100, 1300):
                env.update({'E:SIMULATION TIME': ms / 1000,
                            'L:T154_switchers_ovhd_tks_heat': int(ms >= first)})
                exec_rpn(self.tokens, env)
                self.assertEqual(env['L:D30KU_E07_32872106FDA4'], 1 + int(ms >= first))
                self.assertEqual(env['L:D30KU_E07_5ED1F25C5DB8'], 1)

    def test_ga_mute_and_resume_do_not_replay_start(self):
        env = {'L:T154_HOST_READY': 1}
        for ms, mute, expected in ((0, 0, 1), (350, 1, 1), (700, 1, 1), (800, 0, 1),
                                   (1150, 0, 1), (1400, 0, 2), (1600, 1, 2),
                                   (1800, 0, 2), (2200, 0, 2), (2500, 0, 2),
                                   (3400, 0, 2), (3800, 0, 2), (4100, 0, 2)):
            env.update({'E:SIMULATION TIME': ms / 1000, 'L:T154SND_master_cut': mute})
            exec_rpn(self.tokens, env)
            self.assertEqual(env['L:D30KU_E07_32872106FDA4'], expected, ms)

    def test_fixed_panel_toggle(self):
        project = ROOT / 'WwiseProject'
        def unit(folder):
            return ET.parse(next((project / folder).rglob('D30KU_Tu154M.wwu')))
        actor, events = unit('Actor-Mixer Hierarchy'), unit('Events')
        toggle = actor.find(".//Sound[@Name='panel_toggle']")
        self.assertIsNotNone(toggle)
        self.assertEqual([x.text for x in toggle.iter('AudioFile')], ['panel_toggle_5_1.wav'])
        self.assertIsNotNone(toggle.find(".//ObjectRef[@Name='D30KU_T154SND_MASTER_CUT']"))
        self.assertEqual(toggle.find("./ReferenceList/Reference[@Name='OutputBus']/ObjectRef").get('Name'),
                         'instrument_inside_generic')
        self.assertEqual(toggle.find("./ReferenceList/Reference[@Name='Attenuation']/ObjectRef").get('Name'),
                         'panel08_switch')
        routed = {ev.get('Name') for ev in events.iter('Event')
                  if ev.find(f".//Reference[@Name='Target']/ObjectRef[@ID='{toggle.get('ID')}']") is not None}
        self.assertEqual(len(routed), 220)
        for i in (119, 125):
            self.assertIn(f'Play_D30KU_Tu154M_panel06_metal_{i}', routed)
        meta = ET.parse(project / 'GeneratedSoundBanks/Windows/D30KU_Tu154M.xml')
        media = [f.get('Id') for f in meta.iter('File') if f.findtext('ShortName') == 'panel_toggle_5_1.wav']
        self.assertEqual(len(media), 1)
        bank = {ev.get('Name'): [x.get('Id') for x in ev.iter('MediaRef')]
                for ev in meta.iter('Event') if ev.get('Name') in routed}
        self.assertEqual(bank, dict.fromkeys(routed, media))

    def test_routing(self):
        def unit(folder):
            return ET.parse(next((ROOT / 'WwiseProject' / folder).rglob('D30KU_Tu154M.wwu')))
        actor, events = unit('Actor-Mixer Hierarchy'), unit('Events')
        for i in CONTROLS:
            event = events.find(f".//Event[@Name='Play_D30KU_Tu154M_panel08_switch_{i:03d}']")
            target = event.find(".//Reference[@Name='Target']/ObjectRef")
            name = 'panel09_vibro' if i < 60 else 'panel_toggle'
            self.assertEqual(target.get('Name'), name)
            tag = 'RandomSequenceContainer' if name == 'panel09_vibro' else 'Sound'
            group = actor.find(f".//{tag}[@Name='{name}']")
            self.assertEqual(group.get('ID'), target.get('ID'))
            self.assertEqual(group.find(".//Reference[@Name='Attenuation']/ObjectRef").get('Name'),
                             'panel08_switch')
        rotary = actor.find(".//RandomSequenceContainer[@Name='panel09_vibro']")
        self.assertEqual({n.text for n in rotary.iter('AudioFile')},
                         {f'panel05_rot_big_{i}.wav' for i in range(8)})
        for sound in rotary.iter('Sound'):
            self.assertIsNotNone(sound.find(".//ObjectRef[@Name='D30KU_T154SND_MASTER_CUT']"))
            self.assertEqual(sound.find(".//Reference[@Name='OutputBus']/ObjectRef").get('Name'),
                             'instrument_inside_generic')


if __name__ == '__main__':
    unittest.main()
