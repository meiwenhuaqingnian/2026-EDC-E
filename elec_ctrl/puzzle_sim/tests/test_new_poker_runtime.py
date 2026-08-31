from __future__ import annotations

import numpy as np
import pytest


class _FakeCapture:
    def __init__(self) -> None:
        self.released = False

    def read(self):
        return True, np.zeros((24, 32, 3), dtype=np.uint8)

    def release(self) -> None:
        self.released = True


class _ConfiguredCapture:
    def __init__(self, *, opened=True, mjpg_supported=True) -> None:
        self.opened = opened
        self.mjpg_supported = mjpg_supported
        self.released = False
        self.settings = []
        self.width = 2560
        self.height = 1440

    def isOpened(self):
        return self.opened

    def set(self, prop, value):
        self.settings.append((prop, value))
        if prop == 6:  # cv2.CAP_PROP_FOURCC
            return self.mjpg_supported
        if prop == 3:  # cv2.CAP_PROP_FRAME_WIDTH
            self.width = int(value)
        elif prop == 4:  # cv2.CAP_PROP_FRAME_HEIGHT
            self.height = int(value)
        return True

    def read(self):
        return True, np.zeros(
            (self.height, self.width, 3),
            dtype=np.uint8,
        )

    def release(self):
        self.released = True

    def getBackendName(self):
        return "TEST"

    def get(self, _prop):
        return 30.0


def test_windows_camera_uses_dshow_and_accepts_frame_when_mjpg_set_reports_false():
    from poker_puzzle import engine

    calls = []
    camera = _ConfiguredCapture(mjpg_supported=False)

    result = engine.open_configured_camera(
        1,
        platform_name="nt",
        capture_factory=lambda *args: calls.append(args) or camera,
    )

    assert result is camera
    assert calls == [(1, engine.cv2.CAP_DSHOW)]
    assert camera.released is False


def test_windows_camera_falls_back_from_dshow_to_msmf():
    from poker_puzzle import engine

    calls = []
    cameras = [
        _ConfiguredCapture(opened=False),
        _ConfiguredCapture(),
    ]

    result = engine.open_configured_camera(
        1,
        platform_name="nt",
        capture_factory=lambda *args: calls.append(args)
        or cameras[len(calls) - 1],
    )

    assert result is cameras[1]
    assert calls == [
        (1, engine.cv2.CAP_DSHOW),
        (1, engine.cv2.CAP_MSMF),
    ]
    assert cameras[0].released is True


def test_live_camera_uses_requested_index_and_releases_capture(monkeypatch):
    from poker_puzzle import camera

    opened_indices = []
    capture = _FakeCapture()
    monkeypatch.setattr(
        camera,
        "open_configured_camera",
        lambda camera_index: opened_indices.append(camera_index) or capture,
    )
    monkeypatch.setattr(camera.cv2, "namedWindow", lambda *_args: None)
    monkeypatch.setattr(camera.cv2, "imshow", lambda *_args: None)
    monkeypatch.setattr(camera.cv2, "waitKey", lambda _delay: ord("q"))
    monkeypatch.setattr(camera.cv2, "destroyAllWindows", lambda: None)

    exit_code = camera.run_live_camera(camera_index=5)

    assert exit_code == 0
    assert opened_indices == [5]
    assert capture.released is True


def test_live_camera_delivers_each_successful_action_plan(monkeypatch):
    from poker_puzzle import camera

    capture = _FakeCapture()
    expected_plan = {"quality_passed": True, "actions": [{"piece": 1}]}
    keys = iter((ord("r"), 0, 0, ord("q")))
    delivered = []

    monkeypatch.setattr(
        camera,
        "open_configured_camera",
        lambda _camera_index: capture,
    )
    monkeypatch.setattr(
        camera,
        "process_camera_frame",
        lambda _frame: (
            np.zeros((24, 64, 3), dtype=np.uint8),
            np.zeros((24, 32, 3), dtype=np.uint8),
            expected_plan,
        ),
    )
    monkeypatch.setattr(camera.cv2, "namedWindow", lambda *_args: None)
    monkeypatch.setattr(camera.cv2, "imshow", lambda *_args: None)
    monkeypatch.setattr(camera.cv2, "waitKey", lambda _delay: next(keys))
    monkeypatch.setattr(camera.cv2, "destroyAllWindows", lambda: None)

    exit_code = camera.run_live_camera(
        camera_index=2,
        solution_callback=delivered.append,
    )

    assert exit_code == 0
    assert delivered == [expected_plan]


