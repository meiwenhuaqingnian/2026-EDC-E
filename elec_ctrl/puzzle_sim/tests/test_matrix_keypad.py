from __future__ import annotations

from pathlib import Path
import signal
import subprocess
import sys

import juzhenkey
import pytest


class FakeGpio:
    BCM = "BCM"
    OUT = "OUT"
    IN = "IN"
    HIGH = 1
    LOW = 0
    PUD_UP = "PUD_UP"

    def __init__(self) -> None:
        self.mode = None
        self.setups = []
        self.outputs = {}
        self.cleanup_calls = 0
        self.pressed_position = None
        self._press_observed = False

    def setmode(self, mode) -> None:
        self.mode = mode

    def setup(self, pin, direction, pull_up_down=None) -> None:
        self.setups.append((pin, direction, pull_up_down))

    def output(self, pin, level) -> None:
        self.outputs[pin] = level

    def input(self, pin):
        if self.pressed_position is None:
            return self.HIGH
        row_pin, col_pin = self.pressed_position
        if (
            self.outputs.get(row_pin) == self.LOW
            and pin == col_pin
            and not self._press_observed
        ):
            self._press_observed = True
            return self.LOW
        return self.HIGH

    def cleanup(self) -> None:
        self.cleanup_calls += 1


class ScriptedKeypad:
    def __init__(self, keys) -> None:
        self.keys = iter(keys)
        self.cleanup_calls = 0

    def _next_key(self):
        value = next(self.keys)
        if isinstance(value, BaseException):
            raise value
        return value

    def wait_key(self, valid_keys=None) -> str:
        while True:
            value = self._next_key()
            if valid_keys is None or value in valid_keys:
                return value

    def read_key(self):
        return self._next_key()

    def cleanup(self) -> None:
        self.cleanup_calls += 1


class FakeProcess:
    def __init__(self, poll_results=(None,), wait_results=(0,)) -> None:
        self.poll_results = list(poll_results)
        self.wait_results = list(wait_results)
        self.returncode = None
        self.signals = []
        self.terminate_calls = 0
        self.kill_calls = 0
        self.wait_timeouts = []

    def poll(self):
        if self.poll_results:
            result = self.poll_results.pop(0)
            if result is not None:
                self.returncode = result
            return result
        return self.returncode

    def send_signal(self, value) -> None:
        self.signals.append(value)

    def wait(self, timeout=None):
        self.wait_timeouts.append(timeout)
        result = self.wait_results.pop(0)
        if isinstance(result, BaseException):
            raise result
        self.returncode = result
        return result

    def terminate(self) -> None:
        self.terminate_calls += 1

    def kill(self) -> None:
        self.kill_calls += 1


@pytest.mark.parametrize(
    ("col_pin", "expected_key"),
    [(12, "1"), (16, "2"), (20, "3"), (21, "4")],
)
def test_one_by_four_scanner_maps_each_column(
    col_pin: int,
    expected_key: str,
) -> None:
    gpio = FakeGpio()
    keypad = juzhenkey.ReadGpio(gpio, sleep_fn=lambda _seconds: None)
    gpio.pressed_position = (5, col_pin)

    assert keypad.ROW_PINS == (5,)
    assert keypad.COL_PINS == (12, 16, 20, 21)
    assert gpio.mode == gpio.BCM
    assert keypad.read_key() == expected_key
    assert [
        setup for setup in gpio.setups if setup[1] == gpio.OUT
    ] == [(5, gpio.OUT, None)]
    assert gpio.outputs[5] == gpio.HIGH


def test_wait_key_ignores_no_key_and_keys_outside_allowed_set() -> None:
    keypad = juzhenkey.ReadGpio(FakeGpio(), sleep_fn=lambda _seconds: None)
    keys = iter((None, "5", "2"))
    keypad.read_key = lambda: next(keys)

    assert keypad.wait_key({"1", "2", "3", "4"}) == "2"


