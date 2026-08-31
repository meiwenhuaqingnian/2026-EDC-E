import importlib
import time


def _algorithm_module():
    return importlib.import_module("矩形框界定版.pick_liu_nitian")


def test_new_algorithm_module_loads_bundled_solver_dependencies():
    module = _algorithm_module()

    assert module.SOLVER_CONFIG["paper"]["width_mm"] == 210.0
    assert module.SOLVER_CONFIG["paper"]["height_mm"] == 297.0


def test_new_algorithm_main_has_compatible_keyword_defaults():
    module = _algorithm_module()

    assert module.main.__kwdefaults__ == {
        "camera_index": module.CAMERA_INDEX,
        "solver_mode": "auto",
        "solution_callback": None,
        "auto_solve_delay_seconds": None,
        "auto_solve_retry_seconds": 1.0,
        "monotonic_fn": time.monotonic,
    }


def test_new_algorithm_windows_camera_prefers_directshow_mjpg():
    module = _algorithm_module()
    calls = []

    class Camera:
        def __init__(self):
            self.settings = []

        def isOpened(self):
            return True

        def set(self, prop, value):
            self.settings.append((prop, value))
            return True

    camera = module.open_camera(
        1,
        platform_name="nt",
        capture_factory=lambda *args: calls.append(args) or Camera(),
    )

    assert camera.isOpened()
    assert calls == [(1, module.cv2.CAP_DSHOW)]
    assert camera.settings == [
        (
            module.cv2.CAP_PROP_FOURCC,
            module.cv2.VideoWriter_fourcc(*"MJPG"),
        ),
        (module.cv2.CAP_PROP_FRAME_WIDTH, 1280),
        (module.cv2.CAP_PROP_FRAME_HEIGHT, 720),
        (module.cv2.CAP_PROP_FPS, 30),
    ]


def test_new_algorithm_windows_camera_falls_back_to_msmf_then_default():
    module = _algorithm_module()
    calls = []

    class Camera:
        def __init__(self, opened):
            self.opened = opened
            self.released = False

        def isOpened(self):
            return self.opened

        def release(self):
            self.released = True

        def set(self, _prop, _value):
            return True

    cameras = [Camera(False), Camera(False), Camera(True)]
    result = module.open_camera(
        1,
        platform_name="nt",
        capture_factory=lambda *args: calls.append(args)
        or cameras[len(calls) - 1],
    )

    assert result is cameras[2]
    assert calls == [
        (1, module.cv2.CAP_DSHOW),
        (1, module.cv2.CAP_MSMF),
        (1,),
    ]
    assert cameras[0].released
    assert cameras[1].released


def test_new_algorithm_linux_camera_uses_v4l2_mjpg_low_buffer():
    module = _algorithm_module()
    calls = []

    class Camera:
        def __init__(self):
            self.settings = []

        def isOpened(self):
            return True

        def set(self, prop, value):
            self.settings.append((prop, value))
            return True

    camera = module.open_camera(
        0,
        platform_name="posix",
        capture_factory=lambda *args: calls.append(args) or Camera(),
    )

    assert camera.isOpened()
    assert calls == [(0, module.cv2.CAP_V4L2)]
    assert camera.settings == [
        (
            module.cv2.CAP_PROP_FOURCC,
            module.cv2.VideoWriter_fourcc(*"MJPG"),
        ),
        (module.cv2.CAP_PROP_FRAME_WIDTH, 1280),
        (module.cv2.CAP_PROP_FRAME_HEIGHT, 720),
        (module.cv2.CAP_PROP_FPS, 30),
        (module.cv2.CAP_PROP_BUFFERSIZE, 1),
    ]
