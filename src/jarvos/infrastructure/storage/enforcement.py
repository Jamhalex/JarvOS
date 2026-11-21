"""Transactional local evidence and audit backing for the enforcement boundary."""

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
from secrets import token_bytes, token_urlsafe
import sqlite3
import stat
import time
from threading import Lock
from uuid import uuid4

from jarvos.governance.enforcement import (
    LIFECYCLE_AUDIT_REASONS, LIFECYCLE_COMMANDS, LIFECYCLE_POLICY_REVISION,
    ONBOARDING, REVOKED, STATES, require_rule,
)
from jarvos.temporal.contract import (ClockStatus, TemporalSource, TimeClassification,
                                      TimeUncertainty, TransactionTemporalContext, assess)
from jarvos.temporal.frontier import (ContinuityDisposition, ContinuityReason,
                                     InstallationBinding)
from jarvos.infrastructure.storage.temporal_frontier import TemporalFrontierRepository


_SCHEMA = """
CREATE TABLE IF NOT EXISTS installation_owner (
    id INTEGER PRIMARY KEY CHECK(id = 1), principal TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS installation_key (id INTEGER PRIMARY KEY, value BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    verifier TEXT PRIMARY KEY, principal TEXT NOT NULL, role TEXT NOT NULL,
    channel TEXT NOT NULL, issued REAL NOT NULL, expires REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS owner_session_provenance (
    verifier TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS receipts (
    id TEXT PRIMARY KEY, issuer TEXT NOT NULL, subject TEXT NOT NULL,
    binding TEXT NOT NULL, issued REAL NOT NULL, expires REAL NOT NULL,
    session TEXT, revoked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS challenges (
    verifier TEXT PRIMARY KEY, session TEXT NOT NULL, binding TEXT NOT NULL,
    receipt TEXT NOT NULL, channel TEXT NOT NULL, level INTEGER NOT NULL,
    issued REAL NOT NULL, expires REAL NOT NULL, declared REAL, consumed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS challenge_revisions (
    verifier TEXT PRIMARY KEY, revision INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY, session TEXT NOT NULL, binding TEXT NOT NULL,
    receipt TEXT NOT NULL, revision INTEGER NOT NULL, expires REAL NOT NULL, status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings_claims (
    claim TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS privacy_deletions (
    resource TEXT PRIMARY KEY, actor TEXT NOT NULL, version TEXT NOT NULL,
    content TEXT NOT NULL, intent_id TEXT NOT NULL, completed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS journal (
    id TEXT PRIMARY KEY, actor TEXT NOT NULL, kind TEXT NOT NULL,
    reference TEXT NOT NULL, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS lifecycle_dispositions (
    attempt TEXT PRIMARY KEY, actor TEXT NOT NULL, event_ref TEXT NOT NULL,
    command TEXT NOT NULL, source TEXT NOT NULL, source_revision INTEGER NOT NULL,
    authorization_id TEXT, disposition_id TEXT, outcome TEXT, reason TEXT,
    destination TEXT, resulting_revision INTEGER, policy_revision TEXT NOT NULL
);
"""

def _digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def _binding(key, operation, phase, resource, purpose, scopes):
    if not all(isinstance(value, str) and value for value in (operation, phase, resource, purpose)):
        raise PermissionError("EVIDENCE_SCOPE_MISMATCH")
    if isinstance(scopes, str) or not scopes or any(not isinstance(scope, str) or not scope for scope in scopes):
        raise PermissionError("EVIDENCE_SCOPE_MISMATCH")
    normalized = json.dumps([operation, phase, resource, purpose, sorted(set(scopes))], separators=(",", ":"))
    return hmac.new(key, normalized.encode("utf-8"), sha256).hexdigest()


