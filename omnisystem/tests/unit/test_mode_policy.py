import unittest

from omnisystem.packages.core.modes.policy import apply_mode_overrides


class ModePolicyTest(unittest.TestCase):
    def test_nanny_overrides(self):
        overrides = apply_mode_overrides({"mode": "NANNY"})
        self.assertTrue(overrides["force_automation_read_only"])
        self.assertGreater(overrides["min_confidence_delta"], 0)

    def test_free_overrides(self):
        overrides = apply_mode_overrides({"mode": "FREE"})
        self.assertLessEqual(overrides["min_confidence_delta"], 0)


if __name__ == "__main__":
    unittest.main()
