"""本地运行入口的跨机器兼容性回归测试。"""
from __future__ import annotations

import io
from pathlib import Path

import pytest

import inspect_outputs
import run
from puzzle_sim import demo_render, detect_demo, match_demo, plan_pieces


class ConfigurableTextStream:
    """模拟 Windows GBK 控制台，并记录 reconfigure 调用结果。"""

    def __init__(self) -> None:
        self.encoding = "gbk"
        self.errors = "strict"
        self.buffer = io.BytesIO()

    def reconfigure(self, *, encoding: str, errors: str) -> None:
        self.encoding = encoding
        self.errors = errors

    def write(self, text: str) -> int:
        self.buffer.write(text.encode(self.encoding, self.errors))
        return len(text)


def test_configure_text_stream_allows_unicode_status_symbols() -> None:
    """捕获回归：GBK 控制台未经配置时不能打印主流程的状态符号。"""
    stream = ConfigurableTextStream()
    with pytest.raises(UnicodeEncodeError):
        stream.write("✓")

    run._configure_text_stream(stream)

    assert stream.encoding == "utf-8"
    assert stream.errors == "replace"
    assert stream.write("✓") == 1
    assert stream.buffer.getvalue() == "✓".encode("utf-8")


def test_all_output_directories_are_repository_local() -> None:
    """捕获回归：辅助入口不得写入开发者旧机器的绝对路径。"""
    repository_output = Path(run.__file__).resolve().parent / "output"

    assert Path(run.OUTPUT_DIR).resolve() == repository_output
    assert Path(inspect_outputs.OUTPUT_DIR).resolve() == repository_output
    assert Path(plan_pieces.OUTPUT_DIR).resolve() == repository_output
    assert Path(demo_render.OUTPUT_DIR).resolve() == repository_output
    assert Path(detect_demo.OUTPUT_DIR).resolve() == repository_output
    assert Path(match_demo.OUTPUT_DIR).resolve() == repository_output
