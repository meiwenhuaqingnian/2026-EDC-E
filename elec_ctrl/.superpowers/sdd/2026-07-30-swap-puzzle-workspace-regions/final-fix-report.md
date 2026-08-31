# Final Fix Report

## Status

PASS — all final-review findings were addressed and the requested verification
completed successfully.

## Root Cause and Fix

`verify_no_overlap.py` reused the scattered-piece inset bounds when validating
the target rectangle. That incorrectly restricted the target to
`x ∈ [1, 20]` and `y ∈ [1, 13.85]`, although its contract is to remain inside
the full A4 sheet and strictly below the `y = 14.85` divider.

The target audit now:

- validates against the full A4 bounds;
- rejects a target whose maximum y coordinate touches or crosses the divider;
- accepts the 9 × 12 cm target at origin `(6, 2)`, whose top is `14`;
- leaves the scattered-piece 1 cm inset unchanged.

Failure images now render the target rectangle and include
`target_oob=<target_out_of_bounds>` in the diagnostic text. Audit startup text
separately labels the lower target region and upper scattered-piece region.
The CLI acceptance-test name now refers to the target half.

## TDD Evidence

The regression
`test_audit_accepts_target_inside_a4_and_strictly_below_divider` was added
before the production change.

RED:

```text
FAILED ... assert ['target_rect'] == []
1 failed
```

GREEN:

```text
..... [100%]
5 passed in 1.53s
```

An additional guard verifies that a target touching the divider remains
invalid.

## Verification

Interpreter:
`D:\anaconda3\envs\puzzle-repro\python.exe`

- Covering tests:
  `python -m pytest puzzle_sim\tests\test_verify_no_overlap.py puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_overlap.py puzzle_sim\tests\test_world_regions.py -q`
  — `59 passed in 2.33s`
- Full suite:
  `python -m pytest puzzle_sim\tests -q`
  — `173 passed in 4.82s`
- Exact audit:
  `python verify_no_overlap.py --seeds 30 --cuts poly,guillotine,grid --width 6.3 --height 9.0 --no-viz`
  — `90/90` passed, zero failures and zero errors
- 9 × 12 CLI audit:
  `python verify_no_overlap.py --seeds 1 --cuts poly --width 9 --height 12 --no-viz`
  — `1/1` passed
- Exact 9 × 12 reproduction:
  origin `(6.0, 2.0)`, top `14.0`, `target_out_of_bounds=[]`,
  `passed=True`
- Compile:
  `python -m compileall -q run.py verify_no_overlap.py puzzle_sim`
  — exit code `0`
- Diff hygiene:
  `git diff --check`
  — exit code `0`
- Protected files:
  `git diff -- puzzle_sim/constants.py output/piece_plan.json`
  — no changes

## Scope and Concerns

Only `verify_no_overlap.py`, its regression tests, the corrected CLI test
name, and this report belong to the final-fix commit. Existing untracked SDD
briefs, review packages, progress notes, and earlier reports were left
untouched and are not included.

No product-code concerns remain. The generic WindowsApps `python` launcher and
the Conda base environment were unusable in this shell, so every authoritative
verification used the repository's documented `puzzle-repro` environment.
