# Matrix Keypad Mode Launcher Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn `juzhenkey.py` into a safe Raspberry Pi matrix-keypad launcher for the three existing `run.py` modes, with key `4` performing GPIO cleanup and exit.

**Architecture:** Keep hardware scanning and launcher control in `juzhenkey.py`, and call the existing `run.main()` in-process with an injected `--mode` argument. Make GPIO and mode execution injectable so Windows pytest can verify behavior without Raspberry Pi hardware, cameras, or serial devices.

**Tech Stack:** Python 3.11, RPi.GPIO on Raspberry Pi, pytest, existing `run.py` CLI.

## Global Constraints

- Key `1` maps to `self-prepared`, key `2` to `onsite-white`, key `3` to `poker`, and key `4` exits.
- Preserve BCM rows `5, 6, 13, 19` and columns `12, 16, 20, 21`.
- Do not change the three mode algorithms, plan output, serial protocol, or `run.py` dispatch.
- Only one mode runs at a time; keypad scanning resumes after that mode returns.
- Importing `juzhenkey.py` without RPi.GPIO installed must succeed on Windows.
- Every launcher exit path must clean up GPIO.
- Preserve user changes and keep the currently untracked `juzhenkey.py` as the implementation target.

---

## File Structure

- Modify: `juzhenkey.py` — GPIO scanning, blocking key wait, mode mapping, and launcher entry point.
- Create: `puzzle_sim/tests/test_matrix_keypad.py` — hardware-independent scan and launcher tests.
- Modify: `README.md` — Raspberry Pi invocation, key mapping, and sequential-mode behavior.

---

### Task 1: Testable GPIO scanner

**Files:**
- Modify: `juzhenkey.py`
- Create: `puzzle_sim/tests/test_matrix_keypad.py`

**Interfaces:**
- Consumes: a GPIO-compatible object exposing `BCM`, `OUT`, `IN`, `HIGH`, `LOW`, `PUD_UP`, `setmode`, `setup`, `output`, `input`, and `cleanup`.
- Produces: `ReadGpio(gpio_module, sleep_fn=time.sleep)`, `read_key() -> str | None`, `wait_key(valid_keys: set[str] | None = None) -> str`, and `cleanup() -> None`.

- [ ] **Step 1: Write failing import and scanner tests**

Add tests that import `juzhenkey` on Windows, construct `ReadGpio` with a fake GPIO object, verify the existing BCM pin configuration, make `read_key()` return `"1"` for row 0/column 0, and make `wait_key({"1", "2", "3", "4"})` ignore `None` and `"5"` before returning `"2"`.

Core assertions:

```python
keypad = juzhenkey.ReadGpio(fake_gpio, sleep_fn=lambda _seconds: None)
assert keypad.ROW_PINS == (5, 6, 13, 19)
assert keypad.COL_PINS == (12, 16, 20, 21)
assert keypad.read_key() == "1"

keys = iter((None, "5", "2"))
keypad.read_key = lambda: next(keys)
assert keypad.wait_key({"1", "2", "3", "4"}) == "2"
```

- [ ] **Step 2: Run tests and verify RED**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests\test_matrix_keypad.py -q
```

If that interpreter is absent, use:

```powershell
conda run -n puzzle-repro python -m pytest puzzle_sim\tests\test_matrix_keypad.py -q
```

Expected: FAIL because the template imports `RPi.GPIO` eagerly and does not accept injected dependencies or provide `wait_key`.

- [ ] **Step 3: Implement the minimal scanner boundary**

Change the top-level GPIO import to a guarded import:

```python
try:
    import RPi.GPIO as _GPIO
except ImportError:
    _GPIO = None
```

Give `ReadGpio` an injected GPIO module, immutable pin tuples, the existing 4×4 map represented as strings, `wait_key`, and idempotent cleanup:

```python
def __init__(self, gpio_module=None, sleep_fn=time.sleep):
    gpio = _GPIO if gpio_module is None else gpio_module
    if gpio is None:
        raise RuntimeError("未安装 RPi.GPIO；请在树莓派环境运行矩阵键盘入口")
    self.gpio = gpio
    self.sleep = sleep_fn
    self._cleaned = False
    self.GPIO_init()

def wait_key(self, valid_keys=None):
    while True:
        key = self.read_key()
        if key is not None and (valid_keys is None or key in valid_keys):
            return key

def cleanup(self):
    if not self._cleaned:
        self.gpio.cleanup()
        self._cleaned = True
```

Keep row restoration in `read_key()` under `try/finally` so a scan exception cannot leave the active row low.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests\test_matrix_keypad.py -q
```

Expected: scanner tests PASS with no real GPIO access.

- [ ] **Step 5: Commit the scanner**

```powershell
git add -- juzhenkey.py puzzle_sim/tests/test_matrix_keypad.py
git commit -m "feat: make matrix keypad scanner testable"
```

---

### Task 2: Mode launcher loop and argument forwarding

**Files:**
- Modify: `juzhenkey.py`
- Modify: `puzzle_sim/tests/test_matrix_keypad.py`