def test_mode_three_c_key_saves_and_uses_manual_a4_calibration(
    monkeypatch,
    tmp_path,
):
    from poker_puzzle import camera, engine

    capture = _FakeCapture()
    calibration_path = tmp_path / "a4_corners.json"
    clicked = np.asarray(
        [[2, 2], [29, 2], [29, 21], [2, 21]],
        dtype=np.float32,
    )
    keys = iter((ord("c"), ord("q")))

    monkeypatch.setattr(
        camera,
        "open_configured_camera",
        lambda _camera_index: capture,
    )
    monkeypatch.setattr(
        camera,
        "select_calibration_corners",
        lambda _frame: clicked.copy(),
    )
    monkeypatch.setattr(camera.cv2, "namedWindow", lambda *_args: None)
    monkeypatch.setattr(camera.cv2, "imshow", lambda *_args: None)
    monkeypatch.setattr(camera.cv2, "waitKey", lambda _delay: next(keys))
    monkeypatch.setattr(camera.cv2, "destroyAllWindows", lambda: None)

    exit_code = camera.run_live_camera(
        camera_index=4,
        calibration_path=calibration_path,
    )

    assert exit_code == 0
    np.testing.assert_allclose(
        camera.load_calibration(calibration_path),
        clicked,
    )
    assert capture.released is True
    assert engine._runtime_a4_fixed_quad is None


def test_manual_a4_quad_bypasses_automatic_detector():
    from poker_puzzle import engine

    clicked = np.asarray(
        [[5, 4], [25, 3], [27, 20], [4, 21]],
        dtype=np.float32,
    )
    try:
        engine.set_runtime_a4_fixed_quad(clicked)
        detected = engine.detect_a4_quad(
            np.zeros((24, 32, 3), dtype=np.uint8)
        )
        np.testing.assert_allclose(detected, clicked)
    finally:
        engine.clear_runtime_a4_fixed_quad()


def test_mode_three_leaves_about_four_mm_between_adjacent_pieces():
    from poker_puzzle import engine

    targets = [
        np.asarray(
            [[70, 190], [90, 190], [90, 210], [70, 210]],
            dtype=np.float64,
        ),
        np.asarray(
            [[90, 190], [110, 190], [110, 210], [90, 210]],
            dtype=np.float64,
        ),
    ]

    shifted = engine.add_robot_target_clearance(targets)

    np.testing.assert_allclose(engine.polygon_centroid(shifted[0]), [78, 200])
    np.testing.assert_allclose(engine.polygon_centroid(shifted[1]), [102, 200])
    np.testing.assert_allclose(
        shifted[0] - targets[0], [[-2, 0], [-2, 0], [-2, 0], [-2, 0]]
    )
    np.testing.assert_allclose(
        shifted[1] - targets[1], [[2, 0], [2, 0], [2, 0], [2, 0]]
    )
    assert shifted[1][:, 0].min() - shifted[0][:, 0].max() == pytest.approx(
        engine.ROBOT_TARGET_GAP_MM
    )


def test_mode_three_display_transforms_leave_three_mm_gap():
    from types import SimpleNamespace

    from poker_puzzle import engine

    pieces = [
        SimpleNamespace(
            polygon=np.asarray(
                [[70, 190], [90, 190], [90, 210], [70, 210]],
                dtype=np.float64,
            )
        ),
        SimpleNamespace(
            polygon=np.asarray(
                [[90, 190], [110, 190], [110, 210], [90, 210]],
                dtype=np.float64,
            )
        ),
    ]
    transforms = {0: np.eye(3), 1: np.eye(3)}

    display_transforms = engine.add_target_gap_to_transforms(
        pieces,
        transforms,
        a4_width_px=210,
        a4_height_px=297,
        target_gap_mm=engine.DISPLAY_TARGET_GAP_MM,
    )
    displayed = [
        engine.apply_transform(piece.polygon, display_transforms[index])
        for index, piece in enumerate(pieces)
    ]

    assert displayed[1][:, 0].min() - displayed[0][:, 0].max() == (
        pytest.approx(engine.DISPLAY_TARGET_GAP_MM)
    )
    np.testing.assert_allclose(
        display_transforms[0][:2, :2], transforms[0][:2, :2]
    )
    np.testing.assert_allclose(
        display_transforms[1][:2, :2], transforms[1][:2, :2]
    )


def test_mode_three_places_robot_targets_ten_mm_below_divider():
    from types import SimpleNamespace

    from poker_puzzle import engine

    pieces = [
        SimpleNamespace(
            polygon=np.asarray(
                [[70, 0], [90, 0], [90, 20], [70, 20]],
                dtype=np.float64,
            )
        ),
        SimpleNamespace(
            polygon=np.asarray(
                [[90, 0], [110, 0], [110, 20], [90, 20]],
                dtype=np.float64,
            )
        ),
    ]
    transforms = {
        0: engine.translation_transform(0, 250),
        1: engine.translation_transform(0, 250),
    }

    positioned = engine.move_target_transforms_near_divider(
        pieces,
        transforms,
        a4_width_px=210,
        a4_height_px=297,
        divider_y=149,
        lower_margin_px=8,
    )
    robot_transforms = engine.add_target_gap_to_transforms(
        pieces,
        positioned,
        a4_width_px=210,
        a4_height_px=297,
        target_gap_mm=engine.ROBOT_TARGET_GAP_MM,
    )
    robot_polygons = [
        engine.apply_transform(piece.polygon, robot_transforms[index])
        for index, piece in enumerate(pieces)
    ]
    robot_vertices = np.vstack(robot_polygons)

    assert robot_vertices[:, 1].min() == pytest.approx(
        149 + engine.TARGET_DIVIDER_OFFSET_MM
    )
    assert robot_vertices[:, 1].max() <= 297 - 8
    np.testing.assert_allclose(
        positioned[0][:2, :2], transforms[0][:2, :2]
    )
    np.testing.assert_allclose(
        positioned[1][:2, :2], transforms[1][:2, :2]
    )


