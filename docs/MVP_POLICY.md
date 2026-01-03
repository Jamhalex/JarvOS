# MVP Policy: Open House Freeze

## Scope
This policy defines how we protect the MVP used for the Open House demo.
The frozen line is `release/mvp-openhouse`.

## What IS allowed on release/mvp-openhouse
- Bugfixes that do not change product scope
- Copy/wording fixes and typos
- Stability and reliability improvements
- Security patches with minimal surface area

## What is NOT allowed on release/mvp-openhouse
- New features or capabilities
- Experiments or prototypes
- Large refactors or architecture changes
- Dependency upgrades that change behavior

## Hotfix workflow
1) Branch from the frozen release:
   - `git checkout release/mvp-openhouse`
   - `git checkout -b hotfix/<name>`
2) Make the smallest possible fix and test.
3) Merge the hotfix back into `release/mvp-openhouse`.
4) If needed, backport the hotfix to `main` or `lab/experiments`.

## Rationale
The Open House demo must remain stable and predictable. All experimentation
happens in the lab branches, not on the frozen MVP line.
