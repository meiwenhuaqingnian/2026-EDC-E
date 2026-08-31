# Repository Guidelines Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a concise, repository-specific contributor guide at `AGENTS.md`.

**Architecture:** Use one root-level Markdown document as the contributor entry point. Base every instruction on existing paths, commands, dependencies, tests, and observed Git history.

**Tech Stack:** Markdown, Python 3.10+, Conda, pytest, Git.

## Global Constraints

- Title must be exactly `Repository Guidelines`.
- Keep the document between 200 and 400 words.
- Do not invent lint, coverage, review, or release policies.
- Treat generated outputs and caches as repository hygiene concerns.

---

### Task 1: Create and validate the contributor guide

**Files:**
- Create: `AGENTS.md`

**Interfaces:**
- Consumes: repository layout, `requirements.txt`, README commands, pytest layout, and Git history.
- Produces: contributor instructions read from the repository root.

- [ ] Create `AGENTS.md` with sections for structure, development commands, style, testing, commits/PRs, and repository hygiene.
- [ ] Include valid examples for Conda setup, fixed-seed execution, pytest, and the multi-seed audit.
- [ ] Count prose words and confirm the total is between 200 and 400.
- [ ] Verify the title, referenced paths, and commands against the repository.
- [ ] Run `git diff --check -- AGENTS.md` to catch Markdown whitespace errors.
