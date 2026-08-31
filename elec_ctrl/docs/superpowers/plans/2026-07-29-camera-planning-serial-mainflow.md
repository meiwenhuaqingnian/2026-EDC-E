# Camera Planning Serial Mainflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make all three menu modes default to real USB camera planning, emit a shared plan JSON and automatically send to STM32 with safe no-port fallback.

**Architecture:** Keep camera capture, geometry solving, JSON serialization and serial transport in separate modules. `modes.py` orchestrates camera observations through a new camera-planning service; `run.py` owns default-source selection and post-plan serial policy.

**Tech Stack:** Python 3.11 (`puzzle-repro`), NumPy, OpenCV, pyserial, pytest

## Global Constraints

- Coordinates are A4 bottom-left origin, x right, y up, centimetres.
- Rotation is counter-clockwise positive in degrees.
- Camera index defaults to `1`.
- Real modes never read simulation `target_pose`.
- Missing/unopenable serial falls back to terminal and JSON with exit code 0.
- Failure after a serial port opens stops remaining commands and returns nonzero.
- Existing user changes and generated output files are not overwritten during development.

---

### Task 1: Camera solution and shared plan output

**Files:**
- Create: `puzzle_sim/camera_planning.py`
- Modify: `puzzle_sim/plan_output.py`
- Create: `puzzle_sim/tests/test_camera_planning.py`
- Modify: `puzzle_sim/tests/test_plan_output.py`

**Interfaces:**
- Consumes: `PieceObservation`, `PuzzlePieceGeometry`, `PuzzleSolution`
- Produces: `solve_camera_observations(observations, mode, target_center_cm) -> PuzzleSolution`
- Produces: `write_solution_plan(solution, path) -> Path`

- [ ] **Step 1: Write failing tests**

