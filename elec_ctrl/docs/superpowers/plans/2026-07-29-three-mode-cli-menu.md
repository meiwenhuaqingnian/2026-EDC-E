# Three-Mode CLI Menu Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a tested interactive three-mode terminal menu and mode dispatch while preserving the existing poker workflow and legacy CLI.

**Architecture:** `run.py` becomes the CLI boundary, `app_config.py` owns typed mode/config validation, and `modes.py` owns mode runners. Known-template and unknown-template modes fail explicitly until their required inputs/solvers exist; poker delegates to the existing end-to-end implementation.

**Tech Stack:** Python 3.10+, argparse, dataclasses, Enum, pytest, NumPy/OpenCV/Pillow.

## Global Constraints

- Display the three approved Chinese mode names.
- No-argument execution opens the interactive menu.
- Preserve `python run.py 7 poly`.
- Support `python run.py --mode poker --seed 7 --cut poly`.
- Do not generate fake plans for unfinished modes 1 and 2.

---

### Task 1: Typed configuration and menu selection

**Files:**
- Create: `puzzle_sim/app_config.py`
- Create: `puzzle_sim/tests/test_cli_menu.py`

**Interfaces:**
- Produces: `PuzzleMode`, `RunConfig`, `select_mode(input_fn, output_fn)`.

- [ ] Write tests for valid mode values, 1/2/3/q selection, invalid-input retry, and cut validation.
- [ ] Run focused tests and verify imports/behavior fail before implementation.
- [ ] Implement the minimal enum, dataclass validation, and menu loop.
- [ ] Run focused tests and verify they pass.

### Task 2: Mode dispatch and unfinished-mode safety

**Files:**
- Create: `puzzle_sim/modes.py`
- Test: `puzzle_sim/tests/test_cli_menu.py`

**Interfaces:**
- Produces: `run_self_prepared(config) -> int`, `run_onsite_white(config) -> int`,
  `run_poker(config) -> int`, `dispatch_mode(config) -> int`.

- [ ] Write tests proving modes 1/2 return nonzero with actionable messages and dispatch maps every enum correctly.
- [ ] Run focused tests and verify failure.
- [ ] Implement explicit placeholder runners and dispatch without creating output plans.
- [ ] Run focused tests and verify pass.

### Task 3: CLI parsing and poker workflow extraction

**Files:**
- Modify: `run.py`
- Modify: `puzzle_sim/modes.py`
- Test: `puzzle_sim/tests/test_cli_menu.py`
- Test: `puzzle_sim/tests/test_local_run.py`

**Interfaces:**
- Produces: `parse_run_config(argv) -> RunConfig | None`, `main(argv=None) -> int`.
- `run_poker` produces the existing five output artifacts.

- [ ] Write tests for modern arguments, legacy arguments, interactive quit, and poker dispatch.
- [ ] Run focused tests and verify failure against the old positional parser.
- [ ] Move the current poker pipeline behind `run_poker` and make `run.py` a compatible CLI/menu boundary.
- [ ] Run focused and full tests.

### Task 4: End-to-end verification and docs

**Files:**
- Modify: `README.md`

- [ ] Document interactive, modern non-interactive, and legacy commands.
- [ ] Pipe menu choices 1/2/3/q into the real CLI and verify exit behavior.
- [ ] Run fixed seed with modern and legacy poker commands.
- [ ] Validate JSON still contains four pieces and RMS below 0.3 cm.
- [ ] Run `git diff --check` and the complete test suite.
