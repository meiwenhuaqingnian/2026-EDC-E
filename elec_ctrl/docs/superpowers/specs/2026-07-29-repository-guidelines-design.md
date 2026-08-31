# Repository Guidelines Design

## Deliverable

Create `AGENTS.md` at the repository root with the title `Repository Guidelines`.
Keep the document between 200 and 400 words and use concise Markdown sections.

## Audience and Purpose

The guide targets human and automated contributors making changes to this Python
simulation repository. It should provide enough repository-specific context to
run, test, review, and submit changes without duplicating the README.

## Required Content

1. **Project Structure & Module Organization**
   - Identify `puzzle_sim/` as source, `puzzle_sim/tests/` as tests,
     `output/` as generated artifacts, and `docs/E题/` as competition references.
   - Name `run.py` as the supported end-to-end entry point.

2. **Build, Test, and Development Commands**
   - Show Conda creation with Python 3.11 and requirements installation.
   - Include fixed-seed execution, pytest, and multi-seed audit commands.
   - State what each command verifies.

3. **Coding Style & Naming Conventions**
   - Require four-space indentation, type hints, docstrings for non-obvious
     geometry, `snake_case` functions, and `PascalCase` classes.
   - Preserve centimetres internally and convert to pixels only at rendering
     boundaries.

4. **Testing Guidelines**
   - Identify pytest and `test_*.py` / `test_*` naming.
   - Require deterministic seeds and regression tests for bug fixes.

5. **Commit & Pull Request Guidelines**
   - Describe the observed short imperative and optional `type:` prefix style
     without overstating the two-commit history.
   - Require PR summaries, verification commands, linked issues when relevant,
     and screenshots for visualization changes.

6. **Repository Hygiene & Architecture**
   - Do not commit caches, environment folders, or machine-specific paths.
   - Treat `output/` as generated unless a reviewed fixture update is intended.
   - Identify the main pipeline: generate → scatter → detect → match → plan.

## Validation

- Title is exactly `Repository Guidelines`.
- Word count is 200–400.
- Every command and path exists or is valid for this repository.
- No unsupported lint, formatter, coverage, or PR policy is invented.
