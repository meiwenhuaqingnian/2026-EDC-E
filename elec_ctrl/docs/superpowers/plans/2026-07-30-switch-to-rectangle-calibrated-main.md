# Switch to Rectangle-Calibrated Main Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Route all three camera puzzle modes through `矩形框标定版/main.py` while preserving plan output and STM32 delivery.

**Architecture:** `puzzle_sim.modes` imports the new module directly and continues mapping the three application modes to `auto`, `white`, and `pattern`. The new camera entry accepts the existing runtime contract and publishes each successful background reconstruction through the supplied callback.

**Tech Stack:** Python 3.11, OpenCV, pytest

## Global Constraints

- Keep the existing three-mode solver mapping: self-prepared → `auto`, onsite-white → `white`, poker → `pattern`.
- Preserve direct execution of `矩形框标定版/main.py` through default arguments.
- Preserve JSON planning and serial delivery through the existing callback.

---

### Task 1: Define the new runtime contract with regression tests

**Files:**
- Modify: `puzzle_sim/tests/test_new_pick_runtime.py`
- Modify: `puzzle_sim/tests/test_new_solver_bridge.py`

**Interfaces:**
- Consumes: `矩形框标定版.main`
- Produces: tests for compatible `main(camera_index, solver_mode, solution_callback)` and callback error cleanup

- [ ] Update imports to target `矩形框标定版.main`.
- [ ] Run the focused tests and verify they fail because the compatibility API is absent.

### Task 2: Connect the new algorithm

**Files:**
- Modify: `矩形框标定版/main.py`
- Modify: `puzzle_sim/modes.py`

**Interfaces:**
- Produces: `main(camera_index=CAMERA_INDEX, solver_mode="auto", solution_callback=None) -> None`
- Produces: `deliver_reconstruction(reconstruction, callback, cleanup_on_error=None) -> None`

- [ ] Add the minimal compatible runtime parameters and callback helper.
- [ ] Use `camera_index` for camera opening and `solver_mode` for the P-key default.
- [ ] Deliver every successful background result before continuing the UI loop.
- [ ] Import `矩形框标定版.main` from the three-mode dispatcher.
- [ ] Run focused tests and verify they pass.

### Task 3: Verify the complete integration

**Files:**
- Verify: `run.py`
- Verify: `puzzle_sim/tests`

**Interfaces:**
- Consumes: all three `PuzzleMode` values
- Produces: camera sessions routed to the new algorithm with planning intact

- [ ] Run the camera-mode and solver-bridge tests.
- [ ] Compile the changed Python modules.
- [ ] Run the complete pytest suite and report exact results.

## Deferred Control Change: Rotation Angle Normalization

**Status:** Deferred by user on 2026-07-30; do not change angle behavior yet.

Field testing found that the controller has difficulty executing rotations
between `-90°` and `-170°`. A future change may replace only that interval
with the equivalent positive rotation by adding `360°`:

- `-90°` → `270°`
- `-120°` → `240°`
- `-170°` → `190°`

Angles outside the inclusive interval `[-170°, -90°]` should remain unchanged
unless later field testing establishes a different controller constraint.
Before implementation, confirm the controller accepts positive commands up to
`270°`, then add regression tests at `-170°`, `-90°`, and both neighboring
boundaries. The current implementation in `puzzle_sim/full_solver_bridge.py`
must retain its existing signed-angle output until that confirmation.
