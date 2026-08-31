# 新拼图算法入口迁移 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 `python run.py` 使用新 `pick_Liu_nitian.py` 算法，同时保留旧算法文件、统一 JSON 输出和 STM32 串口发送。

**Architecture:** 新算法通过兼容参数和成功回调接入现有摄像头会话；独立桥接函数把新算法左上角毫米计划转换为现有右下角机械厘米计划。`puzzle_sim.modes` 只负责分发与交付，继续复用原有 JSON 和串口组件。

**Tech Stack:** Python 3.11、NumPy、OpenCV、pytest、现有 `puzzle_sim` 数据模型与串口协议。

## Global Constraints

- 保留 `矩形框界定版/pick_first.py`，但运行入口不得继续导入它。
- 新算法直接运行时维持无参数默认行为。
- JSON 坐标系保持 A4 右下角原点、x 向上、y 向左、厘米、逆时针为正。
- 不实际连接摄像头或 STM32；硬件边界使用依赖注入验证。
- 当前未完成 merge 在实现验证完成前不提交、不 push。

---

### Task 1: 解析 Git 冲突并锁定新桥接契约

**Files:**
- Modify index state: `矩形框界定版/pick_first.py`
- Create: `puzzle_sim/tests/test_new_solver_bridge.py`
- Modify: `puzzle_sim/full_solver_bridge.py`

**Interfaces:**
- Consumes: 新算法 `ReconstructionResult.plan`
- Produces: `reconstruction_to_plan(reconstruction) -> puzzle_sim.puzzle_solver.PuzzleSolution`

- [ ] **Step 1: 保留旧算法文件并标记冲突已解决**

Run:

```powershell
git add "矩形框界定版/pick_first.py"
git status --short
```

Expected: 不再出现 `UD`，旧文件显示为已保留。

- [ ] **Step 2: 写坐标与字段映射失败测试**

用包含两个 `piece_N` 条目的真实结构 `SimpleNamespace` 构造 reconstruction；
手算断言 `(u=20, v=30) mm -> (26.7, 19.0) cm`，角度 `+30 -> -30`，
并断言目标矩形与 piece ID。

- [ ] **Step 3: 运行测试确认 RED**

Run:

```powershell
python -m pytest puzzle_sim\tests\test_new_solver_bridge.py -q
```

Expected: FAIL，因为 `reconstruction_to_plan` 尚不存在。

- [ ] **Step 4: 最小实现桥接函数**

在 `full_solver_bridge.py` 中移除旧算法类型导入，增加：

```python
def reconstruction_to_plan(reconstruction) -> PuzzleSolution:
    ...
```

验证非空计划、合法且唯一的 `piece_N`、有限坐标和至少三个目标顶点；
以 `cv2.minAreaRect`/`cv2.boxPoints` 生成目标矩形；评分按 spec 的优先级读取。

- [ ] **Step 5: 运行桥接测试确认 GREEN**

Run:

```powershell
python -m pytest puzzle_sim\tests\test_new_solver_bridge.py -q
```

Expected: PASS。

### Task 2: 给新算法增加兼容会话接口

**Files:**
- Create: `puzzle_sim/tests/test_new_pick_runtime.py`
- Modify: `矩形框标定版_第一题和第二题/pick_Liu_nitian.py`

**Interfaces:**
- Consumes: `camera_index: int`, `solver_mode: str`, `solution_callback`
- Produces: 成功恢复后一次 `solution_callback(ReconstructionResult)`

- [ ] **Step 1: 写默认参数与回调辅助函数失败测试**

测试 `main.__defaults__` 对应摄像头常量、`"auto"` 和 `None`；为避免真实硬件，
把成功结果交付提取为：

```python
def deliver_reconstruction(result, callback) -> None:
    if callback is not None:
        callback(result)
```

断言 callback 恰好收到原对象一次，None 时无动作。

- [ ] **Step 2: 运行测试确认 RED**

