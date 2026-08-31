# 本地运行兼容性修复设计

## 目标

让仓库在 Windows 本地环境中可重复运行，并在环境或依赖不满足时给出明确、可操作的错误信息。此次修改不改变拼图生成、检测、匹配和规划算法。

## 已确认的根因

1. 当前系统的 `python` 命令首先命中 Windows Store 的失效占位程序，`run.bat` 无法可靠启动解释器。
2. `run.py` 在 GBK 控制台打印 `✓` 时会触发 `UnicodeEncodeError`。
3. `inspect_outputs.py` 与 `puzzle_sim/plan_pieces.py` 使用旧机器上的绝对输出路径。
4. 仓库缺少依赖清单，README 中测试路径仍引用旧目录。

## 方案

### Python 主入口

在 `run.py` 启动阶段配置标准输出和标准错误：

- Windows 下优先调用 `reconfigure(encoding="utf-8", errors="replace")`。
- 不支持 `reconfigure` 的输出流保持原样。
- 该行为封装为可单元测试的小函数。

这样直接执行 `python run.py` 时不再依赖调用者预设 `PYTHONUTF8=1`。

### Windows 启动脚本

`run.bat` 按下列顺序寻找解释器：

1. 当前已激活 Conda/venv 环境中的 `python`；
2. `py -3.11` 或其他可用的 Python Launcher 解释器；
3. PATH 中可正常执行的 `python`。

启动前检查 `numpy`、`cv2` 和 `PIL`。依赖缺失时显示创建环境和安装依赖的命令并返回非零状态，而不是继续进入难以理解的导入错误。批处理脚本设置 UTF-8 代码页和 `PYTHONUTF8=1` 作为第二层防护。

### 路径可移植性

所有输出目录都由当前脚本的 `__file__` 推导为仓库根目录下的 `output/`。不再依赖盘符、用户名或旧工作目录。

### 依赖与文档

新增 `requirements.txt`，列出：

- `numpy`
- `opencv-python`
- `Pillow`
- `pytest`
- `matplotlib`

README 改为从仓库根目录执行，说明推荐 Python 3.10–3.12、Conda/venv 安装方式、固定种子运行、测试和审计命令。

## 错误处理

- 找不到 Python：`run.bat` 显示安装 Python 3.11 或创建 Conda 环境的命令。
- 缺少依赖：显示 `python -m pip install -r requirements.txt`。
- Python 本身无法启动：在进入项目代码前失败并返回非零退出码。
- 算法运行失败：保留 `run.py` 现有堆栈和可读错误信息。

## 测试与验收

采用测试先行：

1. 新增测试，证明 GBK 风格输出流经过配置后可以输出 Unicode 状态符号。
2. 新增测试，证明主入口和辅助入口的输出目录均位于仓库内。
3. 在修改生产代码前运行并观察测试因缺少行为而失败。
4. 实施最小修改后运行全部单元测试。

最终验收命令：

```powershell
python -m pytest puzzle_sim\tests -q
python run.py 7 poly
python run.py 7 guillotine
python run.py 7 grid
python verify_no_overlap.py --seeds 30 --cuts poly,guillotine,grid --width 6.3 --height 9.0 --no-viz
```

验收标准：

- 测试零失败；
- 三种模式均生成 4 片规划和全部输出文件；
- 固定种子 `7` 的最大拟合误差低于内部目标 `0.3 cm`；
- 90 个审计场景无重叠、无越界、无生成错误；
- 仓库源码中不再存在 `D:\26电赛\puzzle_sim` 硬编码路径。

## 非目标

- 不修改视觉检测或模板匹配算法。
- 不增加 GUI 或安装器。
- 不修改输出 JSON 格式。
- 不要求用户永久更改系统区域或控制台设置。
