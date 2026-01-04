import os
import subprocess
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[3]


def _run_node(script, env=None):
    env = env or os.environ.copy()
    output = subprocess.check_output(
        ["node", "--input-type=module", "-e", script],
        cwd=str(ROOT_DIR),
        env=env,
        text=True,
    )
    return output.strip()


def test_get_api_base_url_env_set():
    env = os.environ.copy()
    env["VITE_OMNISYSTEM_API_URL"] = "http://127.0.0.1:9999"
    script = "import { getApiBaseUrl } from './desktop/shared/api.js'; console.log(getApiBaseUrl());"
    assert _run_node(script, env=env) == "http://127.0.0.1:9999"


def test_get_api_base_url_env_unset():
    env = os.environ.copy()
    env.pop("VITE_OMNISYSTEM_API_URL", None)
    script = "import { getApiBaseUrl } from './desktop/shared/api.js'; console.log(getApiBaseUrl());"
    assert _run_node(script, env=env) == "http://127.0.0.1:8000"


def test_ui_does_not_auto_demo_on_error():
    script = (
        "import { resolveConnectionState } from './desktop/shared/api.js'; "
        "console.log(resolveConnectionState({ forceDemo: false, healthOk: false }));"
    )
    assert _run_node(script) == "error"
