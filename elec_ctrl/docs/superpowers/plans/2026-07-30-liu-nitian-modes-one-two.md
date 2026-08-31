# Liu Nitian Modes One and Two Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make camera modes 1 and 2 use `矩形框界定版/pick_liu_nitian.py` while preserving the existing JSON and serial delivery pipeline.

**Architecture:** Adapt the standalone script to the existing camera-session callback contract, repair its package-relative imports, then replace only the full-camera default session import in `puzzle_sim.modes`. Mode 3 remains isolated behind `poker_puzzle`.

**Tech Stack:** Python 3.11, OpenCV, NumPy, pytest, existing serial transport

## Global Constraints

- Mode 1 uses `solver_mode="auto"`.
- Mode 2 uses `solver_mode="white"`.
- Mode 3 remains on `poker_puzzle`.
- Successful mode 1/2 results continue through `reconstruction_to_plan`, `write_solution_plan`, and `send_plan_file`.

---

### Task 1: Make `pick_liu_nitian` importable and callback-compatible

**Files:**
- Modify: `矩形框界定版/pick_liu_nitian.py`
- Create: `puzzle_sim/tests/test_liu_nitian_runtime.py`

**Interfaces:**
- Produces: `main(*, camera_index=CAMERA_INDEX, solver_mode="auto", solution_callback=None) -> None`

- [x] Write a failing import test and a failing P-key callback test.
- [x] Run the focused tests and confirm import and signature failures.
- [x] Add package-relative dependency imports with direct-script fallback.
- [x] Add camera index, solver mode, and success callback support.
- [x] Run the focused tests and confirm they pass.

### Task 2: Switch only modes one and two

**Files:**
- Modify: `puzzle_sim/modes.py`
- Modify: `puzzle_sim/tests/test_full_camera_modes.py`

**Interfaces:**
- Consumes: `pick_liu_nitian.main`
- Preserves: `run_full_camera_mode` JSON and serial delivery behavior

- [x] Write a failing test proving the default full-camera session is the Liu Nitian entry.
- [x] Run it and confirm failure against the old import.
- [x] Replace the old algorithm import without changing the poker branch.
- [x] Run focused tests and the complete `puzzle_sim/tests` suite.
