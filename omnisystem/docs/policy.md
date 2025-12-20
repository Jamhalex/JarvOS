# Core Policy Gates

Decisions: ALLOW | DEGRADE | REFUSE

## Thresholds
- High-stakes: confidence < 0.8 => REFUSE
- Non-high-stakes: confidence < 0.5 => DEGRADE

## Sanctuary Categories
- health
- finance
- biometric
- child

If a sanctuary category is present, consent scope must explicitly include it.

## High-Stakes Events
- IMPORT_TAKEOUT_FOLDER
- INGEST_PHONE_BACKUP
- Any event tagged with sanctuary categories

## Privilege Rule
High-stakes events require actor_role == "user".
