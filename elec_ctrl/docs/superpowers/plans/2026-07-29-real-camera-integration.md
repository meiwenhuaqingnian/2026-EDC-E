# Real USB Camera Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Connect `pick.py`'s real Windows USB camera and A4 calibration pipeline to the existing three-mode entry point without changing existing simulation behavior.

**Architecture:** Add a hardware-independent observation model and a focused `camera_input` module. The CLI selects `simulation` by default or `camera` explicitly; camera observations enter mode dispatch through `RunConfig`, while modes 2 and 3 still stop before the not-yet-implemented unknown-template solver.

**Tech Stack:** Python 3.10+, OpenCV 4.8+, NumPy 1.24+, pytest 8+

## Global Constraints

- Preserve the no-argument menu, `python run.py 7 poly`, and existing `--mode` simulation behavior.
- Use A4 bottom-left origin, x right, y up, and centimetres in business-layer observations.
- Default camera index is `1`; requested frame size is `1920×1080`.
- Calibration maps the complete portrait A4 sheet to `840×1188` pixels.
- Real-camera capture is interactive: C recalibrates, Space confirms, Q/Escape cancels.
- Do not implement unknown-template rectangle solving.
- Never use simulation `target_pose` in camera mode.

---

### Task 1: Camera-neutral piece observation model

**Files:**
- Create: `puzzle_sim/observations.py`
- Create: `puzzle_sim/tests/test_observations.py`

**Interfaces:**
- Produces: `PieceObservation(piece_id: int, center_cm: tuple[float, float], vertices_cm: tuple[tuple[float, float], ...], area_cm2: float)`
- Produces: `pixel_piece_to_observation(piece_id, center_px, vertices_px, area_px, warp_size_px=(840, 1188), a4_size_cm=(21.0, 29.7)) -> PieceObservation`

- [ ] **Step 1: Write failing coordinate-conversion tests**

```python
from puzzle_sim.observations import pixel_piece_to_observation


def test_pixel_piece_uses_a4_top_left_centimetres():
    result = pixel_piece_to_observation(
        piece_id=3,
        center_px=(420, 594),
        vertices_px=((0, 0), (840, 0), (840, 1188)),
        area_px=840 * 1188 / 4,
    )
    assert result.piece_id == 3
    assert result.center_cm == (10.5, 14.85)
    assert result.vertices_cm == ((0.0, 0.0), (21.0, 0.0), (21.0, 29.7))
    assert result.area_cm2 == 21.0 * 29.7 / 4
```

- [ ] **Step 2: Run the test and verify missing-module failure**

Run: `python -m pytest puzzle_sim/tests/test_observations.py -v`

Expected: FAIL with `ModuleNotFoundError: puzzle_sim.observations`.

- [ ] **Step 3: Implement immutable observations and scaling**

Implement a frozen dataclass, validate positive warp/A4 dimensions and at least three vertices, and scale x/y/area independently. Round public centimetre values to six decimals to make JSON and tests stable.

- [ ] **Step 4: Run the focused test**

Run: `python -m pytest puzzle_sim/tests/test_observations.py -v`

Expected: PASS.

- [ ] **Step 5: Commit Task 1**

```powershell
git add puzzle_sim/observations.py puzzle_sim/tests/test_observations.py
git commit -m "feat: add camera-neutral piece observations"
```

### Task 2: Reusable USB camera and A4 calibration module

**Files:**
- Create: `puzzle_sim/camera_input.py`
- Create: `puzzle_sim/tests/test_camera_input.py`
- Modify: `pick.py`

**Interfaces:**
- Consumes: `pixel_piece_to_observation(...)`
- Produces: `CameraConfig(index=1, width=1920, height=1080, warp_width=840, warp_height=1188, calibration_path=...)`
- Produces: `load_calibration(path) -> np.ndarray | None`
- Produces: `save_calibration(path, corners) -> None`
- Produces: `capture_piece_observations(config, capture_factory=cv2.VideoCapture) -> list[PieceObservation] | None`

