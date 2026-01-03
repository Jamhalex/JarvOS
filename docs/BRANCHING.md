# Branching Guide

## Stable MVP (frozen)
- `release/mvp-openhouse`
  - Frozen line for Open House MVP.
  - Only bugfixes, copy tweaks, and stability fixes.

## Lab (experiments integration)
- `lab/experiments`
  - Integration branch for experimental work.

## Experiment branches
- `exp/<topic>`
  - Feature branches for experiments (examples: `exp/drivebox`, `exp/agentsmith`).
  - Merge into `lab/experiments` when ready for review.

## Hotfix branches
- `hotfix/<name>`
  - Only for the frozen MVP line.
  - Branch from `release/mvp-openhouse` and merge back.

## Common workflows
- Start a new experiment:
  - `git checkout -b exp/<topic> lab/experiments`
- Switch to MVP:
  - `git checkout release/mvp-openhouse`
- Return to lab:
  - `git checkout lab/experiments`
