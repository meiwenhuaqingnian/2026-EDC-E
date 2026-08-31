"""拼图应用的模式、运行配置和终端菜单。"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable


class PuzzleMode(str, Enum):
    """题目规定的三种独立运行模式。"""

    SELF_PREPARED = "self-prepared"
    ONSITE_WHITE = "onsite-white"
    POKER = "poker"


class InputSource(str, Enum):
    """碎片观测来自仿真场景或真实摄像头。"""

    SIMULATION = "simulation"
    CAMERA = "camera"


@dataclass(frozen=True)
class RunConfig:
    """一次菜单或命令行运行所需的最小公共配置。"""

    mode: PuzzleMode
    seed: int = 7
    cut_mode: str = "poly"
    source: InputSource = InputSource.SIMULATION
    camera_index: int = 1
    send_serial: bool = False
    no_serial: bool = False
    serial_port: str | None = None
    baudrate: int = 230400
    ack_timeout: float = 2.0
    serial_retries: int = 2
    target_center_cm: tuple[float, float] = (7.425, 10.5)

    def __post_init__(self) -> None:
        if self.cut_mode not in {"poly", "guillotine", "grid"}:
            raise ValueError(
                "cut_mode 必须是 poly、guillotine 或 grid，"
                f"实际为 {self.cut_mode!r}"
            )
        if self.camera_index < 0:
            raise ValueError("camera_index 不能为负数")
        if self.baudrate <= 0:
            raise ValueError("baudrate 必须大于 0")
        if self.ack_timeout <= 0:
            raise ValueError("ack_timeout 必须大于 0")
        if self.serial_retries < 0:
            raise ValueError("serial_retries 不能为负数")
        if self.send_serial and self.no_serial:
            raise ValueError("send_serial 与 no_serial 不能同时启用")
        target_x, target_y = self.target_center_cm
        if not 0.0 <= target_x < 14.85:
            raise ValueError("target_center_cm 的 x 必须位于机械臂目标拼图区")
        if not 0.0 <= target_y <= 21.0:
            raise ValueError("target_center_cm 的 y 必须位于 A4 内部")


_CHOICE_TO_MODE = {
    "1": PuzzleMode.SELF_PREPARED,
    "2": PuzzleMode.ONSITE_WHITE,
    "3": PuzzleMode.POKER,
}


def select_mode(
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> PuzzleMode | None:
    """显示三模式菜单，返回选择的模式；输入 q 时返回 None。"""
    while True:
        output_fn(
            "\n拼图装置\n"
            "├─ 1. 自备纯色固定碎片\n"
            "├─ 2. 现场白色未知碎片\n"
            "└─ 3. 白底扑克牌碎片\n"
            "   q. 退出"
        )
        choice = input_fn("请选择模式 [1/2/3/q]: ").strip().lower()
        if choice in {"q", "quit", "exit"}:
            return None
        mode = _CHOICE_TO_MODE.get(choice)
        if mode is not None:
            return mode
        output_fn("输入无效，请输入 1、2、3 或 q。")
