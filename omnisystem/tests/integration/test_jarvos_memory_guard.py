import os
import tempfile
import unittest

from omnisystem.packages.jarvos.contracts import QueryRequest
from omnisystem.packages.jarvos.engine import respond
from omnisystem.tests.helpers.runtime import init_runtime_security


class JarvosMemoryGuardIntegrationTest(unittest.TestCase):
    def test_jarvos_refuses_without_memory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            response = respond(QueryRequest(query="any data?", context={"source": "agent_smith"}))
            self.assertEqual(response.answer, "I do not have sufficient memory to answer.")
            self.assertEqual(response.item_ids, [])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
