"""Explicit disposable repository for a frontier in canonical SQLite."""

from dataclasses import replace
from hashlib import sha256
import sqlite3

from jarvos.temporal.contract import ClockReading
from jarvos.temporal.frontier import (
    ContinuityDisposition, ContinuityReason, FrontierRecord, InstallationBinding,
    MAX_SEQUENCE, VERSION, decode_frontier, encode_frontier,
)


_TABLE = "temporal_frontier"
_SCHEMA = "CREATE TABLE temporal_frontier (id INTEGER PRIMARY KEY CHECK(id = 1), payload TEXT NOT NULL)"
_FRESH_TABLES = (
    "installation_owner", "sessions", "owner_session_provenance", "receipts",
    "challenges", "challenge_revisions", "claims", "settings_claims",
    "privacy_deletions", "journal", "lifecycle_dispositions",
)


class TemporalFrontierRepository:
    """Stage evidence inside an existing BEGIN IMMEDIATE; never authorize."""

    def __init__(self, db: sqlite3.Connection, installation: InstallationBinding):
        if not isinstance(db, sqlite3.Connection) or not isinstance(installation, InstallationBinding):
            raise TypeError("Canonical SQLite connection and installation binding required")
        self.db = db
        self.installation = installation

    def _canonical_key(self):
        if not self.db.in_transaction:
            raise RuntimeError("Temporal frontier requires an admitted canonical transaction")
        try:
            rows = self.db.execute("SELECT id, value FROM installation_key LIMIT 2").fetchall()
        except sqlite3.Error as exc:
            raise PermissionError("TEMPORAL_INSTALLATION_INVALID") from exc
        if (len(rows) != 1 or rows[0][0] != 1 or type(rows[0][1]) is not bytes
                or len(rows[0][1]) != 32
                or sha256(rows[0][1]).hexdigest() != self.installation.fingerprint):
            raise PermissionError("TEMPORAL_INSTALLATION_INVALID")

    def initialize_fresh(self, reading: ClockReading) -> FrontierRecord:
        """Explicit genesis only; caller must already own the disposable transaction."""
        self._canonical_key()
        try:
            existing = self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE name = ? LIMIT 1", (_TABLE,),
            ).fetchone()
            if existing is not None or any(
                self.db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None
                for table in _FRESH_TABLES
            ):
                raise PermissionError("TEMPORAL_FRONTIER_NOT_FRESH")
            frontier = FrontierRecord(VERSION, self.installation, 1, reading)
            self.db.execute(_SCHEMA)
            self.db.execute("INSERT INTO temporal_frontier VALUES (1, ?)", (encode_frontier(frontier),))
            return frontier
        except sqlite3.Error as exc:
            raise PermissionError("TEMPORAL_FRONTIER_INVALID") from exc

    def load(self) -> FrontierRecord:
        """Refuse absent, malformed, ambiguous or differently bound state."""
        self._canonical_key()
        try:
            rows = self.db.execute("SELECT id, payload FROM temporal_frontier LIMIT 2").fetchall()
            if len(rows) != 1 or rows[0][0] != 1:
                raise ValueError("Missing or ambiguous temporal frontier")
            frontier = decode_frontier(rows[0][1])
            if frontier.installation != self.installation:
                raise ValueError("Temporal frontier belongs to a different installation")
            return frontier
        except (sqlite3.Error, ValueError) as exc:
            raise PermissionError("TEMPORAL_FRONTIER_INVALID") from exc

    def _replace(self, expected: FrontierRecord, replacement: FrontierRecord) -> FrontierRecord:
        current = self.load()
        if not isinstance(expected, FrontierRecord) or current != expected:
            raise PermissionError("TEMPORAL_FRONTIER_STALE")
        changed = self.db.execute(
            "UPDATE temporal_frontier SET payload = ? WHERE id = 1 AND payload = ?",
            (encode_frontier(replacement), encode_frontier(expected)),
        )
        if changed.rowcount != 1:
            raise PermissionError("TEMPORAL_FRONTIER_STALE")
        return replacement

    def stage_accept(self, expected: FrontierRecord, reading: ClockReading) -> FrontierRecord:
        """Stage one caller-approved observation; classification belongs to 10E.4C."""
        if not isinstance(expected, FrontierRecord) or expected.disposition is not ContinuityDisposition.ACTIVE:
            raise PermissionError("TEMPORAL_FRONTIER_SUSPENDED")
        if expected.accepted_sequence >= MAX_SEQUENCE:
            raise PermissionError("TEMPORAL_FRONTIER_SEQUENCE_EXHAUSTED")
        candidate = replace(expected, accepted_sequence=expected.accepted_sequence + 1, reading=reading)
        return self._replace(expected, candidate)

    def stage_disposition(self, expected: FrontierRecord, disposition: ContinuityDisposition,
                          reason: ContinuityReason, recovery_reference: str | None = None) -> FrontierRecord:
        """Only fail-closed transitions; no method resumes ACTIVE."""
        allowed = {
            ContinuityDisposition.ACTIVE: {ContinuityDisposition.SUSPENDED},
            ContinuityDisposition.SUSPENDED: {ContinuityDisposition.RECOVERY_PENDING},
            ContinuityDisposition.RECOVERY_PENDING: set(),
        }
        if not isinstance(expected, FrontierRecord) or disposition not in allowed[expected.disposition]:
            raise PermissionError("TEMPORAL_DISPOSITION_REFUSED")
        candidate = replace(expected, disposition=disposition, reason=reason,
                            recovery_reference=recovery_reference)
        return self._replace(expected, candidate)
