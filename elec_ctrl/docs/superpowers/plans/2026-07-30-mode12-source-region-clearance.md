# Mode 1/2 Source Region and Clearance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restrict mode 1/2 detection to robot x > 14.85 cm and increase their radial placement clearance to 10 mm without changing mode 3.

**Architecture:** Crop the mode 1/2 binary detection mask before contour extraction. Keep the existing bridge-based radial translation and change only its mode 1/2 clearance value.

**Tech Stack:** Python 3.11, OpenCV, NumPy, pytest

## Global Constraints

- Modes 1 and 2 use `矩形框界定版/pick_liu_nitian.py`.
- Mode 3 remains on `poker_puzzle/question3.py`.
- Detection is limited to robot `x > 14.85 cm`.
- Mode 1/2 radial placement clearance is exactly 10 mm.

---

### Task 1: Restrict mode 1/2 detection

**Files:**
- Modify: `矩形框界定版/pick_liu_nitian.py`
- Test: `puzzle_sim/tests/test_liu_nitian_runtime.py`

**Interfaces:**
- Consumes: `create_piece_mask(calibrated_region) -> np.ndarray`
- Produces: `detect_pieces(calibrated_region) -> tuple[list[DetectedPiece], np.ndarray]`

- [x] Add a test image containing valid polygons in both A4 halves and assert only the upper-half polygon is returned.
- [x] Run the focused test and verify it fails because both halves are detected.
- [x] Clear mask rows from `ceil(WARP_HEIGHT / 2)` onward before `findContours`.
- [x] Run the focused test and verify it passes.

### Task 2: Increase mode 1/2 placement clearance

**Files:**
- Modify: `puzzle_sim/full_solver_bridge.py`
- Test: `puzzle_sim/tests/test_new_solver_bridge.py`

**Interfaces:**
- Consumes: reconstruction target polygons in millimetres
- Produces: `PuzzleSolution` with target polygons translated radially by 10 mm

- [x] Add a two-piece bridge test with hand-derived target centroids and assert each moves outward by 10 mm.
- [x] Run the focused test and verify it fails against the current 3 mm behavior.
- [x] Change `PLACEMENT_CLEARANCE_MM` from `3.0` to `10.0`.
- [x] Run focused tests and the complete `puzzle_sim/tests` suite.
