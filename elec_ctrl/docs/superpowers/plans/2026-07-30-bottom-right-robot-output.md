# A4 Bottom-Right Robot Output Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convert every business-facing coordinate to A4 bottom-right origin with x up and y left while retaining the proven internal geometry coordinate system.

**Architecture:** Add a single internal-world/robot-frame transform in `coordinates.py`. Apply it at solution output boundaries, move the fixed-template target into the robot target region, update JSON and serial validation contracts, and convert legacy terminal diagnostics without changing image drawing.

**Tech Stack:** Python 3.11, NumPy, OpenCV, pytest, JSON, pyserial

## Global Constraints

- Robot origin is A4 bottom-right `(0, 0)`.
- Robot x points up and spans `0～29.7 cm`.
- Robot y points left and spans `0～21.0 cm`.
- Scatter region is `0 <= x < 14.85`.
- Target region is `14.85 < x <= 29.7`.
- The divider `x = 14.85 cm` is not a valid center.
- `x_robot = y_internal`; `y_robot = 21.0 - x_internal`.
- Relative rotation remains counter-clockwise-positive without an offset.
- Image processing and puzzle-search geometry remain in the current internal frame.
- Old `A4 bottom-left/right/up` JSON must be rejected before serial transmission.

---

### Task 1: Central Robot Coordinate Transform

**Files:**
- Modify: `puzzle_sim/coordinates.py`
- Test: `puzzle_sim/tests/test_coordinates.py`

**Interfaces:**
- Produces: `internal_to_robot_points(points_cm) -> np.ndarray`
- Produces: `robot_to_internal_points(points_cm) -> np.ndarray`
- Produces: `internal_to_robot_point(point_cm) -> tuple[float, float]`
- Produces: `robot_to_internal_point(point_cm) -> tuple[float, float]`

- [ ] **Step 1: Write failing corner and round-trip tests**

Add tests asserting:

```python
assert internal_to_robot_point((0.0, 0.0)) == (0.0, 21.0)
assert internal_to_robot_point((21.0, 0.0)) == (0.0, 0.0)
assert internal_to_robot_point((21.0, 29.7)) == (29.7, 0.0)
assert internal_to_robot_point((0.0, 29.7)) == (29.7, 21.0)
```

Use a three-point NumPy array and assert
`robot_to_internal_points(internal_to_robot_points(points))` equals `points`.
Add a malformed `(2, 3)` input rejection assertion.

- [ ] **Step 2: Run RED test**

Run:

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_coordinates.py -q
```

Expected: import failures for the four new functions.

- [ ] **Step 3: Implement the transform**

Reuse `_points_array`; copy the input and assign:

```python
result[:, 0] = points[:, 1]
result[:, 1] = 21.0 - points[:, 0]
```

Implement the inverse and scalar wrappers. Validate finite coordinates.

- [ ] **Step 4: Run GREEN test**

Run the Task 1 test command and expect all tests to pass.

- [ ] **Step 5: Commit**

```powershell
git add puzzle_sim/coordinates.py puzzle_sim/tests/test_coordinates.py
git commit -m "feat: add robot output coordinate transform"
```

### Task 2: Camera Solution Boundary and Target Region

**Files:**
- Modify: `puzzle_sim/full_solver_bridge.py`
- Modify: `矩形框界定版/pick_first.py`
- Test: `puzzle_sim/tests/test_full_solver_bridge.py`
- Test: `puzzle_sim/tests/test_pick_first_runtime.py`

**Interfaces:**
- Consumes: Task 1 transform functions.
- Produces: `legacy_solution_to_plan()` returning robot-frame `PuzzleSolution`.
- Produces: fixed-template targets in internal upper half, which maps to robot `x > 14.85`.

- [ ] **Step 1: Write failing bridge tests**

Update the legacy conversion expectations:

```python
old_start = np.array([200 * 21 / 839, 900 * 29.7 / 1187])
expected_start = np.array([old_start[1], 21.0 - old_start[0]])
```

Assert transformed start center, target center, every target vertex, and rectangle corner.
Assert the transformed target center equals the transformed target polygon centroid.

- [ ] **Step 2: Write failing target-region test**

Construct the known four-piece fixture already used by the template solver and assert its
target centers have internal y greater than `WARP_HEIGHT / 2`, which converts to robot
`x > 14.85`.

- [ ] **Step 3: Run RED tests**

Run:

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_full_solver_bridge.py puzzle_sim\tests\test_pick_first_runtime.py -q
```

