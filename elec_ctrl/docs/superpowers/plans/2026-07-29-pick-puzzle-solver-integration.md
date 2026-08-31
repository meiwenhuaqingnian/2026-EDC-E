# Camera Puzzle Solver Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrate commit `1e3effe2c964e843142fef1d0f5641db4c893402`'s known-template and generic rectangle puzzle solving into the existing `pick.py` camera entry point, with solving triggered only by `P`.

**Architecture:** Keep camera capture, calibration, live detection, key handling, and OpenCV overlays in `pick.py`. Move camera-independent polygon geometry, known-template recognition, generic shared-edge search, solution data models, and stable table formatting into focused `puzzle_sim` modules that accept and return centimetre geometry.

**Tech Stack:** Python 3.10+, NumPy, OpenCV, pytest

## Global Constraints

- Preserve the dirty working-tree change `pick.py: CAMERA_INDEX = 1`.
- Preserve unrelated dirty and untracked files; never stage them.
- `pick.py` remains executable with `python pick.py`.
- Camera detection runs continuously; only `P` snapshots the current pieces and invokes solving.
- Public solver coordinates use bottom-left origin, x right, y up, and centimetres.
- Rotation is counter-clockwise and normalized to `[-180, 180)`.
- Every piece is rigid: rotation and translation only; no per-piece scaling or deformation.
- Known figure-2 solving is attempted only for exactly four pieces and falls back to generic solving when it does not match.
- Generic solving accepts 3–5 convex pieces with 3–5 straight sides.
- Existing `run.py`, simulation modes, and `puzzle_sim.plan_pieces` behavior remain unchanged.
- Keep `矩形框界定版/pick_first.py` as a migration reference; do not modify or delete it.

---

## File Map

- Create `puzzle_sim/puzzle_solver.py`: immutable solver models, polygon primitives, known-template recognition, generic shared-edge search, and `solve_puzzle_to_rectangle`.
- Create `puzzle_sim/plan_output.py`: pure formatting of a `PuzzleSolution` into the required placement table.
- Create `puzzle_sim/tests/test_puzzle_solver.py`: deterministic unit and integration fixtures for geometry, known-template solving, generic solving, and invalid inputs.
- Create `puzzle_sim/tests/test_plan_output.py`: exact table contract tests.
- Create `puzzle_sim/tests/test_pick_integration.py`: non-hardware tests for `P` dispatch and failure-state behavior.
- Modify `pick.py`: convert detected pieces into solver inputs, invoke solving on `P`, render the returned solution, and print the stable table.
- Modify `README.md`: document the camera `P` workflow and placement table.

### Task 1: Establish Solver Models and Geometry Primitives

**Files:**
- Create: `puzzle_sim/puzzle_solver.py`
- Create: `puzzle_sim/tests/test_puzzle_solver.py`

**Interfaces:**
- Produces: `PuzzleSolveError(RuntimeError)`
- Produces: `PuzzlePieceGeometry(piece_id, vertices_cm, center_cm, area_cm2)`
- Produces: `PiecePlacement(piece_id, start_center_cm, rotation_deg, target_center_cm, target_vertices_cm)`
- Produces: `PuzzleSolution(placements, rectangle_vertices_cm, score, mode)`
- Produces: `polygon_area(points) -> float`
- Produces: `polygon_centroid(points) -> np.ndarray`
- Produces: `normalize_angle_degrees(angle_deg) -> float`
- Produces: `ensure_counter_clockwise(points) -> np.ndarray`

- [ ] **Step 1: Write failing model and angle tests**

