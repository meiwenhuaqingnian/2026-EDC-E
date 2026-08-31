# Windows Camera Backend Fix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让索引 1 的 USB 摄像头在 Windows 上使用已实测正常的 MSMF 后端，避免 DirectShow 黑屏、花屏和阻塞。

**Architecture:** `open_camera()` 保持返回摄像头对象，按 MSMF → DirectShow → 默认后端顺序创建；非 Windows 只使用默认后端。`main()` 打印实际后端，并通过连续失败计数容忍短暂空帧，完整识别、求解和串口链路保持不变。

**Tech Stack:** Python 3.10+、OpenCV、NumPy、pytest

## Global Constraints

- Windows 默认首先使用 Media Foundation（`CAP_MSMF`）。
- MSMF 无法打开时才回退 DirectShow（`CAP_DSHOW`），最后回退 OpenCV 默认后端。
- Linux/树莓派保持 `VideoCapture(index)`。
- 单次读帧失败不退出，连续失败 30 次才结束。
- 不改变三个模式、完整拼图求解、坐标系、JSON 或串口行为。
- 真实验收必须检查画面内容，不能只检查 `read=True`。

---

### Task 1: Windows 后端选择顺序

**Files:**
- Modify: `矩形框界定版/pick_first.py`
- Test: `puzzle_sim/tests/test_pick_first_runtime.py`

**Interfaces:**
- Consumes: `open_camera(camera_index, platform_name=None, capture_factory=None)`
- Produces: 同一接口和返回类型，Windows 回退顺序改为 MSMF → DSHOW → 默认。

- [ ] **Step 1: 替换现有 DirectShow 首选测试并写回退失败测试**

```python
def test_windows_camera_prefers_msmf_backend():
    calls = []

    class Camera:
        def isOpened(self):
            return True

    camera = pick_first.open_camera(
        1,
        platform_name="nt",
        capture_factory=lambda *args: calls.append(args) or Camera(),
    )

    assert camera.isOpened()
    assert calls == [(1, pick_first.cv2.CAP_MSMF)]


def test_windows_camera_falls_back_from_msmf_to_dshow_then_default():
    calls = []

    class Camera:
        def __init__(self, opened):
            self.opened = opened
            self.released = False

        def isOpened(self):
            return self.opened

        def release(self):
            self.released = True

    cameras = [Camera(False), Camera(False), Camera(True)]
    result = pick_first.open_camera(
        1,
        platform_name="nt",
        capture_factory=lambda *args: calls.append(args) or cameras[len(calls) - 1],
    )

    assert result is cameras[2]
    assert calls == [
        (1, pick_first.cv2.CAP_MSMF),
        (1, pick_first.cv2.CAP_DSHOW),
        (1,),
    ]
    assert cameras[0].released
    assert cameras[1].released
```

- [ ] **Step 2: 运行测试并确认 RED**

```powershell
python -m pytest puzzle_sim\tests\test_pick_first_runtime.py -q
```

预期：首选后端仍为 `CAP_DSHOW`，两个新断言失败。

- [ ] **Step 3: 最小实现后端顺序**

```python
if platform_name == "nt":
    for backend in (cv2.CAP_MSMF, cv2.CAP_DSHOW):
        camera = capture_factory(camera_index, backend)
        if camera.isOpened():
            return camera
        camera.release()

return capture_factory(camera_index)
```

- [ ] **Step 4: 运行测试并确认 GREEN**

```powershell
python -m pytest puzzle_sim\tests\test_pick_first_runtime.py -q
```

预期：全部通过。

- [ ] **Step 5: 提交**

```powershell
git add 矩形框界定版/pick_first.py puzzle_sim/tests/test_pick_first_runtime.py
git commit -m "fix: prefer MSMF for Windows cameras"
```

### Task 2: 空帧容错、诊断输出和真实画面验收

**Files:**
- Modify: `矩形框界定版/pick_first.py`
- Modify: `docs/真实USB摄像头接入指南.md`
- Test: `puzzle_sim/tests/test_pick_first_runtime.py`
- Delete: `tmp_camera_format_probe.py`

**Interfaces:**
- Produces: `next_camera_read_state(success, frame, failure_count, limit=30) -> tuple[int, bool]`
- `bool` 为 `True` 时表示连续失败达到上限，应退出会话。

- [ ] **Step 1: 写失败测试**

```python
def test_single_empty_camera_frame_does_not_abort_session():
    failures, should_abort = pick_first.next_camera_read_state(
        False,
        None,
        failure_count=0,
    )

    assert failures == 1
    assert should_abort is False


def test_camera_read_aborts_after_thirty_consecutive_failures():
    failures = 0
    should_abort = False
    for _ in range(30):
        failures, should_abort = pick_first.next_camera_read_state(
            False,
            None,
            failure_count=failures,
        )

    assert failures == 30
    assert should_abort is True
```

- [ ] **Step 2: 运行测试并确认 RED**

```powershell
python -m pytest puzzle_sim\tests\test_pick_first_runtime.py -q
```

预期：`next_camera_read_state` 尚不存在。

- [ ] **Step 3: 实现状态函数并接入主循环**

```python
MAX_CONSECUTIVE_READ_FAILURES = 30


def next_camera_read_state(
    success: bool,
    frame: Optional[np.ndarray],
    failure_count: int,
    limit: int = MAX_CONSECUTIVE_READ_FAILURES,
) -> tuple[int, bool]:
    if success and frame is not None and frame.size > 0:
        return 0, False
    failures = failure_count + 1
    return failures, failures >= limit
```

`main()` 在进入循环前打印 `camera.getBackendName()`，并初始化
`consecutive_read_failures = 0`。每次读取后调用状态函数；未达到上限时执行
`cv2.waitKey(20)` 后继续，达到上限才打印错误并退出。

- [ ] **Step 4: 更新摄像头指南**

在 `docs/真实USB摄像头接入指南.md` 说明 Windows 默认 MSMF、DirectShow 仅作为
回退，以及连续空帧重试规则。

- [ ] **Step 5: 运行全套测试**

```powershell
python -m pytest puzzle_sim\tests -q
python -m py_compile run.py 矩形框界定版\pick_first.py
```

预期：全部测试通过且编译无输出。

- [ ] **Step 6: 真实索引 1 内容验收**

用 `open_camera(1)` 读取 45 帧，保存最后一帧并确认：

```text
backend=MSMF
shape=(480, 640, 3)
mean > 10
black_ratio < 0.95
```

再用图像查看工具检查画面不存在黑屏、错行或色块撕裂。验证进程必须显式
`release()`，随后强制结束，避免残留进程占用摄像头。

- [ ] **Step 7: 清理诊断文件并提交**

删除 `tmp_camera_format_probe.py` 和 `camera_diagnostics/`，然后：

```powershell
git add 矩形框界定版/pick_first.py puzzle_sim/tests/test_pick_first_runtime.py docs/真实USB摄像头接入指南.md
git commit -m "fix: tolerate USB camera warmup frames"
```
