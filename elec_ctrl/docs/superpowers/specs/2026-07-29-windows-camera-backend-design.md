# Windows 摄像头后端修复设计

## 问题与证据

当前 `矩形框界定版/pick_first.py::open_camera()` 在 Windows 上强制优先使用
`cv2.CAP_DSHOW`。索引 1 本身正确，但该 USB 摄像头在 DirectShow 下的
`read()` 会阻塞至少 30 秒，用户界面表现为黑屏或花屏。

同一设备、同一索引、同一 Conda 环境下，`cv2.CAP_MSMF` 连续读取 45 帧成功：

```text
shape=(480, 640, 3)
mean=149.59
std=31.93
black_ratio=0.000
```

保存并检查的帧内容正常。因此根因是后端兼容性，不是索引、权限、标定或求解器。

## 目标行为

- Windows 默认首先使用 Media Foundation（`CAP_MSMF`）。
- MSMF 无法打开时才回退 DirectShow（`CAP_DSHOW`），最后回退 OpenCV 默认后端。
- Linux/树莓派保持 `VideoCapture(index)`，不引入 Windows 后端。
- 启动时打印实际选中的后端，便于现场诊断。
- 摄像头打开后允许短暂预热；单次读帧失败不立即退出，连续失败达到上限才报错。
- 不改变三个模式、完整拼图求解、坐标系、JSON 或串口行为。

## 实现边界

`open_camera()` 只负责按平台顺序创建并返回已打开的设备，保持现有返回类型。
`main()` 通过 `getBackendName()` 打印后端，并负责帧读取：累计连续失败次数，
成功帧会清零计数；达到 30 次才结束。这能覆盖 USB 摄像头启动时的短暂空帧，
但不在 Python 中对可能永久阻塞的 DirectShow `read()` 创建无法安全终止的后台
线程。

## 测试与验收

- 单元测试证明 Windows 首选 MSMF，并按 MSMF → DSHOW → 默认顺序回退。
- 单元测试证明短暂读帧失败不会立刻结束会话。
- 运行全部 pytest。
- 使用真实索引 1 读取并保存 MSMF 帧，检查尺寸、平均亮度、黑色像素比例和实际
  图像内容；不能再只以 `read=True` 作为验收标准。
