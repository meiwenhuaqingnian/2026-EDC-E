#!/usr/bin/env python3
"""树莓派 1×4 矩阵键盘扫描与拼图模式启动入口。"""
from __future__ import annotations

import signal
import subprocess
import sys
import time
from collections.abc import Callable
from collections.abc import Sequence
from pathlib import Path
from typing import Any

try:
    import RPi.GPIO as _GPIO
except ImportError:
    _GPIO = None


KEY_TO_MODE = {
    "1": "self-prepared",
    "2": "onsite-white",
    "3": "poker",
}
MODE_KEYS = frozenset(KEY_TO_MODE)
STOP_KEY = "4"
INTERRUPT_TIMEOUT = 3.0
TERMINATE_TIMEOUT = 1.0


class ReadGpio:
    """扫描使用 BCM 编号的 1×4 矩阵键盘。"""

    ROW_PINS = (5,)
    COL_PINS = (12, 16, 20, 21)
    KEY_MAP = (("1", "2", "3", "4"),)

    def __init__(
        self,
        gpio_module: Any = None,
        *,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        gpio = _GPIO if gpio_module is None else gpio_module
        if gpio is None:
            raise RuntimeError(
                "未安装 RPi.GPIO；请在树莓派环境运行矩阵键盘入口"
            )
        self.gpio = gpio
        self.sleep = sleep_fn
        self._cleaned = False
        self.GPIO_init()

    def GPIO_init(self) -> None:
        """配置矩阵键盘行输出与列上拉输入。"""
        self.gpio.setmode(self.gpio.BCM)
        for pin in self.ROW_PINS:
            self.gpio.setup(pin, self.gpio.OUT)
            self.gpio.output(pin, self.gpio.HIGH)
        for pin in self.COL_PINS:
            self.gpio.setup(
                pin,
                self.gpio.IN,
                pull_up_down=self.gpio.PUD_UP,
            )

    def read_key(self) -> str | None:
        """扫描一次键盘；没有按键时返回 None。"""
        self.sleep(0.05)
        for row, row_pin in enumerate(self.ROW_PINS):
            self.gpio.output(row_pin, self.gpio.LOW)
            try:
                for col, col_pin in enumerate(self.COL_PINS):
                    if self.gpio.input(col_pin) != self.gpio.LOW:
                        continue
                    key = self.KEY_MAP[row][col]
                    while self.gpio.input(col_pin) == self.gpio.LOW:
                        self.sleep(0.01)
                    return key
            finally:
                self.gpio.output(row_pin, self.gpio.HIGH)
        return None

    def wait_key(self, valid_keys: set[str] | frozenset[str] | None = None) -> str:
        """阻塞到矩阵键盘产生允许的按键。"""
        while True:
            key = self.read_key()
            if key is not None and (
                valid_keys is None or key in valid_keys
            ):
                return key

    def cleanup(self) -> None:
        """释放 GPIO；重复调用不会重复清理。"""
        if self._cleaned:
            return
        self.gpio.cleanup()
        self._cleaned = True


def start_mode_process(
    argv: Sequence[str],
    *,
    popen_factory: Callable[[Sequence[str]], Any] = subprocess.Popen,
) -> Any:
    """使用当前 Python 环境启动独立的 run.py 模式进程。"""
    run_path = Path(__file__).resolve().with_name("run.py")
    return popen_factory([sys.executable, str(run_path), *argv])


def stop_mode_process(
    process: Any,
    *,
    interrupt_timeout: float = INTERRUPT_TIMEOUT,
    terminate_timeout: float = TERMINATE_TIMEOUT,
    output_fn: Callable[[str], None] = print,
) -> int:
    """中断模式进程；无响应时逐级强制结束。"""
    return_code = process.poll()
    if return_code is not None:
        return int(return_code)

    output_fn("收到按键 4，正在关闭当前模式。")
    process.send_signal(signal.SIGINT)
    try:
        return int(process.wait(timeout=interrupt_timeout))
    except subprocess.TimeoutExpired:
        output_fn("当前模式未及时退出，正在终止进程。")
        process.terminate()

    try:
        return int(process.wait(timeout=terminate_timeout))
    except subprocess.TimeoutExpired:
        output_fn("当前模式仍未退出，正在强制结束进程。")
        process.kill()
        return int(process.wait())


def monitor_mode_process(
    keypad: ReadGpio,
    process: Any,
    *,
    output_fn: Callable[[str], None] = print,
) -> int:
    """扫描运行期按键，按键 4 停止当前模式。"""
    while True:
        return_code = process.poll()
        if return_code is not None:
            return int(return_code)

        key = keypad.read_key()
        if key == STOP_KEY:
            return stop_mode_process(process, output_fn=output_fn)


def run_keypad_loop(
    keypad: ReadGpio,
    process_factory: Callable[[Sequence[str]], Any],
    passthrough_args: Sequence[str] = (),
    *,
    output_fn: Callable[[str], None] = print,
) -> int:
    """等待模式按键，并监控所启动的模式进程。"""
    while True:
        output_fn(
            "矩阵键盘：1=自备纯色，2=现场白色，3=扑克牌；"
            "模式运行时按 4 返回选择界面，Ctrl+C 退出启动器"
        )
        key = keypad.wait_key(MODE_KEYS)
        mode = KEY_TO_MODE[key]
        mode_argv = ["--mode", mode, *passthrough_args]
        output_fn(f"按键 {key}：启动模式 {mode}。")
        process = process_factory(mode_argv)
        try:
            exit_code = monitor_mode_process(
                keypad,
                process,
                output_fn=output_fn,
            )
        except KeyboardInterrupt:
            stop_mode_process(process, output_fn=output_fn)
            raise
        except Exception as exc:
            output_fn(f"模式 {mode} 运行异常：{exc}")
            continue
        if exit_code not in (0, 130):
            output_fn(
                f"模式 {mode} 已结束，返回码 {exit_code}；"
                "继续等待矩阵键盘输入。"
            )
        else:
            output_fn(f"模式 {mode} 已关闭，继续等待矩阵键盘输入。")


def main(
    argv: Sequence[str] | None = None,
    *,
    keypad_factory: Callable[[], ReadGpio] = ReadGpio,
    process_factory: Callable[[Sequence[str]], Any] | None = None,
    output_fn: Callable[[str], None] = print,
) -> int:
    """运行矩阵键盘启动器，并把其他参数透传给 run.py。"""
    passthrough_args = list(sys.argv[1:] if argv is None else argv)
    if any(
        arg == "--mode" or arg.startswith("--mode=")
        for arg in passthrough_args
    ):
        output_fn("请使用矩阵键盘选择模式，不要传入 --mode。")
        return 2

    if process_factory is None:
        process_factory = start_mode_process

    try:
        keypad = keypad_factory()
    except RuntimeError as exc:
        output_fn(f"矩阵键盘初始化失败：{exc}")
        return 2

    try:
        return run_keypad_loop(
            keypad,
            process_factory,
            passthrough_args,
            output_fn=output_fn,
        )
    except KeyboardInterrupt:
        output_fn("收到中断，退出矩阵键盘启动器。")
        return 0
    finally:
        keypad.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
