# Bottom-Left Coordinate Migration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Migrate every business coordinate in simulation, real camera, JSON, target placement and robot planning to A4 bottom-left origin with x right, y up and counter-clockwise-positive angles.

**Architecture:** Add one `coordinates.py` conversion boundary between Cartesian world coordinates and OpenCV image pixels. Keep all geometry, matching and planning in world coordinates; update scene placement and region predicates to the new y direction, then update camera observations, renderers, JSON and documentation.

**Tech Stack:** Python 3.11 in Conda environment `puzzle-repro`, NumPy, OpenCV, pytest

## Global Constraints

- A4 world origin is bottom-left `(0, 0)`, x points right, y points up, unit cm.
- Scatter zone is `14.85 < y <= 29.7`; target-puzzle-area is `0 <= y < 14.85`.
- `TargetRect.origin` means the target rectangle's bottom-left corner.
- Positive angles are counter-clockwise in world coordinates.
- OpenCV pixels remain top-left/y-down only inside image-processing boundaries.
- Existing menu, simulation commands and `--source camera --camera-index 1` remain available.
- Modes 2 and 3 still stop before the unknown-template solver.

---

### Task 1: Central world/pixel coordinate boundary

**Files:**
- Create: `puzzle_sim/coordinates.py`
- Create: `puzzle_sim/tests/test_coordinates.py`
- Modify: `puzzle_sim/constants.py`

**Interfaces:**
- Produces: `world_to_image_point(point_cm, image_size_px, world_size_cm=(21.0, 29.7)) -> tuple[float, float]`
- Produces: `image_to_world_point(point_px, image_size_px, world_size_cm=(21.0, 29.7)) -> tuple[float, float]`
- Produces: `world_to_image_points(points_cm, image_size_px, world_size_cm=(21.0, 29.7)) -> np.ndarray`
- Produces: `image_to_world_points(points_px, image_size_px, world_size_cm=(21.0, 29.7)) -> np.ndarray`
- Produces: `target_rect_origin(width_cm, height_cm, center_cm) -> tuple[float, float]`

- [ ] **Step 1: Write failing endpoint and round-trip tests**

```python
def test_a4_world_corners_map_to_image_corners():
    assert world_to_image_point((0, 0), (1050, 1485)) == (0, 1484)
    assert world_to_image_point((21, 29.7), (1050, 1485)) == (1049, 0)


def test_world_image_round_trip():
    points = np.array([[0, 0], [10.5, 14.85], [21, 29.7]])
    pixels = world_to_image_points(points, (1050, 1485))
    np.testing.assert_allclose(
        image_to_world_points(pixels, (1050, 1485)),
        points,
    )
```

Map the complete physical A4 extent to valid pixel endpoints by using
`scale_x = (width_px - 1) / width_cm` and
`scale_y = (height_px - 1) / height_cm`. `PX_PER_CM` remains a local texture
resolution and must not define the A4 endpoint mapping.

- [ ] **Step 2: Verify RED**

Run:

```powershell
& D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim/tests/test_coordinates.py -v
```

Expected: FAIL because `puzzle_sim.coordinates` does not exist.

- [ ] **Step 3: Implement vectorized conversions and target origin helper**

Validate image dimensions greater than one, positive world dimensions and Nx2 point arrays. Use:

```text
scale_x = (image_width_px - 1) / world_width_cm
scale_y = (image_height_px - 1) / world_height_cm
x_px = x_cm × scale_x
y_px = image_height_px - 1 - y_cm × scale_y
```

and its inverse. Update `constants.py` coordinate documentation but retain scalar distance helpers `cm_to_px` and `px_to_cm`.

- [ ] **Step 4: Verify GREEN and full regression**

Run focused tests, then `python -m pytest -q`; expected focused PASS and existing suite still PASS.

- [ ] **Step 5: Commit**

```powershell
git add puzzle_sim/coordinates.py puzzle_sim/constants.py puzzle_sim/tests/test_coordinates.py
git commit -m "feat: centralize bottom-left coordinate transforms"
```

### Task 2: Scene geometry, target origin and region predicates

**Files:**
- Modify: `puzzle_sim/geometry.py`
- Modify: `puzzle_sim/cutter.py`
- Modify: `puzzle_sim/scatter.py`
- Modify: `puzzle_sim/poker_mode.py`
- Modify: `puzzle_sim/plan_pieces.py`
- Modify: `puzzle_sim/demo_render.py`
- Modify: `puzzle_sim/detect_demo.py`
- Modify: `puzzle_sim/match_demo.py`
- Modify: `puzzle_sim/tests/test_overlap.py`
- Create: `puzzle_sim/tests/test_world_regions.py`

