# Serial Millimeter Output Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Send STM32 motion coordinates in millimeters while preserving centimeter semantics everywhere before serial encoding.

**Architecture:** Keep `MotionCommand`, JSON loading, validation, geometry, and terminal planning output in centimeters. Convert only the four positional fields inside `encode_packet()`; leave rotation degrees and batch count unchanged.

**Tech Stack:** Python 3.11, pytest, pyserial ASCII line protocol

## Global Constraints

- Internal geometry, `MotionCommand`, and `output/piece_plan.json` remain in centimeters.
- Serial start and target coordinates are multiplied by exactly `10.0`.
- Rotation remains degrees and batch count remains an integer.
- All serialized floating-point fields retain three decimal places.
- Preserve ACK, retry, port discovery, and baud-rate behavior.

---

### Task 1: Convert serial coordinates to millimeters

**Files:**
- Modify: `puzzle_sim/tests/test_serial_transport.py:34-54`
- Modify: `puzzle_sim/serial_transport.py:165-180`
- Modify: `docs/树莓派直接串口通信指南.md:15-31`
- Modify: `docs/真实USB摄像头接入指南.md:74-94`

**Interfaces:**
- Consumes: `encode_packet(command: MotionCommand, count: int) -> bytes`
- Produces: the unchanged interface with positional fields serialized in millimeters

- [ ] **Step 1: Change the packet regression expectation to literal millimeter values**

```python
def test_loads_robot_frame_plan_and_encodes_millimeter_packet():
    commands = load_motion_commands(valid_plan())

    assert commands == [
        MotionCommand(
            piece_id=2,
            start_x=22.192,
            start_y=15.644,
            rotation_deg=69.21,
            target_x=7.725,
            target_y=4.234,
        )
    ]
    assert encode_packet(commands[0], count=4) == (
        b"221.920,156.440,69.210,77.250,42.340,4\n"
    )
```

- [ ] **Step 2: Run the focused test and verify RED**

Run:

```powershell
python -m pytest puzzle_sim\tests\test_serial_transport.py::test_loads_robot_frame_plan_and_encodes_millimeter_packet -q
```

Expected: FAIL because the current packet contains centimeter coordinates.

- [ ] **Step 3: Implement the conversion only at the packet boundary**

```python
coordinate_values_mm = (
    command.start_x * 10.0,
    command.start_y * 10.0,
    command.target_x * 10.0,
    command.target_y * 10.0,
)
if not all(math.isfinite(value) for value in coordinate_values_mm):
    raise ValueError("运动指令必须全部为有限数")
packet = (
    f"{coordinate_values_mm[0]:.3f},"
    f"{coordinate_values_mm[1]:.3f},"
    f"{command.rotation_deg:.3f},"
    f"{coordinate_values_mm[2]:.3f},"
    f"{coordinate_values_mm[3]:.3f},"
    f"{count}\n"
)
return packet.encode("ascii")
```

- [ ] **Step 4: Run serial transport tests and verify GREEN**

Run:

```powershell
python -m pytest puzzle_sim\tests\test_serial_transport.py -q
```

Expected: all tests pass.

- [ ] **Step 5: Update operator documentation**

Document the wire format as:

```text
start_x_mm,start_y_mm,rotation_deg,target_x_mm,target_y_mm,count\n
```

State explicitly that planning tables and JSON remain centimeters and that STM32 must not multiply received positions by ten again.

- [ ] **Step 6: Run full regression and dry-run verification**

Run:

```powershell
python -m pytest puzzle_sim\tests -q
python .\send_piece_plan.py --dry-run
```

Expected: all tests pass; dry-run positional fields are ten times the current JSON centimeter values while angles and count are unchanged.

- [ ] **Step 7: Review the diff and commit**

```powershell
git diff --check
git diff -- puzzle_sim\serial_transport.py puzzle_sim\tests\test_serial_transport.py docs\树莓派直接串口通信指南.md docs\真实USB摄像头接入指南.md
git add puzzle_sim\serial_transport.py puzzle_sim\tests\test_serial_transport.py docs\树莓派直接串口通信指南.md docs\真实USB摄像头接入指南.md
git commit -m "feat: send serial coordinates in millimeters"
```
