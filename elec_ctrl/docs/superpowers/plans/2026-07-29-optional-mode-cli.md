# Optional Mode CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 允许用户只传 `--camera-index` 等辅助参数时仍进入模式菜单，并把这些参数保留到最终运行配置。

**Architecture:** 保持 `parse_run_config()` 为唯一的 `RunConfig` 构造入口。将 `--mode` 改为可选，并允许 `main()` 在菜单选定模式后通过 `selected_mode` 回填，再用原始命令行参数构造最终配置。

**Tech Stack:** Python 3.10+、argparse、pytest

## Global Constraints

- 未提供模式时不得默认选择任何模式。
- 显式 `--mode` 时不得显示交互菜单。
- `--camera-index`、`--no-serial`、输入源和串口参数必须完整保留。
- 旧式 `python run.py 7 poly` 行为保持不变。
- 未按 `P` 退出摄像头时应明确说明摄像头已运行但未执行求解。

---

### Task 1: 菜单回填模式并保留 CLI 参数

**Files:**
- Modify: `run.py`
- Modify: `puzzle_sim/modes.py`
- Test: `puzzle_sim/tests/test_cli_menu.py`
- Test: `puzzle_sim/tests/test_full_camera_modes.py`

**Interfaces:**
- Consumes: `select_mode(input_fn, output_fn) -> PuzzleMode | None`
- Produces: `parse_run_config(argv, *, selected_mode=None) -> RunConfig | None`
- Produces: `main()` 在命令行缺少模式时显示菜单，并把所选模式回填到原参数。

- [ ] **Step 1: 写失败测试**

```python
def test_camera_index_without_mode_opens_menu_and_preserves_options(monkeypatch):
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
```

```python
def test_explicit_mode_does_not_open_menu(monkeypatch):
    run_module = importlib.import_module("run")
    monkeypatch.setattr(run_module, "dispatch_mode", lambda _config: 2)

    exit_code = run_module.main(
        ["--mode", "poker", "--camera-index", "1"],
        input_fn=lambda _prompt: pytest.fail("显式模式不得打开菜单"),
        output_fn=lambda _message: None,
    )

    assert exit_code == 2
```

在 `test_quitting_without_p_solution_returns_nonzero()` 中收集输出并断言：

```python
assert any(
    "摄像头已正常运行" in message and "未按 P" in message
    for message in output
)
```

- [ ] **Step 2: 运行测试并确认 RED**

```powershell
python -m pytest puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_full_camera_modes.py -q
```

预期：`argparse` 因缺少 `--mode` 抛出 `SystemExit`，新提示断言失败。

- [ ] **Step 3: 最小实现**

```python
def parse_run_config(
    argv: Sequence[str],
    *,
    selected_mode: PuzzleMode | None = None,
) -> RunConfig | None:
    # 保留旧式参数分支。
    parser.add_argument("--mode", choices=[mode.value for mode in PuzzleMode])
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
```

`main()` 在 `config is None` 时调用菜单，再执行：

```python
config = parse_run_config(actual_argv, selected_mode=mode)
```

`run_full_camera_mode()` 在没有成功方案时输出：

```python
output_fn("摄像头已正常运行，但本次未按 P 执行矩形重构，因此未生成方案。")
```

- [ ] **Step 4: 运行聚焦测试并确认 GREEN**

```powershell
python -m pytest puzzle_sim\tests\test_cli_menu.py puzzle_sim\tests\test_full_camera_modes.py -q
```

预期：全部通过。

- [ ] **Step 5: 运行完整回归和 CLI 最小验证**

```powershell
python -m pytest puzzle_sim\tests -q
python run.py --camera-index 1 --help
```

预期：全部测试通过；帮助信息中 `--mode` 不再显示为必填参数。

- [ ] **Step 6: 提交**

```powershell
git add run.py puzzle_sim/modes.py puzzle_sim/tests/test_cli_menu.py puzzle_sim/tests/test_full_camera_modes.py
git commit -m "fix: preserve options when selecting mode interactively"
```
