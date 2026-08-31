# Mode Two Automatic White Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make hardware key `2` start mode two and, after five seconds, automatically run the same forced autonomous solid-color recovery as keyboard `W`, retrying until reconstruction and serial delivery succeed.

**Architecture:** Keep the existing keypad-to-`onsite-white` mapping and the existing `pick_liu_nitian.AutoSolveController`. Change only the mode-two session arguments in `run_full_camera_mode`; mode one continues using `auto`, and mode three remains on its independent poker entry.

**Tech Stack:** Python 3.11, pytest, OpenCV session boundary, existing serial-delivery callback.

## Global Constraints

- Only mode two production behavior may change.
- Mode two must use `solver_mode="white"`, equivalent to keyboard `W`, not `P` auto-classification.
- Mode two must set `auto_solve_delay_seconds=5.0`.
- Reconstruction or delivery failure must retain the existing one-second automatic retry behavior.
- Mode one and mode three code and behavior must remain unchanged.
- Do not simulate operating-system keyboard input.

---

### Task 1: Protect and enable mode-two automatic white recovery

**Files:**
- Modify: `puzzle_sim/tests/test_full_camera_modes.py`
- Modify: `puzzle_sim/modes.py:126-135`

**Interfaces:**
- Consumes: `run_full_camera_mode(config: RunConfig, session_fn=..., ...) -> int`
- Produces: a mode-two call to `pick_liu_nitian.main(camera_index=..., solver_mode="white", solution_callback=..., auto_solve_delay_seconds=5.0)`

- [ ] **Step 1: Change the camera-mode routing test to require five-second automation for modes one and two**

Replace `test_camera_modes_one_and_two_keep_existing_algorithm` with a test whose injected session records all keyword arguments and asserts these literal expectations:

```python
def test_camera_modes_one_and_two_use_expected_automatic_solver(tmp_path):
    from puzzle_sim.modes import dispatch_mode

    expected_session_args = {
        PuzzleMode.SELF_PREPARED: ("auto", 5.0),
        PuzzleMode.ONSITE_WHITE: ("white", 5.0),
    }
    for mode, (solver_mode, auto_delay) in expected_session_args.items():
        calls = []

        def session(**kwargs):
            calls.append(kwargs)
            kwargs["solution_callback"](_reconstruction())

        exit_code = dispatch_mode(
            RunConfig(
                mode,
                source=InputSource.CAMERA,
                camera_index=4,
                no_serial=True,
            ),
            full_session_fn=session,
            poker_session_fn=lambda **_kwargs: (_ for _ in ()).throw(
                AssertionError("模式一、二不得调用扑克牌算法")
            ),
            write_plan_fn=lambda _solution, path: path,
        )

        assert exit_code == 0
        assert len(calls) == 1
        assert calls[0]["camera_index"] == 4
        assert calls[0]["solver_mode"] == solver_mode
        assert calls[0]["auto_solve_delay_seconds"] == auto_delay
```

This catches a missing mode-two delay, an accidental `auto` route for mode two, and changes to mode one's existing behavior.

- [ ] **Step 2: Run the focused test and verify RED**

Run `.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests\test_full_camera_modes.py::test_camera_modes_one_and_two_use_expected_automatic_solver -q`.

Expected: FAIL for `PuzzleMode.ONSITE_WHITE` because its delay is absent or `None`; mode one must pass.

- [ ] **Step 3: Implement the minimal mode-two argument change**

In `run_full_camera_mode`, change only the condition that adds the existing delay argument:

```python
if config.mode in {
    PuzzleMode.SELF_PREPARED,
    PuzzleMode.ONSITE_WHITE,
}:
    session_kwargs["auto_solve_delay_seconds"] = 5.0
```

Do not modify the solver-mode mapping, `AutoSolveController`, `run_poker_camera_mode`, or keypad launcher.

- [ ] **Step 4: Run the focused test and verify GREEN**

Run the command from Step 2 again. Expected: PASS.

- [ ] **Step 5: Verify delivery failure still controls automatic retry**

Run `.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests\test_liu_nitian_runtime.py::test_auto_solve_waits_retries_and_stops_after_delivery_success puzzle_sim\tests\test_full_camera_modes.py::test_mode_one_delivery_result_controls_automatic_retry -q`.

Expected: both PASS, proving the reused controller retries after failure and stops after success.

---

### Task 2: Prove modes one and three remain unchanged

**Files:**
- Verify: `puzzle_sim/tests/test_full_camera_modes.py`
- Verify: `puzzle_sim/tests/test_new_poker_runtime.py`

**Interfaces:**
- Consumes: mode-one `solver_mode="auto"` and independent `run_poker_camera_mode` behavior.
- Produces: regression evidence only; no production edits.

- [ ] **Step 1: Run mode-one and mode-three focused regressions**

Run `.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests\test_full_camera_modes.py puzzle_sim\tests\test_new_poker_runtime.py -q`.

Expected: all PASS. If a failure identifies an unintended production change, revert that out-of-scope change rather than modifying mode-one or mode-three implementation.

- [ ] **Step 2: Run the complete repository test suite required by AGENTS.md**

Run `.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests -q`. Expected: all PASS.

- [ ] **Step 3: Check the final patch scope and whitespace**

Run `git diff --check` and `git diff -- puzzle_sim/modes.py puzzle_sim/tests/test_full_camera_modes.py`.

Expected: no whitespace errors; the production diff changes only mode-two eligibility for the existing five-second delay.

- [ ] **Step 4: Commit the tested implementation**

Run `git add -- puzzle_sim/modes.py puzzle_sim/tests/test_full_camera_modes.py docs/superpowers/plans/2026-08-01-mode-two-auto-white-recovery.md` and then `git commit -m "feat: automate mode two white recovery"`.
