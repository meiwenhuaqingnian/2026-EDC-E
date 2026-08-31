# 串口坐标改用毫米输出设计

## 目标

STM32 串口报文中的起点和终点坐标改用毫米。视觉、几何、规划、校验、
终端方案表以及 `output/piece_plan.json` 继续使用厘米，旋转角继续使用度。

## 单位边界

单位转换只发生在 `puzzle_sim.serial_transport.encode_packet()`：

```text
MotionCommand（坐标 cm，角度 deg）
    → 四个坐标分别乘以 10
    → ASCII 串口报文（坐标 mm，角度 deg）
```

报文字段顺序保持不变：

```text
start_x_mm,start_y_mm,rotation_deg,target_x_mm,target_y_mm,count\n
```

例如：

```text
输入：MotionCommand(25.925, 7.350, -151.195, 9.476, 6.819)
输出：259.250,73.500,-151.195,94.760,68.190,4\n
```

所有浮点字段继续保留三位小数。`count` 继续表示本批碎片数量，不做单位转换。

## 保持不变的行为

- `load_motion_commands()` 继续读取 `center_cm` 并按 A4 厘米范围校验。
- `MotionCommand` 的坐标字段语义继续为厘米。
- 规划 JSON 的 `length_unit` 和 `center_cm` 保持不变。
- 正负旋转方向、角度单位、ACK、重试、端口发现和波特率保持不变。
- `send_piece_plan.py --dry-run` 与真实发送共用 `encode_packet()`，因此输出与线上
  报文完全一致。

## 测试

先修改串口编码回归测试，使现有厘米输入期望得到毫米报文，并确认测试在生产代码
修改前因坐标仍按厘米发送而失败。随后只修改编码实现使测试通过。

验证范围：

1. 精确验证四个坐标均乘以 10。
2. 精确验证旋转角和碎片数量未变化。
3. 运行 `puzzle_sim/tests/test_serial_transport.py`。
4. 运行全部 `puzzle_sim/tests`，确认规划和几何厘米语义未受影响。
5. 执行 `send_piece_plan.py --dry-run`，确认实际规划显示毫米报文。

## 文档

更新串口通信指南和真实摄像头接入指南，明确：

- 终端规划表和 JSON 坐标为厘米；
- STM32 串口报文坐标为毫米；
- STM32 固件不得再把收到的坐标当作厘米或额外乘以 10。

## 风险控制

这是一项不向后兼容的线协议变更。部署新 Python 发送端时必须同时确认 STM32
固件按毫米解释坐标。首次带电验证应抬高末端、降低速度，并先检查
`--dry-run` 输出；不得将同一规划重复发送。
