import unittest
import xml.etree.ElementTree as ET

from leaf_bus import MixerBuses, apply_routes, check_routes, set_output_bus, window_bus


class LeafBusTest(unittest.TestCase):
    def setUp(self):
        mixer = ET.fromstring("""
            <WorkUnit ID="work">
                <ChildrenList>
                    <Bus ID="player" Name="aircraft_wwisedata_player">
                        <ChildrenList>
                            <Bus ID="wind" Name="winds_inside_generic" />
                            <Bus ID="jet" Name="jetwhine_inside_generic" />
                        </ChildrenList>
                    </Bus>
                </ChildrenList>
            </WorkUnit>
        """)
        self.buses = MixerBuses(mixer)
        self.actor = ET.fromstring("""
            <ActorMixer>
                <ChildrenList>
                    <BlendContainer Name="d30ku_window_left" ShortID="123">
                        <ChildrenList>
                            <Sound Name="win01_left_compressor_whine_low" ShortID="456">
                                <PropertyList>
                                    <Property Name="Volume" Type="Real64" Value="-7" />
                                </PropertyList>
                            </Sound>
                        </ChildrenList>
                    </BlendContainer>
                </ChildrenList>
            </ActorMixer>
        """)
        set_output_bus(self.actor, ("aircraft_wwisedata_player", "player", "work"))
        self.window = self.actor.find(".//BlendContainer")
        self.sound = self.actor.find(".//Sound")

    def test_inheritance_migration_and_idempotence(self):
        with self.assertRaisesRegex(ValueError, "2 invalid output routes"):
            check_routes(self.actor, self.buses)
        self.assertEqual(apply_routes(self.actor, self.buses), 2)
        self.assertEqual(check_routes(self.actor, self.buses), 2)
        self.assertEqual(apply_routes(self.actor, self.buses), 0)
        ref = "./ReferenceList/Reference[@Name='OutputBus']/ObjectRef"
        self.assertEqual(self.window.find(ref).get("ID"), "wind")
        self.assertEqual(self.sound.find(ref).get("ID"), "jet")
        self.assertEqual(self.sound.get("ShortID"), "456")
        self.assertEqual(self.sound.find("./PropertyList/Property[@Name='Volume']").get("Value"), "-7")

    def test_disabled_override_inherits_despite_a_stored_reference(self):
        set_output_bus(self.window, self.buses.route("winds_inside_generic"))
        set_output_bus(self.sound, ("aircraft_wwisedata_player", "player", "work"))
        self.sound.find("./PropertyList/Property[@Name='OverrideOutput']").set("Value", "False")
        self.assertEqual(check_routes(self.actor, self.buses), 2)

    def test_no_override_and_no_inherited_route(self):
        self.actor.find("PropertyList").clear()
        with self.assertRaisesRegex(ValueError, "no effective OutputBus"):
            check_routes(self.actor, self.buses)

    def test_unknown_reference_and_wrong_workunit_are_rejected(self):
        set_output_bus(self.window, ("winds_inside_generic", "missing", "work"))
        with self.assertRaisesRegex(ValueError, "unknown output bus"):
            check_routes(self.actor, self.buses)
        set_output_bus(self.window, ("winds_inside_generic", "wind", "other"))
        with self.assertRaisesRegex(ValueError, "inconsistent output bus reference"):
            check_routes(self.actor, self.buses)

    def test_window_source_classes(self):
        for suffix, bus in (
            ("wind", "winds_inside_generic"),
            ("d30_apu_run_outside_rpm", "miscellaneous_inside_generic"),
            ("gpu_v3_out_run_load_loop", "miscellaneous_inside_generic"),
            ("d30_e1_left_outside_exhaust_broadband_bed", "combustion_inside_generic"),
            ("d30_e1_left_outside_compressor_whine_high", "jetwhine_inside_generic"),
        ):
            for side in ("left", "right"):
                with self.subTest(suffix=suffix, side=side):
                    self.assertEqual(window_bus(f"win01_{side}_{suffix}"), bus)


if __name__ == "__main__":
    unittest.main()
