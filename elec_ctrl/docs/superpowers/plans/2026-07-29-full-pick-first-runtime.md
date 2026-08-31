# Full pick_first Runtime Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Run the exact proven `pick_first.py` camera solver from all three real modes and immediately bridge each P-key solution to JSON and STM32.

**Architecture:** Treat `矩形框界定版/pick_first.py` as the canonical camera algorithm. Add only injectable runtime parameters and a successful-solution callback; a separate `puzzle_sim/full_solver_bridge.py` converts the legacy pixel solution and handles current JSON/serial boundaries.

**Tech Stack:** Python 3.11, OpenCV, NumPy, pyserial, pytest

## Global Constraints

- Preserve all original search thresholds, scoring formulas and candidate ordering.
- Camera index defaults to `1`.
- Mode 1 uses `auto`; modes 2 and 3 use `generic`.
- P immediately solves, prints, writes JSON and attempts serial without a second confirmation.
- The camera window remains open with the original target overlay.
- Missing serial is a successful terminal/JSON-only fallback.

---

### Task 1: Parameterize the exact P-key runtime

**Files:**
- Modify: `矩形框界定版/pick_first.py`
- Create: `矩形框界定版/__init__.py`
- Create: `puzzle_sim/tests/test_pick_first_runtime.py`

**Interfaces:**
- Produce: `main(camera_index=1, solver_mode="auto", solution_callback=None) -> None`
- Produce: callback `Callable[[PuzzleSolution], None]`

- [ ] Write tests proving P calls the exact solver once, invokes the callback only on success,
keeps the solution for overlay, and failure does not invoke the callback.
- [ ] Run the focused test and verify it fails because `main` is not injectable.
- [ ] Extract key handling into a tested helper and parameterize camera index/mode/callback
without changing solver constants or search functions.
- [ ] Run focused tests and verify PASS.
- [ ] Commit with `feat: expose full pick first camera runtime`.

### Task 2: Convert the complete legacy solution

**Files:**
- Create: `puzzle_sim/full_solver_bridge.py`
- Create: `puzzle_sim/tests/test_full_solver_bridge.py`

**Interfaces:**
- Produce: `legacy_solution_to_plan(solution, warp_size_px=(840, 1188)) -> puzzle_sim.puzzle_solver.PuzzleSolution`

- [ ] Write a literal fixture test for ID, start/target centres, target vertices and unchanged
rotation using `21/839` and `29.7/1187`.
- [ ] Run the focused test and verify import failure.
- [ ] Implement the conversion only at the module boundary; retain original pixel algorithm.
- [ ] Verify the converted solution passes `write_solution_plan()` and
`load_motion_commands()`.
- [ ] Commit with `feat: bridge full camera solutions to robot plans`.

### Task 3: Route three modes and deliver each P solution

**Files:**
- Modify: `puzzle_sim/modes.py`
- Modify: `run.py`
- Modify: `puzzle_sim/tests/test_cli_menu.py`

**Interfaces:**
- Consume: exact `pick_first.main(...)`
- Consume: `legacy_solution_to_plan(...)`
- Produce: P callback that prints current table, writes JSON and applies serial policy

- [ ] Write tests for mode 1→`auto`, modes 2/3→`generic`, camera index 1, immediate JSON,
`--no-serial`, unavailable fallback and post-open serial failure.
- [ ] Run focused tests and verify current `capture_piece_observations` routing fails them.
- [ ] Replace the real-camera branch with the full runtime session; retain explicit simulation.
- [ ] Ensure every successful P callback replaces JSON before attempting serial and records
delivery errors without clearing the overlay.
- [ ] Run focused tests and verify PASS.
- [ ] Commit with `feat: run full camera solver in three modes`.

### Task 4: Documentation and verification

**Files:**
- Modify: `README.md`
- Modify: `docs/真实USB摄像头接入指南.md`
- Modify: `docs/树莓派直接串口通信指南.md`

- [ ] Document `C/P/T/D/Q`, exact solver modes and immediate serial behavior.
- [ ] Run all pytest tests and Python compilation.
- [ ] Verify explicit simulation and serial dry-run.
- [ ] Open camera index 1, press P on recognized fragments and verify overlay, terminal,
JSON timestamp and disconnected-serial fallback.
- [ ] Commit with `docs: document full camera solver workflow`.