**Interfaces:**
- Consumes: coordinate conversion functions from Task 1.
- Produces: all scene polygons and poses in bottom-left/y-up world coordinates.

- [ ] **Step 1: Write failing world-region tests**

Create deterministic scene assertions:

```python
def test_scattered_pieces_are_in_upper_zone(scene):
    for piece in scene.scattered_pieces:
        _, y0, _, y1 = piece.world_polygon().bounding_box()
        assert C.A4_MID_Y < y0 <= y1 <= C.A4_H_CM


def test_target_rectangle_is_in_lower_zone(scene):
    ox, oy = scene.target_rect.origin
    assert oy >= 0
    assert oy + scene.target_rect.height < C.A4_MID_Y
```

Add a test proving a `+90°` transform maps vector `(1, 0)` to `(0, 1)`.

- [ ] **Step 2: Verify RED**

Run the new test file and confirm failures show current scatter y values are below the midline and target y values are above it.

- [ ] **Step 3: Migrate world placement**

- change scatter bounds to `A4_MID_Y + margin ... A4_H_CM - margin`;
- change target defaults from `A4_MID_Y + 2` to a lower-zone bottom margin such as `2.0`;
- update `TargetRect.origin` and cutter docs to bottom-left;
- replace all world-to-image multiplication in renderers with Task 1 conversion functions;
- draw target rectangle using bottom-left plus width/height;
- reverse upper/lower self-check predicates in `poker_mode.py`;
- keep local polygon normalization at its numeric bounding-box minimum `(x_min, y_min)`, now described as bottom-left.

- [ ] **Step 4: Update existing overlap tests and verify**

Update only coordinate expectations, not overlap algorithms. Run:

```powershell
python -m pytest puzzle_sim/tests/test_world_regions.py puzzle_sim/tests/test_overlap.py -v
python -m pytest -q
```

Expected: all PASS.

- [ ] **Step 5: Commit**

```powershell
git add puzzle_sim/geometry.py puzzle_sim/cutter.py puzzle_sim/scatter.py puzzle_sim/poker_mode.py puzzle_sim/plan_pieces.py puzzle_sim/demo_render.py puzzle_sim/detect_demo.py puzzle_sim/match_demo.py puzzle_sim/tests/test_overlap.py puzzle_sim/tests/test_world_regions.py
git commit -m "feat: migrate puzzle world geometry to y-up"
```

### Task 3: Detection, planning visualization and JSON contract

**Files:**
- Modify: `puzzle_sim/detector.py`
- Modify: `puzzle_sim/plan_pieces.py`
- Modify: `puzzle_sim/poker_mode.py`
- Modify: `puzzle_sim/match_demo.py`
- Create: `puzzle_sim/tests/test_coordinate_pipeline.py`

**Interfaces:**
- Consumes: `image_to_world_points` and `world_to_image_points`.
- Produces: JSON metadata `{origin: "A4 bottom-left", x_axis: "right", y_axis: "up", angle_positive: "counter-clockwise"}`.

- [ ] **Step 1: Write failing render/detect and JSON tests**

Generate one fixed simulation scene and assert:

- detected centers have `y > A4_MID_Y`;
- planned target centers have `y < A4_MID_Y`;
- JSON coordinate metadata exactly matches the new contract;
- rendered/detected polygon areas and fitted RMS remain within existing thresholds.

- [ ] **Step 2: Verify RED**

Run the new test and confirm the old detector returns y-down values or old metadata.

- [ ] **Step 3: Convert detector output at the boundary**

Keep masks and contours in image coordinates. Convert centroid, polygon vertices and fallback min-area boxes through `image_to_world_*`, using the full rendered image height. Ensure polygon vertex ordering remains valid after y reflection.

Convert every planning/debug overlay back through `world_to_image_*`; do not multiply both x and y directly by `PX_PER_CM`.

- [ ] **Step 4: Update JSON metadata and report labels**

Change target origin labels to “左下角”; update region self-check output and add `angle_positive`.

- [ ] **Step 5: Verify focused and complete suites**

Run focused test, `python -m pytest -q`, and both simulation CLI forms. Expected: tests and commands exit 0; maximum RMS remains within the existing 2 cm acceptance threshold.

- [ ] **Step 6: Commit**

```powershell
git add puzzle_sim/detector.py puzzle_sim/plan_pieces.py puzzle_sim/poker_mode.py puzzle_sim/match_demo.py puzzle_sim/tests/test_coordinate_pipeline.py
git commit -m "feat: emit y-up detection plans and JSON"
```

### Task 4: Real camera output and calibration cancellation

