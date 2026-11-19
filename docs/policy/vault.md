# Data Core Vault

## Inventory vs Copy
- inventory: store metadata only (paths, sizes, timestamps)
- copy: store encrypted blobs and reference blob_ids in item records

## Encryption-at-Rest
- AES-GCM using a local key
- key stored at `omnisystem/.runtime/data_core/keys/data_core.key`
- if key is missing or crypto backend unavailable, copy mode is refused

## Key Rotation (placeholder)
- generate a new key
- re-encrypt blobs
- update references