```python
import numpy as np
import pytest

from puzzle_sim.puzzle_solver import (
    PuzzlePieceGeometry,
    PuzzleSolveError,
    ensure_counter_clockwise,
    normalize_angle_degrees,
    polygon_area,
    polygon_centroid,
)


def test_normalize_angle_uses_half_open_signed_range():
    assert normalize_angle_degrees(0.0) == pytest.approx(0.0)
    assert normalize_angle_degrees(180.0) == pytest.approx(-180.0)
    assert normalize_angle_degrees(-180.0) == pytest.approx(-180.0)
    assert normalize_angle_degrees(181.0) == pytest.approx(-179.0)
    assert normalize_angle_degrees(-181.0) == pytest.approx(179.0)


def test_polygon_primitives_return_positive_area_and_centroid():
    clockwise = np.array([[0, 0], [0, 2], [4, 2], [4, 0]], dtype=float)
    ccw = ensure_counter_clockwise(clockwise)
    assert polygon_area(ccw) == pytest.approx(8.0)
    np.testing.assert_allclose(polygon_centroid(ccw), [2.0, 1.0])


def test_piece_geometry_rejects_degenerate_polygon():
    with pytest.raises(PuzzleSolveError, match="至少需要3个"):
        PuzzlePieceGeometry(
            piece_id=1,
            vertices_cm=np.array([[0, 0], [1, 0]], dtype=float),
            center_cm=np.array([0.5, 0.0]),
            area_cm2=0.0,
        )
```

- [ ] **Step 2: Run the focused tests and verify RED**

Run: `python -m pytest puzzle_sim/tests/test_puzzle_solver.py -v`

Expected: FAIL with `ModuleNotFoundError: puzzle_sim.puzzle_solver`.

- [ ] **Step 3: Implement immutable public models and primitives**

Use frozen dataclasses with NumPy arrays copied on construction. Validate finite coordinates, 3–5 vertices, positive area, unique `piece_id` at solution construction, and target-center/target-polygon consistency. Port the corresponding geometry semantics from `pick_first.py`, but keep all public names and errors defined in `puzzle_solver.py`.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run: `python -m pytest puzzle_sim/tests/test_puzzle_solver.py -v`

Expected: all Task 1 tests PASS.

- [ ] **Step 5: Commit Task 1**

```powershell
git add puzzle_sim/puzzle_solver.py puzzle_sim/tests/test_puzzle_solver.py
git commit -m "feat: add puzzle solver geometry models"
```

### Task 2: Extract Known Figure-2 Template Solver

**Files:**
- Modify: `puzzle_sim/puzzle_solver.py`
- Modify: `puzzle_sim/tests/test_puzzle_solver.py`

**Interfaces:**
- Produces: `build_known_template_pieces(total_area_cm2) -> tuple[np.ndarray, ...]`
- Produces: `solve_known_template_pieces(pieces) -> PuzzleSolution | None`
- Guarantees: `solution.mode == "known-template"` when matched
- Guarantees: one shared scale derived from total detected area

- [ ] **Step 1: Add a failing deterministic known-template test**

Build the four exact figure-2 templates using the area relationship `4.8`, `10.8`, `20.4`, and `24.0 cm²`. Apply distinct rigid transforms to each template and construct four `PuzzlePieceGeometry` values. Assert:

```python
solution = solve_known_template_pieces(scattered_pieces)
assert solution is not None
assert solution.mode == "known-template"
assert [p.piece_id for p in solution.placements] == [0, 1, 2, 3]
assert sum(polygon_area(p.target_vertices_cm) for p in solution.placements) == pytest.approx(
    sum(piece.area_cm2 for piece in scattered_pieces),
    rel=0.03,
)
for placement in solution.placements:
    np.testing.assert_allclose(
        placement.target_center_cm,
        polygon_centroid(placement.target_vertices_cm),
        atol=1e-6,
    )
    assert -180.0 <= placement.rotation_deg < 180.0
```

Also add a negative test whose four equal squares return `None`, proving that generic fallback remains possible.

- [ ] **Step 2: Run the known-template tests and verify RED**

Run: `python -m pytest puzzle_sim/tests/test_puzzle_solver.py -k known_template -v`

Expected: FAIL because the known-template APIs are missing.

- [ ] **Step 3: Port the known-template algorithm**

Port these behaviors from `pick_first.py` into `puzzle_solver.py`:

- shared scale inferred from four-piece total area;
- exact figure-2 template construction;
- side-count-preserving polygon approximation;
- rigid best-rotation fit without per-piece scale;
- one-to-one template assignment;
- normalized target layout and placement generation.

Keep OpenCV image conversion and drawing out of this module. If a four-piece set violates template side counts, area ordering, or fit tolerance, return `None` instead of raising.

- [ ] **Step 4: Run focused and accumulated tests**

