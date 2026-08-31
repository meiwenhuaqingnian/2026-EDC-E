# Mode Two Divider Placement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Place the mode-two reconstructed rectangle 10 mm from the A4 divider while keeping it centered horizontally and wholly inside the opposite half of the paper.

**Architecture:** Add an optional divider-clearance setting to the unknown-puzzle solver configuration. A focused placement helper will convert rectangle size, target zone, and clearance into the global target origin; mode two enables the setting, while other modes retain the existing zone-centered behavior.

**Tech Stack:** Python 3.11, NumPy, pytest

## Global Constraints

- The divider is `y = 148.5 mm` in solver coordinates and `x = 14.85 cm` in robot coordinates.
- The target rectangle must keep a `10.0 mm` clearance from the divider.
- The rectangle stays horizontally centered and wholly within its target half and A4 bounds.
- Move the target polygon, target centre, and robot placement point with the same rigid translation.
- Do not change mode one or mode three placement.
- Do not clamp or independently offset `robot_target_cm.x`.

---

### Task 1: Divider-aware target origin

**Files:**
- Modify: `矩形框界定版/pick_rdk_solver_complete/puzzle_vision/solver.py:2398-2410`
- Test: `puzzle_sim/tests/test_new_solver_bridge.py`

**Interfaces:**
- Consumes: rectangle `size: np.ndarray`, `zone: np.ndarray`, and optional `divider_clearance_mm: float | None`.
- Produces: `_target_origin_for_zone(size, zone, divider_clearance_mm=None) -> np.ndarray`.

- [ ] **Step 1: Write failing unit tests for both target halves and legacy centering**

```python
from 矩形框界定版.pick_rdk_solver_complete.puzzle_vision.solver import (
    _target_origin_for_zone,
)


def test_target_origin_keeps_ten_mm_below_divider():
    origin = _target_origin_for_zone(
        np.array([100.0, 60.0]),
        np.array([0.0, 148.5, 210.0, 297.0]),
        divider_clearance_mm=10.0,
    )
    assert origin == pytest.approx([55.0, 158.5])


def test_target_origin_keeps_ten_mm_above_divider():
    origin = _target_origin_for_zone(
        np.array([100.0, 60.0]),
        np.array([0.0, 0.0, 210.0, 148.5]),
        divider_clearance_mm=10.0,
    )
    assert origin == pytest.approx([55.0, 78.5])


def test_target_origin_retains_zone_centering_without_clearance():
    origin = _target_origin_for_zone(
        np.array([100.0, 60.0]),
        np.array([0.0, 148.5, 210.0, 297.0]),
    )
    assert origin == pytest.approx([55.0, 192.75])
```

- [ ] **Step 2: Run the focused tests and confirm RED**

Run: `python -m pytest puzzle_sim/tests/test_new_solver_bridge.py -q`

Expected: collection fails because `_target_origin_for_zone` does not exist.

- [ ] **Step 3: Implement the placement helper and use it in autonomous assembly**

```python
def _target_origin_for_zone(
    size: np.ndarray,
    zone: np.ndarray,
    divider_clearance_mm: float | None = None,
) -> np.ndarray:
    size = np.asarray(size, dtype=np.float64).reshape(2)
    zone = np.asarray(zone, dtype=np.float64).reshape(4)
    available = zone[2:] - zone[:2]
    if np.any(size > available + 1e-9):
        raise SolveError("Target rectangle does not fit inside target zone")
    origin = zone[:2] + (available - size) * 0.5
    if divider_clearance_mm is None:
        return origin
    clearance = float(divider_clearance_mm)
    if not math.isfinite(clearance) or clearance < 0.0:
        raise SolveError("Divider clearance must be a finite non-negative value")
    divider_y = 148.5
    if zone[1] >= divider_y:
        origin[1] = zone[1] + clearance
    elif zone[3] <= divider_y:
        origin[1] = zone[3] - clearance - size[1]
    if origin[1] < zone[1] - 1e-9 or origin[1] + size[1] > zone[3] + 1e-9:
        raise SolveError("Target rectangle and divider clearance do not fit inside target zone")
    return origin
```

