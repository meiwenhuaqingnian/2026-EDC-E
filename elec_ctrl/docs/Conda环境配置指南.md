# Conda 环境配置指南

本文面向 Windows PowerShell 用户。推荐让 **Conda 管理 Python 版本和环境隔离**，
再在该环境中使用 pip 安装仓库唯一的 Python 依赖清单 `requirements.txt`。

## 1. 环境要求

- Anaconda 或 Miniconda；
- Python 3.10+，推荐 Python 3.11；
- 环境名统一使用 `puzzle-repro`；
- 在仓库根目录执行命令；
- 不要复用 `base` 或已有的深度学习环境。

Miniconda 体积更小，适合只为本项目创建独立环境；已经安装 Anaconda 时无需重复
安装。本文不要求修改系统全局 Python。

## 2. 检查 Conda

打开 PowerShell：

```powershell
conda --version
conda info --base
```

两条命令都应成功，并显示 Conda 版本和安装目录。若提示找不到 `conda`，请从
“Anaconda Prompt”执行：

```powershell
conda init powershell
```

关闭所有 PowerShell 窗口并重新打开，再次运行 `conda --version`。如果公司策略
禁止 PowerShell 加载配置脚本，可以直接使用 Anaconda Prompt 完成后续步骤。

## 3. 创建并激活独立环境

进入仓库：

```powershell
cd D:\Documents\code\python\2026-EI
```

创建 Python 3.11 环境：

```powershell
conda create -n puzzle-repro python=3.11 pip -y
conda activate puzzle-repro
```

成功激活后，提示符通常以 `(puzzle-repro)` 开头。进一步检查：

```powershell
conda info --envs
$env:CONDA_PREFIX
python --version
where.exe python
python -m pip --version
```

验收要点：

- `python --version` 显示 `3.11.x`；
- `$env:CONDA_PREFIX` 末尾为 `envs\puzzle-repro`；
- `where.exe python` 的第一项位于该环境中；
- pip 输出路径也位于 `puzzle-repro`，而不是 `base`、WindowsApps 或其他环境。

始终使用 `python -m pip`，可确保 pip 与当前 Python 属于同一环境。

## 4. 安装项目依赖

确保当前目录包含 `requirements.txt`：

```powershell
Test-Path .\requirements.txt
```

升级 pip 并安装依赖：

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

当前依赖包括：

- `numpy>=1.24`
- `opencv-python>=4.8`
- `Pillow>=10.0`
- `pytest>=8.0`
- `matplotlib>=3.7`

不要再用 Conda 重复安装另一套 NumPy/OpenCV。混合安装同一个二进制包可能导致
版本覆盖或 DLL 冲突。

本仓库开发和摄像头运行统一使用 `puzzle-repro`，不要直接调用 WindowsApps 中的
占位 `python.exe`，也不要使用 `base` 环境。可用下面的命令确认：

```powershell
conda activate puzzle-repro
python -c "import sys; print(sys.executable)"
```

输出路径应包含 `envs\puzzle-repro\python.exe`。

## 5. 验证安装

检查解释器和库版本：

```powershell
python -c "import sys; print(sys.executable); print(sys.version)"
python -c "import numpy, cv2, PIL, pytest, matplotlib; print('numpy', numpy.__version__); print('opencv', cv2.__version__); print('Pillow', PIL.__version__); print('pytest', pytest.__version__); print('matplotlib', matplotlib.__version__)"
python -m pip check
```

`pip check` 应输出：

```text
No broken requirements found.
```

如果共享环境中出现与本项目无关的 `transformers`、`omegaconf` 等冲突，不要在
原环境继续修补；删除并重建 `puzzle-repro` 通常更快、更可靠。

## 6. 运行项目

固定种子运行主流程：

```powershell
python run.py 7 poly
```

测试三种切割方式：

```powershell
python run.py 7 poly
python run.py 7 guillotine
python run.py 7 grid
```

Windows 也可在环境激活后执行：

```powershell
.\run.bat 7 poly
```

运行成功后应在 `output/` 中生成：

- `01_scene.png`
- `02_detected.png`
- `03_plan.png`
- `piece_plan.json`
- `run_report.txt`

## 7. 测试和鲁棒性审计

运行全部单元测试：

```powershell
python -m pytest puzzle_sim\tests -q
```

运行 30 个种子、3 种切割模式的摆放审计：

```powershell
python verify_no_overlap.py --seeds 30 --cuts poly,guillotine,grid --width 6.3 --height 9.0 --no-viz
```

