import unittest

from omnisystem.packages.core.connectors.automation import (
    redact_dom,
    redact_value,
    validate_flow_spec,
)


class AutomationRedactionTest(unittest.TestCase):
    def test_redact_value_password(self):
        value = redact_value("input#password", "secret", [])
        self.assertEqual(value, "<redacted>")

    def test_redact_dom_password(self):
        html = '<input type="password" value="secret" />'
        redacted = redact_dom(html, [])
        self.assertIn("<redacted>", redacted)

    def test_validate_flow_spec(self):
        errors = validate_flow_spec({"flow_id": "x"})
        self.assertTrue(any("missing" in err for err in errors))


if __name__ == "__main__":
    unittest.main()
