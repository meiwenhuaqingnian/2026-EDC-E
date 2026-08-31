"""不依赖 ROS，直接把拼图规划发送给 STM32。"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Callable, Sequence

from puzzle_sim.serial_transport import (
    PlanValidationError,
    SerialConfig,
    SerialPlanSender,
    SerialTransportError,
    encode_packet,
    load_motion_commands,
)


DEFAULT_PLAN = Path(__file__).resolve().parent / "output" / "piece_plan.json"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="通过串口发送拼图运动规划")
    parser.add_argument(
        "plan",
        nargs="?",
        type=Path,
        default=DEFAULT_PLAN,
        help="规划 JSON，默认 output/piece_plan.json",
    )
    parser.add_argument("--port", help="串口设备，如 COM7 或 /dev/ttyUSB0")
    parser.add_argument("--baudrate", type=int, default=230400)
    parser.add_argument("--ack-timeout", type=float, default=2.0)
    parser.add_argument("--serial-retries", type=int, default=2)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只校验并打印报文，不打开串口",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    output_fn: Callable[[str], None] = print,
    sender_factory: Callable[[SerialConfig], SerialPlanSender] = SerialPlanSender,
) -> int:
    args = _parser().parse_args(argv)
    try:
        commands = load_motion_commands(args.plan)
        if args.dry_run:
            count = len(commands)
            for command in commands:
                output_fn(encode_packet(command, count).decode("ascii").rstrip())
            return 0

        config = SerialConfig(
            port=args.port,
            baudrate=args.baudrate,
            ack_timeout=args.ack_timeout,
            max_retries=args.serial_retries,
        )
        sender_factory(config).send_commands(commands)
        output_fn(f"已发送并确认 {len(commands)} 条运动指令。")
        return 0
    except (PlanValidationError, SerialTransportError, OSError, ValueError) as exc:
        output_fn(f"发送失败: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
