# 拼图规划直接串口接入设计

## 目标

树莓派在同一个 Python 进程中完成视觉、拼图规划和串口发送，不引入 ROS 2包或
ROS 话题。STM32继续负责机械臂运动。

主链路为：

```text
USB摄像头
→ 碎片识别
→ 拼图规划
→ 起点/旋转角/终点
→ Python串口
→ STM32
```

用户提供的 `serial_sender_node.py` 保留为已验证协议参考；新的主流程不导入
`rclpy`。

## 串口协议

沿用已验证文件中的实际协议。每块碎片对应五个规划字段：

```text
start_x,start_y,rotation_deg,target_x,target_y
```

发送到 STM32 时追加本批次碎片数量：

```text
start_x,start_y,rotation_deg,target_x,target_y,count\n
```

例如：

```text
14.073,19.693,-153.010,8.714,8.000,4\n
```

其中：

- 起点和终点单位为 cm；
- 坐标原点为 A4 左下角，x 向右、y 向上；
- 旋转角使用 `rotation.delta_deg`，逆时针为正；
- `count` 是本批次有效碎片数量，不是抓取/放置状态；
- 碎片 ID 不占用 STM32协议字段，只用于树莓派日志和错误定位。

STM32返回一行：

```text
OK
```

收到 `OK` 后发送下一块。收到 `ERROR`、响应超时或串口异常时，重试当前块；重试
耗尽后停止，禁止继续发送后续碎片。

## 模块边界

新增 `puzzle_sim/serial_transport.py`，不依赖 ROS：

- `MotionCommand`：保存 ID、起点、终点、旋转角；
- `load_motion_commands()`：读取并验证 `piece_plan.json`；
- `encode_packet()`：生成 STM32 ASCII 数据包；
- `find_serial_ports()`：寻找 `/dev/ttyUSB*` 和 `/dev/ttyACM*`；
- `SerialPlanSender`：打开串口、逐块发送、等待反馈和重试。

新增 `send_piece_plan.py` 独立命令，便于先在树莓派上单独联调：

```bash
python send_piece_plan.py output/piece_plan.json
```

同时给现有 `run.py` 增加显式参数：

```text
--send-serial
--serial-port
--baudrate
--ack-timeout
--serial-retries
```

默认不发送串口。只有用户显式传入 `--send-serial`，并且规划成功且验证通过时才
驱动 STM32。仿真测试、摄像头预览和普通菜单运行不会意外启动机械臂。

## 规划验证

发送前一次性验证全部指令：

- 坐标元数据为 `A4 bottom-left / right / up`；
- 碎片数为 1～4；
- ID 唯一；
- 所有数值有限；
- 起点满足 `y > 14.85`；
- 终点满足 `y < 14.85`；
- 角度来自 `rotation.delta_deg`；
- 数据包各数值保留三位小数。

任一验证失败时零发送。

## 串口配置与资源

默认参数与已验证代码一致：

```text
baudrate = 230400
timeout = 0.01 s（串口轮询）
ack_timeout = 2.0 s
max_retries = 2
```

未指定端口时依次尝试 `/dev/ttyUSB*`、`/dev/ttyACM*`；指定端口时只使用该设备。
串口对象使用上下文管理或 `finally` 保证关闭。

`requirements.txt` 增加 `pyserial>=3.5`。`rclpy` 不加入 pip 依赖。

## 测试与验收

核心测试使用假串口，不连接电机，覆盖：

- 有效 JSON 转换为 1～4 条命令；
- 坐标、ID、区域和非有限数验证；
- 精确 ASCII 编码；
- `OK` 后发送下一块；
- `ERROR`、超时和写入异常只重试当前块；
- 重试耗尽停止后续发送；
- 任何预验证失败均零写入；
- 所有路径关闭串口；
- 未设置 `--send-serial` 时原流程完全不变。

树莓派实机验收：

1. 枚举并打开 STM32串口；
2. 使用一块测试规划确认字段顺序；
3. STM32返回 `OK` 后再测试四块顺序发送；
4. 拔掉串口验证安全停止；
5. 最后才启用 `run.py --send-serial` 的端到端执行。