Run: `python -m pytest puzzle_sim/tests/test_puzzle_solver.py -v`

Expected: all Task 1–2 tests PASS.

- [ ] **Step 5: Commit Task 2**

```powershell
git add puzzle_sim/puzzle_solver.py puzzle_sim/tests/test_puzzle_solver.py
git commit -m "feat: add known four-piece puzzle solver"
```

### Task 3: Extract Generic Shared-Edge Rectangle Search

**Files:**
- Modify: `puzzle_sim/puzzle_solver.py`
- Modify: `puzzle_sim/tests/test_puzzle_solver.py`

**Interfaces:**
- Produces: `solve_generic_rectangle(pieces) -> PuzzleSolution`
- Produces: `solve_puzzle_to_rectangle(pieces) -> PuzzleSolution`
- Guarantees: public dispatcher tries known-template solving first for four pieces, then generic solving
- Guarantees: `solution.mode == "generic"` for generic results

- [ ] **Step 1: Add failing generic-layout tests**

Create a fixed rectangle split into three convex pieces with shared edges, rigidly scatter each piece, and assert:

```python
solution = solve_puzzle_to_rectangle(scattered_three_piece_fixture)
assert solution.mode == "generic"
assert {p.piece_id for p in solution.placements} == {10, 11, 12}
assert len(solution.placements) == 3
target_area = polygon_area(solution.rectangle_vertices_cm)
piece_area = sum(polygon_area(p.target_vertices_cm) for p in solution.placements)
assert target_area == pytest.approx(piece_area, abs=0.05)
```

Add failure tests for two pieces, six pieces, duplicate IDs, a non-convex polygon, and a valid-looking set that cannot form a rectangle. Assert `PuzzleSolveError` messages state the actual reason.

- [ ] **Step 2: Run generic tests and verify RED**

Run: `python -m pytest puzzle_sim/tests/test_puzzle_solver.py -k "generic or rejects or cannot" -v`

Expected: FAIL because the generic solver and public dispatcher are missing.

- [ ] **Step 3: Port generic search primitives**

Port the camera-independent functions from `pick_first.py`:

- polygon edge enumeration;
- compatible edge-length test;
- edge-to-edge rigid alignment;
- convex intersection and overlap area;
- inferred internal contacts;
- polygon union area;
- candidate rectangle axis selection;
- layout scoring;
- canonical search-state key;
- bounded global search.

Retain deterministic ordering by piece ID, edge index, and score. Bound candidate expansion with the same tolerances and state limits as the source commit so repeated runs produce the same solution.

- [ ] **Step 4: Implement validation and public dispatch**

`solve_puzzle_to_rectangle` must:

1. validate 3–5 unique convex pieces;
2. attempt `solve_known_template_pieces` only for four pieces;
3. return the known solution when matched;
4. otherwise call `solve_generic_rectangle`;
5. raise `PuzzleSolveError` when all-piece rigid rectangle reconstruction has no solution.

- [ ] **Step 5: Run solver tests and full existing tests**

Run:

```powershell
python -m pytest puzzle_sim/tests/test_puzzle_solver.py -v
python -m pytest puzzle_sim/tests -q
```

Expected: all tests PASS.

- [ ] **Step 6: Commit Task 3**

```powershell
git add puzzle_sim/puzzle_solver.py puzzle_sim/tests/test_puzzle_solver.py
git commit -m "feat: add generic rectangle puzzle search"
```

### Task 4: Add Stable Placement Table Formatting

**Files:**
- Create: `puzzle_sim/plan_output.py`
- Create: `puzzle_sim/tests/test_plan_output.py`

**Interfaces:**
- Consumes: `PuzzleSolution`
- Produces: `format_solution_table(solution, decimals=2) -> str`
- Produces exact columns: `碎片ID | 起点中心 (cm) | 旋转角 | 终点中心 (cm)`

- [ ] **Step 1: Write a failing exact-format test**

Construct a two-row `PuzzleSolution` directly and assert:

```python
text = format_solution_table(solution)
lines = text.splitlines()
assert "碎片ID" in lines[0]
assert "起点中心 (cm)" in lines[0]
assert "旋转角" in lines[0]
assert "终点中心 (cm)" in lines[0]
assert "(1.25, 2.50)" in text
assert "-30.00°" in text
assert "(7.00, 8.50)" in text
assert text.index("碎片 1") < text.index("碎片 2")
```

