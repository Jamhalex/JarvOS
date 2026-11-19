"""Wire connector execution to the governed Airlock plan lifecycle."""

from functools import partial

from jarvos.application.airlock.engine import AirlockConnectors, execute_action_plan as execute_plan
from jarvos.infrastructure.connectors.automation import run_flow
from jarvos.infrastructure.connectors.email import send_email
from jarvos.infrastructure.connectors.http import redact_body, redact_headers, send_http


execute_action_plan = partial(
    execute_plan,
    connectors=AirlockConnectors(
        send_email=send_email,
        send_http=send_http,
        run_flow=run_flow,
        redact_headers=redact_headers,
        redact_body=redact_body,
    ),
)
