# Swap Puzzle Workspace Regions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the target zone `x < 14.85 cm` and the scattered-piece zone `x > 14.85 cm` throughout camera, simulation, planning, validation, tests, and documentation.

**Architecture:** Preserve the existing internal-to-robot coordinate transform and reverse only the business meaning of the two A4 halves. Keep real-camera detection full-frame, mirror the target center, move simulated scattering/detection to the internal upper half, and enforce the new strict inequalities at output boundaries.

**Tech Stack:** Python 3.11, NumPy, OpenCV, pytest

## Global Constraints

- Robot coordinates remain A4 bottom-right origin, `x` up, `y` left.
- Target zone is `0 <= x < 14.85 cm`; scattered zone is `14.85 < x <= 29.7 cm`.
- `x = 14.85 cm` is invalid for both start and target centers.
- Real-camera detection continues to inspect the complete calibrated A4 image.
- Preserve the user's existing edits to `MIN_RECOMMENDED_FILL_RATIO`, `MIN_RECOMMENDED_BOUNDARY_SCORE`, and `output/piece_plan.json`.

---

### Task 1: Configuration and real-camera target center

**Files:**
- Modify: `puzzle_sim/app_config.py:39-61`
- Modify: `矩形框界定版/pick_first.py:166-167`
- Test: `puzzle_sim/tests/test_cli_menu.py:220-239`
- Test: `puzzle_sim/tests/test_pick_first_runtime.py:76-83`

**Interfaces:**
- Consumes: `RunConfig.target_center_cm`, `pick_first.refresh_geometry_constants()`
- Produces: default robot target center `(7.425, 10.5)` and internal pixel target center at one quarter of warp height

- [ ] **Step 1: Change tests to require the mirrored target**

```python
def test_default_target_center_is_in_new_target_zone():
    config = parse_run_config(["--mode", "self-prepared"])
    assert config.target_center_cm == pytest.approx((7.425, 10.5))


@pytest.mark.parametrize(
    "center",
    [(14.85, 10.5), (14.86, 10.5), (-0.01, 10.5), (7.0, -0.01), (7.0, 21.01)],
)
def test_target_center_rejects_points_outside_new_target_zone(center):
    with pytest.raises(ValueError, match="target_center_cm"):
        RunConfig(mode=PuzzleMode.SELF_PREPARED, target_center_cm=center)
```

Change the geometry assertion to:

```python
assert pick_first.TARGET_RECT_CENTER_Y == pytest.approx(
    pick_first.WARP_HEIGHT / 4.0
)
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_pick_first_runtime.py -q
```

Expected: failures report the old `(22.275, 10.5)` default and `3/4` target height.

- [ ] **Step 3: Implement the mirrored defaults and validation**

In `RunConfig`:

```python
target_center_cm: tuple[float, float] = (7.425, 10.5)

if not 0.0 <= target_x < 14.85:
    raise ValueError("target_center_cm 的 x 必须位于机械臂目标拼图区")
```

In `refresh_geometry_constants()`:

```python
TARGET_RECT_CENTER_Y = WARP_HEIGHT / 4.0
```

- [ ] **Step 4: Run the focused tests and verify GREEN**

Run the command from Step 2. Expected: all selected tests pass.

### Task 2: Serial and reporting region enforcement

**Files:**
- Modify: `puzzle_sim/serial_transport.py:140-150`
- Modify: `puzzle_sim/poker_mode.py:191-200`
- Test: `puzzle_sim/tests/test_serial_transport.py:80-112`

**Interfaces:**
- Consumes: robot-coordinate plan JSON and `C.A4_MID_Y`
- Produces: strict start-in-scatter and end-in-target validation using the swapped regions

- [ ] **Step 1: Write failing acceptance and boundary tests**

Add a valid plan case with start `x=22.0` and end `x=7.0`. Parameterize invalid values so start rejects `14.85` and below, while end rejects `14.85` and above:

```python
@pytest.mark.parametrize(
    ("path", "value", "label"),
    [
        (("pieces", 0, "start", "center_cm", 0), 14.85, "散落"),
        (("pieces", 0, "start", "center_cm", 0), 14.84, "散落"),
        (("pieces", 0, "end", "center_cm", 0), 14.85, "目标"),
        (("pieces", 0, "end", "center_cm", 0), 14.86, "目标"),
    ],
)
```

- [ ] **Step 2: Run serial tests and verify RED**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_serial_transport.py -q
```

Expected: the newly valid reversed plan is rejected by the old comparisons.

- [ ] **Step 3: Reverse validation and report comparisons**

```python
if start_x <= C.A4_MID_Y:
    raise PlanValidationError(...)
if target_x >= C.A4_MID_Y:
    raise PlanValidationError(...)
```

In `poker_mode.py` use `start_x > C.A4_MID_Y` and `end_x < C.A4_MID_Y`.

- [ ] **Step 4: Re-run serial tests and verify GREEN**

Run the command from Step 2. Expected: all tests pass.

### Task 3: Simulation scattering and foreground detection

**Files:**
- Modify: `puzzle_sim/scatter.py:1-242`
- Modify: `puzzle_sim/detector.py:74-137`
- Test: `puzzle_sim/tests/test_world_regions.py`
- Test: `puzzle_sim/tests/test_overlap.py:200-260`

**Interfaces:**
- Consumes: internal A4 coordinates and `C.A4_MID_Y`
- Produces: simulated pieces wholly in internal `y > 14.85`, with detector ROI covering that same upper half

- [ ] **Step 1: Reverse world-region tests**

Rename the lower-zone test and assert:

```python
def test_scattered_pieces_are_in_internal_upper_zone():
    scene = _build_scene()
    for piece in scene.scattered_pieces:
        polygon = piece.world_polygon()
        y_min, y_max = polygon[:, 1].min(), polygon[:, 1].max()
        assert C.A4_MID_Y < y_min <= y_max <= C.A4_H_CM
