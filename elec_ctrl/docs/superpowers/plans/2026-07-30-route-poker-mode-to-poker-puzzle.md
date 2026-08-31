# Route Poker Mode to `poker_puzzle` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `python run.py` menu option 3 use the new `poker_puzzle` camera algorithm without changing mode 1, mode 2, or simulation routing.

**Architecture:** Keep the existing full-camera adapter for modes 1 and 2. Add a dedicated poker-camera adapter that calls `poker_puzzle.camera.run_live_camera(camera_index=...)`; route only the `(InputSource.CAMERA, PuzzleMode.POKER)` combination to it.

**Tech Stack:** Python 3.11, pytest, OpenCV, Conda environment `puzzle-repro`

## Global Constraints

- Mode 1 must continue to use `矩形框标定版.main` with solver mode `auto`.
- Mode 2 must continue to use `矩形框标定版.main` with solver mode `white`.
- Mode 3 with camera input must use the new `poker_puzzle` package.
- Mode 3 with simulation input must continue to use `puzzle_sim.poker_mode.run_poker`.
- The CLI camera index must be passed into the new camera runtime.

---

### Task 1: Protect camera-mode dispatch

**Files:**
- Modify: `puzzle_sim/tests/test_full_camera_modes.py`
- Modify: `puzzle_sim/modes.py`

**Interfaces:**
- Consumes: `RunConfig.mode`, `RunConfig.source`, and `RunConfig.camera_index`
- Produces: `run_poker_camera_mode(config, session_fn=...) -> int` and a `poker_session_fn` injection point on `dispatch_mode`

- [x] **Step 1: Write the failing dispatch tests**

Add tests which inject separate old and poker sessions. Assert that camera mode 3 invokes only the poker session with the configured camera index, while camera modes 1 and 2 invoke only the existing full session with their unchanged solver modes.

- [x] **Step 2: Run the focused test to verify it fails**

Run: `conda run -n puzzle-repro python -m pytest puzzle_sim/tests/test_full_camera_modes.py -q`

Expected: FAIL because `dispatch_mode` has no poker-specific session injection and routes mode 3 to `run_full_camera_mode`.

- [x] **Step 3: Implement the minimal dedicated route**

Import `poker_puzzle.camera.run_live_camera`, add `run_poker_camera_mode`, and branch on camera poker mode before calling `run_full_camera_mode`. Convert a new-runtime `RuntimeError` into exit code 2 with a readable message.

- [x] **Step 4: Run the focused test to verify it passes**

Run: `conda run -n puzzle-repro python -m pytest puzzle_sim/tests/test_full_camera_modes.py -q`

Expected: PASS.

### Task 2: Pass the selected camera index into the new runtime

**Files:**
- Modify: `puzzle_sim/tests/test_new_poker_runtime.py`
- Modify: `poker_puzzle/camera.py`
- Modify: `poker_puzzle/engine.py`

**Interfaces:**
- Consumes: `camera_index: int`
- Produces: `run_live_camera(*, camera_index: int = CAMERA_INDEX) -> int` and `open_configured_camera(camera_index: int = CAMERA_INDEX) -> cv2.VideoCapture`

- [x] **Step 1: Write the failing camera-index test**

Inject a fake `open_configured_camera` and an immediate quit key. Assert `run_live_camera(camera_index=5)` opens index 5 and releases the capture.

- [x] **Step 2: Run the focused test to verify it fails**

Run: `conda run -n puzzle-repro python -m pytest puzzle_sim/tests/test_new_poker_runtime.py -q`

Expected: FAIL because `run_live_camera` currently accepts no camera index.

- [x] **Step 3: Implement parameter propagation**

Give both camera functions a keyword camera index with the existing configured index as their default. Use the selected value for both camera opening and the console status.

- [x] **Step 4: Run focused and full regression tests**

Run: `conda run -n puzzle-repro python -m pytest puzzle_sim/tests/test_new_poker_runtime.py puzzle_sim/tests/test_full_camera_modes.py -q`

Run: `conda run -n puzzle-repro python -m pytest puzzle_sim/tests -q`

Expected: all tests PASS.
