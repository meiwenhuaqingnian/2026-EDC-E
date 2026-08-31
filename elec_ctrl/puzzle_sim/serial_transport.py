"""把拼图规划转换为 STM32 串口运动指令。"""
from __future__ import annotations

import json
import math
import time
from collections.abc import Mapping
from dataclasses import dataclass
from glob import glob
from pathlib import Path
from typing import Any, Callable, Iterable

from . import constants as C


class PlanValidationError(ValueError):
    """规划文件不满足串口发送前置条件。"""


class SerialTransportError(RuntimeError):
    """串口打开、发送或 STM32 确认失败。"""


class SerialUnavailableError(SerialTransportError):
    """串口依赖、设备发现或端口打开失败，尚未发送任何动作。"""


@dataclass(frozen=True)
class SerialConfig:
    """树莓派到 STM32 的串口参数。"""

    port: str | None = None
    baudrate: int = 230400
    read_timeout: float = 0.1
    ack_timeout: float = 5.0
    max_retries: int = 2


@dataclass(frozen=True)
class MotionCommand:
    """一块碎片对应的一条 STM32 运动指令。"""

    piece_id: int
    start_x: float
    start_y: float
    rotation_deg: float
    target_x: float
    target_y: float


def _load_plan_source(source: Path | Mapping[str, Any]) -> Mapping[str, Any]:
    if isinstance(source, Mapping):
        return source
    path = Path(source)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PlanValidationError(f"规划文件读取失败: {path}: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PlanValidationError(f"规划文件 JSON 格式错误: {exc}") from exc
    if not isinstance(data, Mapping):
        raise PlanValidationError("规划 JSON 顶层必须是对象")
    return data


def _finite_float(value: Any, label: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise PlanValidationError(f"{label} 必须是数值") from exc
    if not math.isfinite(result):
        raise PlanValidationError(f"{label} 必须是有限数")
    return result


def _center(piece: Mapping[str, Any], key: str, label: str) -> tuple[float, float]:
    try:
        center = piece[key]["center_cm"]
        if len(center) != 2:
            raise ValueError
        return (
            _finite_float(center[0], f"{label} x"),
            _finite_float(center[1], f"{label} y"),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise PlanValidationError(f"{label} center_cm 必须包含两个数") from exc


def load_motion_commands(
    source: Path | Mapping[str, Any],
) -> list[MotionCommand]:
    """读取并一次性验证全部规划，验证失败时不产生部分指令。"""
    plan = _load_plan_source(source)
    metadata = plan.get("coordinate_system")
    expected = {
        "origin": "A4 bottom-right",
        "x_axis": "up",
        "y_axis": "left",
    }
    if not isinstance(metadata, Mapping) or any(
        metadata.get(key) != value for key, value in expected.items()
    ):
        raise PlanValidationError("规划坐标系必须是 A4 bottom-right/up/left")

    pieces = plan.get("pieces")
    if not isinstance(pieces, list) or not 1 <= len(pieces) <= 4:
        raise PlanValidationError("规划碎片数必须在 1～4 之间")

    commands: list[MotionCommand] = []
    seen_ids: set[int] = set()
    for index, raw_piece in enumerate(pieces):
        if not isinstance(raw_piece, Mapping):
            raise PlanValidationError(f"碎片 {index} 必须是对象")
        piece_id = raw_piece.get("id")
        if not isinstance(piece_id, int) or isinstance(piece_id, bool):
            raise PlanValidationError(f"碎片 {index} 的 ID 必须是整数")
        if piece_id in seen_ids:
            raise PlanValidationError(f"碎片 ID 重复: {piece_id}")
        seen_ids.add(piece_id)

        start_x, start_y = _center(raw_piece, "start", f"碎片 {piece_id} 起点")
        target_x, target_y = _center(raw_piece, "end", f"碎片 {piece_id} 目标")
        try:
            rotation = _finite_float(
                raw_piece["rotation"]["delta_deg"],
                f"碎片 {piece_id} 旋转角",
            )
        except (KeyError, TypeError) as exc:
            raise PlanValidationError(
                f"碎片 {piece_id} 缺少 rotation.delta_deg"
            ) from exc

        if not (0.0 <= start_x <= C.A4_H_CM and 0.0 <= start_y <= C.A4_W_CM):
            raise PlanValidationError(
                f"碎片 {piece_id} 起点超出A4机械臂坐标范围"
            )
        if not (0.0 <= target_x <= C.A4_H_CM and 0.0 <= target_y <= C.A4_W_CM):
            raise PlanValidationError(
                f"碎片 {piece_id} 目标超出A4机械臂坐标范围"
            )
        if start_x <= C.A4_MID_Y:
            raise PlanValidationError(
                f"碎片 {piece_id} 起点不在散落碎片区: x={start_x}"
            )
        if not (
            C.ROBOT_TARGET_X_MIN_CM
            <= target_x
            <= C.ROBOT_TARGET_X_MAX_CM
        ):
            raise PlanValidationError(
                f"碎片 {piece_id} 目标放置点超出机械臂临时可达范围 "
                f"[{C.ROBOT_TARGET_X_MIN_CM}, {C.ROBOT_TARGET_X_MAX_CM}] cm: "
                f"x={target_x}"
            )

        commands.append(
            MotionCommand(
                piece_id=piece_id,
                start_x=start_x,
                start_y=start_y,
                rotation_deg=rotation,
                target_x=target_x,
                target_y=target_y,
            )
        )
    return commands


def encode_packet(command: MotionCommand, count: int) -> bytes:
    """编码 STM32 ASCII 协议，坐标由内部厘米转换为串口毫米。"""
    if not 1 <= count <= 4:
        raise ValueError("count 必须在 1～4 之间")
    values = (
        command.start_x * 10.0,
        command.start_y * 10.0,
        command.rotation_deg,
        command.target_x * 10.0,
        command.target_y * 10.0,
    )
    if not all(math.isfinite(value) for value in values):
        raise ValueError("运动指令必须全部为有限数")
    packet = ",".join(f"{value:.3f}" for value in values)
    return f"{packet},{count}\n".encode("ascii")


def find_serial_ports(
    glob_fn: Callable[[str], Iterable[str]] = glob,
    comports_fn: Callable[[], Iterable[Any]] | None = None,
) -> list[str]:
    """查找树莓派设备节点和 Windows COM 端口。"""
    usb = sorted(glob_fn("/dev/ttyUSB*"))
    acm = sorted(glob_fn("/dev/ttyACM*"))
    if comports_fn is None:
        try:
            from serial.tools.list_ports import comports
        except ImportError:
            windows = []
        else:
            comports_fn = comports
            windows = sorted(port.device for port in comports_fn())
    else:
        windows = sorted(port.device for port in comports_fn())
    return [*usb, *acm, *windows]


class SerialPlanSender:
    """逐条发送运动规划，并以 STM32 的 OK/ERROR 做流控。"""

    def __init__(
        self,
        config: SerialConfig,
        serial_factory: Callable[..., Any] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        port_finder: Callable[[], list[str]] = find_serial_ports,
    ):
        self.config = config
        self._serial_factory = serial_factory
        self._monotonic = monotonic
        self._port_finder = port_finder

    def _resolve_port(self) -> str:
        if self.config.port:
            return self.config.port
        ports = self._port_finder()
        if not ports:
            raise SerialUnavailableError(
                "未找到串口，请连接 STM32 或通过 --port 指定设备"
            )
        return ports[0]

    def _open(self):
        factory = self._serial_factory
        if factory is None:
            try:
                import serial
            except ImportError as exc:
                raise SerialUnavailableError(
                    "缺少 pyserial，请执行 pip install -r requirements.txt"
                ) from exc
            factory = serial.Serial
        try:
            return factory(
                port=self._resolve_port(),
                baudrate=self.config.baudrate,
                timeout=self.config.read_timeout,
            )
        except SerialUnavailableError:
            raise
        except Exception as exc:
            raise SerialUnavailableError(f"串口打开失败: {exc}") from exc

    def _wait_for_ack(self, connection: Any) -> bool:
        deadline = self._monotonic() + self.config.ack_timeout
        while self._monotonic() < deadline:
            raw = connection.readline()
            response = raw.decode("ascii", errors="ignore").strip().upper()
            if response == "OK":
                return True
            if response == "ERROR":
                return False
        return False

    def send_commands(self, commands: list[MotionCommand]) -> None:
        """发送全部指令；任意一条未确认时停止后续发送。"""
        if not commands:
            raise SerialTransportError("没有可发送的运动指令")
        if not 1 <= len(commands) <= 4:
            raise SerialTransportError("串口一次只允许发送 1～4 块碎片")
        if self.config.max_retries < 0:
            raise SerialTransportError("max_retries 不能小于 0")

        connection = self._open()
        try:
            count = len(commands)
            for command in commands:
                packet = encode_packet(command, count)
                last_error: Exception | None = None
                for _attempt in range(self.config.max_retries + 1):
                    try:
                        connection.write(packet)
                        connection.flush()
                        if self._wait_for_ack(connection):
                            break
                        last_error = SerialTransportError("未收到 OK")
                    except Exception as exc:
                        last_error = exc
                else:
                    detail = f": {last_error}" if last_error else ""
                    raise SerialTransportError(
                        f"碎片 {command.piece_id} 发送失败{detail}"
                    ) from last_error
        finally:
            connection.close()


def send_plan_file(path: Path, config: SerialConfig) -> None:
    """读取规划文件并通过串口同步发送。"""
    commands = load_motion_commands(path)
    SerialPlanSender(config).send_commands(commands)
