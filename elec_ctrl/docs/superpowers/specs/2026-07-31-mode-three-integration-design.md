# 模式三新算法集成设计

## 目标

保留提交 `32e29b1` 引入的新模式三识别与拼接算法，同时恢复它与现有
`run.py`、摄像头配置、统一规划 JSON 和 STM32 串口交付链路的兼容性。

## 范围

- Windows 使用命令行传入的摄像头 ID；仓库默认值恢复为 `1`。
- 模式三入口继续接受 `camera_index` 和 `solution_callback`。
- 每次按空格或 `R` 成功拼接后，将新算法生成的动作规划立即传给回调。
- 回调继续由 `puzzle_sim.modes.run_poker_camera_mode` 负责坐标转换、写入
  `output/piece_plan.json`，并在未指定 `--no-serial` 时发送给 STM32。
- 模式一、模式二的算法及交付流程保持不变。
- 不恢复或修改当前工作区中用户已有的三个本地删除文件。

## 架构

现有统一流程仍然是唯一的业务入口：

```text
run.py
  -> puzzle_sim.modes.dispatch_mode
  -> poker_puzzle.question3.main
  -> poker_puzzle.camera.run_live_camera
  -> poker_puzzle.engine.process_camera_frame
  -> action plan
  -> solution_callback
  -> poker_action_plan_to_solution
  -> output/piece_plan.json
  -> serial transport（除非 --no-serial）
```

新算法内部的识别、分割和拼接逻辑不回退。修复集中在入口和边界接口，避免
把串口职责重新放入算法包。

## 接口设计

`poker_puzzle.question3` 从同包的 `poker_puzzle.camera` 导入 `main`。

`poker_puzzle.camera.main` 和 `run_live_camera` 使用以下兼容接口：

```python
def main(
    *,
    camera_index: int = CAMERA_INDEX,
    solution_callback: Callable[[dict], None] | None = None,
) -> int: ...
```

`open_configured_camera` 接受摄像头 ID，并保留可注入的平台名称及 capture
factory，以便在无真实摄像头的测试中验证 Windows 后端选择。

`process_camera_frame` 返回 `(comparison, camera_overlay, action_plan)`。动作
规划必须是本次成功拼接产生的数据，而不是重新读取可能过期的输出文件。

## Windows 摄像头策略

Windows 按 DirectShow、MSMF、默认后端顺序尝试打开指定 ID。每次失败均释放
capture。MJPG、宽高、FPS 和缓冲区设置属于尽力配置：驱动的 `set()` 返回
`False` 本身不判定失败。最终以设备已打开且能读取首帧为成功标准。

该策略兼容常见 USB 摄像头驱动差异，同时仍对“无法打开”和“无法读取首帧”
给出明确错误。

## 错误处理

- 导入错误通过正确的包内导入从根源修复。
- 摄像头所有后端均失败时抛出包含摄像头 ID 的 `RuntimeError`。
- 成功识别但动作规划无效时，沿用统一规划转换层的校验并禁止串口下发。
- 单次识别异常显示在终端和预览状态中，不泄漏摄像头资源。
- 退出窗口时始终释放摄像头并关闭 OpenCV 窗口。

## 测试与验收

先使用现有失败测试作为回归基线，并仅在新算法返回结构发生变化时补充最小测试。
验收条件：

1. `python run.py` 可以进入菜单，不再出现 `ModuleNotFoundError`。
2. 模式三收到并使用 `--camera-index 1`。
3. Windows 后端可以从 DirectShow 回退到 MSMF/默认后端。
4. 每次成功拼接都恰好调用一次 `solution_callback`。
5. `--no-serial` 仍写入统一规划；启用串口时继续走既有发送链路。
6. 模式三相关测试及完整 `puzzle_sim/tests` 测试全部通过。

真实摄像头的最终人工验收命令：

```powershell
conda run -n puzzle-repro python run.py --mode poker --camera-index 1 --no-serial
```
