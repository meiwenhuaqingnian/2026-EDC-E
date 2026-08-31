from __future__ import annotations

import json

import pytest

from puzzle_sim.serial_transport import (
    MotionCommand,
    PlanValidationError,
    SerialConfig,
    SerialPlanSender,
    SerialTransportError,
    SerialUnavailableError,
    encode_packet,
    find_serial_ports,
    load_motion_commands,
)


def valid_plan():
    return {
        "coordinate_system": {
            "origin": "A4 bottom-right",
            "x_axis": "up",
            "y_axis": "left",
        },
        "pieces": [
            {
                "id": 2,
                "start": {"center_cm": [22.192, 15.644]},
                "rotation": {"delta_deg": 69.21},
                "end": {"center_cm": [7.725, 4.234]},
            }
        ],
    }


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


def test_loads_plan_from_utf8_json_file(tmp_path):
    path = tmp_path / "piece_plan.json"
    path.write_text(
        json.dumps(valid_plan(), ensure_ascii=False),
        encoding="utf-8",
    )

    assert load_motion_commands(path)[0].piece_id == 2


@pytest.mark.parametrize(
    "field,value",
    [
        ("origin", "A4 bottom-left"),
        ("x_axis", "right"),
        ("y_axis", "up"),
    ],
)
def test_rejects_wrong_coordinate_metadata(field, value):
    plan = valid_plan()
    plan["coordinate_system"][field] = value

    with pytest.raises(PlanValidationError, match="坐标系"):
        load_motion_commands(plan)


@pytest.mark.parametrize("pieces", [[], [valid_plan()["pieces"][0]] * 5])
def test_rejects_piece_count_outside_one_to_four(pieces):
    plan = valid_plan()
    plan["pieces"] = pieces

    with pytest.raises(PlanValidationError, match="1.*4"):
        load_motion_commands(plan)


def test_rejects_duplicate_piece_ids():
    plan = valid_plan()
    plan["pieces"] = [plan["pieces"][0], dict(plan["pieces"][0])]

    with pytest.raises(PlanValidationError, match="ID"):
        load_motion_commands(plan)


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("pieces", 0, "rotation", "delta_deg"), float("nan"), "有限"),
        (("pieces", 0, "start", "center_cm", 0), 14.85, "散落"),
        (("pieces", 0, "end", "center_cm", 0), 4.999999, "目标"),
        (("pieces", 0, "end", "center_cm", 0), 14.850001, "目标"),
        (("pieces", 0, "start", "center_cm", 0), 7.0, "散落"),
        (("pieces", 0, "end", "center_cm", 0), 22.0, "目标"),
        (("pieces", 0, "start", "center_cm", 0), -0.01, "范围"),
        (("pieces", 0, "end", "center_cm", 0), 29.71, "范围"),
        (("pieces", 0, "start", "center_cm", 1), 21.01, "范围"),
    ],
)
def test_rejects_invalid_motion_values(path, value, message):
    plan = valid_plan()
    target = plan
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value

    with pytest.raises(PlanValidationError, match=message):
        load_motion_commands(plan)


@pytest.mark.parametrize("target_x", [5.0, 14.85])
def test_accepts_inclusive_temporary_target_x_limits(target_x):
    plan = valid_plan()
    plan["pieces"][0]["end"]["center_cm"][0] = target_x

    command = load_motion_commands(plan)[0]

    assert command.target_x == pytest.approx(target_x)


@pytest.mark.parametrize("count", [0, 5])
def test_encode_rejects_invalid_batch_count(count):
    command = load_motion_commands(valid_plan())[0]

    with pytest.raises(ValueError, match="count"):
        encode_packet(command, count)