- [ ] **Step 1: Write failing non-hardware tests**

Tests must cover:

```python
def test_invalid_calibration_is_ignored(tmp_path):
    path = tmp_path / "corners.json"
    path.write_text('{"corners": [[1, 2]]}', encoding="utf-8")
    assert load_calibration(path) is None


def test_camera_is_released_when_open_fails():
    fake = FakeCapture(opened=False)
    with pytest.raises(CameraOpenError, match="index=2"):
        capture_piece_observations(CameraConfig(), capture_factory=lambda *_: fake)
    assert fake.released
```

Also test valid calibration round-trip, perspective matrix destination corners, cancellation returning `None`, empty confirmation continuing, and release on successful confirmation. Inject key reading, window drawing, corner selection and frame detection so tests never open a GUI.

- [ ] **Step 2: Run tests and verify missing API failures**

Run: `python -m pytest puzzle_sim/tests/test_camera_input.py -v`

Expected: FAIL because `puzzle_sim.camera_input` does not exist.

- [ ] **Step 3: Implement module by extracting `pick.py` behavior**

Move reusable behavior into `camera_input.py`:

- deterministic four-corner ordering;
- JSON calibration load/save;
- perspective matrices and warp;
- scatter-zone masking;
- white/bright fragment mask and convex 3–5 edge extraction;
- conversion to `PieceObservation`;
- live preview with C, Space, Q/Escape;
- DirectShow-first open on Windows and default-backend fallback;
- guaranteed camera/window cleanup in `finally`.

Keep OpenCV's image coordinates internal. Do not export `pick.py`'s bottom-left coordinate convention.

- [ ] **Step 4: Convert `pick.py` into a compatibility/debug wrapper**

Import `CameraConfig` and `capture_piece_observations`, retain direct execution, print the confirmed observations, and keep its documented keys aligned with Space confirmation. Remove duplicated camera lifecycle code only after focused tests pass.

- [ ] **Step 5: Run module tests**

Run: `python -m pytest puzzle_sim/tests/test_camera_input.py puzzle_sim/tests/test_observations.py -v`

Expected: PASS without opening a physical camera.

- [ ] **Step 6: Commit Task 2**

```powershell
git add pick.py puzzle_sim/camera_input.py puzzle_sim/tests/test_camera_input.py
git commit -m "feat: extract reusable USB camera capture"
```

### Task 3: Add explicit camera source to the existing main flow

**Files:**
- Modify: `puzzle_sim/app_config.py`
- Modify: `run.py`
- Modify: `puzzle_sim/modes.py`
- Modify: `puzzle_sim/tests/test_cli_menu.py`

**Interfaces:**
- Produces: `InputSource.SIMULATION = "simulation"` and `InputSource.CAMERA = "camera"`
- Extends: `RunConfig(..., source=InputSource.SIMULATION, camera_index=2)`
- Consumes: `capture_piece_observations(CameraConfig(index=config.camera_index))`

- [ ] **Step 1: Write failing CLI compatibility and camera-routing tests**

Add tests proving:

```python
assert parse_run_config(["--mode", "self-prepared"]).source is InputSource.SIMULATION
config = parse_run_config([
    "--mode", "onsite-white", "--source", "camera", "--camera-index", "1"
])
assert config.source is InputSource.CAMERA
assert config.camera_index == 1
```

Inject a `capture_fn` into dispatch or mode handlers and assert camera mode calls it exactly once. Assert cancellation returns a nonzero status without planning. Assert mode 2/3 output says observations were captured but the unknown-template solver is pending. Preserve all existing legacy assertions.

- [ ] **Step 2: Run focused CLI tests**

Run: `python -m pytest puzzle_sim/tests/test_cli_menu.py -v`

Expected: FAIL because source arguments and routing do not exist.

