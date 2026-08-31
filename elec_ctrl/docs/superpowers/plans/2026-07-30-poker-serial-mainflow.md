# Poker Serial Mainflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Route mode 3's new poker algorithm output through the existing JSON and serial transport pipeline owned by `python run.py`.

**Architecture:** Add a callback to the new camera runtime, convert its action-plan dictionary at the `puzzle_sim.modes` boundary into the existing `PuzzleSolution`, then reuse `write_solution_plan` and `send_plan_file`. Keep all other mode routing unchanged.

**Tech Stack:** Python 3.11, NumPy, OpenCV, pytest, existing serial transport

## Global Constraints

- Only the mode 3 visual algorithm changes.
- Output JSON must retain the existing bottom-right/up/left schema.
- Serial protocol, ACK timeout, retries, and `--no-serial` remain unchanged.
- Unvalidated candidates must never be sent.

---

### Task 1: Expose successful poker plans

**Files:**
- Modify: `puzzle_sim/tests/test_new_poker_runtime.py`
- Modify: `poker_puzzle/camera.py`
- Modify: `poker_puzzle/engine.py`

**Interfaces:**
- Produces: `process_camera_frame(frame) -> (comparison, overlay, plan)`
- Produces: `run_live_camera(..., solution_callback=None) -> int`

- [x] Write a failing test proving a successful key-triggered run invokes the callback.
- [x] Run it and confirm failure is caused by the missing callback interface.
- [x] Return the plan from frame processing and invoke the callback after success.
- [x] Run the focused test and confirm it passes.

### Task 2: Convert and deliver through the original serial path

**Files:**
- Modify: `puzzle_sim/tests/test_full_camera_modes.py`
- Modify: `puzzle_sim/modes.py`

**Interfaces:**
- Produces: `poker_action_plan_to_solution(plan: Mapping) -> PuzzleSolution`
- Consumes: existing `write_solution_plan` and `send_plan_file`

- [x] Write failing tests for coordinate conversion, write-before-send ordering, and `--no-serial`.
- [x] Run them and confirm expected failures.
- [x] Implement the minimal converter and delivery callback.
- [x] Run focused tests and confirm they pass.
- [x] Run the complete test suite in `puzzle-repro`.