Expected: bridge still emits internal coordinates and template target y is below midpoint.

- [ ] **Step 4: Convert the complete legacy solution**

In `full_solver_bridge.py`, first convert pixels to internal cm, then call
`internal_to_robot_points` for starts, target vertices, and rectangle vertices. Derive each
robot target center with `polygon_centroid(target_vertices)`.

- [ ] **Step 5: Move the fixed target center**

Change `TARGET_RECT_CENTER_Y` in `refresh_geometry_constants()` from
`WARP_HEIGHT / 4.0` to `3.0 * WARP_HEIGHT / 4.0`. Update runtime text from A4 lower half
to target region and retain x-centering.

- [ ] **Step 6: Run GREEN tests**

Run the Task 2 command and expect all tests to pass.

- [ ] **Step 7: Commit**

```powershell
git add puzzle_sim/full_solver_bridge.py 矩形框界定版/pick_first.py puzzle_sim/tests/test_full_solver_bridge.py puzzle_sim/tests/test_pick_first_runtime.py
git commit -m "feat: emit camera plans in robot coordinates"
```

### Task 3: JSON and Serial Protocol Contract

**Files:**
- Modify: `puzzle_sim/plan_output.py`
- Modify: `puzzle_sim/serial_transport.py`
- Test: `puzzle_sim/tests/test_plan_output.py`
- Test: `puzzle_sim/tests/test_serial_transport.py`
- Test: `puzzle_sim/tests/test_coordinate_pipeline.py`

**Interfaces:**
- Consumes: robot-frame `PuzzleSolution`.
- Produces: JSON metadata `A4 bottom-right/up/left`.
- Produces: serial validation for scatter `start_x < 14.85` and target `target_x > 14.85`.

- [ ] **Step 1: Change test fixtures to the robot contract**

Use:

```python
"coordinate_system": {
    "origin": "A4 bottom-right",
    "x_axis": "up",
    "y_axis": "left",
}
```

Set valid starts such as `(8.0, 6.0)` and valid targets such as `(22.0, 12.0)`.
Assert old metadata is rejected. Assert start or target exactly at x `14.85` is rejected.
Assert x outside `0～29.7` or y outside `0～21.0` is rejected.

- [ ] **Step 2: Run RED tests**

Run:

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_plan_output.py puzzle_sim\tests\test_serial_transport.py puzzle_sim\tests\test_coordinate_pipeline.py -q
```

Expected: metadata and region assertions fail against the old contract.

- [ ] **Step 3: Update JSON metadata**

Change `solution_plan_data()` metadata to bottom-right/up/left. Keep field nesting and
rotation serialization unchanged.

- [ ] **Step 4: Update serial validation**

Require exact new metadata. Validate both start and target bounds. Reject `start_x >= 14.85`
and `target_x <= 14.85`. Preserve packet ordering and baud/ACK behavior.

- [ ] **Step 5: Run GREEN tests**

Run the Task 3 command and expect all tests to pass.

- [ ] **Step 6: Commit**

```powershell
git add puzzle_sim/plan_output.py puzzle_sim/serial_transport.py puzzle_sim/tests/test_plan_output.py puzzle_sim/tests/test_serial_transport.py puzzle_sim/tests/test_coordinate_pipeline.py
git commit -m "feat: switch plan protocol to robot coordinates"
```

### Task 4: Configuration, Simulation Output, and Terminal Diagnostics

**Files:**
- Modify: `puzzle_sim/app_config.py`
- Modify: `puzzle_sim/poker_mode.py`
- Modify: `puzzle_sim/plan_pieces.py`
- Modify: `puzzle_sim/scatter.py`
- Modify: `矩形框界定版/pick_first.py`
- Test: `puzzle_sim/tests/test_cli_menu.py`
- Test: `puzzle_sim/tests/test_coordinate_pipeline.py`
- Test: `puzzle_sim/tests/test_pick_first_runtime.py`
- Test: `puzzle_sim/tests/test_world_regions.py`

**Interfaces:**
- Consumes: Task 1 transform.
- Produces: default robot target center `(22.275, 10.5)`.
- Produces: simulation JSON in the same robot protocol.
- Produces: terminal coordinate labels and numeric values in robot coordinates.

- [ ] **Step 1: Write failing config and terminal tests**

Assert `RunConfig(...).target_center_cm == (22.275, 10.5)`. Reject target x at or below
`14.85`, x above `29.7`, y outside `0～21`. Capture `print_results()` and
`print_puzzle_solution()` output and assert it names bottom-right/x-up/y-left and prints
transformed centers.

- [ ] **Step 2: Write failing simulation output test**

For fixed seed 7, assert metadata bottom-right/up/left, all start x values are below 14.85,
all target x values are above 14.85, and target vertices stay inside robot bounds.
Update the world-region test so internal scattered polygons lie below the internal midpoint
and the internal target rectangle lies above it; after Task 1 conversion these become the
required robot regions.

- [ ] **Step 3: Run RED tests**

Run:

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_coordinate_pipeline.py puzzle_sim\tests\test_pick_first_runtime.py puzzle_sim\tests\test_world_regions.py -q
```

