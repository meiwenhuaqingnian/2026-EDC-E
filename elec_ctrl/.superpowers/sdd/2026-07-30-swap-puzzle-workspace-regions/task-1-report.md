# Task 1 Report: Configuration and real-camera target center

## Files changed

- `puzzle_sim/app_config.py`
  - Swapped the default target center to `(7.425, 10.5)` cm.
  - Restricted valid target x coordinates to `0.0 <= x < 14.85`.
- `矩形框界定版/pick_first.py`
  - Set `TARGET_RECT_CENTER_Y` to `WARP_HEIGHT / 4.0` when refreshing geometry constants.
- `puzzle_sim/tests/test_cli_menu.py`
  - Updated default, accepted-boundary, and rejected-region coverage.
- `puzzle_sim/tests/test_pick_first_runtime.py`
  - Updated the real-camera target-center expectation.

## RED evidence

Command:

```powershell
& 'D:\anaconda3\envs\puzzle-repro\python.exe' -m pytest puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_pick_first_runtime.py -q
```

Before implementation: `6 failed, 38 passed in 0.58s`.

The failures demonstrated the intended behavior was absent: the old default remained
`(22.275, 10.5)`, x values in the new left-half interval were rejected, old-region
x `22.0` was accepted, and the camera target center remained `3 * WARP_HEIGHT / 4`.

## GREEN verification

Command:

```powershell
& 'D:\anaconda3\envs\puzzle-repro\python.exe' -m pytest puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_pick_first_runtime.py -q
```

Output: `44 passed in 0.33s`.

## Self-review

- The middle line `x=14.85`, the old target half, and negative x coordinates are rejected.
- The original inclusive y boundary validation (`0.0 <= y <= 21.0`) is unchanged.
- The camera detection path was not edited; only the target-overlay center changed.
- No generated output files were modified.

## Commit

Implementation commit: `91117faac538784f76e2cfa4ce5e2c904d26446c`
(`Swap puzzle workspace regions` on `feature/swap-puzzle-workspace-regions`).

## Concerns

None.
