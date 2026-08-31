# Direct Serial Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Send validated puzzle plans directly from Raspberry Pi Python to STM32 over the proven 230400-baud ASCII serial protocol, without ROS.

**Architecture:** Keep plan parsing, protocol encoding and serial transport in `puzzle_sim/serial_transport.py`. Provide a standalone `send_piece_plan.py` command for hardware bring-up, then add an explicit opt-in `--send-serial` post-planning step to `run.py`; normal simulation and camera runs remain non-actuating.

**Tech Stack:** Python 3.11 (`puzzle-repro`), pyserial 3.5+, pytest

## Global Constraints

- No ROS package, `rclpy`, topics or ROS message types in the direct path.
- Packet format is `start_x,start_y,rotation_deg,target_x,target_y,count\n`.
- Coordinates are A4 bottom-left, x right, y up, cm; positive rotation is counter-clockwise.
- One plan contains 1–4 unique pieces.
- Send the next piece only after STM32 returns `OK`.
- Retry only the current piece after `ERROR`, timeout or serial write failure.
- Default behavior never opens a serial port; only `--send-serial` actuates hardware.
- Preserve all existing camera, simulation and menu behavior.

---

### Task 1: Plan parsing and protocol encoding

**Files:**
- Create: `puzzle_sim/serial_transport.py`
- Create: `puzzle_sim/tests/test_serial_transport.py`

**Interfaces:**
- Produces: `MotionCommand(piece_id: int, start_x: float, start_y: float, rotation_deg: float, target_x: float, target_y: float)`
- Produces: `load_motion_commands(source: Path | Mapping) -> list[MotionCommand]`
- Produces: `encode_packet(command: MotionCommand, count: int) -> bytes`
- Produces: `PlanValidationError(ValueError)`

- [ ] **Step 1: Write failing valid-plan test**

```python
def test_loads_y_up_plan_and_encodes_proven_packet():
    commands = load_motion_commands(valid_plan())
    assert commands[0] == MotionCommand(
        piece_id=2,
        start_x=5.192,
        start_y=25.644,
        rotation_deg=69.21,
        target_x=10.725,
        target_y=4.234,
    )
    assert encode_packet(commands[0], count=4) == (
        b"5.192,25.644,69.210,10.725,4.234,4\n"
    )
```

- [ ] **Step 2: Write failing validation tests**

Parameterize:

- missing or malformed JSON;
- wrong coordinate metadata;
- zero or more than four pieces;
- duplicate IDs;
- NaN/Inf;
- start y at or below 14.85;
- target y at or above 14.85;
- count outside 1–4.

Assert validation raises before any transport is created.

- [ ] **Step 3: Verify RED**

Run:

```powershell
& D:\anaconda3\envs\puzzle-repro\python.exe -m pytest puzzle_sim/tests/test_serial_transport.py -v
```

Expected: module import failure.

- [ ] **Step 4: Implement immutable command, parser and encoder**

Read either a mapping or UTF-8 JSON path. Require:

```python
metadata["origin"] == "A4 bottom-left"
metadata["x_axis"] == "right"
metadata["y_axis"] == "up"
```

Preserve JSON piece order. Format five floats to three decimals and count as an integer.

- [ ] **Step 5: Verify GREEN and full regression**

Run focused tests and `python -m pytest -q`; expected all PASS.

- [ ] **Step 6: Commit**

```powershell
git add puzzle_sim/serial_transport.py puzzle_sim/tests/test_serial_transport.py
git commit -m "feat: parse and encode STM32 motion plans"
```

### Task 2: ACK-gated serial sender

**Files:**
- Modify: `puzzle_sim/serial_transport.py`
- Modify: `puzzle_sim/tests/test_serial_transport.py`

**Interfaces:**
- Produces: `find_serial_ports(glob_fn=glob.glob) -> list[str]`
- Produces: `SerialConfig(port: str | None = None, baudrate: int = 230400, read_timeout: float = 0.01, ack_timeout: float = 2.0, max_retries: int = 2)`
- Produces: `SerialPlanSender(config, serial_factory=None, monotonic=time.monotonic)`
- Produces: `SerialPlanSender.send(commands) -> None`
- Produces: `send_plan_file(plan_path: Path, config: SerialConfig) -> None`
- Produces: `SerialTransportError(RuntimeError)`

- [ ] **Step 1: Write failing sequential-ACK test**

Use a fake serial context that records writes and yields `OK\n` per command:

```python
sender.send([command_1, command_2])
assert fake.writes == [
    encode_packet(command_1, 2),
    encode_packet(command_2, 2),
]
assert fake.closed
```

Assert the second write is observed only after the first `readline()` returns `OK`.

- [ ] **Step 2: Write failing safety tests**

Cover:

- `ERROR` then `OK` repeats only current packet;
- empty reads until ACK timeout retry current packet;
- write exception retries current packet;
- retry exhaustion raises with piece ID and never writes later pieces;
- unknown response does not advance;
- explicit port is used exactly;
- automatic discovery checks `/dev/ttyUSB*` then `/dev/ttyACM*`;
- no available port raises before writes;
- context closes on success and failure.

