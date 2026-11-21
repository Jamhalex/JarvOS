"""Inert, process-local storage-continuity witness for disposable fixtures."""

from hashlib import sha256
import hmac
from threading import Lock
from typing import Callable

from jarvos.continuity.witness import (
    StorageCommitment, WitnessAcknowledgment, WitnessConflict, WitnessDisposition,
    WitnessIdentity, WitnessInspection, WitnessPreparation, WitnessUnavailable,
    WitnessUncertain, commitment_ref, encode_inspection,
)


class InMemoryStorageWitness:
    """Retain one independently held fixture state; never supply authority.

    The caller owns this object separately from any copied installation tree.
    A new object has no knowledge of the old object. Neither memory nor HMAC
    establishes hardware custody or persistence across machine loss.
    """

    def __init__(self, identity: WitnessIdentity, key: bytes, *, fault: Callable[[str], None] | None = None):
        if type(identity) is not WitnessIdentity or type(key) is not bytes or len(key) != 32:
            raise ValueError("Exact synthetic witness identity and 32-byte key required")
        if not hmac.compare_digest(sha256(key).hexdigest(), identity.key_fingerprint):
            raise ValueError("Witness key differs from its exact identity")
        if fault is not None and not callable(fault):
            raise TypeError("Fault port must be callable")
        self.identity = identity
        self._key = key
        self._fault = fault
        self._lock = Lock()
        self._state = WitnessInspection(WitnessDisposition.UNINITIALIZED)
        self._seal = self._mac(encode_inspection(self._state).encode("ascii"))
        self._ever_initialized = False
        self._available = True

    def _mac(self, payload: bytes) -> str:
        return hmac.new(self._key, b"jarvos-storage-witness-v1\0" + payload, sha256).hexdigest()

    def _verified_state(self) -> WitnessInspection:
        if not self._available:
            raise WitnessUnavailable("Synthetic witness unavailable")
        try:
            encoded = encode_inspection(self._state).encode("ascii")
        except (TypeError, ValueError, AttributeError) as exc:
            raise WitnessUncertain("Synthetic witness state cannot be verified") from exc
        if (self._ever_initialized and self._state.disposition is WitnessDisposition.UNINITIALIZED
                or type(self._seal) is not str
                or not hmac.compare_digest(self._seal, self._mac(encoded))):
            raise WitnessUncertain("Synthetic witness state cannot be verified")
        return self._state

    def _publish(self, state: WitnessInspection) -> None:
        self._state = state
        self._seal = self._mac(encode_inspection(state).encode("ascii"))

    def _checkpoint(self, name: str, *, after: bool = False) -> None:
        if self._fault is None:
            return
        try:
            self._fault(name)
        except Exception as exc:
            if after:
                raise WitnessUncertain(f"Synthetic witness {name} acknowledgment uncertain") from exc
            raise WitnessUnavailable(f"Synthetic witness {name} unavailable") from exc

    def _ack(self, commitment: StorageCommitment, disposition: WitnessDisposition) -> WitnessAcknowledgment:
        reference = commitment_ref(commitment)
        payload = f"{disposition.value}:{commitment.sequence}:{reference}".encode("ascii")
        return WitnessAcknowledgment(disposition, reference, commitment.sequence, self._mac(payload))

    def inspect(self) -> WitnessInspection:
        with self._lock:
            try:
                return self._verified_state()
            except WitnessUnavailable:
                return WitnessInspection(WitnessDisposition.UNAVAILABLE)
            except WitnessUncertain:
                return WitnessInspection(WitnessDisposition.UNCERTAIN)

    def verify_acknowledgment(self, acknowledgment: WitnessAcknowledgment,
                              expected: StorageCommitment) -> None:
        if (type(acknowledgment) is not WitnessAcknowledgment
                or type(expected) is not StorageCommitment or expected.witness != self.identity):
            raise WitnessConflict("Exact witness acknowledgment required")
        with self._lock:
            state = self._verified_state()
            exact = self._ack(expected, acknowledgment.disposition)
            if (acknowledgment != exact
                    or (acknowledgment.disposition is WitnessDisposition.PREPARED
                        and (state.disposition is not WitnessDisposition.PREPARED
                             or state.prepared.candidate != expected))
                    or (acknowledgment.disposition is WitnessDisposition.FINALIZED
                        and (state.disposition is not WitnessDisposition.FINALIZED
                             or state.committed != expected))):
                raise WitnessConflict("Witness acknowledgment differs from current exact commitment")

    def initialize(self, initial: StorageCommitment) -> WitnessAcknowledgment:
        if type(initial) is not StorageCommitment or initial.witness != self.identity or initial.sequence != 0:
            raise WitnessConflict("Exact initial installation commitment required")
        with self._lock:
            state = self._verified_state()
            if self._ever_initialized or state.disposition is not WitnessDisposition.UNINITIALIZED:
                raise WitnessConflict("Witness cannot be reinitialized")
            self._checkpoint("before_initialize")
            self._publish(WitnessInspection(WitnessDisposition.FINALIZED, initial))
            self._ever_initialized = True
            self._checkpoint("after_initialize", after=True)
            return self._ack(initial, WitnessDisposition.FINALIZED)

    def prepare(self, transition: WitnessPreparation) -> WitnessAcknowledgment:
        if type(transition) is not WitnessPreparation or transition.previous.witness != self.identity:
            raise WitnessConflict("Preparation belongs to another witness")
        with self._lock:
            state = self._verified_state()
            if state.disposition is WitnessDisposition.PREPARED and state.prepared == transition:
                return self._ack(transition.candidate, WitnessDisposition.PREPARED)
            if state.disposition is WitnessDisposition.FINALIZED and state.committed == transition.candidate:
                return self._ack(transition.candidate, WitnessDisposition.FINALIZED)
            if state.disposition is not WitnessDisposition.FINALIZED or state.committed != transition.previous:
                raise WitnessConflict("Witness predecessor differs")
            self._checkpoint("before_prepare")
            self._publish(WitnessInspection(WitnessDisposition.PREPARED, state.committed, transition))
            self._checkpoint("after_prepare", after=True)
            return self._ack(transition.candidate, WitnessDisposition.PREPARED)

    def finalize(self, transition: WitnessPreparation) -> WitnessAcknowledgment:
        if type(transition) is not WitnessPreparation or transition.previous.witness != self.identity:
            raise WitnessConflict("Finalization belongs to another witness")
        with self._lock:
            state = self._verified_state()
            if state.disposition is WitnessDisposition.FINALIZED and state.committed == transition.candidate:
                return self._ack(transition.candidate, WitnessDisposition.FINALIZED)
            if state.disposition is not WitnessDisposition.PREPARED or state.prepared != transition:
                raise WitnessConflict("Exact prepared candidate required")
            self._checkpoint("before_finalize")
            self._publish(WitnessInspection(WitnessDisposition.FINALIZED, transition.candidate))
            self._checkpoint("after_finalize", after=True)
            return self._ack(transition.candidate, WitnessDisposition.FINALIZED)

    def retire_for_test(self, expected: StorageCommitment) -> WitnessInspection:
        """Explicit fixture retirement; no reset or recovery path follows."""
        with self._lock:
            state = self._verified_state()
            if state.disposition is not WitnessDisposition.FINALIZED or state.committed != expected:
                raise WitnessConflict("Retirement requires the exact finalized commitment")
            self._publish(WitnessInspection(WitnessDisposition.RETIRED, expected))
            return self._state

    def set_available_for_test(self, available: bool) -> None:
        if type(available) is not bool:
            raise ValueError("Boolean fixture availability required")
        with self._lock:
            self._available = available

    def simulate_reset_for_test(self) -> None:
        """Show that a retained process latch refuses a missing prior state."""
        with self._lock:
            self._state = WitnessInspection(WitnessDisposition.UNINITIALIZED)
            self._seal = self._mac(encode_inspection(self._state).encode("ascii"))
