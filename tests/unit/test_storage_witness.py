"""Synthetic installation-continuity evidence, never authorization."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import json
from threading import Event

import pytest

from jarvos.continuity.witness import (
    StorageCommitment, WitnessAcknowledgment, WitnessConflict, WitnessDisposition,
    WitnessIdentity, WitnessInspection, WitnessPreparation, WitnessPurpose,
    WitnessUnavailable, WitnessUncertain, commitment_ref, decode_acknowledgment,
    decode_commitment, decode_identity, decode_inspection, decode_preparation,
    encode_acknowledgment, encode_commitment, encode_identity, encode_inspection,
    encode_preparation,
)
from jarvos.infrastructure.storage.storage_witness import InMemoryStorageWitness
from jarvos.temporal.frontier import InstallationBinding


KEY = bytes(range(32))


def digest(value: str) -> str:
    return sha256(value.encode("ascii")).hexdigest()


def identity(installation="installation-a", *, purpose=WitnessPurpose.STORAGE_CONTINUITY):
    return WitnessIdentity(1, InstallationBinding(digest(installation)), digest("witness-a"),
                           purpose, 1, sha256(KEY).hexdigest())


def initial(witness=None):
    return StorageCommitment(1, witness or identity(), 0, None, None, digest("state-0"),
                             digest("time-0"), digest("denial-0"), digest("privacy-0"))


def successor(previous, label="one"):
    return StorageCommitment(1, previous.witness, previous.sequence + 1, previous.state_ref,
                             commitment_ref(previous),
                             digest("state-" + label), digest("time-" + label),
                             digest("denial-" + label), digest("privacy-" + label))


def prepared(label="one"):
    parent = initial()
    return WitnessPreparation(1, parent, successor(parent, label))


def provider(*, fault=None):
    return InMemoryStorageWitness(identity(), KEY, fault=fault)


def test_records_are_immutable_and_references_are_exact():
    transition = prepared()
    with pytest.raises(FrozenInstanceError):
        transition.candidate.sequence = 3
    with pytest.raises(FrozenInstanceError):
        transition.previous.witness.witness_id = digest("other")
    assert transition.candidate.previous_state_ref == transition.previous.state_ref
    assert commitment_ref(transition.candidate) == sha256(encode_commitment(transition.candidate).encode()).hexdigest()


@pytest.mark.parametrize("invalid", [
    lambda: replace(identity(), version=2),
    lambda: replace(identity(), generation=True),
    lambda: replace(identity(), witness_id="A" * 64),
    lambda: replace(identity(), key_fingerprint="missing"),
    lambda: identity(purpose="storage-continuity"),
    lambda: replace(initial(), version=2),
    lambda: replace(initial(), sequence=True),
    lambda: replace(initial(), previous_state_ref=digest("unexpected")),
    lambda: replace(initial(), previous_commitment_ref=digest("unexpected")),
    lambda: replace(initial(), privacy_ref="0" * 63),
    lambda: WitnessPreparation(1, initial(), replace(successor(initial()), witness=identity("other"))),
    lambda: WitnessPreparation(1, initial(), replace(successor(initial()), sequence=3)),
    lambda: WitnessPreparation(1, initial(), replace(successor(initial()), previous_state_ref=digest("other"))),
    lambda: WitnessPreparation(1, initial(), replace(successor(initial()), previous_commitment_ref=digest("other"))),
    lambda: WitnessInspection(WitnessDisposition.UNAVAILABLE, initial()),
    lambda: WitnessInspection(WitnessDisposition.PREPARED, initial()),
    lambda: WitnessInspection(WitnessDisposition.UNINITIALIZED, version=2),
    lambda: WitnessAcknowledgment("prepared", digest("candidate"), 1, digest("tag")),
    lambda: WitnessAcknowledgment(WitnessDisposition.FINALIZED, digest("candidate"), 1, digest("tag"), 2),
])
def test_contract_rejects_invalid_values(invalid):
    with pytest.raises(ValueError):
        invalid()


def test_deterministic_encoding_and_round_trip():
    transition = prepared()
    state = WitnessInspection(WitnessDisposition.PREPARED, transition.previous, transition)
    receipt = provider().initialize(transition.previous)
    for value, encode, decode in (
        (transition.previous.witness, encode_identity, decode_identity),
        (transition.previous, encode_commitment, decode_commitment),
        (transition, encode_preparation, decode_preparation),
        (state, encode_inspection, decode_inspection),
        (receipt, encode_acknowledgment, decode_acknowledgment),
    ):
        encoded = encode(value)
        assert encoded == encode(value) == encode(decode(encoded))
        assert decode(encoded) == value
        assert encoded == json.dumps(json.loads(encoded), sort_keys=True, separators=(",", ":"))


@pytest.mark.parametrize("payload", [
    "{}", "[]", "not json", '{"version":1,"version":1}',
    '{"version":NaN}', "x" * 8193,
])
def test_decoding_refuses_unknown_duplicate_or_unbounded_payload(payload):
    with pytest.raises(ValueError):
        decode_commitment(payload)


def test_decoding_refuses_unknown_versions_and_fields():
    data = json.loads(encode_commitment(initial()))
    data["version"] = 2
    with pytest.raises(ValueError):
        decode_commitment(json.dumps(data))
    data["version"] = 1
    data["extra"] = "not admitted"
    with pytest.raises(ValueError):
        decode_commitment(json.dumps(data))
    data.pop("extra")
    data["witness"]["purpose"] = "owner-authority"
    with pytest.raises(ValueError):
        decode_commitment(json.dumps(data))


def test_explicit_initialization_and_matching_acknowledgment():
    witness = provider()
    parent = initial()
    assert witness.inspect() == WitnessInspection(WitnessDisposition.UNINITIALIZED)
    receipt = witness.initialize(parent)
    assert receipt.disposition is WitnessDisposition.FINALIZED
    assert receipt.commitment_ref == commitment_ref(parent)
    assert witness.inspect() == WitnessInspection(WitnessDisposition.FINALIZED, parent)
    with pytest.raises(WitnessConflict):
        witness.initialize(parent)
    with pytest.raises(WitnessConflict):
        witness.initialize(initial(identity("other")))


def test_interrupted_initialization_keeps_exact_genesis_and_refuses_reset():
    def fault(name):
        if name == "after_initialize":
            raise OSError("lost synthetic acknowledgment")

    witness = provider(fault=fault)
    parent = initial()
    with pytest.raises(WitnessUncertain):
        witness.initialize(parent)
    assert witness.inspect() == WitnessInspection(WitnessDisposition.FINALIZED, parent)
    with pytest.raises(WitnessConflict):
        witness.initialize(parent)


def test_prepare_finalize_and_exact_idempotent_retries():
    witness = provider()
    transition = prepared()
    witness.initialize(transition.previous)
    first = witness.prepare(transition)
    assert witness.prepare(transition) == first
    assert first.disposition is WitnessDisposition.PREPARED
    assert first.commitment_ref == commitment_ref(transition.candidate)
    witness.verify_acknowledgment(first, transition.candidate)
    assert witness.inspect() == WitnessInspection(WitnessDisposition.PREPARED, transition.previous, transition)
    final = witness.finalize(transition)
    assert final.disposition is WitnessDisposition.FINALIZED
    assert final != first
    assert witness.finalize(transition) == final
    assert witness.prepare(transition) == final
    witness.verify_acknowledgment(final, transition.candidate)
    with pytest.raises(WitnessConflict):
        witness.verify_acknowledgment(first, transition.candidate)
    with pytest.raises(WitnessConflict):
        witness.verify_acknowledgment(replace(final, authenticator=digest("wrong-tag")), transition.candidate)
    with pytest.raises(WitnessConflict):
        witness.verify_acknowledgment(final, transition.previous)
    assert witness.inspect() == WitnessInspection(WitnessDisposition.FINALIZED, transition.candidate)


def test_conflicting_and_stale_commitments_never_advance():
    witness = provider()
    transition = prepared()
    alternate = prepared("alternate")
    witness.initialize(transition.previous)
    with pytest.raises(WitnessConflict):
        witness.finalize(transition)
    witness.prepare(transition)
    with pytest.raises(WitnessConflict):
        witness.prepare(alternate)
    with pytest.raises(WitnessConflict):
        witness.finalize(alternate)
    witness.finalize(transition)
    with pytest.raises(WitnessConflict):
        witness.prepare(alternate)
    assert witness.inspect().committed == transition.candidate


def test_wrong_key_and_installation_refuse_without_initialization():
    with pytest.raises(ValueError):
        InMemoryStorageWitness(identity(), bytes(reversed(KEY)))
    witness = provider()
    with pytest.raises(WitnessConflict):
        witness.initialize(initial(identity("other")))
    assert witness.inspect().disposition is WitnessDisposition.UNINITIALIZED


def test_concurrent_preparations_have_one_exact_winner():
    witness = provider()
    left, right = prepared("left"), prepared("right")
    witness.initialize(left.previous)
    start = Event()

    def run(transition):
        start.wait()
        try:
            return witness.prepare(transition)
        except WitnessConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [pool.submit(run, proposal) for proposal in (left, right)]
        start.set()
        results = [future.result() for future in outcomes]
    assert sum(isinstance(result, WitnessAcknowledgment) for result in results) == 1
    assert results.count("conflict") == 1
    state = witness.inspect()
    assert state.disposition is WitnessDisposition.PREPARED
    assert state.committed == left.previous
    assert state.prepared in (left, right)


@pytest.mark.parametrize("boundary,expected", [
    ("before_prepare", WitnessDisposition.FINALIZED),
    ("after_prepare", WitnessDisposition.PREPARED),
    ("before_finalize", WitnessDisposition.PREPARED),
    ("after_finalize", WitnessDisposition.FINALIZED),
])
def test_interrupted_boundaries_preserve_exact_state(boundary, expected):
    faults = {boundary}

    def fault(name):
        if name in faults:
            raise OSError("injected interruption")

    witness = provider(fault=fault)
    transition = prepared()
    witness.initialize(transition.previous)
    if boundary.endswith("finalize"):
        witness.prepare(transition)
    with pytest.raises(WitnessUncertain if boundary.startswith("after") else WitnessUnavailable):
        getattr(witness, "prepare" if "prepare" in boundary else "finalize")(transition)
    state = witness.inspect()
    assert state.disposition is expected
    assert state.committed == (transition.candidate if boundary == "after_finalize"
                               else transition.previous)
    faults.clear()
    if boundary == "after_finalize":
        assert witness.finalize(transition).commitment_ref == commitment_ref(transition.candidate)
    elif expected is WitnessDisposition.PREPARED:
        assert witness.prepare(transition).disposition is WitnessDisposition.PREPARED
        witness.finalize(transition)
    else:
        witness.prepare(transition)
        witness.finalize(transition)
    assert witness.inspect().committed == transition.candidate


def test_unavailable_and_uncertain_never_expose_positive_commitment():
    witness = provider()
    transition = prepared()
    initial_ack = witness.initialize(transition.previous)
    witness.set_available_for_test(False)
    assert witness.inspect() == WitnessInspection(WitnessDisposition.UNAVAILABLE)
    with pytest.raises(WitnessUnavailable):
        witness.prepare(transition)
    with pytest.raises(WitnessUnavailable):
        witness.verify_acknowledgment(initial_ack, transition.previous)
    witness.set_available_for_test(True)
    assert witness.inspect().committed == transition.previous
    witness._seal = digest("tampered")
    assert witness.inspect() == WitnessInspection(WitnessDisposition.UNCERTAIN)
    with pytest.raises(WitnessUncertain):
        witness.prepare(transition)


def test_malformed_internal_state_is_explicitly_uncertain():
    witness = provider()
    transition = prepared()
    witness.initialize(transition.previous)
    witness._state = None
    assert witness.inspect() == WitnessInspection(WitnessDisposition.UNCERTAIN)
    with pytest.raises(WitnessUncertain):
        witness.prepare(transition)


def test_retirement_and_reset_cannot_reinitialize_or_restore_access():
    witness = provider()
    parent = initial()
    witness.initialize(parent)
    assert witness.retire_for_test(parent) == WitnessInspection(WitnessDisposition.RETIRED, parent)
    with pytest.raises(WitnessConflict):
        witness.prepare(prepared())
    with pytest.raises(WitnessConflict):
        witness.initialize(parent)
    witness.simulate_reset_for_test()
    assert witness.inspect() == WitnessInspection(WitnessDisposition.UNCERTAIN)
    with pytest.raises(WitnessUncertain):
        witness.initialize(parent)


def test_installation_copy_cannot_roll_back_separately_held_fixture_witness():
    witness = provider()
    transition = prepared()
    local_image = {"state": transition.previous.state_ref}
    witness.initialize(transition.previous)
    old_image = dict(local_image)
    witness.prepare(transition)
    witness.finalize(transition)
    local_image["state"] = transition.candidate.state_ref
    local_image = old_image
    assert local_image["state"] == transition.previous.state_ref
    assert witness.inspect().committed == transition.candidate
    with pytest.raises(WitnessConflict):
        witness.prepare(prepared("stale-alternate"))
