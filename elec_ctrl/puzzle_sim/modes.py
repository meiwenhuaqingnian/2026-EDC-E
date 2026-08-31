"""三种题目模式的运行入口和分发。"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import numpy as np

from poker_puzzle import question3 as poker_algorithm

from . import constants as C
from .app_config import InputSource, PuzzleMode, RunConfig
from .coordinate_scale import load_coordinate_scale, scale_solution_coordinates
from .full_solver_bridge import (
    attach_final_solution_overlay,
    reconstruction_to_plan,
)
from .plan_output import format_solution_table, write_solution_plan
from .poker_mode import run_poker
from .puzzle_solver import (
    PiecePlacement,
    PuzzleSolution,
    PuzzleSolveError,
    polygon_centroid,
)
from .serial_transport import (
    PlanValidationError,
    SerialConfig,
    SerialTransportError,
    SerialUnavailableError,
    send_plan_file,
)
from 矩形框界定版 import pick_liu_nitian as pick_algorithm


OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output"


def run_self_prepared(config: RunConfig) -> int:
    """固定模板模式入口；模板配置接入前拒绝生成规划。"""
    print(
        "\n[模式 1] 自备纯色固定碎片\n"
        "尚未配置固定碎片模板。下一步需要提供目标矩形尺寸、目标区域和"
        "每片顶点坐标；当前不会生成虚假规划。"
    )
    return 2


def run_onsite_white(config: RunConfig) -> int:
    """现场未知白色碎片入口；未知求解器接入前拒绝使用仿真真值。"""
    print(
        "\n[模式 2] 现场白色未知碎片\n"
        "未知拼图求解器尚未实现。该模式必须根据现场轮廓搜索拼接关系，"
        "禁止读取仿真的 target_pose 作为答案。"
    )
    return 2


def _serial_config(config: RunConfig) -> SerialConfig:
    return SerialConfig(
        port=config.serial_port,
        baudrate=config.baudrate,
        ack_timeout=config.ack_timeout,
        max_retries=config.serial_retries,
    )


def run_full_camera_mode(
    config: RunConfig,
    *,
    session_fn=pick_algorithm.main,
    write_plan_fn=write_solution_plan,
    send_plan_fn=send_plan_file,
    output_dir: Path = OUTPUT_DIR,
    output_fn=print,
    coordinate_scale_loader=load_coordinate_scale,
) -> int:
    """运行新算法，并在每次恢复成功后立即交付统一规划。"""
    solver_mode = {
        PuzzleMode.SELF_PREPARED: "auto",
        PuzzleMode.ONSITE_WHITE: "white",
        PuzzleMode.POKER: "pattern",
    }[config.mode]
    state = {
        "solution_count": 0,
        "delivery_failed": False,
    }
    plan_path = Path(output_dir) / "piece_plan.json"

    def deliver(reconstruction) -> bool:
        try:
            solution = reconstruction_to_plan(reconstruction)
            coordinate_scale = None
            if config.mode is PuzzleMode.ONSITE_WHITE:
                coordinate_scale = coordinate_scale_loader()
                solution = scale_solution_coordinates(
                    solution,
                    coordinate_scale,
                )

            # 把真正写入 JSON、发送给 STM32 的最终方案挂回恢复结果。
            # 摄像头叠加、D 键输出和保存图片均读取同一份数据。
            attach_final_solution_overlay(
                reconstruction,
                solution,
                coordinate_scale=coordinate_scale,
            )
            write_plan_fn(solution, plan_path)
            state["solution_count"] += 1
            output_fn(
                "\n统一厘米规划：\n"
                f"{format_solution_table(solution)}\n"
                f"规划文件：{plan_path}"
            )
            if config.no_serial:
                state["delivery_failed"] = False
                output_fn("已启用 --no-serial，仅输出规划。")
                return True
            try:
                send_plan_fn(plan_path, _serial_config(config))
            except SerialUnavailableError as exc:
                output_fn(f"串口不可用，仅输出规划：{exc}")
                if config.mode in {
                    PuzzleMode.SELF_PREPARED,
                    PuzzleMode.ONSITE_WHITE,
                }:
                    state["delivery_failed"] = True
                    return False
                return True
            except (
                PlanValidationError,
                SerialTransportError,
                OSError,
                ValueError,
            ) as exc:
                state["delivery_failed"] = True
                output_fn(f"串口发送失败，已停止后续指令：{exc}")
                return False
            else:
                state["delivery_failed"] = False
                output_fn("STM32 已确认全部运动指令。")
                return True
        except (
            PuzzleSolveError,
            PlanValidationError,
            OSError,
            ValueError,
        ) as exc:
            state["delivery_failed"] = True
            output_fn(f"规划转换或写入失败：{exc}")
            return False

    try:
        session_kwargs = dict(
            camera_index=config.camera_index,
            solver_mode=solver_mode,
            solution_callback=deliver,
        )
        if config.mode in {
            PuzzleMode.SELF_PREPARED,
            PuzzleMode.ONSITE_WHITE,
        }:
            session_kwargs["auto_solve_delay_seconds"] = 5.0
        session_fn(**session_kwargs)
    except RuntimeError as exc:
        output_fn(f"真实摄像头运行失败：{exc}")
        return 2

    if state["solution_count"] == 0:
        if state["delivery_failed"]:
            output_fn(
                "已执行矩形重构，但规划转换、写入或发送失败，因此未生成可用方案。"
            )
        else:
            output_fn(
                "摄像头已正常运行，但本次未按 P 执行矩形重构，因此未生成方案。"
            )
        return 2
    return 2 if state["delivery_failed"] else 0


def run_poker_camera_mode(
    config: RunConfig,
    *,
    session_fn=poker_algorithm.main,
    write_plan_fn=write_solution_plan,
    send_plan_fn=send_plan_file,
    output_dir: Path = OUTPUT_DIR,
    output_fn=print,
    coordinate_scale_loader=load_coordinate_scale,
) -> int:
    """运行模式三算法，并复用统一规划与串口交付链路。"""
    state = {"solution_count": 0, "delivery_failed": False}
    plan_path = Path(output_dir) / "piece_plan.json"

    def deliver(action_plan: Mapping) -> bool:
        try:
            solution = poker_action_plan_to_solution(action_plan)
            solution = scale_solution_coordinates(
                solution,
                coordinate_scale_loader(),
            )
            write_plan_fn(solution, plan_path)
            state["solution_count"] += 1
            output_fn(
                "\n统一厘米规划：\n"
                f"{format_solution_table(solution)}\n"
                f"规划文件：{plan_path}"
            )
            if config.no_serial:
                state["delivery_failed"] = False
                output_fn("已启用 --no-serial，仅输出规划。")
                return True
            try:
                send_plan_fn(plan_path, _serial_config(config))
            except SerialUnavailableError as exc:
                state["delivery_failed"] = True
                output_fn(f"串口不可用，将继续自动重试：{exc}")
                return False
            except (
                PlanValidationError,
                SerialTransportError,
                OSError,
                ValueError,
            ) as exc:
                state["delivery_failed"] = True
                output_fn(f"串口发送失败，将继续自动重试：{exc}")
                return False
            else:
                state["delivery_failed"] = False
                output_fn("STM32 已确认全部运动指令。")
                return True
        except (
            PuzzleSolveError,
            PlanValidationError,
            OSError,
            ValueError,
        ) as exc:
            state["delivery_failed"] = True
            output_fn(f"规划转换或写入失败：{exc}")
            return False

    try:
        session_fn(
            camera_index=config.camera_index,
            solution_callback=deliver,
            auto_solve_delay_seconds=5.0,
        )
    except RuntimeError as exc:
        output_fn(f"扑克牌摄像头运行失败：{exc}")
        return 2
    if state["solution_count"] == 0:
        if state["delivery_failed"]:
            output_fn("扑克牌拼接完成，但未生成可用的串口规划。")
        else:
            output_fn("摄像头已正常运行，但本次未执行扑克牌拼接。")
        return 2
    return 2 if state["delivery_failed"] else 0


def _top_left_to_bottom_right(points) -> np.ndarray:
    source = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if not np.all(np.isfinite(source)):
        raise ValueError("扑克牌动作规划坐标必须是有限数值")
    converted = np.empty_like(source)
    converted[:, 0] = C.A4_H_CM - source[:, 0]
    converted[:, 1] = C.A4_W_CM - source[:, 1]
    return converted


def poker_action_plan_to_solution(action_plan: Mapping) -> PuzzleSolution:
    """把模式三左上角动作规划转换为统一的右下角机械臂规划。"""
    if not action_plan.get("quality_passed", False):
        raise ValueError("未通过质量检查的扑克牌方案禁止下发")
    actions = action_plan.get("actions")
    if not isinstance(actions, list) or not 1 <= len(actions) <= 4:
        raise ValueError("扑克牌动作规划必须包含 1～4 块碎片")

    placements = []
    target_polygons = []
    for action in actions:
        if not isinstance(action, Mapping):
            raise ValueError("扑克牌动作必须是对象")
        piece_id = action.get("piece")
        if not isinstance(piece_id, int) or isinstance(piece_id, bool):
            raise ValueError("扑克牌碎片 ID 必须是整数")
        target_vertices = _top_left_to_bottom_right(
            action["target_vertices_a4_cm"]
        )
        target_polygons.append(target_vertices)
        placements.append(
            PiecePlacement(
                piece_id=piece_id,
                start_center_cm=_top_left_to_bottom_right(
                    [action["pick_center_a4_cm"]]
                )[0],
                rotation_deg=float(action["rotation_delta_deg_ccw"]),
                target_center_cm=polygon_centroid(target_vertices),
                target_vertices_cm=target_vertices,
                robot_target_cm=_top_left_to_bottom_right(
                    [action["place_center_a4_cm"]]
                )[0],
            )
        )

    merged = np.vstack(target_polygons)
    minimum = merged.min(axis=0)
    maximum = merged.max(axis=0)
    rectangle_vertices = np.asarray(
        [
            [minimum[0], minimum[1]],
            [maximum[0], minimum[1]],
            [maximum[0], maximum[1]],
            [minimum[0], maximum[1]],
        ],
        dtype=np.float64,
    )
    return PuzzleSolution(
        placements=tuple(placements),
        rectangle_vertices_cm=rectangle_vertices,
        score=float(action_plan.get("assembly_score", 0.0)),
        mode="poker",
    )


def dispatch_mode(
    config: RunConfig,
    *,
    write_plan_fn=write_solution_plan,
    full_session_fn=pick_algorithm.main,
    poker_session_fn=poker_algorithm.main,
    send_plan_fn=send_plan_file,
) -> int:
    """把运行配置分发到对应且互不混淆的模式实现。"""
    if config.source is InputSource.CAMERA:
        if config.mode is PuzzleMode.POKER:
            return run_poker_camera_mode(
                config,
                session_fn=poker_session_fn,
                write_plan_fn=write_plan_fn,
                send_plan_fn=send_plan_fn,
            )
        return run_full_camera_mode(
            config,
            session_fn=full_session_fn,
            write_plan_fn=write_plan_fn,
            send_plan_fn=send_plan_fn,
        )
    if config.mode is PuzzleMode.SELF_PREPARED:
        return run_self_prepared(config)
    if config.mode is PuzzleMode.ONSITE_WHITE:
        return run_onsite_white(config)
    if config.mode is PuzzleMode.POKER:
        return run_poker(config)
    raise ValueError(f"不支持的拼图模式: {config.mode!r}")