**Files:**
- Modify: `puzzle_sim/observations.py`
- Modify: `puzzle_sim/camera_input.py`
- Modify: `puzzle_sim/tests/test_observations.py`
- Modify: `puzzle_sim/tests/test_camera_input.py`

**Interfaces:**
- Consumes: Task 1 coordinate functions.
- Produces: camera `PieceObservation` in the same bottom-left/y-up centimetre coordinates as simulation.

- [ ] **Step 1: Write failing camera conversion tests**

Change observation expectations:

```python
assert pixel_piece_to_observation(
    piece_id=1,
    center_px=(0, 0),
    vertices_px=((0, 0), (10, 0), (0, 10)),
    area_px=50,
).center_cm == (0.0, 29.7)
```

Use a pixel-grid-consistent tolerance for the bottom row. Add a test asserting camera and common coordinate functions return the same values.

- [ ] **Step 2: Write regression test for Esc during calibration**

Inject `select_corners_fn` raising `RuntimeError("已取消标定")`, then provide a following Q key. Assert the capture returns `None`, does not propagate the exception and releases the fake camera.

- [ ] **Step 3: Verify RED**

Run both camera test files. Expected: old observation y value and uncaught RuntimeError cause failures.

- [ ] **Step 4: Implement camera migration and cancellation handling**

Make `pixel_piece_to_observation` delegate coordinate conversion to Task 1. Update camera output docs/labels to bottom-left/y-up. Catch only the known calibration-cancel `RuntimeError` around corner selection, retain previous corners, and continue preview; do not suppress unrelated camera errors.

- [ ] **Step 5: Verify**

Run focused tests and full suite. Expected: PASS without GUI or physical camera.

- [ ] **Step 6: Commit**

```powershell
git add puzzle_sim/observations.py puzzle_sim/camera_input.py puzzle_sim/tests/test_observations.py puzzle_sim/tests/test_camera_input.py
git commit -m "feat: unify camera observations with y-up world coordinates"
```

### Task 5: Documentation migration

**Files:**
- Modify: `README.md`
- Modify: `docs/拼图识别与位姿规划原理.md`
- Modify: `docs/真实USB摄像头接入指南.md`
- Modify: `docs/superpowers/specs/2026-07-29-real-camera-integration-design.md`
- Modify: `docs/superpowers/plans/2026-07-29-real-camera-integration.md`

**Interfaces:**
- Documents the single bottom-left/y-up contract and removes obsolete business-coordinate guidance.

- [ ] **Step 1: Replace diagrams and formulas**

Document A4 bottom-left origin, upper scatter zone, lower target-puzzle-area, image/world y reflection, target rectangle bottom-left origin and CCW-positive angles.

- [ ] **Step 2: Remove contradictory guidance**

Search:

```powershell
rg -n "A4 top-left|A4纸左上角|A4 纸左上角|y_axis.*down|y向下|y 向下|目标矩形左上角" README.md docs puzzle_sim -g "*.md" -g "*.py"
```

Remaining matches may describe OpenCV image coordinates only; every such line must explicitly say it is internal image space.

- [ ] **Step 3: Commit**

```powershell
git add README.md docs/拼图识别与位姿规划原理.md docs/真实USB摄像头接入指南.md docs/superpowers/specs/2026-07-29-real-camera-integration-design.md docs/superpowers/plans/2026-07-29-real-camera-integration.md
git commit -m "docs: document unified bottom-left coordinates"
```

### Task 6: Final automated and hardware verification

**Files:**
- Inspect only: all changed source, tests and generated JSON.

**Interfaces:**
- Verifies every global constraint and prior task interface.

- [ ] **Step 1: Run fresh automated verification**

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
& D:\anaconda3\envs\puzzle-repro\python.exe -m pytest -q
& D:\anaconda3\envs\puzzle-repro\python.exe run.py 7 poly
& D:\anaconda3\envs\puzzle-repro\python.exe run.py --mode poker --seed 7 --cut poly
```

Expected: all tests pass; both commands exit 0.

- [ ] **Step 2: Audit outputs and forbidden old semantics**

Inspect `output/piece_plan.json`; verify all starts are in the upper zone, all ends in the lower zone and metadata is bottom-left/y-up/CCW. Search obsolete coordinate strings and inspect every remaining match.

- [ ] **Step 3: Run Windows camera smoke test**

```powershell
python run.py --mode self-prepared --source camera --camera-index 1
```

Verify C calibration, Esc cancellation returning to preview, Space confirmation, y-up centimetre output, Q cancellation and resource release. Do not claim this step passes without interactive evidence.

- [ ] **Step 4: Review repository state**

Run `git diff --check`, `git status --short` and `git log --oneline main..HEAD`. Remove only generated artifacts created during this implementation; preserve user files.