Run:

```powershell
python -m pytest puzzle_sim\tests\test_new_pick_runtime.py -q
```

Expected: FAIL，因为兼容签名/交付函数不存在。

- [ ] **Step 3: 实现最小兼容接口**

增加 `Callable` 导入和 `deliver_reconstruction`；`main` 使用传入的
`camera_index` 打开摄像头。P 键使用 `solver_mode`，F/W/G 保持按键覆盖；
成功打印结果后调用交付函数。

- [ ] **Step 4: 运行测试确认 GREEN**

Run:

```powershell
python -m pytest puzzle_sim\tests\test_new_pick_runtime.py -q
```

Expected: PASS。

### Task 3: 切换模式入口并保持交付链路

**Files:**
- Modify: `puzzle_sim/modes.py`
- Modify: `puzzle_sim/tests/test_full_camera_modes.py`
- Modify: `puzzle_sim/tests/test_cli_menu.py`

**Interfaces:**
- Consumes: 新算法 `main` 和 `reconstruction_to_plan`
- Produces: `run_full_camera_mode` 的既有 JSON/串口行为

- [ ] **Step 1: 更新摄像头端到端失败测试**

测试 fake session 收到 `camera_index`、映射后的 solver mode 和 callback；
用新 `ReconstructionResult` 结构调用 callback，断言真实
`write_solution_plan` 写出可被 `load_motion_commands` 接受的 JSON。

- [ ] **Step 2: 运行针对性测试确认 RED**

Run:

```powershell
python -m pytest puzzle_sim\tests\test_full_camera_modes.py puzzle_sim\tests\test_cli_menu.py -q
```

Expected: 至少一个测试因仍导入旧入口或旧桥接器而失败。

- [ ] **Step 3: 切换生产入口**

`modes.py` 导入新算法模块；默认会话函数改为新 `main`；deliver 使用
`reconstruction_to_plan`；文档字符串去掉旧算法名称。保留全部串口异常分支。

- [ ] **Step 4: 运行针对性测试确认 GREEN**

Run:

```powershell
python -m pytest puzzle_sim\tests\test_new_solver_bridge.py puzzle_sim\tests\test_new_pick_runtime.py puzzle_sim\tests\test_full_camera_modes.py puzzle_sim\tests\test_cli_menu.py -q
```

Expected: PASS。

### Task 4: 迁移旧算法耦合测试并完整验证

**Files:**
- Delete: `puzzle_sim/tests/test_full_solver_bridge.py`
- Preserve: `矩形框界定版/pick_first.py`

**Interfaces:**
- Consumes: Tasks 1–3 的最终入口
- Produces: 无旧运行入口依赖且完整测试通过的工作树

- [ ] **Step 1: 搜索残留运行依赖**

Run:

```powershell
rg -n "矩形框界定版|pick_first" run.py puzzle_sim
```

Expected: 生产代码无旧算法 import；旧算法专项历史测试可保留，但不得影响主入口。

- [ ] **Step 2: 修正或移除被新桥接测试替代的旧桥接测试**

旧 `legacy_solution_to_plan` 若已无生产消费者则删除，同时删除只验证该函数的
测试；旧算法文件本身不删除。

- [ ] **Step 3: 运行完整测试**

Run:

```powershell
python -m pytest puzzle_sim\tests -q
```

Expected: 0 failed。

- [ ] **Step 4: 静态编译与 Git 状态复核**

Run:

```powershell
python -m compileall -q run.py puzzle_sim "矩形框标定版_第一题和第二题"
git diff --check
git status --short
```

Expected: 编译和 diff 检查退出码 0；无未合并路径；旧、新算法文件都存在。

- [ ] **Step 5: 复核不连接硬件的入口加载**

Run:

```powershell
python -c "import run; import puzzle_sim.modes; print(puzzle_sim.modes.pick_algorithm.__name__)"
```

Expected: 输出新算法模块全名，且不启动摄像头。