Replace the current `zone_center - size * 0.5` calculation with:

```python
target_lower = _target_origin_for_zone(
    size,
    zone,
    self.config.get("target_divider_clearance_mm"),
)
```

- [ ] **Step 4: Run the focused tests and confirm GREEN**

Run: `python -m pytest puzzle_sim/tests/test_new_solver_bridge.py -q`

Expected: all tests pass.

- [ ] **Step 5: Commit the independently tested helper**

```powershell
git add -- puzzle_sim/tests/test_new_solver_bridge.py "矩形框界定版/pick_rdk_solver_complete/puzzle_vision/solver.py"
git commit -m "feat: position unknown targets near divider"
```

### Task 2: Enable 10 mm clearance only for mode two

**Files:**
- Modify: `矩形框界定版/pick_liu_nitian.py:1133-1146`
- Test: `puzzle_sim/tests/test_liu_nitian_runtime.py`

**Interfaces:**
- Consumes: `unknown_config_for_source(source_region: str, pattern_mode: bool)`.
- Produces: mode-two config containing `target_divider_clearance_mm == 10.0`; pattern mode contains no such override.

- [ ] **Step 1: Write failing configuration tests**

```python
def test_mode_two_uses_ten_mm_divider_clearance():
    upper = module.unknown_config_for_source("upper", pattern_mode=False)
    lower = module.unknown_config_for_source("lower", pattern_mode=False)
    assert upper["target_divider_clearance_mm"] == pytest.approx(10.0)
    assert lower["target_divider_clearance_mm"] == pytest.approx(10.0)


def test_pattern_mode_does_not_inherit_mode_two_divider_clearance():
    config = module.unknown_config_for_source("upper", pattern_mode=True)
    assert "target_divider_clearance_mm" not in config
```

- [ ] **Step 2: Run the tests and confirm RED**

Run: `python -m pytest puzzle_sim/tests/test_liu_nitian_runtime.py -q`

Expected: mode-two assertion fails because the key is absent.

- [ ] **Step 3: Enable the setting for white mode only**

```python
MODE_TWO_DIVIDER_CLEARANCE_MM = 10.0


def unknown_config_for_source(source_region: str, pattern_mode: bool) -> dict[str, Any]:
    cfg = deepcopy(SOLVER_CONFIG["unknown"])
    cfg["use_taught_layout"] = False
    cfg["target_orientation"] = "portrait" if pattern_mode else "landscape"
    if not pattern_mode:
        cfg["target_divider_clearance_mm"] = MODE_TWO_DIVIDER_CLEARANCE_MM
    # Preserve the existing source-region target-zone selection below.
```

- [ ] **Step 4: Run mode configuration and solver tests**

Run: `python -m pytest puzzle_sim/tests/test_liu_nitian_runtime.py puzzle_sim/tests/test_new_solver_bridge.py -q`

Expected: all tests pass.

- [ ] **Step 5: Commit mode-two activation**

```powershell
git add -- puzzle_sim/tests/test_liu_nitian_runtime.py "矩形框界定版/pick_liu_nitian.py"
git commit -m "feat: keep mode two targets one cm from divider"
```

### Task 3: Full regression verification

**Files:**
- Verify only; no production files are expected to change.

**Interfaces:**
- Consumes: completed mode-two placement behavior.
- Produces: verification evidence for repository handoff.

- [ ] **Step 1: Run all project tests**

Run: `python -m pytest puzzle_sim/tests -q`

Expected: all tests pass with zero failures.

- [ ] **Step 2: Run the geometry audit required by repository guidance**

Run: `python verify_no_overlap.py --seeds 30 --cuts poly,guillotine,grid --width 6.3 --height 9.0 --no-viz`

Expected: audit exits successfully with no overlap or out-of-bounds violations.

- [ ] **Step 3: Inspect the final patch**

Run: `git diff HEAD~2 --check` and `git status --short`

Expected: no whitespace errors and no unintended files.

