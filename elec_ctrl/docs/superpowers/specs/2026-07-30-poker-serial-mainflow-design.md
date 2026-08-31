# 模式三串口主链路设计

## 目标

`python run.py` 选择“3. 白底扑克牌碎片”后，仅将视觉拼接算法替换为
`poker_puzzle`；规划输出、坐标约定、串口协议、ACK 和重试继续复用项目原链路。

## 架构

`poker_puzzle.camera.run_live_camera` 在每次拼接成功后把动作规划交给可选回调。
`puzzle_sim.modes.run_poker_camera_mode` 是新算法与统一主链路之间的适配边界：
它把新算法的左上角 A4 坐标转换成右下角机械臂坐标，构造
`PuzzleSolution`，再调用现有 `write_solution_plan` 和 `send_plan_file`。

模式一、二继续调用 `run_full_camera_mode`；仿真模式三继续调用
`puzzle_sim.poker_mode.run_poker`。

## 数据转换

新算法动作字段：

- `pick_center_a4_cm = [X_down, Y_right]`
- `place_center_a4_cm = [X_down, Y_right]`
- `target_vertices_a4_cm = [[X_down, Y_right], ...]`
- `rotation_delta_deg_ccw`

统一机械臂坐标：

- `x_up = 29.7 - X_down`
- `y_left = 21.0 - Y_right`
- 旋转角仍为数学逆时针正值，不改变符号

转换后通过 `PiecePlacement` 和 `PuzzleSolution` 的既有校验，再由
`write_solution_plan` 生成串口兼容的 `output/piece_plan.json`。

## 交付时机与错误处理

- 每次按空格或 R 得到质量合格方案后立即写 JSON。
- `--no-serial` 时只写 JSON，不打开串口。
- 串口不可用时保留 JSON 并继续摄像头会话。
- 已打开串口但 ACK 超时或协议失败时标记本次运行失败，不把失败误报为未识别。
- 未通过质量检查的候选不得触发回调、写 JSON或发送。
- 退出时不重复发送最后一份规划。

## 测试

- 验证新动作规划到右下角坐标的转换和串口加载兼容性。
- 验证模式三识别成功后的调用顺序为写入后发送。
- 验证 `--no-serial` 禁止发送。
- 验证模式一、二仍只调用原摄像头算法。
- 运行完整 `puzzle_sim/tests` 回归。
