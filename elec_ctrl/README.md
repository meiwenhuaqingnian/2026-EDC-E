# 拼图装置仿真 (E题)

```text
python run.py --mode poker --camera-index 1 --serial-port COM9 --baudrate 230400 --ack-timeout 5
```
PLACEMENT_CLEARANCE_MM
UNKNOWN_WHITE_PIECE_OFFSET_MM = 2.5 wei 5mm

sudo usermod -aG dialout xin
 uv run -m serial.tools.list_ports -v

source .venv/bin/activate
uv run run.py

source .venv/bin/activate
uv run juzhenkey.py
uv run juzhenkey.py --camera-index 0 --serial-port /dev/ttyUSB0

2026 全国大学生电子设计竞赛 E 题《拼图装置》PC 端仿真。
完整流程: **纯代码生成随机扑克牌纹理 → 切成 4 片多边形碎片 →
散落到 A4 上半区 → CV 识别 → 模板匹配 → 输出每片的
起点中心 / 旋转角 / 终点中心**。

牌面尺寸采用**标准扑克牌**规格: **宽 6.3cm × 高 9.0cm** (竖向,
真牌 6.3×8.8cm,长边 +2mm 以满足题目"长边≥9cm"约束;
比例 0.70 vs 真牌 0.716,肉眼几乎无差)。

---

## 🚀 一键运行 (最简单)

### 真实摄像头识别与拼图

在 `puzzle-repro` Conda 环境中启动：

```powershell
conda activate puzzle-repro
python pick.py
```

当前默认摄像头编号为 `1`。画面会持续标定并识别碎片：

- `C`：重新点击并保存 A4 标定区域四角；
- `P`：锁定当前帧的有效碎片，执行一次矩形拼图求解；
- `D`：输出当前检测到的中心和顶点；
- `Q` / `Esc`：退出并释放摄像头。

按 P 成功后会叠加绿色目标矩形、各碎片目标轮廓和旋转角，并输出：

```text
碎片ID | 起点中心 (cm) | 旋转角 | 终点中心 (cm)
```

这一摄像头入口以标定区域左下角为原点，x 向右、y 向上，单位为厘米。
正角表示逆时针，负角表示顺时针。求解失败时会打印具体原因并继续预览；
移动碎片后可再次按 P 重新求解。

### 三模式终端菜单

不传参数时进入交互菜单：

```powershell
python run.py
```

```text
拼图装置
├─ 1. 自备纯色固定碎片
├─ 2. 现场白色未知碎片
└─ 3. 白底扑克牌碎片
```

三个菜单模式默认均进入真实摄像头流程。模式 1 固定模板优先，模板不匹配时
回退到未知矩形通用求解；模式 2、3直接根据现场轮廓搜索矩形拼接。真实流程
不会使用仿真 `target_pose`。

### 树莓派矩阵键盘选择模式

`juzhenkey.py` 同时支持 Raspberry Pi 4 和 Raspberry Pi 5，但两代板卡需要
安装不同的 GPIO 驱动。先确认型号：

```bash
cat /proc/device-tree/model
echo
```

#### Raspberry Pi 4

Pi 4 使用 `RPi.GPIO`：

```bash
uv remove rpi-lgpio 2>/dev/null || true
uv add RPi.GPIO
uv run python -c "import RPi.GPIO as GPIO; print(GPIO.VERSION)"
```

#### Raspberry Pi 5

Pi 5 使用兼容 `RPi.GPIO` 接口的 `rpi-lgpio`，不要安装旧版
`RPi.GPIO`：

```bash
uv remove RPi.GPIO 2>/dev/null || true
uv add rpi-lgpio
uv run python -c "import RPi.GPIO as GPIO; print(GPIO.VERSION)"
```

`RPi.GPIO` 和 `rpi-lgpio` 都提供 `RPi.GPIO` 导入路径，不能同时安装。
`uv add` 会更新当前设备上的 `pyproject.toml` 和 `uv.lock`；这是按树莓派型号
人工选择驱动时的预期行为。

