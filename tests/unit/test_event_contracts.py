import ast
import json
from dataclasses import FrozenInstanceError, replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest

import jarvos
from jarvos.application.events import ports
from jarvos.application.events.contracts import (
    EventEnvelope, EventType, IdentityRelation, Namespace, Partition, Producer,
    ScopedReference, SourceKey, Stream, compare_identity,
)
from jarvos.application.events.registry import SCHEMAS, validate_event
from jarvos.application.events.synthetic_codec import decode, encode
from jarvos.domain.events.facts import LifecycleState, SuppressionRecorded, TransitionApplied
from jarvos.governance.service import AuthorizationRequest, AuthorizationResult, Operation, Outcome


def identifier(value):
    return UUID(int=value)


@pytest.fixture
def transition():
    partition = Partition(identifier(1), Namespace.SYSTEM, None)
    stream = Stream(partition, Producer.LIFECYCLE, identifier(2))
    return EventEnvelope(
        1, EventType.TRANSITION_APPLIED, 1, identifier(3), stream, 1, SourceKey(identifier(4), 0),
        datetime(2030, 1, 2, tzinfo=timezone.utc), None,
        ScopedReference(partition, identifier(5)), ScopedReference(partition, identifier(8)),
        ScopedReference(partition, identifier(6)), ScopedReference(partition, identifier(7)),
        TransitionApplied(LifecycleState.OPERATIONAL, LifecycleState.PAUSED, 4),
    )


@pytest.fixture
def suppression(transition):
    partition = Partition(identifier(1), Namespace.CONTEXT, identifier(10))
    return replace(
        transition,
        event_type=EventType.SUPPRESSION_RECORDED,
        stream=Stream(partition, Producer.PRIVACY, identifier(11)),
        payload=SuppressionRecorded(identifier(12), 2),
        correlation_ref=None,
        causation_ref=None,
        visibility_ref=ScopedReference(partition, identifier(6)),
        retention_ref=ScopedReference(partition, identifier(7)),
        occurred_at=transition.recorded_at,
    )


@pytest.mark.parametrize("fixture_name", ["transition", "suppression"])
def test_codecs_round_trip_and_normalize(fixture_name, request):
    event = request.getfixturevalue(fixture_name)
    encoded = encode(event, event.stream)
    wire = json.loads(encoded)
    pretty = json.dumps(dict(reversed(list(wire.items()))), indent=2).encode()
    assert decode(encoded, event.stream) == event
    assert encode(decode(pretty, event.stream), event.stream) == encoded
    assert b'"recorded_at":"2030-01-02T00:00:00.000000+00:00"' in encoded


@pytest.mark.parametrize(("field", "value"), [
    ("schema_version", 2),
    ("schema_version", True),
    ("envelope_version", 2),
    ("event_type", "lifecycle.pause"),
    ("sequence", 0),
    ("sequence", 1.0),
    ("recorded_at", "2030-01-02T00:00:00"),
    ("event_id", "0" * 32),
    ("visibility_ref", None),
    ("payload", {"previous": "OPERATIONAL", "current": "PAUSED", "source_revision": 4, "token": "secret"}),
    ("payload", {"previous": "OPERATIONAL", "current": "BOGUS", "source_revision": 4}),
    ("payload", {"previous": "PAUSED", "current": "PAUSED", "source_revision": 4}),
    ("payload", {"previous": "OPERATIONAL", "current": "PAUSED", "source_revision": False}),
    ("payload", {"previous": "OPERATIONAL", "current": "PAUSED"}),
])
def test_decode_rejects_malformed_or_unknown_contracts(transition, field, value):
    wire = json.loads(encode(transition, transition.stream))
    wire[field] = value
    with pytest.raises(ValueError):
        decode(json.dumps(wire).encode(), transition.stream)


def test_rejects_duplicate_fields_credentials_and_invalid_bytes(transition):
    data = encode(transition, transition.stream)
    for wire in (
        b'{"schema_version":1,' + data[1:],
        b'{"session_token":"synthetic",' + data[1:],
        data.replace(b'"ordinal":0', b'"ordinal":0,"ordinal":1'),
        b'\xff', b'[' * 1200, b' ' * 8193,
    ):
        with pytest.raises(ValueError):
            decode(wire, transition.stream)


def test_registry_requires_exact_producer_and_payload(transition, suppression):
    with pytest.raises(ValueError):
        validate_event(transition, suppression.stream)
    forged = replace(transition, stream=replace(transition.stream, producer=Producer.PRIVACY))
    with pytest.raises(ValueError):
        validate_event(forged, forged.stream)
    with pytest.raises(ValueError):
        encode(replace(transition, payload=suppression.payload), transition.stream)
    with pytest.raises(TypeError):
        SCHEMAS[(2, transition.event_type, 1)] = None