```

Change target-origin assertions to require the target rectangle entirely below `C.A4_MID_Y`. Update overlap-test bounds to:

```python
y_lo, y_hi = C.A4_MID_Y + margin, C.A4_H_CM - margin
```

- [ ] **Step 2: Run region and overlap tests and verify RED**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_world_regions.py puzzle_sim\tests\test_overlap.py -q
```

Expected: scattered pieces remain in the old internal lower half.

- [ ] **Step 3: Move scattering, divider annotation, and detector ROI**

In `scatter_pieces()`:

```python
y_lo, y_hi = C.A4_MID_Y + margin, C.A4_H_CM - margin
```

Update the rendered region annotation from the lower half to the upper half without changing the A4 image coordinate conversion.

In `segment_foreground()`, select image rows corresponding to internal `y > C.A4_MID_Y` (the top half of the OpenCV image), leave a two-pixel safety gap at the dividing line, and keep the rest of the output mask zero.

- [ ] **Step 4: Run tests and verify GREEN**

Run the command from Step 2. Expected: all selected tests pass with no overlap or out-of-bounds failures.

### Task 4: Coordinate-pipeline and bridge integration

**Files:**
- Modify: `puzzle_sim/tests/test_coordinate_pipeline.py`
- Modify: `puzzle_sim/tests/test_full_solver_bridge.py`
- Modify: `puzzle_sim/tests/test_camera_planning.py`
- Modify: `puzzle_sim/tests/test_plan_output.py` only where fixtures violate the new business zones

**Interfaces:**
- Consumes: unchanged `internal_to_robot_points()` conversion
- Produces: integration evidence that starts have robot `x > 14.85` and targets have robot `x < 14.85`

- [ ] **Step 1: Reverse integration assertions**

```python
assert all(
    piece["start"]["center_cm"][0] > C.A4_MID_Y
    for piece in payload["pieces"]
)
assert all(
    piece["end"]["center_cm"][0] < C.A4_MID_Y
    for piece in payload["pieces"]
)
```

Update test fixtures so start centers occupy the internal upper half and target polygons occupy the internal lower half.

- [ ] **Step 2: Run integration tests and verify RED**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_coordinate_pipeline.py puzzle_sim\tests\test_full_solver_bridge.py puzzle_sim\tests\test_camera_planning.py puzzle_sim\tests\test_plan_output.py -q
```

Expected: old fixtures or old target placement violate the reversed assertions.

- [ ] **Step 3: Apply only fixture/expectation changes required by the new region contract**

Do not alter `coordinates.py`; its basis transformation remains correct.

- [ ] **Step 4: Re-run integration tests and verify GREEN**

Run the command from Step 2. Expected: all selected tests pass.

### Task 5: Documentation and stale-semantic cleanup

**Files:**
- Modify: `docs/真实USB摄像头接入指南.md`
- Modify: `docs/树莓派直接串口通信指南.md`
- Modify: `docs/拼图识别与位姿规划原理.md`
- Modify: comments/docstrings in `puzzle_sim/constants.py`, `puzzle_sim/scatter.py`, `puzzle_sim/detector.py`, `puzzle_sim/geometry.py`, `puzzle_sim/poker_mode.py`, and `矩形框界定版/pick_first.py`

**Interfaces:**
- Consumes: implemented region contract
- Produces: no active documentation describing the old `start x < 14.85 / target x > 14.85` semantics

- [ ] **Step 1: Search for stale descriptions**

```powershell
rg -n "散落.*x < 14\.85|目标.*x > 14\.85|起点.*< C\.A4_MID_Y|终点.*> C\.A4_MID_Y|内部下半区.*散落|内部上半区.*目标" puzzle_sim docs 矩形框界定版
```

Expected: matches identify every stale active description.

- [ ] **Step 2: Update prose and comments**

Document exactly:

```text
目标拼图区：0 <= x < 14.85 cm
散落碎片区：14.85 < x <= 29.7 cm
中线 x = 14.85 cm 不允许作为中心
```

State explicitly that real-camera contour detection still covers the complete A4.

- [ ] **Step 3: Re-run stale-description search**

Run the command from Step 1. Expected: no active source or current-guide matches; historical design/plan documents may retain dated context only when clearly historical.

### Task 6: Full verification

**Files:**
- No additional production changes

**Interfaces:**
- Consumes: all previous tasks
- Produces: verified swapped-region implementation

- [ ] **Step 1: Run the complete pytest suite**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests -q
```

Expected: all tests pass.

- [ ] **Step 2: Run multi-seed geometry audit**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe verify_no_overlap.py --seeds 30 --cuts poly,guillotine,grid --width 6.3 --height 9.0 --no-viz
```

Expected: every seed/cut combination reports no overlap and no out-of-bounds geometry.

- [ ] **Step 3: Compile affected entry points**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m py_compile run.py puzzle_sim\app_config.py puzzle_sim\scatter.py puzzle_sim\detector.py puzzle_sim\serial_transport.py puzzle_sim\poker_mode.py 矩形框界定版\pick_first.py
```

Expected: exit code 0 with no output.

- [ ] **Step 4: Inspect the final diff**

```powershell
git diff --check
git status --short
git diff --stat
```

Confirm the user-owned threshold edits and generated JSON remain intact and are not attributed to this implementation.