Also verify `decimals=3` and that formatting does not mutate the solution arrays.

- [ ] **Step 2: Run formatting tests and verify RED**

Run: `python -m pytest puzzle_sim/tests/test_plan_output.py -v`

Expected: FAIL with `ModuleNotFoundError: puzzle_sim.plan_output`.

- [ ] **Step 3: Implement pure deterministic formatting**

Sort placements by `piece_id`, use fixed-width columns, append `°` to signed rotation, and include `solution.mode` and score on a summary line after the table. Return the complete string without printing.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run: `python -m pytest puzzle_sim/tests/test_plan_output.py -v`

Expected: all tests PASS.

- [ ] **Step 5: Commit Task 4**

```powershell
git add puzzle_sim/plan_output.py puzzle_sim/tests/test_plan_output.py
git commit -m "feat: format camera placement plans"
```

### Task 5: Integrate `P`-Triggered Solving into `pick.py`

**Files:**
- Modify: `pick.py`
- Create: `puzzle_sim/tests/test_pick_integration.py`

**Interfaces:**
- Consumes: `solve_puzzle_to_rectangle(...)`
- Consumes: `format_solution_table(...)`
- Produces: `detected_piece_to_geometry(piece) -> PuzzlePieceGeometry`
- Produces: `solve_detected_snapshot(pieces, solve_fn=solve_puzzle_to_rectangle) -> PuzzleSolution`
- Produces: `handle_puzzle_key(key, pieces, previous_solution, solve_fn=...) -> tuple[PuzzleSolution | None, str | None]`

- [ ] **Step 1: Write failing non-camera key-dispatch tests**

Load `pick.py` as a module without invoking `main`. Build minimal detected pieces and inject a counting solver:

```python
def test_non_p_key_does_not_invoke_solver():
    calls = []
    previous = object()
    solution, message = handle_puzzle_key(
        ord("x"), valid_detected_pieces(), previous, solve_fn=lambda pieces: calls.append(pieces)
    )
    assert solution is previous
    assert message is None
    assert calls == []


def test_p_key_snapshots_and_invokes_solver_once():
    calls = []
    expected = valid_solution()
    solution, message = handle_puzzle_key(
        ord("p"),
        valid_detected_pieces(),
        None,
        solve_fn=lambda pieces: calls.append(pieces) or expected,
    )
    assert solution is expected
    assert message is None
    assert len(calls) == 1
```

Add tests that uppercase `P` works, no pieces yields a Chinese status message, solver failure clears the old target solution, and the input arrays passed to the solver are copies rather than views into the live detector state.

- [ ] **Step 2: Run integration tests and verify RED**

Run: `python -m pytest puzzle_sim/tests/test_pick_integration.py -v`

Expected: FAIL because the key-dispatch helpers do not exist.

- [ ] **Step 3: Add solver conversion and key helpers**

Import only public interfaces from `puzzle_sim.puzzle_solver` and `puzzle_sim.plan_output`. Convert `DetectedPiece.vertices_cm`, `center_cm`, and `area_cm2` into copied `PuzzlePieceGeometry` values. Catch only `PuzzleSolveError` in the key helper and return its message for display.

- [ ] **Step 4: Port solution overlay drawing**

Move the target-layout drawing behavior from `pick_first.py` into `pick.py`:

- convert Cartesian centimetres to warp-image pixels;
- project target rectangle and target piece polygons back to camera coordinates;
- draw the rectangle boundary, piece target outlines, target centers, IDs, and rotation labels;
- draw only the current valid `PuzzleSolution`;
- never perform solving inside a drawing function.

- [ ] **Step 5: Wire the camera loop**

Initialize `latest_solution = None`. Continue detecting every frame. After the frame's detection and display are prepared:

1. read the key once;
2. keep existing `C` recalibration and quit behavior;
3. on `P`, call `handle_puzzle_key`;
4. print `format_solution_table(solution)` on success;
5. print the domain error on failure;
6. overlay `latest_solution` on subsequent frames until another `P`, recalibration, or exit.

