from __future__ import annotations

import json

import send_piece_plan


def write_plan(path):
    path.write_text(
        json.dumps(
            {
                "coordinate_system": {
                    "origin": "A4 bottom-right",
                    "x_axis": "up",
                    "y_axis": "left",
                },
                "pieces": [
                    {
                        "id": 1,
                        "start": {"center_cm": [22.0, 15.0]},
                        "rotation": {"delta_deg": 30.0},
                        "end": {"center_cm": [7.0, 5.0]},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def test_dry_run_prints_packet_without_opening_serial(tmp_path):
    plan = tmp_path / "plan.json"
    write_plan(plan)
    output = []

    exit_code = send_piece_plan.main(
        [str(plan), "--dry-run"],
        output_fn=output.append,
        sender_factory=lambda _config: (_ for _ in ()).throw(
            AssertionError("dry-run 不得打开串口")
        ),
    )

    assert exit_code == 0
    assert output == ["220.000,150.000,30.000,70.000,50.000,1"]


def test_cli_passes_serial_options_and_commands_to_sender(tmp_path):
    plan = tmp_path / "plan.json"
    write_plan(plan)
    captured = {}

    class FakeSender:
        def __init__(self, config):
            captured["config"] = config

        def send_commands(self, commands):
            captured["commands"] = commands

    exit_code = send_piece_plan.main(
        [
            str(plan),
            "--port",
            "COM7",
            "--baudrate",
            "115200",
            "--ack-timeout",
            "3.5",
            "--serial-retries",
            "4",
        ],
        output_fn=lambda _message: None,
        sender_factory=FakeSender,
    )

    assert exit_code == 0
    assert captured["config"].port == "COM7"
    assert captured["config"].baudrate == 115200
    assert captured["config"].ack_timeout == 3.5
    assert captured["config"].max_retries == 4
    assert captured["commands"][0].piece_id == 1


def test_cli_returns_nonzero_for_invalid_plan(tmp_path):
    output = []

    exit_code = send_piece_plan.main(
        [str(tmp_path / "missing.json"), "--dry-run"],
        output_fn=output.append,
    )

    assert exit_code == 2
    assert "发送失败" in output[0]