#### 矩阵键盘接线

当前只使用四个功能按键，按 `1×4` 矩阵连接。程序使用 BCM 编号，不是物理
针脚编号；Pi 4 和 Pi 5 的接线相同：

| 键盘端 | BCM 编号 | 40 针接口物理针脚 |
|---|---:|---:|
| 公共行 R1 | GPIO5 | 29 |
| 按键 1 列 C1 | GPIO12 | 32 |
| 按键 2 列 C2 | GPIO16 | 36 |
| 按键 3 列 C3 | GPIO20 | 38 |
| 按键 4 列 C4 | GPIO21 | 40 |

使用四个独立按钮时，把每个按钮的一端共同连接到 GPIO5，另一端分别连接四个
列引脚：

```text
GPIO5（物理针脚 29）
   │
   ├── 按键 1 ── GPIO12（物理针脚 32）
   ├── 按键 2 ── GPIO16（物理针脚 36）
   ├── 按键 3 ── GPIO20（物理针脚 38）
   └── 按键 4 ── GPIO21（物理针脚 40）
```

这是无源按键矩阵，不连接 5V、3.3V 或 GND。GPIO5 是扫描输出，四个列引脚
使用程序配置的内部上拉输入。接线前应关闭树莓派电源。

连接键盘后启动：

```bash
uv run juzhenkey.py
```

需要覆盖默认摄像头或串口时：

```bash
uv run juzhenkey.py \
uv run juzhenkey.py \
  --camera-index 0 \
  --serial-port /dev/ttyUSB0 \
  --baudrate 230400
```

按键 `1` 启动自备纯色模式，`2` 启动现场白色模式，`3` 启动扑克牌模式。
任一模式运行时按 `4` 会关闭当前摄像头模式并返回按键选择，此后仍可再次按
`1/2/3`；未运行模式时按 `4` 不会退出启动器。需要退出整个启动器时，在终端按
`Ctrl+C`。摄像头索引和串口参数会原样传给 `run.py`，不要再传 `--mode`，
模式必须由矩阵键盘选择。

模式 `1` 启动后无需再操作电脑键盘：程序等待摄像头稳定 `5` 秒，然后自动执行
原来由 `P` 键触发的矩形恢复和串口发送。矩形恢复、规划写入、串口连接或 STM32
确认任一环节失败时，程序每隔 `1` 秒重新尝试；收到 STM32 成功确认后停止自动
重试，摄像头窗口继续显示。此时仍可按矩阵键盘 `4` 关闭当前模式并返回选择界面。

模式 `3` 同样无需再按电脑键盘 `R` 或空格：启动 `5` 秒后自动执行扑克牌识别、
矩形恢复、规划和串口发送；任一环节失败时每隔 `1` 秒重新执行，收到 STM32
成功确认后停止自动重试。电脑键盘 `Q/Esc` 和矩阵键盘 `4` 都能退出当前模式，
其中矩阵键盘 `4` 会返回模式选择界面。模式 `2` 保持原有触发方式。

### 真实 USB 摄像头

先激活本项目固定使用的 Conda 环境：

```powershell
conda activate puzzle-repro
python run.py --mode self-prepared --camera-index 1
```

当前 Windows 设备默认摄像头索引为 `1`。实时窗口中按 `C` 点击 A4 纸四角重新
标定，按 `P` 立即冻结当前识别轮廓并运行完整矩形重构，按 `Q` 或 `Esc` 退出。
`T` 显示/隐藏目标方案，`D` 重印识别与规划，`A` 切换面积阈值框。标定结果保存
在仓库根目录的 `a4_corners.json`。

摄像头输出统一使用 A4 纸左下角为原点、x 向右、y 向上、单位 cm。每次按 `P`
成功后会立即在终端显示起点/旋转角/终点、覆盖写入
`output/piece_plan.json`，并尝试发送 STM32；无需再按空格确认，窗口会继续预览。
完整说明见
[`docs/真实USB摄像头接入指南.md`](docs/真实USB摄像头接入指南.md)。

