from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from puzzle_sim.app_config import InputSource, PuzzleMode, RunConfig
from puzzle_sim.coordinate_scale import CoordinateScale
from puzzle_sim.serial_transport import load_motion_commands
from puzzle_sim.serial_transport import (
    SerialTransportError,
    SerialUnavailableError,
)


def _reconstruction():
    return SimpleNamespace(
        mode="unknown-white",
        plan=[
            {
                "piece_id": "piece_1",
                "pick_mm": [20.0, 30.0],
                "place_mm": [30.0, 200.0],
                "rotate_deg": 20.0,
                "target_polygon_mm": [
                    [20.0, 190.0],
                    [40.0, 190.0],
                    [40.0, 210.0],
                    [20.0, 210.0],
                ],
            }
        ],
        solver_info={"solution_score": 0.95},
    )


def _successful_session(calls):
    def session(
        *,
        camera_index,
        solver_mode,
        solution_callback,
        auto_solve_delay_seconds=None,
    ):
        calls.append(("session", camera_index, solver_mode))
        calls.append(("auto-delay", auto_solve_delay_seconds))
        solution_callback(_reconstruction())

    return session


def _poker_action_plan():
    return {
        "piece_count": 1,
        "assembly_score": 0.25,
        "quality_passed": True,
        "actions": [
            {
                "piece": 1,
                "pick_center_a4_cm": [5.0, 6.0],
                "place_center_a4_cm": [20.0, 7.0],
                "target_vertices_a4_cm": [
                    [19.0, 6.0],
                    [19.0, 8.0],
                    [21.0, 8.0],
                    [21.0, 6.0],
                ],
                "rotation_delta_deg_ccw": 30.0,
            }
        ],
    }


def test_modes_one_and_two_default_to_liu_nitian_algorithm():
    from puzzle_sim import modes
    from 矩形框界定版 import pick_liu_nitian

    assert modes.pick_algorithm is pick_liu_nitian
    assert modes.run_full_camera_mode.__kwdefaults__["session_fn"] is (
        pick_liu_nitian.main
    )


def test_mode_three_defaults_to_question3_entry():
    from poker_puzzle import question3
    from puzzle_sim import modes

    assert modes.poker_algorithm is question3
    assert modes.run_poker_camera_mode.__kwdefaults__["session_fn"] is (
        question3.main
    )
    assert modes.dispatch_mode.__kwdefaults__["poker_session_fn"] is (
        question3.main
    )


def test_mode_three_passes_com9_and_five_second_ack_timeout_to_serial(tmp_path):
    from puzzle_sim.modes import run_poker_camera_mode

    serial_configs = []

    def session(
        *,
        camera_index,
        solution_callback,
        auto_solve_delay_seconds,
    ):
        assert auto_solve_delay_seconds == 5.0
        solution_callback(_poker_action_plan())

    exit_code = run_poker_camera_mode(
        RunConfig(
            PuzzleMode.POKER,
            source=InputSource.CAMERA,
            serial_port="COM9",
            ack_timeout=5.0,
        ),
        session_fn=session,
        write_plan_fn=lambda _solution, path: path,
        send_plan_fn=lambda _path, config: serial_configs.append(config),
        output_dir=tmp_path,
        output_fn=lambda _message: None,
    )

    assert exit_code == 0
    assert serial_configs[0].port == "COM9"
    assert serial_configs[0].ack_timeout == 5.0


def test_poker_action_plan_converts_to_serial_compatible_robot_coordinates():
    from puzzle_sim.modes import poker_action_plan_to_solution
    from puzzle_sim.plan_output import solution_plan_data

    data = solution_plan_data(
        poker_action_plan_to_solution(_poker_action_plan())
    )
    commands = load_motion_commands(data)

    assert len(commands) == 1
    assert commands[0].start_x == 24.7
    assert commands[0].start_y == 15.0
    assert commands[0].target_x == 9.7
    assert commands[0].target_y == 14.0
    assert commands[0].rotation_deg == 30.0


def test_poker_action_plan_preserves_transformed_pickup_place_point():
    from puzzle_sim.modes import poker_action_plan_to_solution
    from puzzle_sim.plan_output import solution_plan_data

    action_plan = _poker_action_plan()
    action_plan["actions"][0]["place_center_a4_cm"] = [19.5, 7.5]

    solution = poker_action_plan_to_solution(action_plan)
    placement = solution.placements[0]
    command = load_motion_commands(solution_plan_data(solution))[0]

    assert placement.target_center_cm == pytest.approx([9.7, 14.0])
    assert placement.robot_target_cm == pytest.approx([10.2, 13.5])
    assert (command.target_x, command.target_y) == pytest.approx(
        [10.2, 13.5]
    )


