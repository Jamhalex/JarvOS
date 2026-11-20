"""Pure transitions over immutable synthetic trust state."""

from dataclasses import dataclass, replace
from typing import Optional, Tuple
from uuid import UUID

from .contracts import (
    AuthorityIdentity,
    CleanupAcknowledgment,
    CleanupDirective,
    CleanupDisposition,
    CleanupStatus,
    DeviceIdentity,
    DeviceRef,
    DeviceSession,
    PairingAttempt,
    PairingOffer,
    PairingResponse,
    PairingStatus,
    Projection,
    ReadGrant,
    ReadRequest,
    TrustRefusal,
    require_id,
    require_number,
    require_type,
)
from .ports import Clock, DeviceCustody, OwnerAction, OwnerTarget, OwnerVerifier


@dataclass(frozen=True)
class TrustState:
    authority: AuthorityIdentity
    observed_at: int
    evidence_revision: int = 0
    closed: bool = False
    attempts: Tuple[PairingAttempt, ...] = ()
    devices: Tuple[DeviceIdentity, ...] = ()
    grants: Tuple[ReadGrant, ...] = ()
    retired: frozenset = frozenset()
    withdrawn: frozenset = frozenset()
    used_challenges: frozenset = frozenset()
    cleanup: Tuple[CleanupDisposition, ...] = ()


