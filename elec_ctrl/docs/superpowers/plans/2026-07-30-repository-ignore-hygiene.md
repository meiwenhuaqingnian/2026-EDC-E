# Repository Ignore Hygiene Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ignore generated/local files and remove their existing Git index entries without deleting local files.

**Architecture:** Expand the root `.gitignore` by artifact category. Resolve the exact tracked matches with `git ls-files`, pass only those paths to `git rm --cached`, then verify ignored, tracked, local-presence, and test-suite invariants.

**Tech Stack:** Git, Python 3.11, pytest

## Global Constraints

- Preserve every local file on disk.
- Keep `output/` tracked.
- Do not untrack source, tests, documentation, competition materials, or production scripts.
- Do not use filesystem deletion or `git reset --hard`.

---

### Task 1: Ignore Rules

**Files:**
- Modify: `.gitignore`

**Interfaces:**
- Produces: repository-wide ignore policy for generated and local-only artifacts.

- [ ] Replace `.gitignore` with categorized rules for Python caches, pytest/coverage,
  environments, build artifacts, temporary files, logs, camera diagnostics, calibration
  files, IDE/OS metadata, and worktrees.
- [ ] Keep `output/` absent from ignore rules.
- [ ] Run `git check-ignore -v` against representative untracked paths and confirm each
  resolves to the intended rule.

### Task 2: Cancel Existing Tracking Safely

**Files:**
- Git index only; local files remain present.

**Interfaces:**
- Consumes: Task 1 ignore rules.
- Produces: no tracked paths matching the new ignore policy.

- [ ] Generate the exact path list from `git ls-files` for `__pycache__`, `*.pyc`,
  `.idea/`, `.vscode/`, `tmp/`, camera diagnostics, `debug.log`, calibration JSON, and
  the temporary camera probe.
- [ ] Record local existence of representative calibration, diagnostic, IDE, and cache
  files.
- [ ] Run `git rm --cached -- <exact path list>`.
- [ ] Assert the representative local files still exist.
- [ ] Assert `git ls-files` contains no ignored generated/local paths.
- [ ] Assert `git ls-files output/piece_plan.json` still returns the tracked example.

### Task 3: Verification and Commit

**Files:**
- Modify: `.gitignore`
- Delete from Git index: generated/local-only paths selected in Task 2.

**Interfaces:**
- Produces: committed repository hygiene change.

- [ ] Run `python -B -m pytest puzzle_sim/tests -q` and require zero failures.
- [ ] Run `git diff --cached --name-status` and verify every deletion is in scope.
- [ ] Commit with `chore: ignore generated and local files`.
