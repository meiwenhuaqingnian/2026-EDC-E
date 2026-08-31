"""拼图装置三模式终端入口。

无参数时显示交互菜单；自动化运行推荐：
    python run.py --mode poker --seed 7 --cut poly

旧命令仍兼容：
    python run.py 7 poly
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable, Sequence

from puzzle_sim.app_config import InputSource, PuzzleMode, RunConfig, select_mode
from puzzle_sim.modes import dispatch_mode
from puzzle_sim.serial_transport import (
    PlanValidationError,
    SerialConfig,
    SerialTransportError,
    SerialUnavailableError,
    send_plan_file,
)


OUTPUT_DIR = Path(__file__).resolve().parent / "output"


def _configure_text_stream(stream) -> None:
    """尽可能把文本流切换为 UTF-8；不支持 reconfigure 时保持原样。"""
    reconfigure = getattr(stream, "reconfigure", None)
    if not callable(reconfigure):
        return
    try:
        reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError, ValueError):
        pass


def _configure_console_encoding() -> None:
    """配置标准输出/错误，使 Unicode 菜单不受系统代码页影响。"""
    _configure_text_stream(sys.stdout)
    _configure_text_stream(sys.stderr)


def parse_run_config(
    argv: Sequence[str],
    *,
    selected_mode: PuzzleMode | None = None,
) -> RunConfig | None:
    """解析参数；未指定模式时返回 None，菜单选择可通过 selected_mode 回填。"""
    args = list(argv)

    if args and args[0].isdigit():
        seed = int(args[0])
        cut_mode = args[1] if len(args) > 1 else "poly"
        if len(args) > 2:
            raise ValueError("旧命令最多接受 seed 和 cut 两个参数")
        return RunConfig(PuzzleMode.POKER, seed=seed, cut_mode=cut_mode)

    parser = argparse.ArgumentParser(description="拼图装置三模式运行入口")
    parser.add_argument(
        "--mode",
        choices=[mode.value for mode in PuzzleMode],
        help="self-prepared / onsite-white / poker",
    )
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--cut",
        dest="cut_mode",
        choices=("poly", "guillotine", "grid"),
        default="poly",
    )
    parser.add_argument(
        "--source",
        choices=[source.value for source in InputSource],
        default=InputSource.CAMERA.value,
        help="输入源：camera（默认，真实 USB 摄像头）或 simulation",
    )

    parser.add_argument(
        "--camera-index",
        type=int,
        default=2,
        help="USB 摄像头索引，当前设备默认为 1",
    )

    serial_policy = parser.add_mutually_exclusive_group()
    serial_policy.add_argument(
        "--send-serial",
        action="store_true",
        help="仿真规划成功后也通过串口发送给 STM32",
    )

    serial_policy.add_argument(
        "--no-serial",
        action="store_true",
        help="禁止连接 STM32，只在终端和 JSON 输出规划",
    )
    parser.add_argument(
        "--serial-port",
        default="/dev/ttyUSB0",
        help="串口设备，如 COM7 或 /dev/ttyUSB0；省略时自动查找",
    )
    parser.add_argument("--baudrate", type=int, default=230400)
    parser.add_argument("--ack-timeout", type=float, default=10.0)
    parser.add_argument("--serial-retries", type=int, default=2)
    parsed = parser.parse_args(args)
    mode = PuzzleMode(parsed.mode) if parsed.mode else selected_mode
    if mode is None:
        return None
    return RunConfig(
        mode=mode,
        seed=parsed.seed,
        cut_mode=parsed.cut_mode,
        source=InputSource(parsed.source),
        camera_index=parsed.camera_index,
        send_serial=parsed.send_serial,
        no_serial=parsed.no_serial,
        serial_port=parsed.serial_port,
        baudrate=parsed.baudrate,
        ack_timeout=parsed.ack_timeout,
        serial_retries=parsed.serial_retries,
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    send_plan_fn: Callable[[Path, SerialConfig], None] = send_plan_file,
) -> int:
    """解析配置、显示菜单并分发到选择的题目模式。"""
    _configure_console_encoding()
    actual_argv = sys.argv[1:] if argv is None else list(argv)
    try:
        config = parse_run_config(actual_argv)
    except ValueError as exc:
        output_fn(f"参数错误: {exc}")
        return 2

    if config is None:
        mode = select_mode(input_fn=input_fn, output_fn=output_fn)
        if mode is None:
            output_fn("已退出。")
            return 0
        config = parse_run_config(actual_argv, selected_mode=mode)
        if config is None:
            raise RuntimeError("菜单已选择模式，但运行配置未能构造")

    try:
        exit_code = dispatch_mode(config)
    except KeyboardInterrupt:
        output_fn("当前模式已停止。")
        return 130
    # 摄像头流程在每次按 P 求解成功后立即写 JSON 并发送，退出窗口时不可重复发送。
    if config.source is InputSource.CAMERA:
        return exit_code
    if exit_code != 0 or not config.send_serial:
        return exit_code

    serial_config = SerialConfig(
        port=config.serial_port,
        baudrate=config.baudrate,
        ack_timeout=config.ack_timeout,
        max_retries=config.serial_retries,
    )
    try:
        send_plan_fn(OUTPUT_DIR / "piece_plan.json", serial_config)
    except SerialUnavailableError as exc:
        output_fn(f"串口不可用，仅输出规划：{exc}")
        return 0
    except (PlanValidationError, SerialTransportError, OSError, ValueError) as exc:
        output_fn(f"串口发送失败: {exc}")
        return 2
    output_fn("STM32 已确认全部运动指令。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
