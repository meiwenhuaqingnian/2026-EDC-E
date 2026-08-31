# Mode Two Five Millimeter Clearance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a 5 mm edge-to-edge placement gap only to mode-two `unknown-white` reconstruction plans.

**Architecture:** Keep rectangle reconstruction unchanged and apply the mechanical clearance in `full_solver_bridge.reconstruction_to_plan`. For multi-piece `unknown-white` plans, translate every target polygon 2.5 mm along the ray from the assembly center to that polygon's centroid; bypass the translation for all other reconstruction modes.

**Tech Stack:** Python 3.11, NumPy, OpenCV, pytest.

## Global Constraints

- Apply clearance only when `reconstruction.mode == "unknown-white"`.
- Translate each mode-two piece outward by exactly `2.5 mm`.
- Two pieces on opposite sides of one seam must have a total `5.0 mm` gap.
- Do not change pickup centers, rotations, or polygon shape.
- A single mode-two piece must remain in place.
- Mode one `fixed` and mode three pattern/poker placement behavior must remain unchanged.
- Allow the final outer envelope to grow.

---

### Task 1: Specify mode-two clearance at the planning boundary

**Files:**
- Modify: `puzzle_sim/tests/test_new_solver_bridge.py`
- Modify: `puzzle_sim/full_solver_bridge.py:12-130`

**Interfaces:**
- Consumes: `reconstruction_to_plan(reconstruction) -> PuzzleSolution`, where `reconstruction.mode` identifies the solver mode and each plan item contains `target_polygon_mm`.
- Produces: `unknown-white` target polygons translated outward by 2.5 mm before conversion to robot centimeters.

- [ ] **Step 1: Replace the stale radial-clearance test with an exact mode-two 5 mm behavior test**

Use the existing two adjacent 20 mm square fixture. Assert hand-derived robot-coordinate centers and the physical seam distance:

```python
def test_unknown_white_adds_five_mm_edge_to_edge_clearance():
    reconstruction = _reconstruction(two_adjacent_square_plan())

    solution = full_solver_bridge.reconstruction_to_plan(reconstruction)

    first, second = solution.placements
    assert first.target_center_cm == pytest.approx([9.7, 18.25])
    assert second.target_center_cm == pytest.approx([9.7, 15.75])
    assert (
        np.min(first.target_vertices_cm[:, 1])
        - np.max(second.target_vertices_cm[:, 1])
    ) == pytest.approx(0.5)
```

The `0.5 cm` assertion independently represents the required `5.0 mm` gap. The centers prove each piece moved `0.25 cm`, not 5 mm per piece.

- [ ] **Step 2: Add isolation tests for a single piece and a non-white mode**

Add a single-piece `unknown-white` assertion that retains the existing center `[25.7, 18.0]`. Add a two-piece reconstruction with `mode="unknown-pattern"` and assert the original touching centers `[9.7, 18.0]` and `[9.7, 16.0]`, plus zero seam distance.

- [ ] **Step 3: Run the new tests and verify RED**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_new_solver_bridge.py -q`.

Expected: the mode-two clearance test FAILS because `PLACEMENT_CLEARANCE_MM` is currently zero. The single-piece and non-white isolation tests must pass or expose an unrelated fixture mistake that must be corrected before implementation.

- [ ] **Step 4: Implement mode-scoped 2.5 mm outward translation**

Replace the unused zero constant with:

```python
UNKNOWN_WHITE_PIECE_OFFSET_MM = 2.5
```

Change `_add_piece_clearance` to accept `piece_offset_mm: float`. Return copies when there is one polygon or the offset is zero. Otherwise retain its current assembly-center and normalized centroid-direction calculation, multiplying by `piece_offset_mm`.

At the call site use:

```python
piece_offset_mm = (
    UNKNOWN_WHITE_PIECE_OFFSET_MM
    if reconstruction_mode == "unknown-white"
    else 0.0
)
target_polygons_mm = _add_piece_clearance(
    target_polygons_mm,
    piece_offset_mm=piece_offset_mm,
)
```

- [ ] **Step 5: Run the bridge tests and verify GREEN**

Run the command from Step 3. Expected: all bridge tests PASS.

---

### Task 2: Verify mode isolation and repository health

**Files:**
- Verify: `puzzle_sim/tests/test_full_camera_modes.py`
- Verify: `puzzle_sim/tests/test_new_poker_runtime.py`
- Verify: `puzzle_sim/tests/`

**Interfaces:**
- Consumes: completed `reconstruction_to_plan` mode-scoped clearance.
- Produces: verification evidence only; no mode-one or mode-three production edits.

- [ ] **Step 1: Run mode routing and poker regressions**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_full_camera_modes.py puzzle_sim\tests\test_new_poker_runtime.py -q`.

Expected: all PASS, proving mode selection and mode-three runtime remain unchanged.

- [ ] **Step 2: Run the complete repository tests**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests -q`.

Expected: all tests related to this change PASS. If known baseline failures remain in untouched files, record their exact names and verify all other tests pass without modifying unrelated modules.

- [ ] **Step 3: Check syntax, whitespace, and patch scope**

Run `D:\anaconda3\envs\puzzle-repro\python.exe -m py_compile puzzle_sim\full_solver_bridge.py`, `git diff --check`, and `git diff -- puzzle_sim/full_solver_bridge.py puzzle_sim/tests/test_new_solver_bridge.py`.

Expected: syntax and whitespace checks pass; the only production edit is in `full_solver_bridge.py` and is gated by `reconstruction_mode == "unknown-white"`.

- [ ] **Step 4: Commit the verified implementation**

Run `git add -- puzzle_sim/full_solver_bridge.py puzzle_sim/tests/test_new_solver_bridge.py docs/superpowers/plans/2026-08-01-mode-two-five-mm-clearance.md` and `git commit -m "feat: add mode two placement clearance"`.
