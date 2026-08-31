# 可选模式 CLI 设计

## 问题

`run.py` 只在完全无参数时显示模式菜单。一旦提供
`--camera-index 1` 等辅助参数，`argparse` 又强制要求 `--mode`，导致合法的
“先配置摄像头、再从菜单选模式”用法失败。

摄像头日志已经证明索引 1 能正常打开。退出窗口前未按 `P` 时出现的
“本次未生成方案”表示没有触发求解，不表示摄像头打开失败。

## 目标行为

- `python run.py`：显示模式菜单，使用全部默认参数。
- `python run.py --camera-index 1`：显示模式菜单，并把索引 1 传入所选模式。
- `python run.py --camera-index 1 --no-serial`：显示菜单，同时保留禁用串口设置。
- `python run.py --mode poker --camera-index 1`：不显示菜单，直接运行模式 3。
- 不提供模式时不得擅自默认某个模式。
- 未按 `P` 就退出时明确说明摄像头已运行、但未执行求解。

## 实现

`parse_run_config()` 将 `--mode` 改为可选，并新增仅供菜单回填的
`selected_mode` 参数。若命令行和菜单均未提供模式，返回 `None`；菜单选定后，
用相同参数再次构造 `RunConfig`，因此摄像头、输入源和串口选项不会丢失。

旧式 `python run.py 7 poly` 保持不变。

## 验证

先添加失败测试，覆盖带 `--camera-index` 进入菜单且参数不丢失，以及显式
`--mode` 不弹菜单。实现后运行 `test_cli_menu.py` 和全部 `puzzle_sim/tests`。
