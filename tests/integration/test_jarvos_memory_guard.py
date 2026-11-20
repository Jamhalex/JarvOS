import os
import tempfile
import unittest

from jarvos.domain.actions.runtime_contracts import QueryRequest
from tests.helpers.legacy.query_composition import respond
from tests.helpers.runtime import init_runtime_security


class JarvosMemoryGuardIntegrationTest(unittest.TestCase):
    def test_jarvos_refuses_without_memory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.environ["OMNISYSTEM_RUNTIME_DIR"] = tmpdir
            init_runtime_security(tmpdir)
            response = respond(QueryRequest(query="any data?", context={"source": "agent_smith"}))
            self.assertEqual(response.answer, "Data Core API unavailable.")
            self.assertEqual(response.item_ids, [])
        os.environ.pop("OMNISYSTEM_RUNTIME_DIR", None)


if __name__ == "__main__":
    unittest.main()