def test_cleanup_releases_gpio_only_once() -> None:
    gpio = FakeGpio()
    keypad = juzhenkey.ReadGpio(gpio, sleep_fn=lambda _seconds: None)

    keypad.cleanup()
    keypad.cleanup()

    assert gpio.cleanup_calls == 1


def test_start_mode_process_uses_current_python_and_absolute_run_path() -> None:
    commands = []
    process = FakeProcess()

    created = juzhenkey.start_mode_process(
        ["--mode", "self-prepared", "--camera-index", "0"],
        popen_factory=lambda command: commands.append(command) or process,
    )

    assert created is process
    assert commands == [
        [
            sys.executable,
            str(Path(juzhenkey.__file__).resolve().with_name("run.py")),
            "--mode",
            "self-prepared",
            "--camera-index",
            "0",
        ]
    ]


def test_active_key_four_sends_sigint_and_returns_to_selection() -> None:
    keypad = ScriptedKeypad(["4"])
    process = FakeProcess(poll_results=(None,), wait_results=(130,))

    exit_code = juzhenkey.monitor_mode_process(
        keypad,
        process,
        output_fn=lambda _message: None,
    )

    assert exit_code == 130
    assert process.signals == [signal.SIGINT]
    assert process.terminate_calls == 0
    assert process.kill_calls == 0


def test_stop_escalates_from_sigint_to_terminate_to_kill() -> None:
    process = FakeProcess(
        wait_results=(
            subprocess.TimeoutExpired("run.py", 3.0),
            subprocess.TimeoutExpired("run.py", 1.0),
            -9,
        )
    )

    exit_code = juzhenkey.stop_mode_process(
        process,
        output_fn=lambda _message: None,
    )

    assert exit_code == -9
    assert process.signals == [signal.SIGINT]
    assert process.terminate_calls == 1
    assert process.kill_calls == 1
    assert process.wait_timeouts == [3.0, 1.0, None]


def test_active_mode_ignores_other_mode_keys_until_four() -> None:
    keypad = ScriptedKeypad(["1", "2", "3", "4"])
    process = FakeProcess(
        poll_results=(None, None, None, None),
        wait_results=(130,),
    )

    juzhenkey.monitor_mode_process(
        keypad,
        process,
        output_fn=lambda _message: None,
    )

    assert process.signals == [signal.SIGINT]


def test_launcher_stops_first_mode_then_can_start_second_mode() -> None:
    keypad = ScriptedKeypad(
        ["1", "4", "2", KeyboardInterrupt()]
    )
    processes = [
        FakeProcess(poll_results=(None,), wait_results=(130,)),
        FakeProcess(poll_results=(0,)),
    ]
    calls = []

    def process_factory(argv):
        calls.append(list(argv))
        return processes.pop(0)

    with pytest.raises(KeyboardInterrupt):
        juzhenkey.run_keypad_loop(
            keypad,
            process_factory,
            ["--camera-index", "0"],
            output_fn=lambda _message: None,
        )

    assert calls == [
        ["--mode", "self-prepared", "--camera-index", "0"],
        ["--mode", "onsite-white", "--camera-index", "0"],
    ]


def test_main_cleans_up_once_on_keyboard_interrupt() -> None:
    keypad = ScriptedKeypad([KeyboardInterrupt()])

    exit_code = juzhenkey.main(
        [],
        keypad_factory=lambda: keypad,
        process_factory=lambda _argv: pytest.fail("不得启动模式"),
        output_fn=lambda _message: None,
    )

    assert exit_code == 0
    assert keypad.cleanup_calls == 1


def test_main_rejects_command_line_mode_before_initializing_gpio() -> None:
    initialized = []
    outputs = []

    exit_code = juzhenkey.main(
        ["--mode=poker"],
        keypad_factory=lambda: initialized.append(True),
        process_factory=lambda _argv: FakeProcess(),
        output_fn=outputs.append,
    )

    assert exit_code == 2
    assert initialized == []
    assert any("矩阵键盘选择" in line for line in outputs)
