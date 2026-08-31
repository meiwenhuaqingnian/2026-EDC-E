"""三模式终端菜单和运行配置的行为测试。"""
from __future__ import annotations

import importlib

import pytest


def _app_config():
    try:
        return importlib.import_module("puzzle_sim.app_config")
    except ImportError as exc:
        pytest.fail(f"菜单配置模块尚未实现: {exc}")


def _modes():
    try:
        return importlib.import_module("puzzle_sim.modes")
    except ImportError as exc:
        pytest.fail(f"模式分发模块尚未实现: {exc}")


@pytest.mark.parametrize(
    ("choice", "expected_value"),
    [("1", "self-prepared"), ("2", "onsite-white"), ("3", "poker")],
)
def test_select_mode_maps_each_number_to_the_expected_mode(
    choice: str, expected_value: str
) -> None:
    app_config = _app_config()
    messages: list[str] = []

    selected = app_config.select_mode(
        input_fn=lambda _prompt: choice,
        output_fn=messages.append,
    )

    assert selected.value == expected_value
    assert any("拼图装置" in message for message in messages)


def test_select_mode_returns_none_when_user_quits() -> None:
    app_config = _app_config()

    selected = app_config.select_mode(
        input_fn=lambda _prompt: "q",
        output_fn=lambda _message: None,
    )

    assert selected is None


def test_select_mode_retries_after_invalid_input() -> None:
    app_config = _app_config()
    answers = iter(["invalid", "2"])
    messages: list[str] = []

    selected = app_config.select_mode(
        input_fn=lambda _prompt: next(answers),
        output_fn=messages.append,
    )

    assert selected is app_config.PuzzleMode.ONSITE_WHITE
    assert any("请输入 1、2、3 或 q" in message for message in messages)


def test_run_config_rejects_unknown_cut_mode() -> None:
    app_config = _app_config()

    with pytest.raises(ValueError, match="cut_mode"):
        app_config.RunConfig(
            mode=app_config.PuzzleMode.POKER,
            seed=7,
            cut_mode="unknown",
        )


def test_self_prepared_mode_requires_a_fixed_template(capsys) -> None:
    app_config = _app_config()
    modes = _modes()
    config = app_config.RunConfig(mode=app_config.PuzzleMode.SELF_PREPARED)

    exit_code = modes.dispatch_mode(config)

    assert exit_code != 0
    assert "固定碎片模板" in capsys.readouterr().out


def test_onsite_white_mode_does_not_use_simulation_truth(capsys) -> None:
    app_config = _app_config()
    modes = _modes()
    config = app_config.RunConfig(mode=app_config.PuzzleMode.ONSITE_WHITE)

    exit_code = modes.dispatch_mode(config)

    assert exit_code != 0
    output = capsys.readouterr().out
    assert "未知拼图求解器尚未实现" in output
    assert "target_pose" in output


def test_modern_cli_arguments_create_poker_config() -> None:
    run_module = importlib.import_module("run")
    app_config = _app_config()

    config = run_module.parse_run_config(
        ["--mode", "poker", "--seed", "17", "--cut", "grid"]
    )

    assert config == app_config.RunConfig(
        mode=app_config.PuzzleMode.POKER,
        seed=17,
        cut_mode="grid",
        source=app_config.InputSource.CAMERA,
        camera_index=1,
        serial_port="COM9",
        ack_timeout=10.0,
    )


def test_legacy_cli_arguments_still_select_poker_mode() -> None:
    run_module = importlib.import_module("run")
    app_config = _app_config()

    config = run_module.parse_run_config(["9", "guillotine"])

    assert config == app_config.RunConfig(
        mode=app_config.PuzzleMode.POKER,
        seed=9,
        cut_mode="guillotine",
        source=app_config.InputSource.SIMULATION,
        camera_index=1,
    )


def test_no_arguments_request_the_interactive_menu() -> None:
    run_module = importlib.import_module("run")

    assert run_module.parse_run_config([]) is None


def test_camera_index_without_mode_opens_menu_and_preserves_options(
    monkeypatch,
) -> None:
    run_module = importlib.import_module("run")
    captured = []
    monkeypatch.setattr(
        run_module,
        "dispatch_mode",
        lambda config: captured.append(config) or 2,
    )

    exit_code = run_module.main(
        ["--camera-index", "1", "--no-serial"],
        input_fn=lambda _prompt: "2",
        output_fn=lambda _message: None,
    )

    assert exit_code == 2
    assert captured[0].mode.value == "onsite-white"
    assert captured[0].camera_index == 1
    assert captured[0].no_serial is True


def test_explicit_mode_does_not_open_menu(monkeypatch) -> None:
    run_module = importlib.import_module("run")
    monkeypatch.setattr(run_module, "dispatch_mode", lambda _config: 2)

    exit_code = run_module.main(
        ["--mode", "poker", "--camera-index", "1"],
        input_fn=lambda _prompt: pytest.fail("显式模式不得打开菜单"),
        output_fn=lambda _message: None,
    )

    assert exit_code == 2


def test_interactive_quit_returns_success_without_running_a_mode() -> None:
    run_module = importlib.import_module("run")

    exit_code = run_module.main(
        [],
        input_fn=lambda _prompt: "q",
        output_fn=lambda _message: None,
    )

    assert exit_code == 0


def test_camera_cli_arguments_create_camera_config() -> None:
    run_module = importlib.import_module("run")
    app_config = _app_config()

    config = run_module.parse_run_config(
        [
            "--mode",
            "onsite-white",
            "--source",
            "camera",
            "--camera-index",
            "1",
        ]
    )

    assert config.source is app_config.InputSource.CAMERA
    assert config.camera_index == 1


