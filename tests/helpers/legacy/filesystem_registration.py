"""Wire the sandbox adapter into the heartbeat action registry."""

from jarvos.application.registry import ActionRegistry
from jarvos.infrastructure.connectors.filesystem import (
    commit_bundle_action,
    commit_write_action,
    list_dir_action,
    read_file_action,
    review_bundle_action,
    review_write_action,
    rollback_bundle_action,
    rollback_write_action,
    search_text_action,
    stat_file_action,
    write_file_action,
)


def register_filesystem_actions(registry: ActionRegistry) -> None:
    registry.register("LIST_DIR", list_dir_action, "List a sandbox directory (list <path>)")
    registry.register("READ_FILE", read_file_action, "Read a sandbox text file (read <path>)")
    registry.register(
        "WRITE_FILE",
        write_file_action,
        "Stage a sandbox write (write <path> <text> | append <path> <text>)",
    )
    registry.register(
        "COMMIT_WRITE",
        commit_write_action,
        "Commit a staged write (commit <change_id>)",
    )
    registry.register(
        "ROLLBACK_WRITE",
        rollback_write_action,
        "Rollback a staged write (rollback <change_id>)",
    )
    registry.register(
        "REVIEW_WRITE",
        review_write_action,
        "Review a staged write (review <change_id>)",
    )
    registry.register(
        "REVIEW_BUNDLE",
        review_bundle_action,
        "Review a bundle of staged writes (review-bundle <change_id> ...)",
    )
    registry.register(
        "COMMIT_BUNDLE",
        commit_bundle_action,
        "Commit a bundle of staged writes (commit-bundle <bundle_id>)",
    )
    registry.register(
        "ROLLBACK_BUNDLE",
        rollback_bundle_action,
        "Rollback a bundle of staged writes (rollback-bundle <bundle_id>)",
    )
    registry.register(
        "SEARCH_TEXT",
        search_text_action,
        "Search for text in sandbox files (search <path> <query>)",
    )
    registry.register("STAT_FILE", stat_file_action, "Show metadata for a sandbox path (stat <path>)")