Inject monotonic time; never sleep in tests.

- [ ] **Step 3: Verify RED**

Run focused tests; expected missing sender interfaces.

- [ ] **Step 4: Implement sender**

Import `serial` lazily only when no factory is injected. Open with:

```python
serial.Serial(
    port=selected_port,
    baudrate=config.baudrate,
    timeout=config.read_timeout,
)
```

Normalize response with ASCII decode, strip and uppercase. Treat only `OK` as success and `ERROR` as immediate failure; ignore other nonempty diagnostic lines until timeout.

- [ ] **Step 5: Verify GREEN and full regression**

Run focused and complete tests; expected all PASS without physical serial hardware.

- [ ] **Step 6: Commit**

```powershell
git add puzzle_sim/serial_transport.py puzzle_sim/tests/test_serial_transport.py
git commit -m "feat: send motion plans with STM32 ACK gating"
```

### Task 3: Standalone Raspberry Pi send command

**Files:**
- Create: `send_piece_plan.py`
- Create: `puzzle_sim/tests/test_send_piece_plan.py`
- Modify: `requirements.txt`

**Interfaces:**
- Consumes: `load_motion_commands`, `SerialConfig`, `SerialPlanSender`.
- Produces: `send_piece_plan.main(argv=None, sender_factory=SerialPlanSender) -> int`

- [ ] **Step 1: Write failing CLI tests**

Test:

- default path is `output/piece_plan.json`;
- `--port /dev/ttyACM0`;
- `--baudrate 230400`;
- `--ack-timeout 2.0`;
- `--serial-retries 2`;
- valid input calls sender once;
- validation/transport error prints a concise error and returns 2;
- `--dry-run` validates and prints packets but never opens serial.

- [ ] **Step 2: Verify RED**

Run the new test file; expected import failure.

- [ ] **Step 3: Implement argument parsing and dry run**

Print each piece ID and exact packet before hardware send. `--dry-run` is the recommended first Raspberry Pi command.

- [ ] **Step 4: Add dependency**

Append:

```text
pyserial>=3.5
```

Do not add ROS dependencies.

- [ ] **Step 5: Verify**

Run focused tests, full suite and:

```powershell
python send_piece_plan.py output/piece_plan.json --dry-run
```

Expected: exit 0 and exact packets printed.

- [ ] **Step 6: Commit**

```powershell
git add send_piece_plan.py requirements.txt puzzle_sim/tests/test_send_piece_plan.py
git commit -m "feat: add standalone STM32 plan sender"
```

### Task 4: Explicit safe integration with `run.py`

**Files:**
- Modify: `puzzle_sim/app_config.py`
- Modify: `run.py`
- Modify: `puzzle_sim/tests/test_cli_menu.py`
- Modify: `README.md`
- Create: `docs/树莓派直接串口通信指南.md`

**Interfaces:**
- Extends: `RunConfig(send_serial=False, serial_port=None, baudrate=230400, ack_timeout=2.0, serial_retries=2)`
- Extends: `run.main(..., send_plan_fn: Callable[[Path, SerialConfig], None] = send_plan_file) -> int`

- [ ] **Step 1: Write failing CLI safety tests**

Assert:

- default config has `send_serial is False`;
- old positional and modern commands retain false;
- new flags parse correctly;
- dispatch failure never calls sender;
- successful planning without flag never calls sender;
- successful planning with flag calls sender once with `output/piece_plan.json`;
- sender failure makes `run.main` return nonzero.

- [ ] **Step 2: Verify RED**

Run `test_cli_menu.py`; expected missing fields/arguments.

- [ ] **Step 3: Implement post-planning serial hook**

Add:

```text
--send-serial
--serial-port
--baudrate
--ack-timeout
--serial-retries
```

Call the direct sender only when dispatch returns 0 and `send_serial` is true. Never send from menu cancellation, camera cancellation or modes whose solver returns nonzero.

- [ ] **Step 4: Document safe deployment**

Document:

```bash
python send_piece_plan.py output/piece_plan.json --dry-run
python send_piece_plan.py output/piece_plan.json --port /dev/ttyACM0
python run.py --mode poker --send-serial --serial-port /dev/ttyACM0
```

Explain packet fields, ACK behavior, coordinate system and unplug/error behavior.

- [ ] **Step 5: Final verification**

Run:

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
python -m pytest -q
python run.py 7 poly
python run.py --mode poker --seed 7 --cut poly
python send_piece_plan.py output/piece_plan.json --dry-run
git diff --check
```

Expected: tests pass; old commands exit 0 without opening serial; dry run prints four packets.

- [ ] **Step 6: Commit**

```powershell
git add puzzle_sim/app_config.py run.py puzzle_sim/tests/test_cli_menu.py README.md docs/树莓派直接串口通信指南.md
git commit -m "feat: opt in to direct serial plan sending"
```