**Interfaces:**
- Consumes: `ReadGpio.wait_key() -> str`, `run.main(argv: Sequence[str]) -> int`, and passthrough CLI arguments.
- Produces: `KEY_TO_MODE: dict[str, str]`, `run_keypad_loop(keypad, run_main, passthrough_args=(), output_fn=print) -> int`, and `main(argv: Sequence[str] | None = None) -> int`.

- [ ] **Step 1: Write failing launcher tests**

Use a scripted keypad returning fixed keys and a recording `run_main` function. Verify:

```python
keypad = ScriptedKeypad(["1", "2", "3", "4"])
calls = []
exit_code = juzhenkey.run_keypad_loop(
    keypad,
    lambda argv: calls.append(list(argv)) or 0,
    ["--camera-index", "0", "--serial-port", "/dev/ttyUSB0"],
)
assert exit_code == 0
assert calls == [
    ["--mode", "self-prepared", "--camera-index", "0",
     "--serial-port", "/dev/ttyUSB0"],
    ["--mode", "onsite-white", "--camera-index", "0",
     "--serial-port", "/dev/ttyUSB0"],
    ["--mode", "poker", "--camera-index", "0",
     "--serial-port", "/dev/ttyUSB0"],
]
```

Add separate tests proving a nonzero mode result and an ordinary mode exception are reported and the next key is still processed; key `4` never calls `run_main`; and `main()` cleans up exactly once on key `4` and on `KeyboardInterrupt`.

- [ ] **Step 2: Run launcher tests and verify RED**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests\test_matrix_keypad.py -q
```

Expected: FAIL because `KEY_TO_MODE`, `run_keypad_loop`, and the injectable launcher `main` do not exist.

- [ ] **Step 3: Implement minimal launcher control**

Add:

```python
KEY_TO_MODE = {
    "1": "self-prepared",
    "2": "onsite-white",
    "3": "poker",
}
CONTROL_KEYS = frozenset((*KEY_TO_MODE, "4"))
```

`run_keypad_loop` waits only for control keys, exits on `"4"`, invokes:

```python
mode_argv = ["--mode", KEY_TO_MODE[key], *passthrough_args]
exit_code = run_main(mode_argv)
```

It reports nonzero returns and catches `Exception` around a single mode invocation, but does not catch `KeyboardInterrupt`. The outer `main` imports `run.main` lazily, rejects any passthrough argument equal to `--mode` or beginning with `--mode=`, constructs `ReadGpio`, and performs cleanup in `finally`.

- [ ] **Step 4: Run focused launcher tests and verify GREEN**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests\test_matrix_keypad.py -q
```

Expected: all keypad tests PASS.

- [ ] **Step 5: Run existing CLI regression tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_full_camera_modes.py -q
```

Expected: all tests PASS, proving the launcher did not alter mode dispatch.

- [ ] **Step 6: Commit the launcher**

```powershell
git add -- juzhenkey.py puzzle_sim/tests/test_matrix_keypad.py
git commit -m "feat: launch puzzle modes from matrix keypad"
```

---

### Task 3: Operator documentation and full verification

**Files:**
- Modify: `README.md`
- Test: `puzzle_sim/tests/test_matrix_keypad.py`
- Test: `puzzle_sim/tests/`

**Interfaces:**
- Consumes: completed `python juzhenkey.py [run.py options]` entry point.
- Produces: deployable Raspberry Pi usage instructions and fresh verification evidence.

- [ ] **Step 1: Add operator instructions**

Document:

```bash
python juzhenkey.py \
  --camera-index 0 \
  --serial-port /dev/ttyUSB0 \
  --baudrate 230400
```

State the exact `1/2/3/4` mapping, that the keypad is paused while a camera mode owns the process, and that closing the mode returns to keypad selection.

- [ ] **Step 2: Check syntax without importing hardware**

Run:

```powershell
.\.venv\Scripts\python.exe -m py_compile juzhenkey.py
```

Expected: exit code 0 with no output.

- [ ] **Step 3: Run focused and integration tests**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests\test_matrix_keypad.py puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_full_camera_modes.py -q
```

Expected: all selected tests PASS.

- [ ] **Step 4: Run the full repository test suite**

Run:

```powershell
.\.venv\Scripts\python.exe -m pytest puzzle_sim\tests -q
```

Expected: exit code 0 and zero failed tests.

- [ ] **Step 5: Inspect final scope**

Run:

```powershell
git diff --check
git status --short
git diff --stat HEAD
```

Expected: no whitespace errors; only `juzhenkey.py`, the keypad test, and README changes remain beyond pre-existing user-owned files.

- [ ] **Step 6: Commit documentation**

```powershell
git add -- README.md
git commit -m "docs: explain matrix keypad controls"
```

## Raspberry Pi Hardware Acceptance

Automated tests intentionally do not access hardware. On the Raspberry Pi:

1. Run `python juzhenkey.py --camera-index 0 --serial-port /dev/ttyUSB0`.
2. Press `1`, verify the self-prepared camera mode opens, then close it.
3. Press `2`, verify the onsite-white camera mode opens, then close it.
4. Press `3`, verify the poker camera mode opens, then close it.
5. Press `4`, verify the launcher exits without a traceback.
6. Restart the launcher immediately; successful GPIO initialization confirms cleanup released the pins.