Expected: defaults, simulation metadata, and terminal labels remain old.

- [ ] **Step 4: Update config and simulation serialization**

Change `RunConfig.target_center_cm` and validation to robot axes. Move simulation scattering
to internal `y < 14.85` and default target rectangle placement to internal `y > 14.85`.
Before writing simulation JSON in `poker_mode.py` and `plan_pieces.py`, transform centers,
polygons and rectangle geometry through Task 1 functions. Do not transform relative
rotations.

- [ ] **Step 5: Convert terminal diagnostics**

Add a small internal-pixel to robot-pixel helper in `pick_first.py`. Use it only in
`print_results()` and `print_puzzle_solution()`. Update labels and runtime instructions.
Do not change OpenCV drawing coordinates.

- [ ] **Step 6: Run GREEN tests**

Run the Task 4 command and expect all tests to pass.

- [ ] **Step 7: Commit**

```powershell
git add puzzle_sim/app_config.py puzzle_sim/poker_mode.py puzzle_sim/plan_pieces.py puzzle_sim/scatter.py 矩形框界定版/pick_first.py puzzle_sim/tests/test_cli_menu.py puzzle_sim/tests/test_coordinate_pipeline.py puzzle_sim/tests/test_pick_first_runtime.py puzzle_sim/tests/test_world_regions.py
git commit -m "feat: align simulation and terminal robot coordinates"
```

### Task 5: Documentation and End-to-End Verification

**Files:**
- Modify: `docs/真实USB摄像头接入指南.md`
- Modify: `docs/树莓派直接串口通信指南.md`
- Modify: `docs/拼图识别与位姿规划原理.md`
- Test: `puzzle_sim/tests`

**Interfaces:**
- Documents the implemented robot protocol and migration boundary.

- [ ] **Step 1: Update user-facing documentation**

Document the right-bottom origin, axes, ranges, transform equations, scatter/target regions,
divider exclusion, unchanged relative angle sign, serial field order, and rejection of old
JSON. Remove current-protocol statements claiming bottom-left/right/up.

- [ ] **Step 2: Search for stale current documentation**

Run:

```powershell
rg -n "原点：A4纸左下角|A4 bottom-left|x向右|y向上|y > 14.85|y < 14.85" docs/真实USB摄像头接入指南.md docs/树莓派直接串口通信指南.md docs/拼图识别与位姿规划原理.md puzzle_sim 矩形框界定版/pick_first.py
```

Inspect every remaining match. Historical files under `docs/superpowers/` are exempt.

- [ ] **Step 3: Run full verification**

Run:

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests -q
D:\anaconda3\envs\puzzle-repro\python.exe -m py_compile run.py puzzle_sim\coordinates.py puzzle_sim\full_solver_bridge.py puzzle_sim\plan_output.py puzzle_sim\serial_transport.py 矩形框界定版\pick_first.py
```

Expected: all tests pass and compilation exits without output.

- [ ] **Step 4: Generate and inspect a fixed plan**

Run mode 3 simulation with seed 7 and no serial. Inspect `output/piece_plan.json`; verify
bottom-right/up/left metadata, four starts with x below 14.85, four targets with x above
14.85, and all y values within `0～21`.

- [ ] **Step 5: Commit**

```powershell
git add docs/真实USB摄像头接入指南.md docs/树莓派直接串口通信指南.md docs/拼图识别与位姿规划原理.md
git commit -m "docs: document robot output coordinates"
```