def test_poker_camera_writes_plan_before_using_existing_serial_sender(tmp_path):
    from puzzle_sim.modes import run_poker_camera_mode

    calls = []

    def session(
        *,
        camera_index,
        solution_callback,
        auto_solve_delay_seconds,
    ):
        assert auto_solve_delay_seconds == 5.0
        calls.append(("session", camera_index))
        solution_callback(_poker_action_plan())
        return 0

    exit_code = run_poker_camera_mode(
        RunConfig(
            PuzzleMode.POKER,
            source=InputSource.CAMERA,
            camera_index=3,
        ),
        session_fn=session,
        write_plan_fn=lambda solution, path: calls.append(("write", path))
        or path,
        send_plan_fn=lambda path, _config: calls.append(("send", path)),
        output_dir=tmp_path,
        output_fn=lambda _message: None,
    )

    plan_path = tmp_path / "piece_plan.json"
    assert exit_code == 0
    assert calls == [
        ("session", 3),
        ("write", plan_path),
        ("send", plan_path),
    ]


def test_poker_camera_no_serial_still_writes_plan(tmp_path):
    from puzzle_sim.modes import run_poker_camera_mode

    calls = []

    def session(
        *,
        camera_index,
        solution_callback,
        auto_solve_delay_seconds,
    ):
        assert auto_solve_delay_seconds == 5.0
        solution_callback(_poker_action_plan())
        return 0

    exit_code = run_poker_camera_mode(
        RunConfig(
            PuzzleMode.POKER,
            source=InputSource.CAMERA,
            no_serial=True,
        ),
        session_fn=session,
        write_plan_fn=lambda _solution, path: calls.append(("write", path))
        or path,
        send_plan_fn=lambda _path, _config: (_ for _ in ()).throw(
            AssertionError("--no-serial 不得发送")
        ),
        output_dir=tmp_path,
        output_fn=lambda _message: None,
    )

    assert exit_code == 0
    assert calls == [("write", tmp_path / "piece_plan.json")]


def test_camera_poker_dispatches_only_to_new_poker_algorithm():
    from puzzle_sim.modes import dispatch_mode

    calls = []

    exit_code = dispatch_mode(
        RunConfig(
            PuzzleMode.POKER,
            source=InputSource.CAMERA,
            camera_index=5,
            no_serial=True,
        ),
        full_session_fn=lambda **_kwargs: (_ for _ in ()).throw(
            AssertionError("模式三不得调用模式一、二的旧摄像头算法")
        ),
        poker_session_fn=lambda *,
        camera_index,
        solution_callback,
        auto_solve_delay_seconds: (
            calls.append(("poker", camera_index)),
            auto_solve_delay_seconds == 5.0
            or (_ for _ in ()).throw(
                AssertionError("模式三应等待 5 秒自动识别")
            ),
            solution_callback(_poker_action_plan()),
        )
        and 0,
        write_plan_fn=lambda _solution, path: path,
    )

    assert exit_code == 0
    assert calls == [("poker", 5)]


def test_mode_three_delivery_result_controls_automatic_retry(tmp_path):
    from puzzle_sim.modes import run_poker_camera_mode

    delivery_results = []
    send_attempts = 0

    def session(
        *,
        camera_index,
        solution_callback,
        auto_solve_delay_seconds,
    ):
        assert camera_index == 1
        assert auto_solve_delay_seconds == 5.0
        delivery_results.append(solution_callback(_poker_action_plan()))
        delivery_results.append(solution_callback(_poker_action_plan()))

    def send_plan(_path, _config):
        nonlocal send_attempts
        send_attempts += 1
        if send_attempts == 1:
            raise SerialTransportError("ACK 超时")

    exit_code = run_poker_camera_mode(
        RunConfig(PuzzleMode.POKER, source=InputSource.CAMERA),
        session_fn=session,
        write_plan_fn=lambda _solution, path: path,
        send_plan_fn=send_plan,
        output_dir=tmp_path,
        output_fn=lambda _message: None,
    )

    assert delivery_results == [False, True]
    assert exit_code == 0


def test_camera_modes_one_and_two_use_expected_automatic_solver(tmp_path):
    from puzzle_sim.modes import dispatch_mode

    expected_session_args = {
        PuzzleMode.SELF_PREPARED: ("auto", 5.0),
        PuzzleMode.ONSITE_WHITE: ("white", 5.0),
    }
    for mode, (solver_mode, auto_delay) in expected_session_args.items():
        calls = []

        def session(**kwargs):
            calls.append(kwargs)
            kwargs["solution_callback"](_reconstruction())

        exit_code = dispatch_mode(
            RunConfig(
                mode,
                source=InputSource.CAMERA,
                camera_index=4,
                no_serial=True,
            ),
            full_session_fn=session,
            poker_session_fn=lambda **_kwargs: (_ for _ in ()).throw(
                AssertionError("模式一、二不得调用扑克牌算法")
            ),
            write_plan_fn=lambda _solution, path: path,
        )

        assert exit_code == 0
        assert len(calls) == 1
        assert calls[0]["camera_index"] == 4
        assert calls[0]["solver_mode"] == solver_mode
        assert calls[0]["auto_solve_delay_seconds"] == auto_delay