def test_run_config_rejects_negative_camera_index() -> None:
    app_config = _app_config()

    with pytest.raises(ValueError, match="camera_index"):
        app_config.RunConfig(
            mode=app_config.PuzzleMode.ONSITE_WHITE,
            source=app_config.InputSource.CAMERA,
            camera_index=-1,
        )


def test_run_config_defaults_target_to_robot_target_region():
    app_config = _app_config()

    config = app_config.RunConfig(mode=app_config.PuzzleMode.SELF_PREPARED)

    assert config.target_center_cm == pytest.approx((7.425, 10.5))


@pytest.mark.parametrize(
    "center",
    [(-0.01, 10.5), (14.85, 10.5), (22.0, 10.5), (7.0, -0.01), (7.0, 21.01)],
)
def test_run_config_rejects_target_outside_robot_target_region(center):
    app_config = _app_config()

    with pytest.raises(ValueError, match="target_center_cm"):
        app_config.RunConfig(
            mode=app_config.PuzzleMode.SELF_PREPARED,
            target_center_cm=center,
        )


@pytest.mark.parametrize("target_x", [0.0, 7.425, 14.849999])
def test_run_config_accepts_target_x_in_target_half_before_middle_line(target_x):
    app_config = _app_config()

    config = app_config.RunConfig(
        mode=app_config.PuzzleMode.SELF_PREPARED,
        target_center_cm=(target_x, 10.5),
    )

    assert config.target_center_cm[0] == pytest.approx(target_x)


def test_serial_cli_arguments_are_opt_in_and_configurable() -> None:
    run_module = importlib.import_module("run")

    default_config = run_module.parse_run_config(["--mode", "poker"])
    assert default_config.send_serial is False

    config = run_module.parse_run_config(
        [
            "--mode",
            "poker",
            "--send-serial",
            "--serial-port",
            "/dev/ttyACM0",
            "--baudrate",
            "115200",
            "--ack-timeout",
            "3.0",
            "--serial-retries",
            "4",
        ]
    )

    assert config.send_serial is True
    assert config.serial_port == "/dev/ttyACM0"
    assert config.baudrate == 115200
    assert config.ack_timeout == 3.0
    assert config.serial_retries == 4


def test_successful_main_sends_plan_only_when_explicitly_enabled(monkeypatch) -> None:
    run_module = importlib.import_module("run")
    calls = []
    monkeypatch.setattr(run_module, "dispatch_mode", lambda _config: 0)

    exit_code = run_module.main(
        [
            "--mode",
            "poker",
            "--source",
            "simulation",
            "--send-serial",
            "--serial-port",
            "COM9",
        ],
        send_plan_fn=lambda path, config: calls.append((path, config)),
    )

    assert exit_code == 0
    assert calls[0][0] == run_module.OUTPUT_DIR / "piece_plan.json"
    assert calls[0][1].port == "COM9"


def test_main_never_sends_after_solver_failure(monkeypatch) -> None:
    run_module = importlib.import_module("run")
    monkeypatch.setattr(run_module, "dispatch_mode", lambda _config: 1)

    exit_code = run_module.main(
        ["--mode", "poker", "--source", "simulation", "--send-serial"],
        send_plan_fn=lambda _path, _config: pytest.fail(
            "求解失败后不得打开串口"
        ),
    )

    assert exit_code == 1


def test_main_does_not_send_without_flag(monkeypatch) -> None:
    run_module = importlib.import_module("run")
    monkeypatch.setattr(run_module, "dispatch_mode", lambda _config: 0)

    exit_code = run_module.main(
        ["--mode", "poker", "--source", "simulation"],
        send_plan_fn=lambda _path, _config: pytest.fail(
            "显式仿真默认不得打开串口"
        ),
    )

    assert exit_code == 0


def test_interactive_menu_defaults_selected_mode_to_real_camera(
    monkeypatch,
) -> None:
    run_module = importlib.import_module("run")
    captured = []
    monkeypatch.setattr(
        run_module,
        "dispatch_mode",
        lambda config: captured.append(config) or 2,
    )

    exit_code = run_module.main(
        [],
        input_fn=lambda _prompt: "3",
        output_fn=lambda _message: None,
        send_plan_fn=lambda _path, _config: pytest.fail(
            "求解失败不得发送串口"
        ),
    )

    assert exit_code == 2
    assert captured[0].source is _app_config().InputSource.CAMERA


def test_camera_serial_delivery_is_owned_by_full_runtime(monkeypatch) -> None:
    run_module = importlib.import_module("run")
    monkeypatch.setattr(run_module, "dispatch_mode", lambda _config: 0)

    exit_code = run_module.main(
        ["--mode", "poker"],
        output_fn=lambda _message: None,
        send_plan_fn=lambda _path, _config: pytest.fail(
            "run.py 不得在退出摄像头窗口后重复发送"
        ),
    )

    assert exit_code == 0


def test_main_reports_keypad_interrupt_as_stopped_mode(monkeypatch) -> None:
    run_module = importlib.import_module("run")
    outputs = []

    def raise_keyboard_interrupt(_config):
        raise KeyboardInterrupt

    monkeypatch.setattr(
        run_module,
        "dispatch_mode",
        raise_keyboard_interrupt,
    )

    exit_code = run_module.main(
        ["--mode", "poker"],
        output_fn=outputs.append,
    )

    assert exit_code == 130
    assert any("当前模式已停止" in line for line in outputs)