预期测试零失败，审计汇总为 90 个场景全部通过。若算法代码发生变化，还应检查
`output/piece_plan.json` 中 `piece_count` 为 4，且 `pose_fit_rms_cm` 未明显恶化。

## 8. 日常环境管理

### 激活和退出

```powershell
conda activate puzzle-repro
conda deactivate
```

每次新开终端都需要重新激活。

### 按 requirements 更新

```powershell
conda activate puzzle-repro
python -m pip install --upgrade -r requirements.txt
python -m pip check
python -m pytest puzzle_sim\tests -q
```

升级依赖后必须重新测试，不要只看安装命令是否成功。

### 查看实际安装版本

```powershell
conda list
python -m pip list
```

### 保存诊断快照

项目复现仍以 `requirements.txt` 为准。需要记录某台机器的精确状态时，可额外导出：

```powershell
conda list --explicit > conda-explicit-win-64.txt
python -m pip freeze > pip-freeze.txt
```

`conda-explicit-win-64.txt` 与平台相关，`pip-freeze.txt` 也可能包含临时依赖；
它们适合排错和归档，不应替代仓库中的 `requirements.txt`。

### 迁移到另一台机器

在新机器复制或克隆仓库后重新创建环境：

```powershell
cd <仓库目录>
conda create -n puzzle-repro python=3.11 pip -y
conda activate puzzle-repro
python -m pip install -r requirements.txt
python -m pytest puzzle_sim\tests -q
```

不要直接复制整个 Conda 环境目录；其中可能包含旧机器的绝对路径和本地 DLL 引用。

### 删除和干净重建

```powershell
conda deactivate
conda remove -n puzzle-repro --all -y
conda create -n puzzle-repro python=3.11 pip -y
conda activate puzzle-repro
python -m pip install -r requirements.txt
```

该操作会永久删除 `puzzle-repro` 环境，但不会删除仓库代码或 `output/`。

## 9. 常见问题排查

### `conda activate puzzle-repro` 无效

先确认环境存在：

```powershell
conda info --envs
```

若环境存在但 PowerShell 未初始化：

```powershell
conda init powershell
```

关闭并重新打开终端。不要只在旧窗口重复执行 `activate`。

### `python` 命中 Windows Store

典型错误路径是：

```text
C:\Users\<用户名>\AppData\Local\Microsoft\WindowsApps\python.exe
```

检查解析顺序：

```powershell
Get-Command python -All
where.exe python
$env:CONDA_PREFIX
```

先执行 `conda activate puzzle-repro`。激活后第一项应为
`...\envs\puzzle-repro\python.exe`。也可以绕过 PATH 直接运行：

```powershell
conda run -n puzzle-repro python --version
conda run -n puzzle-repro python run.py 7 poly
```

### `ModuleNotFoundError: No module named 'cv2'`

OpenCV 的安装包名是 `opencv-python`，导入名是 `cv2`：

```powershell
conda activate puzzle-repro
python -m pip install -r requirements.txt
python -c "import cv2; print(cv2.__version__)"
```

如果安装命令和导入命令使用了不同 Python，优先修复环境激活和路径，不要反复安装。

### NumPy 导入崩溃或出现 DLL/MinGW 警告

先确认解释器和 NumPy 来自同一独立环境：

```powershell
python -c "import sys; print(sys.executable)"
python -m pip show numpy
```

若问题发生在旧 `base` 或共享环境，不要覆盖修复。按第 8 节删除并重建
`puzzle-repro`。干净环境仍失败时再收集：

```powershell
conda list
python -m pip list
python -m pip check
```

### 中文或 `✓` 显示乱码

`run.py` 和 `run.bat` 已配置 UTF-8。仍乱码时可在当前 PowerShell 临时设置：

```powershell
chcp 65001
$env:PYTHONUTF8 = "1"
python run.py 7 poly
```

不要依靠更换随机种子解决编码错误。

### 安装速度慢或下载失败

先重试单个命令并观察完整错误。若使用代理或镜像，应在 Conda/pip 层统一配置，
不要下载来源不明的 `.whl` 或复制其他环境的 `site-packages`。

## 10. 最终验收清单

- [ ] `conda activate puzzle-repro` 后提示符显示环境名；
- [ ] `python --version` 为 3.10+，推荐 3.11；
- [ ] `sys.executable` 位于 `puzzle-repro`；
- [ ] `python -m pip check` 无依赖冲突；
- [ ] `python run.py 7 poly` 退出码为 0；
- [ ] `output/` 中 5 个主产物均已生成；
- [ ] pytest 全部通过；
- [ ] 90 场景审计全部通过。