class LocalEnforcementStore:
    def __init__(self, directory, *, clock=time.time, verify_presence=None, enrolled_only=False,
                 require_initialized=False, temporal_source: TemporalSource | None = None,
                 temporal_validation=False, durable_temporal_binding: InstallationBinding | None = None,
                 durable_temporal_root=None, durable_temporal_path_check=None):
        self.directory = Path(directory)
        self.clock = clock
        self.verify_presence = verify_presence
        self.enrolled_only = enrolled_only
        self.require_initialized = require_initialized
        self.temporal_source = temporal_source
        if temporal_validation and temporal_source is None:
            raise ValueError("Temporal validation requires an explicit source")
        self.temporal_validation = temporal_validation
        self.durable_temporal_binding = durable_temporal_binding
        if durable_temporal_binding is not None:
            root = Path(durable_temporal_root) if durable_temporal_root is not None else None
            if (not temporal_validation or not require_initialized
                    or not isinstance(durable_temporal_binding, InstallationBinding)
                    or root is None or not root.is_absolute() or root.resolve() != root
                    or self.directory != root / "governance"
                    or not callable(durable_temporal_path_check)):
                raise ValueError("Durable temporal fixture requires a validated installation")
            # Import here to avoid the runtime-root module's existing schema import cycle.
            from jarvos.infrastructure.storage.runtime_root import validate_installation

            validate_installation(root, os.getuid(), check=durable_temporal_path_check)
        elif durable_temporal_root is not None or durable_temporal_path_check is not None:
            raise ValueError("Durable temporal fixture arguments require an installation binding")
        self._temporal_lock = Lock()
        self._previous_temporal_reading = None

    @contextmanager
    def transaction(self, *, foreign_keys=False):
        if not self.require_initialized:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        metadata = self.directory.lstat()
        if not stat.S_ISDIR(metadata.st_mode) or (
            os.name == "posix" and (metadata.st_uid != os.getuid() or metadata.st_mode & 0o077)
        ):
            raise PermissionError("Enforcement store must be owner-only")
        path = self.directory / "enforcement.sqlite3"
        flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        if not self.require_initialized:
            flags |= os.O_CREAT
        fd = os.open(str(path), flags, 0o600)
        try:
            metadata = os.fstat(fd)
            if not stat.S_ISREG(metadata.st_mode) or (
                os.name == "posix"
                and (metadata.st_uid != os.getuid() or metadata.st_mode & 0o077 or metadata.st_nlink != 1)
            ):
                raise PermissionError("Enforcement database must be owner-only")
        finally:
            os.close(fd)
        if self.require_initialized:
            db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)
        else:
            db = sqlite3.connect(str(path), timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA synchronous = FULL")
            if foreign_keys:
                db.execute("PRAGMA foreign_keys = ON")
            if not self.require_initialized:
                db.executescript(_SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            if self.durable_temporal_binding is not None:
                repo = TemporalFrontierRepository(db, self.durable_temporal_binding)
                frontier = repo.load()
                if frontier.disposition is not ContinuityDisposition.ACTIVE:
                    raise PermissionError("TEMPORAL_FRONTIER_SUSPENDED")
                with ExitStack() as stack:
                    try:
                        temporal = stack.enter_context(TransactionTemporalContext(self.temporal_source))
                    except Exception as exc:
                        self._suspend_durable_time(db, repo, frontier, ContinuityReason.SOURCE_UNAVAILABLE)
                        raise PermissionError("TEMPORAL_EVIDENCE_UNAVAILABLE") from exc
                    reason = self._durable_time_reason(frontier.reading, temporal.reading)
                    if reason is not None:
                        self._suspend_durable_time(db, repo, frontier, reason)
                        raise PermissionError("TEMPORAL_EVIDENCE_UNCERTAIN")
                    repo.stage_accept(frontier, temporal.reading)
                    with db:
                        yield db
            elif self.temporal_source is None:
                with db:
                    yield db
            else:
                with TransactionTemporalContext(self.temporal_source) as temporal:
                    if self.temporal_validation:
                        self._validate_fixture_time(temporal.reading)
                    with db:
                        yield db
        finally:
            db.close()

    def _key(self, db):
        row = db.execute("SELECT value FROM installation_key WHERE id = 1").fetchone()
        if row is None:
            if self.require_initialized:
                raise PermissionError("Canonical runtime installation key is unavailable")
            key = token_bytes(32)
            db.execute("INSERT INTO installation_key VALUES (1, ?)", (key,))
            return key
        return row["value"]

    def _validate_fixture_time(self, reading):
        if (reading.wall_status is not ClockStatus.AVAILABLE
                or reading.monotonic_status is not ClockStatus.AVAILABLE
                or reading.boot_status is not ClockStatus.AVAILABLE
                or reading.uncertainty is not TimeUncertainty.NONE_CLAIMED):
            raise PermissionError("TEMPORAL_EVIDENCE_UNAVAILABLE")
        with self._temporal_lock:
            assessment = assess(self._previous_temporal_reading, reading)
            if assessment.classification not in {TimeClassification.INITIAL, TimeClassification.CONSISTENT}:
                raise PermissionError("TEMPORAL_EVIDENCE_UNCERTAIN")
            self._previous_temporal_reading = reading

    @staticmethod
    def _durable_time_reason(previous, current):
        if (current.wall_status is not ClockStatus.AVAILABLE
                or current.monotonic_status is not ClockStatus.AVAILABLE
                or current.boot_status is not ClockStatus.AVAILABLE
                or current.uncertainty is not TimeUncertainty.NONE_CLAIMED):
            return ContinuityReason.SOURCE_UNAVAILABLE
        classification = assess(previous, current).classification
        return {
            TimeClassification.CONSISTENT: None,
            TimeClassification.WALL_REGRESSION: ContinuityReason.WALL_REGRESSION,
            TimeClassification.FORWARD_MOVEMENT: ContinuityReason.FORWARD_MOVEMENT,
            TimeClassification.BOOT_CHANGED: ContinuityReason.BOOT_CHANGED,
            TimeClassification.ELAPSED_INCONSISTENCY: ContinuityReason.ELAPSED_INCONSISTENCY,
        }.get(classification, ContinuityReason.SOURCE_UNAVAILABLE)

    @staticmethod
    def _suspend_durable_time(db, repo, frontier, reason):
        try:
            repo.stage_disposition(frontier, ContinuityDisposition.SUSPENDED, reason)
            db.commit()
        except (sqlite3.Error, PermissionError):
            db.rollback()
            raise PermissionError("TEMPORAL_CONTINUITY_UNAVAILABLE") from None

    def _authorization_now(self):
        if not self.temporal_validation:
            return self.clock()
        from jarvos.temporal.contract import current_transaction_time

        reading = current_transaction_time().reading
        return reading.observed_at_utc.timestamp()

    def _append(self, db, actor, kind, reference):
        return self._append_actor(db, _digest(actor), kind, reference)

    def _append_actor(self, db, actor, kind, reference):
        audit_id = uuid4().hex
        db.execute("INSERT INTO journal VALUES (?, ?, ?, ?, ?)",
                   (audit_id, actor, kind, reference, self._authorization_now()))
        return audit_id

    def issue_session(self, principal, role, channel):
        # Only trusted local composition supplies the platform presence verifier.
        if role not in {"owner", "agent"} or not principal or not channel or self.verify_presence is None or not self.verify_presence(principal, role, channel):
            raise PermissionError("ACTOR_UNVERIFIED")
        token = token_urlsafe(32)
        with self.transaction() as db:
            now = self._authorization_now()
            db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, 0)",
                       (_digest(token), principal, role, channel, now, now + 300))
            self._append(db, principal, "session.issue", "")
        return token

    def issue_owner_session(self, principal, *, enroll=False):
        if self.verify_presence is None or not self.verify_presence(principal, "owner", "native"):
            raise PermissionError("ACTOR_UNVERIFIED")
        token = token_urlsafe(32)
        with self.transaction() as db:
            row = db.execute("SELECT principal FROM installation_owner WHERE id = 1").fetchone()
            if enroll:
                if row is not None:
                    raise PermissionError("Owner already enrolled")
                db.execute("INSERT INTO installation_owner VALUES (1, ?)", (principal,))
                self._append(db, principal, "owner.enroll", "")
            elif row is None or row["principal"] != principal:
                raise PermissionError("Owner is not enrolled")
            now = self._authorization_now()
            db.execute("INSERT INTO sessions VALUES (?, ?, 'owner', 'native', ?, ?, 0)",
                       (_digest(token), principal, now, now + 300))
            db.execute("INSERT INTO owner_session_provenance VALUES (?)", (_digest(token),))
            self._append(db, principal, "session.issue", "")
        return token

    def authorize_session(self, token, operation, phase, state):
        with self.transaction() as db:
            actor = self._session(db, token)
            require_rule(operation, phase, state, actor["role"])
            return self._append(db, actor["principal"], f"{operation}.{phase}", "")

    def _session(self, db, token):
        if not isinstance(token, str) or not token:
            raise PermissionError("ACTOR_UNVERIFIED")
        actor = db.execute("SELECT * FROM sessions WHERE verifier = ?", (_digest(token),)).fetchone()
        now = self._authorization_now()
        if self.enrolled_only and actor is not None:
            owner = db.execute("SELECT principal FROM installation_owner WHERE id = 1").fetchone()
            trusted = db.execute("SELECT 1 FROM owner_session_provenance WHERE verifier = ?",
                                 (actor["verifier"],)).fetchone()
            if owner is None or owner["principal"] != actor["principal"] or actor["role"] != "owner" or trusted is None:
                raise PermissionError("ACTOR_UNVERIFIED")
        if actor is None or actor["revoked"] or not actor["issued"] <= now < actor["expires"]:
            raise PermissionError("ACTOR_UNVERIFIED")
        return actor

    def authorize_bound_read(self, token, state, reference, *, operation, phase, resource, purpose, scopes):
        if phase != "read":
            raise PermissionError("UNKNOWN_OPERATION")
        with self.transaction() as db:
            actor = self._session(db, token)
            require_rule(operation, phase, state, actor["role"])
            binding = _binding(self._key(db), operation, phase, resource, purpose, scopes)
            self._receipt(db, actor, reference, binding)
            return self._append(db, actor["principal"], operation + ".read", reference)

    def authorize_bound_reads(self, token, state, requests):
        with self.transaction() as db:
            actor = self._session(db, token)
            for reference, request in requests:
                if request["phase"] != "read":
                    raise PermissionError("UNKNOWN_OPERATION")
                require_rule(request["operation"], request["phase"], state, actor["role"])
                self._receipt(db, actor, reference, _binding(self._key(db), **request))
                self._append(db, actor["principal"], request["operation"] + ".read", reference)

    def authorize_heartbeat(self, token, state, resource, receipt=None):
        with self.transaction() as db:
            actor = self._session(db, token)
            require_rule("heartbeat", "read", state, actor["role"])
            if receipt:
                binding = _binding(self._key(db), "heartbeat", "read", resource, "echo", ["local.echo"])
                self._receipt(db, actor, receipt, binding)
            return self._append(db, actor["principal"], "heartbeat.read", receipt or "")

    def authorize_transition(self, token, state, reference, resource, *, command, event_id, revision, replay_binding=None):
        if ONBOARDING.get(command) != state and not (
            command in {"pause_system", "resume_system", "revoke_consent"}
            and state not in {"REVOKED", "ERROR_SAFE"}
        ):
            raise PermissionError("STATE_FORBIDS_OPERATION")
        with self.transaction() as db:
            actor = self._session(db, token)
            if actor["role"] != "owner":
                raise PermissionError("ACTOR_UNVERIFIED")
            key = self._key(db)
            binding = _binding(key, "lifecycle", "transition", resource, command, ["lifecycle.transition"])
            self._receipt(db, actor, reference, binding)
            principal = _digest(actor["principal"])
            fingerprint = hmac.new(key, f"{principal}:{reference}:{binding}".encode("ascii"), sha256).hexdigest()
            if replay_binding is not None:
                if not hmac.compare_digest(fingerprint.encode("ascii"), replay_binding.encode("utf-8")):
                    raise PermissionError("EVIDENCE_SCOPE_MISMATCH")
                return principal, fingerprint, None
            attempt, event_ref = self._lifecycle_refs(key, principal, event_id, resource, reference)
            if db.execute("SELECT 1 FROM lifecycle_dispositions WHERE actor = ? AND event_ref = ?",
                          (principal, event_ref)).fetchone():
                raise PermissionError("HISTORICAL_EVENT")
            audit_id = self._append_actor(db, principal, "lifecycle.authorize", event_ref)
            db.execute(
                "INSERT INTO lifecycle_dispositions "
                "(attempt, actor, event_ref, command, source, source_revision, authorization_id, policy_revision) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (attempt, principal, event_ref, command, state, revision, audit_id, LIFECYCLE_POLICY_REVISION),
            )
            return principal, fingerprint, attempt

    @staticmethod
    def _lifecycle_refs(key, principal, event_id, resource, receipt):
        def masked(fields):
            encoded = json.dumps(fields, ensure_ascii=True, separators=(",", ":")).encode("ascii")
            return hmac.new(key, encoded, sha256).hexdigest()
        return masked(["attempt", principal, resource, receipt]), masked(["event", principal, event_id])

    def reject_transition(self, token, event_id, command, resource, receipt, source, revision, reason):
        with self.transaction() as db:
            try:
                actor = self._session(db, token)
            except PermissionError:
                return
            if actor["role"] != "owner":
                return
            principal = _digest(actor["principal"])
            key = self._key(db)
            attempt, event_ref = self._lifecycle_refs(key, principal, event_id, resource, receipt)
            prior = db.execute("SELECT outcome FROM lifecycle_dispositions WHERE attempt = ?", (attempt,)).fetchone()
            if prior is not None and prior["outcome"] in {"committed", "interrupted"}:
                # A later refusal must preserve the original disposition and its audit ID.
                attempt = hmac.new(key, f"refused:{attempt}:{reason}".encode("ascii"), sha256).hexdigest()
            db.execute(
                "INSERT OR IGNORE INTO lifecycle_dispositions "
                "(attempt, actor, event_ref, command, source, source_revision, policy_revision) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (attempt, principal, event_ref, command if command in LIFECYCLE_COMMANDS else "",
                 source if source in STATES else "", revision, LIFECYCLE_POLICY_REVISION),
            )
            self._finish_transition(db, attempt, "refused", reason)

    def _finish_transition(self, db, attempt, outcome, reason, destination=None, revision=None):
        row = db.execute("SELECT * FROM lifecycle_dispositions WHERE attempt = ?", (attempt,)).fetchone()
        if row is None or reason not in LIFECYCLE_AUDIT_REASONS:
            raise PermissionError("Lifecycle disposition unavailable")
        if outcome == "committed" and (
            row["authorization_id"] is None or destination not in STATES or revision != row["source_revision"] + 1
        ):
            raise PermissionError("Lifecycle disposition inconsistent")
        if row["disposition_id"] is not None:
            if outcome == "committed" and (row["outcome"], row["destination"], row["resulting_revision"]) != (
                outcome, destination, revision
            ):
                raise PermissionError("Lifecycle disposition conflict")
            return
        audit_id = self._append_actor(db, row["actor"], f"lifecycle.{outcome}", row["event_ref"])
        db.execute(
            "UPDATE lifecycle_dispositions SET disposition_id=?, outcome=?, reason=?, destination=?, "
            "resulting_revision=? WHERE attempt=?",
            (audit_id, outcome, reason, destination, revision, attempt),
        )

    def commit_transition(self, attempt, destination, revision):
        reason = "CONTAINMENT" if destination == "ERROR_SAFE" else "COMMITTED"
        with self.transaction() as db:
            self._finish_transition(db, attempt, "committed", reason, destination, revision)

    def recover_interrupted_transitions(self):
        """Called under the lifecycle writer lock after committed intents are projected."""
        with self.transaction() as db:
            for row in db.execute("SELECT attempt FROM lifecycle_dispositions WHERE disposition_id IS NULL").fetchall():
                self._finish_transition(db, row["attempt"], "interrupted", "INTERRUPTED_BEFORE_COMMIT")

    def verify_lifecycle_owner(self, token):
        with self.transaction() as db:
            if self._session(db, token)["role"] != "owner":
                raise PermissionError("ACTOR_UNVERIFIED")

    def revoke_session(self, token):
        with self.transaction() as db:
            actor = self._session(db, token)
            db.execute("UPDATE sessions SET revoked = 1 WHERE verifier = ?", (actor["verifier"],))
            self._append(db, actor["principal"], "session.revoke", "")

    def grant(self, token, state, *, operation, phase, resource, purpose, scopes, expires, declared, session_bound=True):
        if declared is not True:
            raise PermissionError("Explicit declaration required")
        with self.transaction() as db:
            return self._grant(
                db, token, state, operation=operation, phase=phase, resource=resource,
                purpose=purpose, scopes=scopes, expires=expires, session_bound=session_bound,
            )

    def _grant(self, db, token, state, *, operation, phase, resource, purpose, scopes, expires, session_bound=True):
        binding = _binding(self._key(db), operation, phase, resource, purpose, scopes)
        actor = self._session(db, token)
        require_rule("consent", "grant", state, actor["role"])
        if state not in {"MINIMAL_CORE_ACTIVE", "OPERATIONAL"} and phase != "transition":
            raise PermissionError("Setup grants are transition-bound")
        now = self._authorization_now()
        if not now < expires < float("inf"):
            raise PermissionError("Consent requires finite expiry")
        reference = "local:" + uuid4().hex
        db.execute("INSERT INTO receipts VALUES (?, ?, ?, ?, ?, ?, ?, 0)", (
            reference, actor["principal"], actor["principal"], binding, now,
            expires, actor["verifier"] if session_bound else None,
        ))
        self._append(db, actor["principal"], "consent.grant", reference)
        return reference

    def _receipt(self, db, actor, reference, binding):
        row = db.execute("SELECT * FROM receipts WHERE id = ?", (reference,)).fetchone()
        if row is None or row["binding"] != binding or row["subject"] != actor["principal"]:
            raise PermissionError("EVIDENCE_SCOPE_MISMATCH")
        if row["revoked"]:
            raise PermissionError("CONSENT_REVOKED")
        if not row["issued"] <= self._authorization_now() < row["expires"]:
            raise PermissionError("CONSENT_EXPIRED")
        if row["session"] is not None and row["session"] != actor["verifier"]:
            raise PermissionError("ACTOR_UNVERIFIED")
        return row

    def inspect(self, token, state):
        with self.transaction() as db:
            actor = self._session(db, token)
            require_rule("consent", "inspect", state, actor["role"])
            rows = db.execute("SELECT id, issued, expires, revoked FROM receipts WHERE issuer = ?",
                              (actor["principal"],)).fetchall()
            self._append(db, actor["principal"], "consent.inspect", "")
            return [dict(row) for row in rows]

    def withdraw(self, token, state, reference):
        with self.transaction() as db:
            actor = self._session(db, token)
            require_rule("consent", "withdraw", state, actor["role"])
            changed = db.execute(
                "UPDATE receipts SET revoked = 1 WHERE id = ? AND issuer = ? AND revoked = 0",
                (reference, actor["principal"]),
            )
            if changed.rowcount:
                self._append(db, actor["principal"], "consent.withdraw", reference)
            return bool(changed.rowcount)

    def delete_private_data(self, token, state, resource, prepare):
        """Persist the exact-version intent before unlinking; retry only that version."""
        with self.transaction() as db:
            actor = self._session(db, token)
            require_rule("personal_data", "delete", state, actor["role"])
            subject = _digest(actor["principal"])
            reference = hmac.new(self._key(db), resource.encode("utf-8"), sha256).hexdigest()
            pending = db.execute("SELECT * FROM privacy_deletions WHERE resource = ?", (reference,)).fetchone()
            if pending is not None and pending["actor"] != subject:
                raise PermissionError("Record is not eligible")
            version, content, remove = prepare()
            if pending is None:
                if version is None:
                    return None
                if content is None:
                    raise PermissionError("Vault item missing without a deletion intent")
                intent_id = self._append(db, actor["principal"], "privacy.delete.intent", reference)
                db.execute("INSERT INTO privacy_deletions VALUES (?, ?, ?, ?, ?, 0)",
                           (reference, subject, version, content, intent_id))
            else:
                intent_id = pending["intent_id"]
                if pending["completed"]:
                    if version is not None:
                        raise PermissionError("Vault item changed since deletion")
                    return intent_id
                if version is not None and (
                    version != pending["version"] or content not in (None, pending["content"])
                ):
                    raise PermissionError("Vault item changed since deletion")

        if remove is not None:
            remove()

        with self.transaction() as db:
            completed = db.execute(
                "UPDATE privacy_deletions SET completed = 1 WHERE resource = ? AND completed = 0", (reference,)
            )
            if completed.rowcount:
                self._append(db, actor["principal"], "privacy.delete.completed", reference)
        return intent_id

    def audit(self, token, state=REVOKED):
        """Project owner audit even when the independent lifecycle snapshot is unavailable."""
        with self.transaction() as db:
            actor = self._session(db, token)
            require_rule("audit", "read", state, actor["role"])
            rows = db.execute(
                "SELECT id, kind, reference, created FROM journal WHERE actor = ? OR "
                "(actor = ? AND kind IN ('execution.succeeded', 'execution.failed', 'execution.uncertain', "
                "'execution.invalidated') AND EXISTS ("
                "SELECT 1 FROM claims JOIN sessions ON sessions.verifier = claims.session "
                "WHERE claims.id = journal.reference AND sessions.principal = ?)) ORDER BY rowid",
                (_digest(actor["principal"]), _digest("runtime"), actor["principal"]),
            ).fetchall()
            dispositions = {}
            for row in db.execute(
                "SELECT authorization_id, disposition_id, outcome, reason, command, source, source_revision, "
                "destination, resulting_revision, policy_revision FROM lifecycle_dispositions WHERE actor = ?",
                (_digest(actor["principal"]),),
            ):
                detail = dict(row)
                detail["outcome"] = detail["outcome"] or "pending"
                for audit_id in (row["authorization_id"], row["disposition_id"]):
                    if audit_id is not None:
                        dispositions[audit_id] = detail
            self._append(db, actor["principal"], "audit.read", "")
            return [
                {**dict(row), "lifecycle": dispositions[row["id"]]} if row["id"] in dispositions else dict(row)
                for row in rows
            ]

    def challenge(self, token, state, reference, *, level, operation, resource, purpose, scopes, revision=None):
        if level not in (2, 3):
            raise PermissionError("Unsupported confirmation level")
        with self.transaction() as db:
            binding = _binding(self._key(db), operation, "execute", resource, purpose, scopes)
            actor = self._session(db, token)
            require_rule(operation, "execute", state, actor["role"])
            self._receipt(db, actor, reference, binding)
            return self._issue_challenge(db, actor, reference, binding, level, revision)

    def _issue_challenge(self, db, actor, reference, binding, level, revision):
        challenge = token_urlsafe(32)
        now = self._authorization_now()
        db.execute("INSERT INTO challenges VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, 0)", (
            _digest(challenge), actor["verifier"], binding, reference, actor["channel"], level, now, now + 300,
        ))
        if revision is not None:
            db.execute("INSERT INTO challenge_revisions VALUES (?, ?)", (_digest(challenge), revision))
        self._append(db, actor["principal"], "confirmation.challenge", "")
        return challenge

    def _challenge(self, db, actor, challenge):
        row = db.execute("SELECT * FROM challenges WHERE verifier = ?", (_digest(challenge),)).fetchone()
        if row is None or row["session"] != actor["verifier"] or row["channel"] != actor["channel"]:
            raise PermissionError("ACTOR_UNVERIFIED")
        if row["consumed"]:
            raise PermissionError("CONFIRMATION_CONSUMED")
        if not row["issued"] <= self._authorization_now() < row["expires"]:
            raise PermissionError("CONFIRMATION_EXPIRED")
        return row

    def declare(self, token, challenge, statement):
        if not isinstance(statement, str) or "i consent" not in statement.lower():
            raise PermissionError("Explicit declaration required")
        with self.transaction() as db:
            actor = self._session(db, token)
            row = self._challenge(db, actor, challenge)
            if row["level"] != 3:
                raise PermissionError("Unexpected declaration")
            self._receipt(db, actor, row["receipt"], row["binding"])
            if row["declared"] is None:
                db.execute("UPDATE challenges SET declared = ? WHERE verifier = ?", (self._authorization_now(), row["verifier"]))
                self._append(db, actor["principal"], "confirmation.declare", "")

    def reserve(self, token, challenge, state, revision, *, operation, resource, purpose, scopes, check_policy):
        with self.transaction() as db:
            binding = _binding(self._key(db), operation, "execute", resource, purpose, scopes)
            actor = self._session(db, token)
            require_rule(operation, "execute", state, actor["role"])
            row = self._challenge(db, actor, challenge)
            if operation == "settings":
                issued = db.execute("SELECT revision FROM challenge_revisions WHERE verifier = ?",
                                    (row["verifier"],)).fetchone()
                if issued is None or issued["revision"] != revision:
                    raise PermissionError("STALE_REVISION")
                if db.execute(
                    "SELECT 1 FROM claims JOIN settings_claims ON claims.id = settings_claims.claim "
                    "WHERE status IN ('reserved', 'started', 'uncertain') LIMIT 1"
                ).fetchone():
                    raise PermissionError("Prior settings claim requires reconciliation")
            if row["binding"] != binding:
                raise PermissionError("EVIDENCE_SCOPE_MISMATCH")
            self._receipt(db, actor, row["receipt"], binding)
            if row["level"] == 3 and (row["declared"] is None or self._authorization_now() < row["declared"] + 5):
                raise PermissionError("CONFIRMATION_TOO_EARLY")
            if check_policy() is not True:
                raise PermissionError("POLICY_DENIED")
            claim = uuid4().hex
            db.execute("UPDATE challenges SET consumed = 1 WHERE verifier = ?", (row["verifier"],))
            db.execute("INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, 'reserved')", (
                claim, actor["verifier"], binding, row["receipt"], revision, self._authorization_now() + 10,
            ))
            if operation == "settings":
                db.execute("INSERT INTO settings_claims VALUES (?)", (claim,))
            self._append(db, actor["principal"], "execution.reserve", claim)
            return claim

    def start(self, token, claim, state, revision, *, operation, resource, purpose, scopes, check_policy):
        with self.transaction() as db:
            binding = _binding(self._key(db), operation, "execute", resource, purpose, scopes)
            actor = self._session(db, token)
            require_rule(operation, "execute", state, actor["role"])
            row = db.execute("SELECT * FROM claims WHERE id = ?", (claim,)).fetchone()
            if (row is None or row["session"] != actor["verifier"] or row["binding"] != binding
                    or row["status"] != "reserved" or row["revision"] != revision
                    or self._authorization_now() >= row["expires"]):
                raise PermissionError("STALE_REVISION")
            self._receipt(db, actor, row["receipt"], binding)
            if check_policy() is not True:
                raise PermissionError("POLICY_DENIED")
            db.execute("UPDATE claims SET status = 'started' WHERE id = ?", (claim,))
            self._append(db, actor["principal"], "execution.start", claim)

    def report(self, claim, outcome):
        if outcome not in {"succeeded", "failed", "uncertain"}:
            raise ValueError("Invalid execution outcome")
        with self.transaction() as db:
            changed = db.execute("UPDATE claims SET status = ? WHERE id = ? AND status = 'started'",
                                 (outcome, claim))
            if changed.rowcount:
                self._append(db, "runtime", "execution." + outcome, claim)
            return bool(changed.rowcount)

    def _reconcile(self, db):
        rows = db.execute("SELECT id, status FROM claims WHERE status IN ('started', 'reserved')").fetchall()
        counts = {"invalidated": 0, "uncertain": 0}
        for row in rows:
            status = "uncertain" if row["status"] == "started" else "invalidated"
            db.execute("UPDATE claims SET status = ? WHERE id = ?", (status, row["id"]))
            self._append(db, "runtime", "execution." + status, row["id"])
            counts[status] += 1
        return counts

    def reconcile(self):
        """Quiescent recovery only. This routine never dispatches."""
        with self.transaction() as db:
            return self._reconcile(db)

    def reconcile_owner(self, token, state, *, confirmed):
        if confirmed is not True:
            raise PermissionError("Explicit reconciliation confirmation required")
        with self.transaction() as db:
            actor = self._session(db, token)
            require_rule("recovery", "recover", state, actor["role"])
            audit_id = self._append(db, actor["principal"], "recovery.reconcile", "")
            return {**self._reconcile(db), "audit_id": audit_id}
