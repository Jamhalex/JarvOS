"""Exercise legacy Airlock behavior with explicitly injected fixture connectors."""

from functools import partial
from urllib.parse import urlsplit

from tests.helpers.legacy.engine import AirlockConnectors, execute_action_plan
from jarvos.infrastructure.connectors.automation import run_flow
from jarvos.infrastructure.connectors.email import send_email
from jarvos.infrastructure.connectors.http import redact_body, redact_headers, send_http
from jarvos.interfaces.api.dashboard import _serve
from tests.helpers import legacy_dashboard


def loopback_http(*, url, **kwargs):
    if urlsplit(url).hostname != "127.0.0.1":
        raise AssertionError("Fixture connector permits loopback only")
    return send_http(url=url, **kwargs)


def mock_flow(flow):
    if flow.get("flow_id") != "MOCK_LOGIN_REQUIRED":
        raise AssertionError("Only the mock flow is enabled")
    return run_flow(flow)


if __name__ == "__main__":
    legacy_dashboard.execute_action_plan = partial(
        execute_action_plan,
        connectors=AirlockConnectors(send_email, loopback_http, mock_flow, redact_headers, redact_body),
    )
    _serve(legacy_dashboard.CompatibilityDashboardHandler)
