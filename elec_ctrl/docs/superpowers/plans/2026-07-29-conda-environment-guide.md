# Conda Environment Guide Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a complete Windows Conda setup and troubleshooting guide while keeping README setup concise.

**Architecture:** Conda owns Python 3.11 and environment isolation; pip inside that environment installs the repository's single dependency source, `requirements.txt`. README provides the happy path and links to a detailed operations guide.

**Tech Stack:** Markdown, Conda/Miniconda, PowerShell, Python 3.10+, pip, pytest.

## Global Constraints

- Recommend Python 3.11 and support Python 3.10+.
- Use environment name `puzzle-repro`.
- Do not reuse `base` or add `environment.yml`.
- Commands target Windows PowerShell from the repository root.

---

### Task 1: Write the complete Conda guide

**Files:**
- Create: `docs/Conda环境配置指南.md`

**Interfaces:**
- Consumes: `requirements.txt`, supported run commands, and observed Windows environment failures.
- Produces: a from-zero setup, lifecycle, verification, and troubleshooting manual.

- [ ] Document installation checks, PowerShell initialization, environment creation, interpreter-path checks, and dependency installation.
- [ ] Document version verification, main runs, tests, audits, export/migration, update, removal, and clean rebuild.
- [ ] Document actionable diagnostics for activation, Windows aliases, missing imports, NumPy crashes, dependency conflicts, and encoding.
- [ ] Add an explicit final acceptance checklist.

### Task 2: Make README the quick-start entry point

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: the detailed guide from Task 1.
- Produces: a concise setup section with a valid link and copy-ready commands.

- [ ] Replace duplicated environment prose with the recommended Conda happy path.
- [ ] Add commands that prove `python` and `pip` resolve inside `puzzle-repro`.
- [ ] Link to `docs/Conda环境配置指南.md`.

### Task 3: Validate documentation

**Files:**
- Verify: `README.md`
- Verify: `docs/Conda环境配置指南.md`

**Interfaces:**
- Consumes: both documents and `requirements.txt`.
- Produces: evidence that paths, dependencies, Markdown, and repository tests are valid.

- [ ] Compare documented package names with `requirements.txt`.
- [ ] Check every linked repository path exists.
- [ ] Run `git diff --check` for both documents.
- [ ] Run the full pytest suite.