Retain `CAMERA_INDEX = 1`. Add startup help text for `P`.

- [ ] **Step 6: Run focused and full automated tests**

Run:

```powershell
python -m pytest puzzle_sim/tests/test_pick_integration.py -v
python -m pytest puzzle_sim/tests -q
```

Expected: all tests PASS without opening a camera or GUI.

- [ ] **Step 7: Commit Task 5 without staging the user's unrelated files**

```powershell
git add pick.py puzzle_sim/tests/test_pick_integration.py
git commit -m "feat: solve camera puzzle on P key"
```

Before committing, verify `git diff --cached --name-only` lists only those two files.

### Task 6: Document the Fused Camera Workflow

**Files:**
- Modify: `README.md`

**Interfaces:**
- Documents: `python pick.py`
- Documents: `C` recalibration, `P` solve, `Q`/Escape exit
- Documents: required placement columns and signed rotation semantics

- [ ] **Step 1: Add a focused camera section**

Document:

```powershell
python pick.py
```

Explain that camera index currently defaults to `1`, detection is continuous, `P` snapshots and solves, positive angles are counter-clockwise, negative angles are clockwise, and a failed solve leaves the preview running.

- [ ] **Step 2: Add the output contract**

Include this exact header:

```text
碎片ID | 起点中心 (cm) | 旋转角 | 终点中心 (cm)
```

State that coordinates use bottom-left origin in centimetres for this camera workflow.

- [ ] **Step 3: Run documentation and whitespace checks**

Run:

```powershell
rg -n "python pick.py|起点中心 \\(cm\\)|按 P|逆时针" README.md
git diff --check
```

Expected: all four concepts are present and `git diff --check` is silent.

- [ ] **Step 4: Commit Task 6**

```powershell
git add README.md
git commit -m "docs: explain camera puzzle solving"
```

### Task 7: Final Regression and Real-Camera Verification

**Files:**
- Inspect only: all task files
- Do not modify output baselines unless explicitly required by an observed intentional change

**Interfaces:**
- Verifies all prior interfaces and global constraints

- [ ] **Step 1: Read the verification skill**

Read `superpowers:verification-before-completion` completely before claiming success.

- [ ] **Step 2: Run focused solver and integration tests**

Run:

```powershell
python -m pytest puzzle_sim/tests/test_puzzle_solver.py puzzle_sim/tests/test_plan_output.py puzzle_sim/tests/test_pick_integration.py -v
```

Expected: all new tests PASS.

- [ ] **Step 3: Run the complete existing suite**

Run: `python -m pytest puzzle_sim/tests -q`

Expected: all tests PASS.

- [ ] **Step 4: Run simulation regression**

Run:

```powershell
python run.py 7 poly
python verify_no_overlap.py --seeds 30 --cuts poly,guillotine,grid --width 6.3 --height 9.0 --no-viz
```

Expected: both commands exit `0`; the audit reports no overlaps, out-of-bounds pieces, or invariant violations.

- [ ] **Step 5: Run static integrity checks**

Run:

```powershell
python -m py_compile pick.py puzzle_sim/puzzle_solver.py puzzle_sim/plan_output.py
git diff --check
git status --short
```

Expected: compilation and whitespace checks pass. Status still shows the user's pre-existing `.vscode/settings.json`, `debug.log`, and CanMV documents untouched.

- [ ] **Step 6: Run Windows camera smoke test**

Run `python pick.py` with camera index `1`, confirm live detection, press `P`, and capture evidence that:

- a solution overlay appears;
- the terminal prints the required table;
- moving pieces and pressing `P` recomputes the solution;
- quitting releases the camera.

If GUI automation cannot press keys reliably, use the already-tested pure `handle_puzzle_key` path plus a manual window observation, and report the hardware-only limitation precisely rather than claiming an unobserved pass.

- [ ] **Step 7: Review the final diff and commits**

Run:

```powershell
git diff 1e3effe2c964e843142fef1d0f5641db4c893402..HEAD --stat
git log --oneline --decorate -10
git status --short --branch
```

Verify no `.idea`, generated output, debug log, calibration JSON, or unrelated user file was added by the integration.
