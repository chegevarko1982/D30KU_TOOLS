"""Verify PANEL-02 against the installed aircraft's interior behavior XML."""

import re
import unittest
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

import panel02


INTERIOR = (
    Path("F:/MSFS2024_ADDONS/tu154m-fs-native")
    / "SimObjects/Airplanes/TU154M_NATIVE/common/model/TU154M_2024_interior.xml"
)

# Recognize the complete direct mouse action. A guarded write of 1 in the
# adjacent switch's callback does not establish a two-way cover command.
TOGGLE = re.compile(
    r"\(M:Event\) '(LeftSingle|RightSingle)' scmi 0 == if\{ "
    r"\(L:(T154_\w+), number\) (0\.5 <|0 ==|1 == if\{ 0 \} els\{ 1 \}) "
    r"\(>L:\2, number\) quit \}"
)
RAW_ACTIONS = {
    "0.5 <": lambda raw: int(raw < 0.5),
    "0 ==": lambda raw: int(raw == 0),
    "1 == if{ 0 } els{ 1 }": lambda raw: 0 if raw == 1 else 1,
}

# Verify the animation's actual template, named track and positive scale.
ANIMATION = re.compile(
    r"\(L:(T154X_swanim_tu154b2_custom_(\w+)), number\) "
    r"-2 - 5 / 100 \* 0 max 100 min"
)


def source_bindings(interior):
    mouse_actions = defaultdict(dict)
    callbacks = interior.findall(".//MouseRect/CallbackCode/IMCodeInstances/IMDefault")
    for callback in callbacks:
        for event, raw, expression in TOGGLE.findall(" ".join((callback.text or "").split())):
            name = raw.removeprefix("T154_")
            if name.endswith(("_cap", "_cap_eng")):
                evaluate = RAW_ACTIONS[expression]
                mouse_actions[name][event] = (evaluate(0), evaluate(1))

    pairs = {}
    for template in interior.findall(".//UseTemplate[@Name='ASOBO_GT_Anim_Code']"):
        animation = ANIMATION.fullmatch(" ".join(template.findtext("ANIM_CODE", "").split()))
        if animation is None:
            continue
        swanim, name = animation.groups()
        # Some track names truncate their prefixes and append six hex digits.
        track = template.findtext("ANIM_NAME", "")
        track_pattern = rf"XP_.*_{re.escape(name)}(?:_[0-9a-f]{{6}})?"
        if (
            name in mouse_actions
            and re.fullmatch(track_pattern, track)
            and template.findtext("ANIM_LENGTH") == "100"
        ):
            pairs[name] = ("T154_" + name, swanim)
    return pairs, mouse_actions


class Panel02SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pairs, cls.mouse_actions = source_bindings(ET.parse(INTERIOR))

    def test_pairs_match_source(self):
        self.assertEqual(len(panel02.NAMES), 49)
        self.assertEqual(len(set(panel02.NAMES)), 49)
        configured = {name: panel02.pair(name) for name in panel02.NAMES}
        self.assertEqual(configured, self.pairs)

    def test_cover_commands_invert_both_binary_states(self):
        for name in self.pairs:
            with self.subTest(cover=name):
                expected = {"LeftSingle": (1, 0)}
                # This handle has a second direct command bound to right-click.
                if name == "switchers_eng_hydro_trimm_rud_1_cap":
                    expected["RightSingle"] = (1, 0)
                self.assertEqual(self.mouse_actions[name], expected)


if __name__ == "__main__":
    unittest.main()
