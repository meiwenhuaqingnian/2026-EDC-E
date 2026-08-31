# One-by-Four Keypad Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Pi branch's 4×4 keypad wiring with four function buttons arranged as a 1×4 matrix.

**Architecture:** Keep the existing dynamic matrix scanner and launcher loop. Reduce the scanner configuration to one output row and four input columns, then document the matching Pi 4/Pi 5 wiring.

**Tech Stack:** Python 3.11, pytest, RPi.GPIO-compatible API, Markdown.

## Global Constraints

- Key `1`, `2`, and `3` launch the existing three puzzle modes.
- Key `4` cleans up GPIO and exits.
- Use BCM GPIO5 as the only row.
- Use BCM GPIO12, GPIO16, GPIO20, and GPIO21 as the four columns.
- Pi 4 and Pi 5 use the same physical wiring.
- Do not change camera, solver, planning, or serial behavior.

---

### Task 1: One-row scanner behavior

**Files:**
- Modify: `puzzle_sim/tests/test_matrix_keypad.py`
- Modify: `juzhenkey.py`

**Interfaces:**
- Consumes: `ReadGpio.read_key() -> str | None`
- Produces: a scanner configured as `ROW_PINS = (5,)`, `COL_PINS = (12, 16, 20, 21)`, and `KEY_MAP = (("1", "2", "3", "4"),)`

- [ ] **Step 1: Write the failing scanner test**

Parameterize all four physical button positions:

```python
@pytest.mark.parametrize(
    ("col_pin", "expected_key"),
    [(12, "1"), (16, "2"), (20, "3"), (21, "4")],
)
def test_one_by_four_scanner_maps_each_column(col_pin, expected_key):
    gpio = FakeGpio()
    keypad = juzhenkey.ReadGpio(gpio, sleep_fn=lambda _seconds: None)
    gpio.pressed_position = (5, col_pin)
    assert keypad.read_key() == expected_key
    assert [setup for setup in gpio.setups if setup[1] == gpio.OUT] == [
        (5, gpio.OUT, None)
    ]
```

- [ ] **Step 2: Verify RED**

Run:

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_matrix_keypad.py -q
```

Expected: FAIL because the scanner still configures GPIO6, GPIO13, and GPIO19 as extra rows.

- [ ] **Step 3: Implement the minimal configuration**

Change only the constants:

```python
ROW_PINS = (5,)
COL_PINS = (12, 16, 20, 21)
KEY_MAP = (("1", "2", "3", "4"),)
```

- [ ] **Step 4: Verify GREEN**

Run the focused keypad test again. Expected: all keypad tests PASS.

- [ ] **Step 5: Commit**

```powershell
git add -- juzhenkey.py puzzle_sim/tests/test_matrix_keypad.py
git commit -m "feat: use one by four function keypad"
```

---

### Task 2: Hardware documentation and regression verification

**Files:**
- Modify: `README.md`
- Test: `puzzle_sim/tests/`

**Interfaces:**
- Consumes: the one-row scanner pin contract from Task 1.
- Produces: exact Pi 4/Pi 5 BCM-to-physical-pin wiring instructions.

- [ ] **Step 1: Replace the 4×4 wiring table**

Document GPIO5/physical 29 as the shared row and GPIO12/16/20/21 as columns
on physical pins 32/36/38/40. Include a four-independent-button wiring
diagram and state that VCC, 3.3V, and GND are not connected.

- [ ] **Step 2: Compile the entry point**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m py_compile juzhenkey.py
```

- [ ] **Step 3: Run the complete test suite**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests -q
```

Expected: zero failures.

- [ ] **Step 4: Verify scope**

```powershell
git diff --check
git status --short
```

Expected: only `README.md` remains after the Task 1 commit.

- [ ] **Step 5: Commit**

```powershell
git add -- README.md
git commit -m "docs: explain one by four keypad wiring"
```
