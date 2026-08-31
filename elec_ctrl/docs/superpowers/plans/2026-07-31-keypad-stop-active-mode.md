# Keypad Stop Active Mode Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep scanning the 1×4 keypad while a camera mode runs so key `4` stops only the active mode and returns to mode selection.

**Architecture:** Replace the in-process `run.main()` call with a child process launched by the keypad parent. The parent owns GPIO, polls the child, and performs SIGINT → terminate → kill escalation; `run.py` catches KeyboardInterrupt at the dispatch boundary.

**Tech Stack:** Python 3.11, `subprocess`, POSIX `SIGINT`, pytest, existing RPi.GPIO-compatible scanner.

## Global Constraints

- Idle keys `1`, `2`, and `3` launch exactly one mode child process.
- Idle key `4` does not exit the launcher.
- Active key `4` stops the current child and returns to mode selection.
- Active keys `1`, `2`, and `3` do not launch another mode.
- `Ctrl+C` exits the launcher, stops an active child, and cleans GPIO.
- Child commands use `sys.executable` and the absolute repository `run.py`.
- Camera, solver, planning, and serial behavior remain unchanged.

---

### Task 1: Process lifecycle and active-mode stop

**Files:**
- Modify: `puzzle_sim/tests/test_matrix_keypad.py`
- Modify: `juzhenkey.py`

**Interfaces:**
- Produces: `start_mode_process(argv, popen_factory=subprocess.Popen)`, `stop_mode_process(process, ...)`, `monitor_mode_process(keypad, process, ...)`, and subprocess-based `run_keypad_loop`.
- Consumes: process objects with `poll`, `send_signal`, `wait`, `terminate`, and `kill`.

- [ ] **Step 1: Write failing lifecycle tests**

Create a `FakeProcess` that records signals and supports scripted `poll`/`wait`
results. Assert:

```python
assert commands[0] == [
    sys.executable,
    str(Path(juzhenkey.__file__).with_name("run.py")),
    "--mode",
    "self-prepared",
    "--camera-index",
    "0",
]
```

Script keys `1`, active `4`, then idle `2`; verify the first process receives
`signal.SIGINT` and the second mode starts. Add separate timeout tests proving
`terminate()` and `kill()` escalation, and an active `1/2/3` test proving no
second process starts.

- [ ] **Step 2: Verify RED**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_matrix_keypad.py -q
```

Expected: FAIL because process lifecycle functions do not exist and the
launcher still calls `run.main()` synchronously.

- [ ] **Step 3: Implement minimal subprocess lifecycle**

Use:

```python
command = [
    sys.executable,
    str(Path(__file__).resolve().with_name("run.py")),
    *argv,
]
```

Idle selection uses `wait_key(frozenset(KEY_TO_MODE))`. Active monitoring calls
`read_key()` and reacts only to `"4"`. Stopping sends `signal.SIGINT`, waits
3 seconds, then terminates and finally kills after another 1 second.

- [ ] **Step 4: Verify GREEN**

Run the focused keypad tests and expect all tests to pass without starting a
real process.

- [ ] **Step 5: Commit**

```powershell
git add -- juzhenkey.py puzzle_sim/tests/test_matrix_keypad.py
git commit -m "feat: stop active mode from keypad"
```

---

### Task 2: Graceful child interrupt and documentation

**Files:**
- Modify: `puzzle_sim/tests/test_cli_menu.py`
- Modify: `run.py`
- Modify: `README.md`

**Interfaces:**
- Produces: `run.main(...) -> 130` when mode dispatch raises KeyboardInterrupt.
- Consumes: SIGINT sent by the keypad parent.

- [ ] **Step 1: Write the failing run.py interrupt test**

```python
def test_main_returns_130_when_active_mode_is_interrupted(monkeypatch):
    monkeypatch.setattr(
        run_module,
        "dispatch_mode",
        lambda _config: (_ for _ in ()).throw(KeyboardInterrupt()),
    )
    output = []
    assert run_module.main(["--mode", "poker"], output_fn=output.append) == 130
    assert any("当前模式已停止" in line for line in output)
```

- [ ] **Step 2: Verify RED**

Run only the new CLI test. Expected: KeyboardInterrupt escapes the function.

- [ ] **Step 3: Implement dispatch-boundary handling**

Wrap only `dispatch_mode(config)`:

```python
try:
    exit_code = dispatch_mode(config)
except KeyboardInterrupt:
    output_fn("当前模式已停止。")
    return 130
```

- [ ] **Step 4: Update README**

State that idle `4` is ignored, active `4` stops the camera mode and returns to
selection, and `Ctrl+C` exits the launcher.

- [ ] **Step 5: Run focused and full verification**

```powershell
D:\anaconda3\envs\puzzle-repro\python.exe -m py_compile juzhenkey.py run.py
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests\test_matrix_keypad.py puzzle_sim\tests\test_cli_menu.py -q
D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim\tests -q
```

Expected: zero failures.

- [ ] **Step 6: Commit**

```powershell
git add -- run.py README.md puzzle_sim/tests/test_cli_menu.py
git commit -m "docs: explain active-mode stop key"
```
