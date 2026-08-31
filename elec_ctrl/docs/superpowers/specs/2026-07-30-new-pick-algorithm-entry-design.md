# 新拼图算法入口迁移设计

## 目标

运行 `python run.py` 时使用
`矩形框标定版_第一题和第二题/pick_Liu_nitian.py` 的识别与矩形恢复算法，
同时保留现有统一 JSON 规划输出和 STM32 串口发送链路。

旧文件 `矩形框界定版/pick_first.py` 继续保留在仓库中作为第一版算法，
但不再被运行入口或桥接层导入。

## 当前差异

现有运行链路依赖旧算法的三个接口：

- `main(camera_index=..., solver_mode=..., solution_callback=...)`
- 求解成功后通过 `solution_callback` 立即交付结果
- `full_solver_bridge` 把旧 `PuzzleSolution` 转为统一厘米规划

新算法当前只有无参数 `main()`，并生成 `ReconstructionResult`。其 `plan`
使用 A4 左上角为原点的毫米坐标，角度以顺时针为正；现有统一规划使用
A4 右下角为原点、x 向上、y 向左的厘米坐标，并以逆时针为正。

## 方案

### 新算法运行接口

为新算法 `main` 增加可选参数：

```python
main(
    camera_index: int = CAMERA_INDEX,
    solver_mode: str = "auto",
    solution_callback: Callable[[ReconstructionResult], None] | None = None,
) -> None
```

直接运行新脚本时保持原默认行为。`run.py` 经 `puzzle_sim.modes` 调用时传入
命令行摄像头编号、题目对应的求解模式和交付回调。

按 P 时采用传入的 `solver_mode`；F/W/G 仍以用户按键选择为准。任一恢复按键
成功产生 `ReconstructionResult` 后，立即调用一次 `solution_callback`。
回调异常不应被伪装成算法求解失败，应向上抛出并由现有运行链路报告。

### 结果桥接

桥接层提供 `reconstruction_to_plan`，只负责数据模型和坐标边界转换，不重新
求解。对毫米点 `(u, v)` 使用：

```text
robot_x_cm = (297 - v) / 10
robot_y_cm = (210 - u) / 10
```

字段映射：

- `piece_id`：从 `piece_N` 提取整数 N；
- `start_center_cm`：转换 `pick_mm`；
- `target_center_cm`：转换 `place_mm`；
- `target_vertices_cm`：转换 `target_polygon_mm`；
- `rotation_deg`：对新算法 `rotate_deg` 取反，使统一协议继续以逆时针为正；
- `rectangle_vertices_cm`：汇总所有目标多边形，在新算法毫米坐标中计算最小
  外接矩形后再转换；
- `mode`：使用 `ReconstructionResult.mode`；
- `score`：优先采用 `solution_score`，其次采用 `fill_ratio`，均缺失时使用
  `1.0`；所有值必须是有限数。

桥接器验证 plan 非空、piece ID 合法且不重复、坐标有限、目标多边形至少三个
顶点。错误转换为现有规划错误路径，禁止写入部分或无效 JSON。

### 入口与兼容

`puzzle_sim.modes` 导入新算法模块，并把默认 `session_fn`/
`full_session_fn` 切换到新 `main`。JSON 写入、串口错误处理、无串口降级和
返回码继续复用现有实现。

旧算法文件保留，但相关运行时测试与桥接测试迁移到新算法。旧算法自身不在本次
迁移中重构。

## 测试

按 TDD 增加或更新以下回归覆盖：

1. `dispatch_mode` 默认摄像头会话来自新算法模块；
2. 摄像头编号、自动求解模式和回调正确传入；
3. 新算法成功恢复时回调恰好执行一次；
4. 毫米坐标、角度、piece ID 和目标矩形正确转换；
5. 回调结果可写出通过串口规划校验的 `piece_plan.json`；
6. 现有摄像头模式的无方案、串口不可用和串口失败行为保持不变；
7. 旧 `pick_first.py` 仍存在，但运行入口不再导入它。

最终运行针对性测试和完整 `puzzle_sim/tests` 测试。真实摄像头与 STM32 属于
硬件验证边界，自动测试使用依赖注入验证调用与数据协议，不实际连接设备。

## Git 冲突处理

当前 merge 的唯一未决项是旧文件被远端删除、本地保留。选择保留本地文件并将其
加入索引，完成 delete/modify 冲突解析。新算法文件保留远端版本，再在其上添加
兼容接口。实现和测试完成前不创建 merge commit，也不 push。
