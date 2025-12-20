import unittest

from omnisystem.packages.core.policy.sensitivity import classify_file, is_sanctuary


class SensitivityTest(unittest.TestCase):
    def test_classify_finance(self):
        result = classify_file("bank_statement.pdf", {})
        self.assertIn("finance", result["tags"])
        self.assertTrue(is_sanctuary(result["tags"]))

    def test_classify_health(self):
        result = classify_file("medical_report.txt", {})
        self.assertIn("health", result["tags"])
        self.assertTrue(is_sanctuary(result["tags"]))

    def test_classify_general(self):
        result = classify_file("notes.txt", {})
        self.assertFalse(is_sanctuary(result["tags"]))


if __name__ == "__main__":
    unittest.main()