Test observation-to-geometry conversion, mode 1 fixed-template priority and generic fallback,
mode 2/3 generic solver routing, target rectangle centring in the A4 lower half and compatible
JSON metadata/fields.

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
python -m pytest puzzle_sim\tests\test_camera_planning.py puzzle_sim\tests\test_plan_output.py -q
```

Expected: import or attribute failures for the new service and JSON writer.

- [ ] **Step 3: Implement minimal service and serializer**

Convert immutable observation snapshots to `PuzzlePieceGeometry`. Route mode 1 through
`solve_known_template_pieces()` first and call `solve_generic_rectangle()` when it returns
`None`; route modes 2/3 directly through `solve_generic_rectangle()`. Translate the solved
rectangle so its centre equals the configured lower-half target centre, preserving rotations
and rigid geometry. Serialize to a temporary sibling and replace `piece_plan.json` only after
all validation succeeds.

- [ ] **Step 4: Run focused tests and verify GREEN**

Use the command from Step 2; all focused tests must pass.

- [ ] **Step 5: Commit**

```powershell
git add puzzle_sim/camera_planning.py puzzle_sim/plan_output.py puzzle_sim/tests/test_camera_planning.py puzzle_sim/tests/test_plan_output.py
git commit -m "feat: plan camera observations for all modes"
```

### Task 2: Three-mode orchestration

**Files:**
- Modify: `puzzle_sim/modes.py`
- Modify: `puzzle_sim/app_config.py`
- Modify: `puzzle_sim/tests/test_cli_menu.py`

**Interfaces:**
- Consumes: `solve_camera_observations(...)`, `write_solution_plan(...)`
- Produces: `dispatch_mode(config, capture_fn=..., solve_camera_fn=..., write_plan_fn=...) -> int`

- [ ] **Step 1: Write failing orchestration tests**

Assert that all three camera modes call capture once, solve with the selected mode, print
`format_solution_table()`, and write `output/piece_plan.json`. Assert cancellation and
solver failure do not write a plan. Assert mode 1 falls back to generic solving only when
the fixed template does not match.

- [ ] **Step 2: Run tests and verify RED**

```powershell
python -m pytest puzzle_sim\tests\test_cli_menu.py -q
```

Expected: current fixed “尚未实现” messages and nonzero return codes fail the new assertions.

- [ ] **Step 3: Replace camera stubs with real orchestration**

Add configurable `target_center_cm=(10.5, 7.425)` and `output_dir` to `RunConfig`.
After capture, call the camera-planning service, print the stable table, atomically write
the plan and return 0. Catch `PuzzleSolveError` and validation errors with actionable
messages and return 2.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run the command from Step 2; all menu/orchestration tests must pass.

- [ ] **Step 5: Commit**

```powershell
git add puzzle_sim/modes.py puzzle_sim/app_config.py puzzle_sim/tests/test_cli_menu.py
git commit -m "feat: connect camera solving to three modes"
```

### Task 3: Default camera and automatic serial fallback

**Files:**
- Modify: `run.py`
- Modify: `puzzle_sim/serial_transport.py`
- Modify: `puzzle_sim/tests/test_cli_menu.py`
- Modify: `puzzle_sim/tests/test_serial_transport.py`

**Interfaces:**
- Produces: `SerialUnavailableError(SerialTransportError)`
- Produces: real-mode default auto-send, `--no-serial`, explicit simulation `--send-serial`

- [ ] **Step 1: Write failing policy tests**

Test that an interactive selection creates `InputSource.CAMERA`; all successful real modes
attempt sending; `--no-serial` skips it; `SerialUnavailableError` prints fallback and
returns 0; an ACK/ERROR failure after opening returns 2; explicit simulation does not send
unless `--send-serial` is present.

- [ ] **Step 2: Run tests and verify RED**

```powershell
python -m pytest puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_serial_transport.py -q
```

Expected: menu source remains simulation, no `--no-serial`, and all serial failures share
one exception type.

- [ ] **Step 3: Implement source and serial policy**

Classify discovery/import/open errors as `SerialUnavailableError`. Keep mid-session send
errors as `SerialTransportError`. In `run.main`, create menu configs with camera source,
attempt auto-send after successful camera planning, downgrade only unavailable errors, and
honour `--no-serial`. Keep explicit simulation safe by default.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run the command from Step 2; all tests must pass.

- [ ] **Step 5: Commit**

```powershell
git add run.py puzzle_sim/serial_transport.py puzzle_sim/tests/test_cli_menu.py puzzle_sim/tests/test_serial_transport.py
git commit -m "feat: default real modes to camera and serial"
```

### Task 4: Documentation and end-to-end verification

**Files:**
- Modify: `README.md`
- Modify: `docs/真实USB摄像头接入指南.md`
- Modify: `docs/树莓派直接串口通信指南.md`

**Interfaces:**
- Documents: menu default, key controls, `--source simulation`, `--no-serial`, fallback semantics

- [ ] **Step 1: Update exact operator commands**

Document `python run.py`, camera index 1, calibration/confirmation keys, the no-serial
command and explicit simulation command. Remove statements that real solvers are missing.

- [ ] **Step 2: Run full automated verification**

```powershell
python -m pytest puzzle_sim\tests -q --basetemp=tmp\pytest-camera-mainflow
python -m py_compile run.py puzzle_sim\camera_planning.py puzzle_sim\modes.py puzzle_sim\serial_transport.py
python run.py --mode poker --source simulation --seed 7 --cut poly
python send_piece_plan.py output\piece_plan.json --dry-run
```

Expected: all tests and compilation pass; simulation exits 0 without serial; dry-run emits
one protocol line per planned piece.

- [ ] **Step 3: Hardware smoke test**

Run `python run.py --mode onsite-white --no-serial` with camera index 1 and confirm a real
solution table and JSON. Then connect STM32, run without `--no-serial`, and confirm each
packet advances only after `OK`.

- [ ] **Step 4: Commit**

```powershell
git add README.md docs/真实USB摄像头接入指南.md docs/树莓派直接串口通信指南.md
git commit -m "docs: explain camera-first three-mode workflow"
```