def test_mode_one_runs_exact_auto_solver_and_immediately_delivers(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    calls = []
    config = RunConfig(
        PuzzleMode.SELF_PREPARED,
        source=InputSource.CAMERA,
        camera_index=1,
    )

    exit_code = run_full_camera_mode(
        config,
        session_fn=_successful_session(calls),
        write_plan_fn=lambda _solution, path: calls.append(("write", path))
        or path,
        send_plan_fn=lambda path, _config: calls.append(("send", path)),
        output_dir=tmp_path,
        output_fn=lambda message: calls.append(("output", message)),
    )

    assert exit_code == 0
    assert ("session", 1, "auto") in calls
    assert ("auto-delay", 5.0) in calls
    assert ("write", tmp_path / "piece_plan.json") in calls
    assert ("send", tmp_path / "piece_plan.json") in calls
    assert calls.index(("write", tmp_path / "piece_plan.json")) < calls.index(
        ("send", tmp_path / "piece_plan.json")
    )


def test_mode_one_delivery_result_controls_automatic_retry(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    delivery_results = []
    send_attempts = 0

    def session(
        *,
        camera_index,
        solver_mode,
        solution_callback,
        auto_solve_delay_seconds,
    ):
        assert camera_index == 1
        assert solver_mode == "auto"
        assert auto_solve_delay_seconds == 5.0
        delivery_results.append(solution_callback(_reconstruction()))
        delivery_results.append(solution_callback(_reconstruction()))

    def send_plan(_path, _config):
        nonlocal send_attempts
        send_attempts += 1
        if send_attempts == 1:
            raise SerialTransportError("ACK 超时")

    exit_code = run_full_camera_mode(
        RunConfig(PuzzleMode.SELF_PREPARED, source=InputSource.CAMERA),
        session_fn=session,
        write_plan_fn=lambda _solution, path: path,
        send_plan_fn=send_plan,
        output_dir=tmp_path,
        output_fn=lambda _message: None,
    )

    assert delivery_results == [False, True]
    assert exit_code == 0


def test_mode_two_retries_when_serial_is_unavailable(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    delivery_results = []
    send_attempts = 0

    def session(
        *,
        camera_index,
        solver_mode,
        solution_callback,
        auto_solve_delay_seconds,
    ):
        assert camera_index == 1
        assert solver_mode == "white"
        assert auto_solve_delay_seconds == 5.0
        delivery_results.append(solution_callback(_reconstruction()))
        delivery_results.append(solution_callback(_reconstruction()))

    def send_plan(_path, _config):
        nonlocal send_attempts
        send_attempts += 1
        if send_attempts == 1:
            raise SerialUnavailableError("串口设备不存在")

    exit_code = run_full_camera_mode(
        RunConfig(PuzzleMode.ONSITE_WHITE, source=InputSource.CAMERA),
        session_fn=session,
        write_plan_fn=lambda _solution, path: path,
        send_plan_fn=send_plan,
        output_dir=tmp_path,
        output_fn=lambda _message: None,
    )

    assert delivery_results == [False, True]
    assert exit_code == 0


def test_mode_two_scales_coordinates_but_mode_one_does_not(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    written = {}
    loader_calls = []

    def loader():
        loader_calls.append(True)
        return CoordinateScale(1.1, 0.9)

    for mode in (PuzzleMode.ONSITE_WHITE, PuzzleMode.SELF_PREPARED):
        run_full_camera_mode(
            RunConfig(mode, source=InputSource.CAMERA, no_serial=True),
            session_fn=_successful_session([]),
            write_plan_fn=lambda solution, path, mode=mode: written.setdefault(
                mode, solution
            ) or path,
            output_dir=tmp_path,
            output_fn=lambda _message: None,
            coordinate_scale_loader=loader,
        )

    assert written[PuzzleMode.ONSITE_WHITE].placements[0].start_center_cm == pytest.approx(
        [29.37, 17.1]
    )
    assert written[PuzzleMode.SELF_PREPARED].placements[0].start_center_cm == pytest.approx(
        [26.7, 19.0]
    )
    assert loader_calls == [True]


def test_mode_three_scales_pick_and_distinct_robot_target(tmp_path):
    from puzzle_sim.modes import run_poker_camera_mode

    written = []
    action_plan = _poker_action_plan()
    action_plan["actions"][0]["place_center_a4_cm"] = [19.5, 7.5]

    def session(**kwargs):
        kwargs["solution_callback"](action_plan)

    run_poker_camera_mode(
        RunConfig(PuzzleMode.POKER, source=InputSource.CAMERA, no_serial=True),
        session_fn=session,
        write_plan_fn=lambda solution, path: written.append(solution) or path,
        output_dir=tmp_path,
        output_fn=lambda _message: None,
        coordinate_scale_loader=lambda: CoordinateScale(1.1, 0.9),
    )

    placement = written[0].placements[0]
    assert placement.start_center_cm == pytest.approx([27.17, 13.5])
    assert placement.target_center_cm == pytest.approx([10.67, 12.6])
    assert placement.robot_target_cm == pytest.approx([11.22, 12.15])


def test_unknown_modes_select_new_algorithm_solver_modes(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    expected_modes = {
        PuzzleMode.ONSITE_WHITE: "white",
        PuzzleMode.POKER: "pattern",
    }
    for mode, expected_solver_mode in expected_modes.items():
        calls = []
        exit_code = run_full_camera_mode(
            RunConfig(mode, source=InputSource.CAMERA, no_serial=True),
            session_fn=_successful_session(calls),
            write_plan_fn=lambda _solution, path: path,
            send_plan_fn=lambda _path, _config: (_ for _ in ()).throw(
                AssertionError("--no-serial 不得发送")
            ),
            output_dir=tmp_path,
            output_fn=lambda _message: None,
        )
        assert exit_code == 0
        assert ("session", 1, expected_solver_mode) in calls
        expected_delay = (
            5.0 if mode is PuzzleMode.ONSITE_WHITE else None
        )
        assert ("auto-delay", expected_delay) in calls


def test_new_reconstruction_writes_serial_compatible_json(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    exit_code = run_full_camera_mode(
        RunConfig(
            PuzzleMode.ONSITE_WHITE,
            source=InputSource.CAMERA,
            no_serial=True,
        ),
        session_fn=_successful_session([]),
        output_dir=tmp_path,
        output_fn=lambda _message: None,
    )

    commands = load_motion_commands(tmp_path / "piece_plan.json")
    assert exit_code == 0
    assert len(commands) == 1
    assert commands[0].piece_id == 1
    assert commands[0].rotation_deg == -20.0


def test_unavailable_serial_keeps_successful_plan(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    output = []
    exit_code = run_full_camera_mode(
        RunConfig(PuzzleMode.POKER, source=InputSource.CAMERA),
        session_fn=_successful_session([]),
        write_plan_fn=lambda _solution, path: path,
        send_plan_fn=lambda _path, _config: (_ for _ in ()).throw(
            SerialUnavailableError("未找到串口")
        ),
        output_dir=tmp_path,
        output_fn=output.append,
    )

    assert exit_code == 0
    assert any("仅输出规划" in message for message in output)


def test_opened_serial_failure_is_reported_after_overlay_survives(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    output = []
    exit_code = run_full_camera_mode(
        RunConfig(PuzzleMode.POKER, source=InputSource.CAMERA),
        session_fn=_successful_session([]),
        write_plan_fn=lambda _solution, path: path,
        send_plan_fn=lambda _path, _config: (_ for _ in ()).throw(
            SerialTransportError("ACK 超时")
        ),
        output_dir=tmp_path,
        output_fn=output.append,
    )

    assert exit_code == 2
    assert any("串口发送失败" in message for message in output)


def test_conversion_failure_is_not_misreported_as_missing_p_key(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    output = []
    exit_code = run_full_camera_mode(
        RunConfig(PuzzleMode.SELF_PREPARED, source=InputSource.CAMERA),
        session_fn=_successful_session([]),
        write_plan_fn=lambda _solution, _path: (_ for _ in ()).throw(
            ValueError("目标中心必须与目标多边形质心一致")
        ),
        send_plan_fn=lambda _path, _config: None,
        output_dir=tmp_path,
        output_fn=output.append,
    )

    assert exit_code == 2
    assert any("规划转换或写入失败" in message for message in output)
    assert not any("未按 P" in message for message in output)


def test_quitting_without_p_solution_returns_nonzero(tmp_path):
    from puzzle_sim.modes import run_full_camera_mode

    output = []
    exit_code = run_full_camera_mode(
        RunConfig(PuzzleMode.POKER, source=InputSource.CAMERA),
        session_fn=lambda **_kwargs: None,
        write_plan_fn=lambda _solution, _path: (_ for _ in ()).throw(
            AssertionError("未按 P 不得写规划")
        ),
        send_plan_fn=lambda _path, _config: None,
        output_dir=Path(tmp_path),
        output_fn=output.append,
    )

    assert exit_code == 2
    assert any(
        "摄像头已正常运行" in message and "未按 P" in message
        for message in output
    )