### 方式 A · 双击 (Windows)

先按下方“环境安装”创建环境，然后直接双击 **`run.bat`**。
脚本会优先使用当前 venv/Conda 环境，并在 Python 或依赖不可用时显示修复命令。

### 方式 B · 命令行

推荐的非交互命令：

```powershell
cd D:\\Documents\\code\\python\\2026-EI
python run.py --mode poker --seed 7 --cut poly
```

模式标识为 `self-prepared`、`onsite-white` 和 `poker`。为兼容已有脚本，
旧式命令仍可使用，并自动映射为扑克牌模式：

```powershell
python run.py 7
python run.py 7 poly
```

### 环境安装

要求 Python **3.10+**，推荐 Python 3.11。Conda 负责 Python 和环境隔离，
项目依赖统一由 `requirements.txt` 管理。不要复用 `base` 或已有复杂环境。

```powershell
cd D:\Documents\code\python\2026-EI
conda create -n puzzle-repro python=3.11 pip -y
conda activate puzzle-repro
python -m pip install -r requirements.txt
python -c "import sys; print(sys.executable)"
python -m pip --version
python run.py 7 poly
```

其中 `sys.executable` 和 pip 路径都应位于 `envs\puzzle-repro`。

`run.py` 会自动把标准输出切换为 UTF-8，避免中文 Windows 的 GBK
控制台因 `✓` 等状态符号触发 `UnicodeEncodeError`。

完整的安装验证、环境迁移、删除重建和故障排查见
[Conda 环境配置指南](docs/Conda环境配置指南.md)。

### 树莓派直接串口发送（无需 ROS）

安装依赖后，可先校验规划和查看将要发送的报文，不会打开串口：

```bash
python send_piece_plan.py output/piece_plan.json --dry-run
```

确认后直接发送到 STM32：

```bash
python send_piece_plan.py output/piece_plan.json --port /dev/ttyUSB0
```

三个真实摄像头模式规划成功后会自动尝试连接 STM32 并逐条发送。未连接串口时
自动降级为仅输出终端和 JSON；调试时可明确禁止串口：

```powershell
python run.py --mode poker --no-serial
```

报文沿用已验证格式 `x1,y1,th,x2,y2,a\n`，其中 `a` 是本批碎片数量。
树莓派收到 STM32 的 `OK` 后才发送下一块；失败只重试当前块。详细接线、权限、
ACK 和标定说明见
[树莓派直接串口通信指南](docs/树莓派直接串口通信指南.md)。

离线仿真必须显式指定输入源，默认不会发送串口：

```powershell
python run.py --mode poker --source simulation --seed 7 --cut poly
```

### 自测

```powershell
cd D:\Documents\code\python\2026-EI
python -m pytest puzzle_sim\tests -q
python verify_no_overlap.py --seeds 30 --cuts poly,guillotine,grid --width 6.3 --height 9.0 --no-viz
```

---

## 📂 你要看的所有东西 (运行后输出到 `output/`)

**当前产物** (每次 `run.py` 都会刷新):

| 文件                          | 内容             | 看什么                                                                  |
| ----------------------------- | ---------------- | ----------------------------------------------------------------------- |
| **`01_scene.png`**    | 原始俯拍图       | A4 纸上 4 片碎片散落在上半区, 下半区有目标矩形虚线框                    |
| **`02_detected.png`** | CV 检测结果      | 每片被红框描边 + 编号#0~#3 + 中心红点                                   |
| **`03_plan.png`**     | 起点→终点规划图 | 每片一种颜色: 上半区实心圆 = 起点, 下半区空心圆 = 终点, 箭头 = 移动路径 |
| **`piece_plan.json`** | 机器可读规划数据 | 每片`start.center_cm` / `rotation.delta_deg` / `end.center_cm`    |
| **`run_report.txt`**  | 文本报告         | 种子、坐标、旋转角、拟合精度、合规自检                                  |