def test_bindings_isolate_installations_namespaces_contexts_and_streams(suppression):
    stream = suppression.stream
    partition = stream.partition
    for other in (
        replace(stream, partition=replace(partition, context_ref=identifier(20))),
        replace(stream, partition=replace(partition, installation=identifier(21))),
        replace(stream, partition=replace(partition, namespace=Namespace.HISTORICAL)),
        replace(stream, stream_ref=identifier(22)),
    ):
        with pytest.raises(ValueError):
            decode(encode(suppression, stream), other)
        if other.partition != partition:
            with pytest.raises(ValueError):
                replace(suppression, visibility_ref=ScopedReference(other.partition, identifier(23)))


def test_rejects_historical_delivery_and_invalid_references(suppression):
    old = replace(suppression.stream.partition, namespace=Namespace.HISTORICAL)
    stream = replace(suppression.stream, partition=old)
    historical = replace(
        suppression, stream=stream, visibility_ref=ScopedReference(old, identifier(31)),
        retention_ref=ScopedReference(old, identifier(32)),
    )
    with pytest.raises(ValueError):
        validate_event(historical, stream)
    with pytest.raises(ValueError):
        replace(suppression, causation_ref=ScopedReference(suppression.stream.partition, suppression.event_id))
    wire = json.loads(encode(suppression, suppression.stream))
    wire["retention_ref"]["partition"]["context_ref"] = identifier(40).hex
    with pytest.raises(ValueError):
        decode(json.dumps(wire).encode(), suppression.stream)


def test_identity_distinguishes_duplicate_conflict_and_isolated_records(transition, suppression):
    assert compare_identity(transition, decode(encode(transition, transition.stream), transition.stream)) is (
        IdentityRelation.DUPLICATE
    )
    for conflict in (
        replace(transition, sequence=2),
        replace(transition, event_id=identifier(30), source_key=SourceKey(identifier(31), 0)),
        replace(transition, event_id=identifier(30), sequence=2),
    ):
        assert compare_identity(transition, conflict) is IdentityRelation.CONFLICT
    distinct = replace(transition, event_id=identifier(30), sequence=2, source_key=SourceKey(identifier(31), 0))
    assert compare_identity(transition, distinct) is IdentityRelation.DISTINCT
    assert compare_identity(transition, suppression) is IdentityRelation.DISTINCT


def test_facts_envelopes_and_progress_are_immutable(transition):
    subscription = ports.Subscription(identifier(40), 1, identifier(41), transition.stream)
    checkpoint = ports.Checkpoint(subscription, 1, transition.event_id, ports.Disposition.APPLIED)
    for value, attribute in (
        (transition, "sequence"), (transition.payload, "source_revision"),
        (transition.stream.partition, "context_ref"), (transition.source_key, "ordinal"),
        (transition.visibility_ref, "identifier"), (checkpoint, "sequence"), (subscription, "purpose_ref"),
    ):
        with pytest.raises(FrozenInstanceError):
            setattr(value, attribute, None)


def test_withheld_delivery_carries_no_event_and_applied_delivery_binds_identity(transition, suppression):
    subscription = ports.Subscription(identifier(40), 1, identifier(41), transition.stream)
    checkpoint = ports.Checkpoint(subscription, 1, transition.event_id, ports.Disposition.APPLIED)
    withheld = replace(checkpoint, disposition=ports.Disposition.WITHHELD)
    assert ports.CommittedDelivery(checkpoint, transition).event is transition
    assert ports.CommittedDelivery(withheld, None).event is None
    for progress, event in (
        (withheld, transition), (checkpoint, None), (checkpoint, suppression),
        (replace(checkpoint, sequence=2), transition),
        (replace(checkpoint, event_id=identifier(45)), transition),
    ):
        with pytest.raises(ValueError):
            ports.CommittedDelivery(progress, event)


def test_commands_decisions_and_outcomes_are_not_registered_event_payloads(transition):
    for payload in (
        AuthorizationRequest(Operation.LIFECYCLE_ACTION),
        AuthorizationResult(Outcome.ALLOW, "synthetic", "", "ref", "commit"),
        {"outcome": "succeeded", "claim": "synthetic"},
    ):
        with pytest.raises(ValueError):
            replace(transition, payload=payload)


def test_consumer_ports_and_dependencies_exclude_execution():
    methods = {
        ports.EventReadPort: {"read_committed"},
        ports.CheckpointReadPort: {"read_checkpoint"},
        ports.ProjectionReducer: {"reduce"},
        ports.ProjectionCommitPort: {"commit_projection"},
    }
    for protocol, expected in methods.items():
        assert {name for name in vars(protocol) if not name.startswith("_")} == expected

    root = Path(jarvos.__file__).parent
    for layer in ("domain", "application"):
        for file in (root / layer / "events").glob("*.py"):
            for item in ast.walk(ast.parse(file.read_text())):
                if isinstance(item, ast.Import):
                    names = [alias.name for alias in item.names]
                elif isinstance(item, ast.ImportFrom) and not item.level:
                    names = [item.module]
                else:
                    continue
                assert all(not name.startswith("jarvos.") or name.startswith("jarvos.domain.") for name in names)
