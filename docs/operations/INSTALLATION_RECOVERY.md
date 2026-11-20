# Disposable installation recovery

Use the explicit fixture harness to inspect installation readiness independently of the canonical lifecycle. Retain the original recovery key outside the workspace through verification. The harness uses no historical discovery and never repairs an existing root. [Bootstrap implementation](../architecture/BOOTSTRAP_IMPLEMENTATION.md)

| State | Fixture disposition |
| --- | --- |
| `UNINITIALIZED` | The installation and staging paths are absent. The harness may explicitly request fresh initialization. |
| `INITIALIZING` | An initializer owns the workspace lock. Wait for it to release the lock or exit, then inspect again. |
| `INCOMPLETE` | The final root is absent and staging is incomplete, or a visible root lacks required resources. Resume is available only for a complete authenticated stage and absent final root. |
| `CONFLICTED` | A stage and final root coexist, the stage differs from its seal, or an existing path or resource is unsafe or inconsistent. Preserve the files and stop. |
| `INITIALIZED` | The final root passes its installation identity and required resource checks. Repeated initialization refuses. |

For a sealed stage with no published root, reconstruct the fixture composition with the original workspace and recovery key, then explicitly call `initialize(resume=True)`. It validates the exact staged tree, genesis, binding and credentials before publishing. Missing or changed files, a different key, or a competing destination cause refusal. An unsealed interruption remains incomplete. To continue disposable testing after such a refusal, create a different fresh workspace.

A missing live credential or inconsistent database requires separately approved native recovery. Keep the affected root and canonical evidence intact. Independently available protective operations remain governed by their existing preconditions. [Runtime root contract](../architecture/RUNTIME_ROOT_CONTRACT.md)