- [ ] **Step 3: Extend immutable run configuration and CLI**

Add:

```text
--source simulation|camera
--camera-index INTEGER
```

Defaults remain `simulation` and `2`. Reject negative camera indices. Legacy positional syntax remains simulation-only.

- [ ] **Step 4: Route camera observations before mode-specific solving**

For camera source:

1. capture observations;
2. return cancellation/open/read errors as a concise nonzero result;
3. print a stable observation summary;
4. pass observations to the selected mode boundary;
5. never import or call `poker_mode.run_poker`, `cutter`, or `target_pose` for camera observations.

For simulation source, preserve current dispatch exactly.

- [ ] **Step 5: Run focused and full tests**

Run:

```powershell
python -m pytest puzzle_sim/tests/test_cli_menu.py -v
python -m pytest -q
```

Expected: all tests PASS.

- [ ] **Step 6: Commit Task 3**

```powershell
git add run.py puzzle_sim/app_config.py puzzle_sim/modes.py puzzle_sim/tests/test_cli_menu.py
git commit -m "feat: route real camera through puzzle modes"
```

### Task 4: User documentation and Windows hardware smoke test

**Files:**
- Modify: `README.md`
- Modify: `docs/Conda环境配置指南.md`
- Create: `docs/真实USB摄像头接入指南.md`

**Interfaces:**
- Documents: `python run.py --mode self-prepared --source camera --camera-index 2`
- Documents: C/Space/Q controls and A4/scatter-zone/target-rectangle terminology.

- [ ] **Step 1: Document installation and launch**

Add exact commands:

```powershell
conda activate puzzle-ei
python run.py --mode self-prepared --source camera --camera-index 2
```

Explain how to try indices `0`, `1`, and `2`, how `a4_corners.json` is stored, when to press C, and that Space confirms only a nonempty detection.

- [ ] **Step 2: Document coordinate and algorithm boundaries**

State that camera observations use A4 bottom-left/y-up centimetres; the target-puzzle-area placement point remains configurable; modes 2/3 do not yet solve unknown templates; no simulation truth is used in camera mode.

- [ ] **Step 3: Run automated regression**

Run:

```powershell
python -m pytest -q
python run.py 7 poly
python run.py --mode poker --seed 7 --cut poly
```

Expected: tests pass and both simulation commands exit 0 with their previous outputs.

- [ ] **Step 4: Run real Windows camera smoke test**

Run:

```powershell
python run.py --mode self-prepared --source camera --camera-index 2
```

Verify live preview, C calibration persistence, stable overlays, Space confirmation, centimetre observations and clean Q exit. If the managed environment cannot access the desktop camera, report this single hardware-only check separately; do not claim it passed.

- [ ] **Step 5: Commit Task 4**

```powershell
git add README.md docs/Conda环境配置指南.md docs/真实USB摄像头接入指南.md
git commit -m "docs: add real USB camera workflow"
```

### Task 5: Final verification and scope audit

**Files:**
- Inspect only: all files changed in Tasks 1–4

**Interfaces:**
- Verifies all prior interfaces and global constraints.

- [ ] **Step 1: Search for forbidden camera-path simulation truth**

Run:

```powershell
rg -n "target_pose|target_rect\.pieces|run_poker" puzzle_sim/camera_input.py puzzle_sim/observations.py
```

Expected: no matches.

- [ ] **Step 2: Verify help and source defaults**

Run:

```powershell
python run.py --help
python -c "from run import parse_run_config; print(parse_run_config(['--mode','poker']))"
```

Expected: help lists camera flags and parsed source is `simulation`.

- [ ] **Step 3: Run the complete suite once more**

Run: `python -m pytest -q`

Expected: all tests PASS with no camera or GUI required.

- [ ] **Step 4: Review the final diff**

Run: `git diff --check` and `git status --short`.

Expected: no whitespace errors; only intentional user and task changes remain.