def test_rejects_missing_or_malformed_json(tmp_path):
    missing = tmp_path / "missing.json"
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{not json", encoding="utf-8")

    with pytest.raises(PlanValidationError, match="读取"):
        load_motion_commands(missing)
    with pytest.raises(PlanValidationError, match="JSON"):
        load_motion_commands(malformed)


class FakeSerial:
    def __init__(self, responses=(), write_errors=()):
        self.responses = list(responses)
        self.write_errors = list(write_errors)
        self.writes = []
        self.closed = False

    def write(self, packet):
        if self.write_errors:
            error = self.write_errors.pop(0)
            if error is not None:
                raise error
        self.writes.append(packet)

    def flush(self):
        pass

    def readline(self):
        return self.responses.pop(0) if self.responses else b""

    def close(self):
        self.closed = True


class AdvancingClock:
    def __init__(self):
        self.value = 0.0

    def __call__(self):
        self.value += 0.02
        return self.value


def two_commands():
    command = load_motion_commands(valid_plan())[0]
    return [command, MotionCommand(3, 6.0, 24.0, -15.0, 12.0, 5.0)]


def test_sender_waits_for_ok_before_sending_next_command():
    port = FakeSerial([b"OK\r\n", b"OK\n"])
    sender = SerialPlanSender(
        SerialConfig(port="COM7"),
        serial_factory=lambda **kwargs: port,
    )

    sender.send_commands(two_commands())

    assert port.writes == [
        encode_packet(two_commands()[0], 2),
        encode_packet(two_commands()[1], 2),
    ]
    assert port.closed


def test_sender_retries_only_current_command_after_error():
    port = FakeSerial([b"ERROR\n", b"OK\n", b"OK\n"])
    sender = SerialPlanSender(
        SerialConfig(port="COM7", max_retries=2),
        serial_factory=lambda **kwargs: port,
    )

    sender.send_commands(two_commands())

    assert port.writes == [
        encode_packet(two_commands()[0], 2),
        encode_packet(two_commands()[0], 2),
        encode_packet(two_commands()[1], 2),
    ]


def test_sender_ignores_unknown_responses_until_ok():
    port = FakeSerial([b"booting\n", b"\n", b"OK\n"])
    sender = SerialPlanSender(
        SerialConfig(port="COM7", ack_timeout=1.0),
        serial_factory=lambda **kwargs: port,
        monotonic=AdvancingClock(),
    )

    sender.send_commands([two_commands()[0]])

    assert len(port.writes) == 1


def test_sender_retries_write_error_and_closes_port():
    port = FakeSerial([b"OK\n"], [OSError("busy"), None])
    sender = SerialPlanSender(
        SerialConfig(port="COM7", max_retries=1),
        serial_factory=lambda **kwargs: port,
    )

    sender.send_commands([two_commands()[0]])

    assert port.closed
    assert len(port.writes) == 1


def test_sender_timeout_exhaustion_stops_before_next_command():
    port = FakeSerial()
    sender = SerialPlanSender(
        SerialConfig(
            port="COM7",
            ack_timeout=0.01,
            read_timeout=0.001,
            max_retries=1,
        ),
        serial_factory=lambda **kwargs: port,
        monotonic=AdvancingClock(),
    )

    with pytest.raises(SerialTransportError, match="碎片 2"):
        sender.send_commands(two_commands())

    assert port.writes == [encode_packet(two_commands()[0], 2)] * 2
    assert port.closed


def test_sender_closes_port_when_opened_context_fails():
    port = FakeSerial([b"ERROR\n"])
    sender = SerialPlanSender(
        SerialConfig(port="COM7", max_retries=0),
        serial_factory=lambda **kwargs: port,
    )

    with pytest.raises(SerialTransportError):
        sender.send_commands([two_commands()[0]])

    assert port.closed


def test_find_serial_ports_prefers_usb_then_acm():
    def fake_glob(pattern):
        return {
            "/dev/ttyUSB*": ["/dev/ttyUSB1", "/dev/ttyUSB0"],
            "/dev/ttyACM*": ["/dev/ttyACM0"],
        }[pattern]

    assert find_serial_ports(fake_glob, comports_fn=lambda: []) == [
        "/dev/ttyUSB0",
        "/dev/ttyUSB1",
        "/dev/ttyACM0",
    ]


def test_find_serial_ports_includes_windows_com_devices():
    class Port:
        def __init__(self, device):
            self.device = device

    assert find_serial_ports(
        glob_fn=lambda _pattern: [],
        comports_fn=lambda: [Port("COM7"), Port("COM3")],
    ) == ["COM3", "COM7"]


def test_sender_auto_discovers_port_and_uses_protocol_settings():
    port = FakeSerial([b"OK\n"])
    opened = {}

    def factory(**kwargs):
        opened.update(kwargs)
        return port

    sender = SerialPlanSender(
        SerialConfig(),
        serial_factory=factory,
        port_finder=lambda: ["/dev/ttyUSB0"],
    )
    sender.send_commands([two_commands()[0]])

    assert opened == {
        "port": "/dev/ttyUSB0",
        "baudrate": 230400,
        "timeout": 0.1,
    }


def test_sender_reports_when_no_serial_port_is_found():
    sender = SerialPlanSender(
        SerialConfig(),
        serial_factory=lambda **kwargs: FakeSerial(),
        port_finder=lambda: [],
    )

    with pytest.raises(SerialUnavailableError, match="串口"):
        sender.send_commands([two_commands()[0]])


def test_sender_classifies_open_failure_as_unavailable():
    sender = SerialPlanSender(
        SerialConfig(port="COM7"),
        serial_factory=lambda **_kwargs: (_ for _ in ()).throw(
            OSError("device absent")
        ),
    )

    with pytest.raises(SerialUnavailableError, match="打开"):
        sender.send_commands([two_commands()[0]])
