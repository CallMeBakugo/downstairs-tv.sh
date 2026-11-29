import unittest
from unittest.mock import patch

import household


class StandbyTest(unittest.TestCase):
    def setUp(self):
        self.props = {"idle-active": False, "time-pos": 610.0, "path": "episode-A", "pause": False}
        self.actions = []
        self.power = household.Power()
        stub = patch.object(household, "command", self.command)
        stub.start()
        self.addCleanup(stub.stop)

    def command(self, action, *args):
        if action == "get_property":
            return self.props[args[0]]
        self.actions.append((action, *args))
        if action == "set_property":
            self.props[args[0]] = args[1]

    def test_standby_and_repeated_polls_do_not_toggle(self):
        for state in ["on", "standby", "standby", None, "on", "on"]:
            self.power.apply(state)
        self.assertTrue(self.props["pause"])
        self.assertEqual(self.actions, [
            ("set_property", "pause", True),
            ("script-message", "mpvtk-hud-summon", "direction"),
            ("show-text", "Resume · press OK", 3500),
        ])

    def test_idle_library_is_untouched(self):
        self.props["idle-active"] = True
        self.power.apply("standby")
        self.power.apply("on")
        self.assertEqual(self.actions, [])

    def test_changed_item_does_not_receive_old_resume_prompt(self):
        self.power.apply("standby")
        self.props["path"] = "episode-B"
        self.power.apply("on")
        self.assertEqual(len(self.actions), 1)


if __name__ == "__main__":
    unittest.main()
