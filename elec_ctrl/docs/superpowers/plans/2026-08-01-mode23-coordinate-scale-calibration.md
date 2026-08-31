# Mode Two and Three Coordinate Scale Calibration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Calibrate independent x/y coordinate scale factors from one reference piece after mode-two C calibration, persist them, and apply them to every mode-two and mode-three robot coordinate while leaving mode one unchanged.

**Architecture:** Add a small `puzzle_sim.coordinate_scale` module that owns validation, JSON persistence, ratio calculation, point scaling, and immutable `PuzzleSolution` transformation. Mode two's camera loop collects one reference point after C; `puzzle_sim.modes` loads and applies the shared scale only at mode-two and mode-three delivery boundaries.

**Tech Stack:** Python 3.11, dataclasses, JSON, NumPy, OpenCV, pytest.

## Global Constraints

- Default `x_scale` and `y_scale` are both exactly `1.0`.
- Compute `x_scale = measured_x / raw_x` and `y_scale = measured_y / raw_y` independently.
- Reject booleans, zero, negative, NaN, infinity, and near-zero raw denominators.
- Mode two C calibration requires exactly one detected reference piece.
- Mode two and mode three scale start centers, polygon centers, robot target centers, target vertices, and rectangle vertices.
- Mode one never applies the shared scale, even if its auto solver selects an `unknown-white` reconstruction.
- Preserve piece IDs, rotations, scores, modes, serial schema, recognition thresholds, and `PIXELS_PER_MM`.

---

### Task 1: Shared coordinate scale model and persistence

**Files:**
- Create: `puzzle_sim/coordinate_scale.py`
- Create: `puzzle_sim/tests/test_coordinate_scale.py`

**Interfaces:**
- Produces: `CoordinateScale(x_scale: float = 1.0, y_scale: float = 1.0)`
- Produces: `DEFAULT_COORDINATE_SCALE_FILE: Path`
- Produces: `load_coordinate_scale(path=...) -> CoordinateScale`
- Produces: `save_coordinate_scale(scale, path=...) -> Path`
- Produces: `calculate_coordinate_scale(raw_point_cm, measured_point_cm) -> CoordinateScale`
- Produces: `scale_points_cm(points, scale) -> np.ndarray`
- Produces: `scale_solution_coordinates(solution, scale) -> PuzzleSolution`

- [ ] **Step 1: Write failing unit tests for defaults, persistence, calculation, and rejection**

Create tests that assert literal outcomes:

```python
def test_missing_and_invalid_files_fall_back_to_identity(tmp_path):
    assert load_coordinate_scale(tmp_path / "missing.json") == CoordinateScale()
    broken = tmp_path / "broken.json"
    broken.write_text('{"x_scale": 0, "y_scale": 2}', encoding="utf-8")
    assert load_coordinate_scale(broken) == CoordinateScale()

def test_scale_round_trip_and_reference_calculation(tmp_path):
    scale = calculate_coordinate_scale([10.0, 20.0], [11.0, 18.0])
    assert scale == CoordinateScale(1.1, 0.9)
    path = save_coordinate_scale(scale, tmp_path / "scale.json")
    assert load_coordinate_scale(path) == scale
```

Parametrize invalid values including `True`, `0`, `-1`, `nan`, and `inf`; assert `CoordinateScale` raises `ValueError`. Assert reference points with either raw coordinate equal to zero raise `ValueError`.

- [ ] **Step 2: Write a failing solution-scaling test**

Build one real `PuzzleSolution` whose placement has distinct `target_center_cm` and `robot_target_cm`. Scale by `(1.1, 0.9)` and assert start, target center, robot target, target vertices, and rectangle vertices all contain hand-derived values while `piece_id`, `rotation_deg`, `score`, and `mode` remain unchanged.

- [ ] **Step 3: Run tests and verify RED**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_coordinate_scale.py -q`.

Expected: collection FAILS because `puzzle_sim.coordinate_scale` does not exist.

- [ ] **Step 4: Implement the shared module minimally**

Use a frozen dataclass. Validate both scales in `__post_init__` as finite positive real numbers excluding `bool`. Store JSON beside the repository root as `coordinate_scale.json` using `Path(__file__).resolve().parents[1]`. `load_coordinate_scale` catches `OSError`, `KeyError`, `TypeError`, `ValueError`, and `json.JSONDecodeError` and returns identity. `scale_solution_coordinates` reconstructs every frozen `PiecePlacement` and the containing `PuzzleSolution`, scaling `robot_target_cm` separately from the polygon centroid.

- [ ] **Step 5: Run tests and verify GREEN**

Run the command from Step 3. Expected: all coordinate-scale tests PASS.

---

### Task 2: Mode-two C reference-piece interaction

**Files:**
- Modify: `矩形框界定版/pick_liu_nitian.py`
- Modify: `puzzle_sim/tests/test_liu_nitian_runtime.py`

**Interfaces:**
- Consumes: `calculate_coordinate_scale`, `load_coordinate_scale`, `save_coordinate_scale`
- Produces: `detected_piece_robot_center_cm(piece: DetectedPiece) -> np.ndarray`
- Produces: `calibrate_coordinate_scale_from_piece(piece, *, input_fn, output_fn, scale_path) -> bool`
- Preserves: the existing public `main(...)` signature and keyword defaults

- [ ] **Step 1: Write failing tests for visual center conversion and valid input**

Set calibration globals to a hand-derived A4 mapping, construct a minimal `DetectedPiece` with a known image center, and assert `detected_piece_robot_center_cm` returns the expected right-bottom-origin centimeters. Inject inputs `"11"`, `"18"` for a raw `(10, 20)` point; assert the saved file loads as `(1.1, 0.9)` and output includes both raw coordinates and calculated scales.

- [ ] **Step 2: Write failing tests for empty and invalid input**

Assert two empty strings preserve an existing scale and return completion. Assert one empty value, nonnumeric values, nonpositive measured coordinates, or near-zero raw coordinates do not overwrite the file and return failure.

- [ ] **Step 3: Write a failing camera-loop test for C pending state**

Drive `main` with fake camera keys `C` followed by frames containing zero, multiple, then exactly one piece. Stub four-corner selection and the calibration helper. Assert the helper is invoked once only for the unique piece and only when `solver_mode="white"`; add a paired `solver_mode="auto"` assertion showing mode one never invokes coordinate-scale interaction.

- [ ] **Step 4: Run mode-two runtime tests and verify RED**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_liu_nitian_runtime.py -q`.

