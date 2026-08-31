# 模式一、二切换到 `pick_liu_nitian` 设计

## 目标

`python run.py` 的摄像头模式一、二改用
`矩形框界定版/pick_liu_nitian.py`。模式三、统一规划 JSON、坐标转换和串口
发送链路保持不变。

## 接口适配

`pick_liu_nitian.main` 增加兼容参数：

```python
main(
    *,
    camera_index: int = CAMERA_INDEX,
    solver_mode: str = "auto",
    solution_callback=None,
) -> None
```

模式一传入 `auto`，模式二传入 `white`。用户按 P 时使用传入模式；F、W、G
仍分别强制 fixed、white、pattern。每次恢复成功后调用一次
`solution_callback(ReconstructionResult)`。

## 依赖与运行方式

脚本作为包导入时使用
`矩形框界定版.pick_rdk_solver_complete.puzzle_vision`；直接运行脚本时保留
同目录导入回退。摄像头使用调用方传入的 `camera_index`。

## 后续链路

`puzzle_sim.modes.run_full_camera_mode` 保持为交付边界：

1. `reconstruction_to_plan` 转为右下角、向上/向左的厘米规划；
2. `write_solution_plan` 原子写 `output/piece_plan.json`；
3. `send_plan_file` 使用原串口格式发送并等待 STM32 ACK；
4. `--no-serial` 仍只写文件不发送。

## 验证

- 新模块可由项目根目录导入；
- 模式一、二默认入口确实是 `pick_liu_nitian.main`；
- P 键分别使用 `auto` 和 `white` 并触发成功回调；
- 模式三仍使用 `poker_puzzle`；
- 全部 pytest 回归通过。
