# Coordinate Calibration Live Preview Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show the mode-two reference piece and raw coordinates continuously after C calibration, and enter terminal input only after a second Enter key press.

**Architecture:** Keep `CoordinateCalibrationController` as the pending-state owner and extend it to expose preview text and Enter confirmation. Move the blocking calibration call out of the pre-`imshow` detection block into post-`waitKey` key handling, and gate automatic solving while preview is pending.

**Tech Stack:** Python 3.11, OpenCV, NumPy, pytest.

## Global Constraints

- First Enter completes four-corner selection; second Enter confirms the live reference point.
- Never call terminal input before the refreshed frame has passed through `imshow` and `waitKey`.
- Require exactly one reference piece for confirmation.
- Pause mode-two automatic solve while coordinate preview is pending.
- Invalid input keeps preview pending; success or two empty inputs complete it.
- Do not alter coordinate formulas, scale persistence, modes one/three, serial protocol, solver, clearance, or `PIXELS_PER_MM`.

---

### Task 1: Live preview state and rendering

**Files:**
- Modify: `puzzle_sim/tests/test_liu_nitian_runtime.py`
- Modify: `矩形框界定版/pick_liu_nitian.py`

**Interfaces:**
- Extends: `CoordinateCalibrationController.reference_piece(pieces)`
- Produces: `draw_coordinate_calibration_preview(frame, controller, pieces) -> np.ndarray`
- Preserves: `calibrate_coordinate_scale_from_piece(...) -> bool`

- [ ] **Step 1: Write failing state/render tests**

Assert a pending controller returns no reference for zero/multiple pieces and returns the sole piece for one. Stub `detected_piece_robot_center_cm` to `(10, 20)`, render a unique-piece preview, and verify `cv2.putText` receives text containing both values and `Enter`. Verify zero/multiple cases render waiting guidance without calling the terminal calibration helper.

- [ ] **Step 2: Run and verify RED**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_liu_nitian_runtime.py -q`.

Expected: new render test FAILS because `draw_coordinate_calibration_preview` does not exist.

- [ ] **Step 3: Implement preview rendering**

Add a pure drawing helper that copies or annotates the current result. For one piece compute raw robot coordinates and draw `Scale reference: x=...cm y=...cm; Enter to confirm`; otherwise draw a concise zero/multiple-piece instruction. It must never call `input()`.

- [ ] **Step 4: Run and verify GREEN**

Run the command from Step 2. Expected: runtime unit tests PASS.

---

### Task 2: Post-refresh Enter confirmation and auto-solve pause

**Files:**
- Modify: `puzzle_sim/tests/test_liu_nitian_runtime.py`
- Modify: `矩形框界定版/pick_liu_nitian.py`

**Interfaces:**
- Consumes: `key = cv2.waitKey(20) & 0xFF`
- Produces: Enter handling for key codes `10` and `13` while pending

- [ ] **Step 1: Write a failing ordered-loop test**

Use a fake camera and event log. Start with saved corners, force the controller into pending mode through C, then supply a unique piece and second Enter. Record `imshow`, `waitKey`, and the calibration helper; assert helper invocation occurs after both display events. Assert a failed helper result leaves pending true and a successful result clears it.

- [ ] **Step 2: Add a failing auto-solve gate test**

With an overdue `AutoSolveController` and pending coordinate calibration, assert rectangle reconstruction is not called. After successful Enter calibration, assert it can trigger on the following frame.

- [ ] **Step 3: Run and verify RED**

Run the runtime test command. Expected: ordering/auto-pause tests FAIL because calibration currently occurs before `imshow` and auto solving ignores pending state.

- [ ] **Step 4: Implement minimal loop reordering**

Remove the blocking helper call from the detection branch. Render preview before `imshow`. After `waitKey`, handle Q/ESC first; when pending and key is `10` or `13`, require one current piece, call the calibration helper, and complete only on `True`. Define `auto_triggered` with an additional `not coordinate_calibration.pending` guard.

- [ ] **Step 5: Run and verify GREEN**

Run the runtime test command. Expected: all runtime tests PASS.

---

### Task 3: Verification and commit

**Files:**
- Verify: `puzzle_sim/tests/`
- Verify: `矩形框界定版/pick_liu_nitian.py`

**Interfaces:**
- Produces: regression evidence and focused commit.

- [ ] **Step 1: Run changed-area regressions**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_liu_nitian_runtime.py puzzle_sim\tests\test_coordinate_scale.py puzzle_sim\tests\test_full_camera_modes.py puzzle_sim\tests\test_new_pick_runtime.py puzzle_sim\tests\test_new_poker_runtime.py -q`.

- [ ] **Step 2: Run complete tests**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests -q`; record any known untouched baseline failure separately.

- [ ] **Step 3: Check syntax and scope**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m py_compile 矩形框界定版\pick_liu_nitian.py`, `git diff --check`, and inspect the full diff.

- [ ] **Step 4: Commit**

Run `git add -- 矩形框界定版/pick_liu_nitian.py puzzle_sim/tests/test_liu_nitian_runtime.py docs/superpowers/plans/2026-08-01-coordinate-calibration-live-preview.md` and `git commit -m "fix: preview coordinate calibration before input"`.