Expected: new tests FAIL because the helper functions and C pending state do not exist.

- [ ] **Step 5: Implement the interaction and pending state**

After successful C corner calibration set `coordinate_scale_pending = solver_mode == "white"`. On later frames, if pending and the detected-piece count is not one, keep waiting without prompting. For exactly one piece call the helper; clear pending only when it returns `True`. Empty x and y inputs preserve the existing scale. Invalid input prints an error, returns `False`, and does not write. Keep injection on the helper itself; the main-loop test replaces the helper, so `main(...)` retains its existing public signature and tests never access a terminal or production file.

- [ ] **Step 6: Run runtime tests and verify GREEN**

Run the command from Step 4. Expected: all mode-two runtime tests PASS.

---

### Task 3: Apply shared scale only to modes two and three

**Files:**
- Modify: `puzzle_sim/modes.py`
- Modify: `puzzle_sim/tests/test_full_camera_modes.py`

**Interfaces:**
- Consumes: `load_coordinate_scale()` and `scale_solution_coordinates(solution, scale)`
- Produces: mode-two and mode-three serial plans with scaled coordinate fields; mode-one plans remain raw.

- [ ] **Step 1: Write failing mode-boundary tests**

Inject `CoordinateScale(1.1, 0.9)` through a new `coordinate_scale_loader` dependency on `run_full_camera_mode` and `run_poker_camera_mode`. Capture the real `PuzzleSolution` passed to `write_plan_fn`. Assert mode two and mode three have scaled start, target, robot target, vertices, and rectangle values. Run the same full-camera fixture with `PuzzleMode.SELF_PREPARED`; assert every coordinate is unchanged and assert its scale loader is not called.

- [ ] **Step 2: Run focused mode tests and verify RED**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_full_camera_modes.py -q`.

Expected: new tests FAIL because the runners do not accept or apply `coordinate_scale_loader`.

- [ ] **Step 3: Implement mode-scoped scaling**

In mode two's delivery callback, first call `reconstruction_to_plan`, then apply the loaded scale only when `config.mode is PuzzleMode.ONSITE_WHITE`. In mode three's delivery callback always apply the loaded scale after `poker_action_plan_to_solution`. Do not apply it for `PuzzleMode.SELF_PREPARED`. Load at delivery time so a newly saved C calibration is used without restarting the keypad launcher.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run the command from Step 2. Expected: all full-camera mode tests PASS.

---

### Task 4: Regression verification and commit

**Files:**
- Verify: `puzzle_sim/tests/`
- Verify: production files from Tasks 1–3

**Interfaces:**
- Consumes: completed coordinate calibration feature.
- Produces: verification evidence and a focused commit.

- [ ] **Step 1: Run all changed-area tests**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_coordinate_scale.py puzzle_sim\tests\test_liu_nitian_runtime.py puzzle_sim\tests\test_full_camera_modes.py puzzle_sim\tests\test_new_solver_bridge.py puzzle_sim\tests\test_new_poker_runtime.py -q`.

Expected: all PASS.

- [ ] **Step 2: Run the complete repository suite**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests -q`.

Expected: all feature-related tests PASS. Record any pre-existing failures in untouched files without expanding scope.

- [ ] **Step 3: Check syntax, whitespace, and scope**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m py_compile puzzle_sim\coordinate_scale.py puzzle_sim\modes.py 矩形框界定版\pick_liu_nitian.py`, `git diff --check`, and inspect `git diff --stat` plus the complete production diff.

Expected: checks pass and no mode-one solver, mode-three recognition algorithm, `PIXELS_PER_MM`, or serial schema code changed.

- [ ] **Step 4: Commit**

Run `git add -- puzzle_sim/coordinate_scale.py puzzle_sim/modes.py 矩形框界定版/pick_liu_nitian.py puzzle_sim/tests/test_coordinate_scale.py puzzle_sim/tests/test_liu_nitian_runtime.py puzzle_sim/tests/test_full_camera_modes.py docs/superpowers/plans/2026-08-01-mode23-coordinate-scale-calibration.md` and `git commit -m "feat: calibrate mode two and three coordinates"`.