def test_mode_three_pick_point_uses_original_contour_area_center(monkeypatch):
    from poker_puzzle import engine

    full_mask = np.zeros((40, 50), dtype=np.uint8)
    full_mask[10:20, 12:32] = 255
    full_mask[20:30, 12:20] = 255
    full_image = np.full((40, 50, 3), 255, dtype=np.uint8)
    fitted_polygon = np.asarray(
        [[1, 1], [11, 1], [11, 11], [1, 11]],
        dtype=np.float32,
    )
    monkeypatch.setattr(
        engine,
        "extract_polygon",
        lambda _mask, min_edge_length: fitted_polygon.copy(),
    )
    monkeypatch.setattr(
        engine,
        "extract_piece_texture_features",
        lambda image, geometry_mask: (
            np.zeros(image.shape[:2], dtype=np.uint8),
            np.zeros(image.shape[:2], dtype=np.uint8),
        ),
    )

    piece = engine.build_piece(
        0,
        full_image,
        full_mask,
        min_edge_length=1.0,
    )
    moments = engine.cv2.moments(full_mask, binaryImage=True)
    expected_pick = np.asarray(
        [
            moments["m10"] / moments["m00"],
            moments["m01"] / moments["m00"],
        ]
    )

    np.testing.assert_allclose(
        piece.source_origin + piece.pickup_centroid,
        expected_pick,
    )
    np.testing.assert_allclose(
        piece.centroid,
        engine.polygon_centroid(fitted_polygon),
        atol=0.6,
    )


def test_mode_three_action_plan_uses_area_centres_and_robot_angle_sign():
    import math
    from pathlib import Path
    from types import SimpleNamespace

    from poker_puzzle import engine

    polygon = np.asarray(
        [[0, 0], [20, 0], [20, 20], [0, 20]],
        dtype=np.float64,
    )
    piece = SimpleNamespace(
        area=400.0,
        source_origin=np.asarray([20.0, 30.0]),
        centroid=np.asarray([10.0, 10.0]),
        pickup_centroid=np.asarray([8.0, 12.0]),
        polygon=polygon,
    )
    angle_deg = 25.0
    rotation = engine.make_rigid_transform(
        math.radians(angle_deg),
        np.zeros(2, dtype=np.float64),
    )[:2, :2]
    target_center = np.asarray([80.0, 200.0])
    transform = engine.make_rigid_transform(
        math.radians(angle_deg),
        target_center - rotation @ piece.centroid,
    )
    assembly = SimpleNamespace(
        score=0.25,
        metrics={},
        rectangle_size=(20, 20),
    )

    plan = engine.build_action_plan(
        Path("input.png"),
        Path("output.png"),
        np.zeros((297, 210, 3), dtype=np.uint8),
        [piece],
        assembly,
        {0: transform},
        (70, 190),
    )
    action = plan["actions"][0]

    expected_place = engine.apply_transform(
        piece.pickup_centroid[None, :],
        transform,
    )[0]
    np.testing.assert_allclose(action["pick_center_mm"], [28, 42])
    np.testing.assert_allclose(
        action["place_center_mm"],
        np.round(expected_place, 2),
    )
    assert action["rotation_delta_deg_image_clockwise"] == 25.0
    assert action["rotation_delta_deg_ccw"] == -25.0


def test_live_camera_auto_run_retries_until_delivery_succeeds(monkeypatch):
    from poker_puzzle import camera

    capture = _FakeCapture()
    expected_plan = {"quality_passed": True, "actions": [{"piece": 1}]}
    keys = iter((*([0] * 10), ord("q")))
    times = iter((10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0))
    delivery_results = iter((False, True))
    processed = []

    monkeypatch.setattr(
        camera,
        "open_configured_camera",
        lambda _camera_index: capture,
    )
    monkeypatch.setattr(
        camera,
        "process_camera_frame",
        lambda _frame: processed.append(True)
        or (
            np.zeros((24, 64, 3), dtype=np.uint8),
            np.zeros((24, 32, 3), dtype=np.uint8),
            expected_plan,
        ),
    )
    monkeypatch.setattr(camera.cv2, "namedWindow", lambda *_args: None)
    monkeypatch.setattr(camera.cv2, "imshow", lambda *_args: None)
    monkeypatch.setattr(camera.cv2, "waitKey", lambda _delay: next(keys))
    monkeypatch.setattr(camera.cv2, "destroyAllWindows", lambda: None)

    exit_code = camera.run_live_camera(
        camera_index=2,
        solution_callback=lambda _plan: next(delivery_results),
        auto_solve_delay_seconds=5.0,
        auto_solve_retry_seconds=1.0,
        monotonic_fn=lambda: next(times),
    )

    assert exit_code == 0
    assert len(processed) == 2
    assert capture.released is True
