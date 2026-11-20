"""SQLite schema for the synthetic ontology adapter."""

VERSION = 1
SCHEMA = """
CREATE TABLE metadata (
    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
    version INTEGER NOT NULL, dataset TEXT NOT NULL, mount TEXT NOT NULL,
    backup_id TEXT NOT NULL, verifier BLOB NOT NULL
);
CREATE TABLE partitions (
    id TEXT PRIMARY KEY, revision INTEGER NOT NULL CHECK(revision >= 0),
    frontier INTEGER NOT NULL CHECK(frontier BETWEEN 0 AND revision), payload BLOB NOT NULL
);
CREATE TABLE entities (
    partition TEXT NOT NULL REFERENCES partitions(id),
    id TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY(partition, id)
);
CREATE TABLE records (
    partition TEXT NOT NULL REFERENCES partitions(id),
    id TEXT NOT NULL, sequence INTEGER NOT NULL CHECK(sequence > 0), payload BLOB NOT NULL,
    PRIMARY KEY(partition, id), UNIQUE(partition, sequence)
);
CREATE TABLE links (
    partition TEXT NOT NULL, source TEXT NOT NULL, target TEXT NOT NULL,
    role TEXT NOT NULL,
    PRIMARY KEY(partition, source, target, role),
    FOREIGN KEY(partition, source) REFERENCES records(partition, id),
    FOREIGN KEY(partition, target) REFERENCES records(partition, id)
);
CREATE INDEX links_by_target ON links(partition, target);
CREATE TABLE dispositions (
    partition TEXT NOT NULL, target TEXT NOT NULL, replacement TEXT,
    sequence INTEGER NOT NULL CHECK(sequence > 0), payload BLOB NOT NULL,
    PRIMARY KEY(partition, target), UNIQUE(partition, sequence),
    FOREIGN KEY(partition, target) REFERENCES records(partition, id),
    FOREIGN KEY(partition, replacement) REFERENCES records(partition, id)
);
CREATE TABLE tombstones (
    partition TEXT NOT NULL, target TEXT NOT NULL, frontier INTEGER NOT NULL CHECK(frontier > 0),
    payload BLOB NOT NULL, PRIMARY KEY(partition, target), UNIQUE(partition, frontier),
    FOREIGN KEY(partition, target) REFERENCES records(partition, id)
);
CREATE TABLE audit_intents (
    partition TEXT NOT NULL REFERENCES partitions(id),
    correlation TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY(partition, correlation)
);
CREATE TABLE requests (
    partition TEXT NOT NULL, id TEXT NOT NULL, correlation TEXT NOT NULL, payload BLOB NOT NULL,
    PRIMARY KEY(partition, id),
    FOREIGN KEY(partition, correlation) REFERENCES audit_intents(partition, correlation)
);
CREATE TABLE outbox (
    partition TEXT NOT NULL, id TEXT NOT NULL, sequence INTEGER NOT NULL CHECK(sequence > 0),
    correlation TEXT NOT NULL, payload BLOB NOT NULL,
    PRIMARY KEY(partition, id), UNIQUE(partition, sequence), UNIQUE(partition, correlation),
    FOREIGN KEY(partition, correlation) REFERENCES audit_intents(partition, correlation)
);
CREATE TABLE checkpoints (
    partition TEXT NOT NULL, consumer TEXT NOT NULL, sequence INTEGER NOT NULL CHECK(sequence > 0),
    event TEXT NOT NULL, payload BLOB NOT NULL, PRIMARY KEY(partition, consumer, sequence),
    FOREIGN KEY(partition, event) REFERENCES outbox(partition, id)
);
CREATE TABLE cursors (
    serial INTEGER PRIMARY KEY, partition TEXT NOT NULL REFERENCES partitions(id),
    namespace TEXT NOT NULL, id TEXT NOT NULL UNIQUE, payload BLOB NOT NULL
);
CREATE INDEX cursors_by_partition ON cursors(partition, namespace, serial);
"""

# Identities are also used to authenticate and reseal these rows during rotation.
PRIVACY_ROWS = (
    ("ontology_cleanup", ("id",)),
    ("ontology_cleanup_steps", ("job", "copy")),
    ("ontology_privacy_copies", ("id",)),
    ("ontology_privacy_backups", ("id",)),
)
PRIVACY_SCHEMA = (
    "CREATE TABLE ontology_cleanup (id TEXT PRIMARY KEY, target TEXT NOT NULL UNIQUE, payload BLOB NOT NULL)",
    "CREATE TABLE ontology_privacy_copies (id TEXT PRIMARY KEY, payload BLOB NOT NULL)",
    "CREATE TABLE ontology_privacy_backups (id TEXT PRIMARY KEY, payload BLOB NOT NULL)",
    "CREATE TABLE ontology_cleanup_steps (job TEXT NOT NULL REFERENCES ontology_cleanup(id), "
    "copy TEXT NOT NULL REFERENCES ontology_privacy_copies(id), payload BLOB NOT NULL, PRIMARY KEY(job, copy), UNIQUE(copy))",
)