class TrustModel:
    """Compute candidate state only. Callers own commit, provenance and canonical decisions."""

    def __init__(self, authority: AuthorityIdentity, projection: Projection, policy_revision: int,
                 clock: Clock, owner: OwnerVerifier, custody: DeviceCustody) -> None:
        require_number(policy_revision, 1)
        require_type(authority, AuthorityIdentity)
        require_type(projection, Projection)
        self._authority = authority
        self._projection = projection
        self._policy_revision = policy_revision
        self._clock = clock
        self._owner = owner
        self._custody = custody

    def initial(self) -> TrustState:
        now = self._clock()
        require_number(now)
        return TrustState(self._authority, now)

    def observe(self, state: TrustState) -> TrustState:
        now = self._clock()
        require_number(now)
        if state.authority != self._authority or now < state.observed_at:
            raise TrustRefusal("authority continuity unavailable")
        attempts = tuple(replace(attempt, status=PairingStatus.EXPIRED)
                         if attempt.status_at(now) is PairingStatus.EXPIRED else attempt
                         for attempt in state.attempts)
        return replace(state, observed_at=now, attempts=attempts)

    def _approve(
        self, proof: bytes, action: OwnerAction, target: OwnerTarget,
    ) -> None:
        if type(proof) is not bytes or not proof or self._owner.approves(
            proof, self._authority, action, target,
        ) is not True:
            raise TrustRefusal("verified local owner approval required")

    @staticmethod
    def _active(state: TrustState) -> None:
        if state.closed:
            raise TrustRefusal("interoperability closed")

    @staticmethod
    def _attempt(state: TrustState, challenge: UUID) -> PairingAttempt:
        for attempt in state.attempts:
            if attempt.offer.challenge == challenge:
                return attempt
        raise TrustRefusal("unknown pairing attempt")

    @staticmethod
    def _update_attempt(state: TrustState, attempt: PairingAttempt, status: PairingStatus) -> TrustState:
        return replace(state, attempts=tuple(
            replace(item, status=status) if item is attempt else item for item in state.attempts
        ))

    def open_pairing(self, state: TrustState, offer: PairingOffer, approval: bytes) -> TrustState:
        require_type(offer, PairingOffer)
        state = self.observe(state)
        self._active(state)
        self._approve(approval, OwnerAction.OPEN_PAIRING, offer)
        if (offer.candidate.ref.authority != state.authority
                or not offer.validity.includes(state.observed_at)):
            raise TrustRefusal("invalid pairing authority or expiry")
        for attempt in state.attempts:
            prior = attempt.offer.candidate
            if attempt.offer.challenge == offer.challenge or (
                attempt.status in (PairingStatus.PENDING, PairingStatus.COMPLETED)
                and (prior.ref.device_id == offer.candidate.ref.device_id
                     or prior.key_fingerprint == offer.candidate.key_fingerprint)
            ):
                raise TrustRefusal("duplicate or ambiguous pairing identity")
        return replace(state, attempts=(*state.attempts, PairingAttempt(offer)))

    def complete_pairing(self, state: TrustState, response: PairingResponse, approval: bytes) -> TrustState:
        require_type(response, PairingResponse)
        state = self.observe(state)
        self._active(state)
        self._approve(approval, OwnerAction.COMPLETE_PAIRING, response)
        attempt = self._attempt(state, response.challenge)
        offer = attempt.offer
        if (attempt.status not in (PairingStatus.PENDING, PairingStatus.COMPLETED)
                or not offer.validity.includes(state.observed_at)
                or response.candidate != offer.candidate or response.transcript != offer.transcript
                or response.candidate.ref in state.retired
                or self._custody.verifies_pairing(offer, response) is not True):
            raise TrustRefusal("pairing proof or attempt unavailable")
        if attempt.status is PairingStatus.COMPLETED:
            return state
        state = self._update_attempt(state, attempt, PairingStatus.COMPLETED)
        return replace(state, devices=(*state.devices, response.candidate))

    def cancel_pairing(self, state: TrustState, challenge: UUID, approval: bytes) -> TrustState:
        require_id(challenge)
        state = self.observe(state)
        self._approve(approval, OwnerAction.CANCEL_PAIRING, challenge)
        attempt = self._attempt(state, challenge)
        if attempt.status is PairingStatus.CANCELLED:
            return state
        if attempt.status is not PairingStatus.PENDING:
            raise TrustRefusal("pairing attempt cannot be cancelled")
        return self._update_attempt(state, attempt, PairingStatus.CANCELLED)

    @staticmethod
    def _device(state: TrustState, ref: DeviceRef) -> DeviceIdentity:
        for device in state.devices:
            if device.ref == ref:
                return device
        raise TrustRefusal("device not enrolled")

    def issue_grant(self, state: TrustState, grant: ReadGrant, approval: bytes) -> TrustState:
        require_type(grant, ReadGrant)
        state = self.observe(state)
        self._active(state)
        self._approve(approval, OwnerAction.ISSUE_GRANT, grant)
        scope = grant.scope
        self._device(state, scope.device)
        if (scope.device in state.retired or scope.receipt in state.withdrawn
                or scope.projection != self._projection
                or grant.policy_revision != self._policy_revision
                or grant.evidence_revision != state.evidence_revision
                or not grant.validity.includes(state.observed_at)
                or state.observed_at >= grant.retain_until):
            raise TrustRefusal("grant binding or validity unavailable")
        if any(item.scope.receipt == scope.receipt or (
            item.scope.device == scope.device and item.scope.context != scope.context
        ) for item in state.grants):
            raise TrustRefusal("duplicate receipt or different device context")
        return replace(state, grants=(*state.grants, grant))

    def check_read(
        self, state: TrustState, request: ReadRequest, session: DeviceSession,
    ) -> Tuple[TrustState, ReadGrant]:
        """Consume a synthetic request binding and return its candidate grant."""
        require_type(request, ReadRequest)
        require_type(session, DeviceSession)
        state = self.observe(state)
        self._active(state)
        scope = request.scope
        device = self._device(state, scope.device)
        key = (session.session_id, request.challenge)
        if (device != session.identity or device.ref in state.retired
                or request.session_id != session.session_id or key in state.used_challenges
                or not session.validity.includes(state.observed_at)
                or self._custody.verifies_session(session, request) is not True):
            raise TrustRefusal("live request or device session unavailable")
        for grant in state.grants:
            if grant.scope == scope:
                if (scope.receipt in state.withdrawn or grant.policy_revision != self._policy_revision
                        or scope.projection != self._projection or not grant.validity.includes(state.observed_at)
                        or state.observed_at >= grant.retain_until):
                    break
                return replace(state, used_challenges=state.used_challenges | {key}), grant
        raise TrustRefusal("exact live read grant unavailable")

    @staticmethod
    def _deny(state: TrustState, grants: Tuple[ReadGrant, ...]) -> TrustState:
        revision = state.evidence_revision + 1
        require_number(revision)
        return replace(
            state, evidence_revision=revision,
            withdrawn=state.withdrawn | {grant.scope.receipt for grant in grants},
            cleanup=(*state.cleanup, *(CleanupDisposition(
                CleanupDirective(grant.scope.device, grant.scope.receipt, revision)
            ) for grant in grants if grant.scope.receipt not in state.withdrawn)),
        )

    def withdraw(self, state: TrustState, receipt: UUID, approval: bytes) -> TrustState:
        state = self.observe(state)
        require_id(receipt)
        self._approve(approval, OwnerAction.WITHDRAW, receipt)
        if receipt in state.withdrawn:
            return state
        grants = tuple(grant for grant in state.grants if grant.scope.receipt == receipt)
        state = self._deny(state, grants)
        return replace(state, withdrawn=state.withdrawn | {receipt})

    def retire(self, state: TrustState, ref: DeviceRef, approval: bytes) -> TrustState:
        require_type(ref, DeviceRef)
        state = self.observe(state)
        self._approve(approval, OwnerAction.RETIRE, ref)
        self._device(state, ref)
        if ref in state.retired:
            return state
        state = self._deny(state, tuple(grant for grant in state.grants if grant.scope.device == ref))
        return replace(state, retired=state.retired | {ref})

    def close(self, state: TrustState, approval: bytes) -> TrustState:
        state = self.observe(state)
        self._approve(approval, OwnerAction.CLOSE, state.authority)
        return state if state.closed else replace(self._deny(state, state.grants), closed=True)

    def acknowledge(self, state: TrustState, acknowledgment: CleanupAcknowledgment) -> TrustState:
        require_type(acknowledgment, CleanupAcknowledgment)
        state = self.observe(state)
        directive = acknowledgment.directive
        device = self._device(state, directive.device)
        if self._custody.verifies_cleanup(device, acknowledgment) is not True:
            raise TrustRefusal("invalid cleanup proof")
        for record in state.cleanup:
            if record.directive != directive:
                continue
            if record.status in (CleanupStatus.ACKNOWLEDGED, CleanupStatus.VERIFIED):
                return state
            return replace(state, cleanup=tuple(
                replace(item, status=CleanupStatus.ACKNOWLEDGED) if item is record else item
                for item in state.cleanup
            ))
        raise TrustRefusal("unknown or stale cleanup directive")