> ℹ️ `output/` 里若出现 `audit_summary.png` / `scene_demo.png` / `piece_plan.png`
> 等带序号以外的文件,是旧版调试脚本(`inspect_outputs.py` 等)留下的,
> 可直接删除,不影响 `run.py` 运行。

### `piece_plan.json` 字段含义

```json
{
  "id": 0,
  "start":    { "center_cm": [14.073, 19.693], "theta_deg": 153.01 },
  "rotation": { "delta_deg": -153.01, "direction": "negative" },
  "end":      { "center_cm": [8.714, 8.000], "theta_deg": 0.0 }
}
```

### 坐标系

- 原点: **A4 纸左下角**
- x 向右, y 向上, 单位 **cm**
- 散落碎片区 `y > 14.85`，目标拼图区 `y < 14.85`

---

## 🧪 鲁棒性

修复后实测 **30 个随机种子全部成功**, 最大拟合误差 **0.237 cm**
(题目合格线 2.0cm, 内部目标 0.3cm)。

---

## 🛠 项目结构

```
puzzle_sim/
├── run.py                  ★ 一键入口 (主流程)
├── run.bat                 ★ Windows 双击启动
├── README.md
├── output/                 ★ 所有产物 (运行后生成)
├── inspect_outputs.py         调试脚本 (离线分析输出图, 可选)
├── verify_no_overlap.py       调试脚本 (校验散落无重叠, 可选)
└── puzzle_sim/
    ├── constants.py        A4/碎片/容差等物理常量
    ├── texture.py          纯代码合成扑克牌牌面 (PIL)
    ├── cutter.py           切割成多边形 (poly/guillotine/grid)
    ├── geometry.py         Piece/Polygon/Scene 数据模型
    ├── overlap.py          SAT 凸多边形相交判定
    ├── scatter.py          随机散落 + 俯拍渲染
    ├── detector.py         CV 检测 (背景分割 + 轮廓)
    ├── plan_pieces.py      ★ 模板匹配 + 位姿求解 (主力)
    ├── match.py            ⚠️ 旧锚边枚举求解器 (已弃用, 调用会触发 DeprecationWarning)
    ├── match_demo.py       旧版端到端 demo (已修复但不再推荐)
    └── tests/test_overlap.py   overlap 模块单元测试 (19 个, 全通过)
```

### 核心流程 (5 步)

```
① texture.make_card_face()        生成扑克牌纹理
        ↓
② cutter.make_target_rect()       切成 4 片多边形 (真值 target_pose 已知)
        ↓
③ scatter.scatter_pieces()        散落到 A4 上半区 (SAT 防重叠)
        ↓
④ detector.extract_pieces()       CV 识别散落碎片 (多边形 + 中心 + 角度)
        ↓
⑤ plan_pieces._match_detected_to_targets()
                                   SVD 刚体拟合 + 4! 全局最小代价匹配
                                   → 每片起点中心/旋转角/终点中心
```

---

## 📝 本次修复记录 (2026-07-29)

| 问题                               | 修复                                                 |
| ---------------------------------- | ---------------------------------------------------- |
| 🔴 检测器丢片 (~15% seed 失败)     | cutter 加最小面积下限 5cm²; detector 阈值 4.0→2.5  |
| 🔴 match.py 锚边枚举在矩形场景退化 | 顶部加 DeprecationWarning, 统一到 plan_pieces        |
| 🟡 match_demo.py 导入损坏          | 修复 make_card_face 重复导入                         |
| 🟡 detector 易被分界线干扰         | 上半区采样留 2px 安全带                              |
| 🟢 缺少一键入口                    | 新增`run.py` + `run.bat`, 5 步流程集中可视化输出 |
| 🟢 牌面尺寸改为标准扑克牌          | 新增 `C.CARD_WIDTH_CM=6.3` / `C.CARD_HEIGHT_CM=9.0`, 替换全部硬编码 9×9/9×11 |


python run.py --mode poker --camera-index 1 --serial-port COM9 --baudrate 230400 --ack-timeout 5
