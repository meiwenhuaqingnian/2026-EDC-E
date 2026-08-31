# Local Run Compatibility Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the repository run reliably from a Windows checkout without machine-specific paths or a UTF-8 console prerequisite.

**Architecture:** Keep the simulation pipeline unchanged. Add a small, testable stream-configuration boundary in `run.py`, derive every output directory from `__file__`, and make `run.bat` validate its interpreter and dependencies before launching.

**Tech Stack:** Python 3.10–3.12, NumPy, OpenCV, Pillow, pytest, Windows batch.

## Global Constraints

- Do not modify the generation, detection, matching, or planning algorithms.
- Preserve the existing JSON output format.
- Do not require permanent system locale changes.
- All generated files remain under repository-root `output/`.

---

### Task 1: UTF-8-safe Python entry point

**Files:**
- Modify: `run.py`
- Create: `puzzle_sim/tests/test_local_run.py`

**Interfaces:**
- Produces: `_configure_text_stream(stream) -> None`
- Produces: `_configure_console_encoding() -> None`

- [ ] Write a test with a configurable fake GBK stream that rejects `✓` before configuration and accepts it after `_configure_text_stream`.
- [ ] Run `python -m pytest puzzle_sim/tests/test_local_run.py -q` and verify failure because the function is absent.
- [ ] Implement the two minimal stream configuration functions and invoke console configuration before any banner output.
- [ ] Run the focused test and verify it passes.

### Task 2: Portable output paths

**Files:**
- Modify: `inspect_outputs.py`
- Modify: `puzzle_sim/plan_pieces.py`
- Test: `puzzle_sim/tests/test_local_run.py`

**Interfaces:**
- `inspect_outputs.OUTPUT_DIR: pathlib.Path`
- `puzzle_sim.plan_pieces.OUTPUT_DIR: pathlib.Path`

- [ ] Add tests asserting both output directories resolve to repository-root `output`.
- [ ] Run the focused test and verify it fails against the old absolute paths.
- [ ] Replace both hard-coded paths with `Path(__file__).resolve()`-derived paths and update file operations to accept `Path`.
- [ ] Run the focused test and verify it passes.

### Task 3: Local setup contract and Windows launcher

**Files:**
- Create: `requirements.txt`
- Modify: `run.bat`
- Modify: `README.md`

**Interfaces:**
- `requirements.txt` installs runtime, test, and audit dependencies.
- `run.bat` returns nonzero when no usable interpreter or imports are available.

- [ ] Add the five declared dependencies to `requirements.txt`.
- [ ] Update `run.bat` to set UTF-8, validate `python`, fall back to `py -3.11`, check imports, and print installation commands on failure.
- [ ] Correct README setup, test, audit, and Windows encoding instructions.
- [ ] Run the launcher and direct Python entry point.

### Task 4: Full verification

**Files:**
- Verify all modified files and generated outputs.

- [ ] Run all tests with a usable Python 3.11 environment.
- [ ] Run seed 7 with `poly`, `guillotine`, and `grid`.
- [ ] Run 30 seeds across all three modes with `verify_no_overlap.py`.
- [ ] Search production source for the old absolute path.
- [ ] Inspect generated JSON and confirm four pieces and RMS below `0.3 cm`.
