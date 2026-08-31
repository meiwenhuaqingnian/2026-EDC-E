from __future__ import annotations

import json

import cv2
import numpy as np
import pytest

from puzzle_sim.camera_input import (
    CameraConfig,
    CameraOpenError,
    build_perspective_matrices,
    capture_piece_observations,
    load_calibration,
    save_calibration,
)
from puzzle_sim.observations import PieceObservation


class FakeCapture:
    def __init__(self, *, opened: bool = True, frames=None):
        self._opened = opened
        self._frames = list(frames or [])
        self.released = False
        self.settings = []

    def isOpened(self):
        return self._opened

    def read(self):
        if self._frames:
            return True, self._frames.pop(0)
        return False, None

    def set(self, prop, value):
        self.settings.append((prop, value))
        return True

    def release(self):
        self.released = True


def _observation() -> PieceObservation:
    return PieceObservation(
        piece_id=1,
        center_cm=(3.0, 4.0),
        vertices_cm=((2.0, 3.0), (4.0, 3.0), (3.0, 5.0)),
        area_cm2=2.0,
    )


def test_camera_defaults_to_confirmed_index_one():
    assert CameraConfig().index == 1
    assert (CameraConfig().width, CameraConfig().height) == (1920, 1080)


def test_calibration_round_trip(tmp_path):
    path = tmp_path / "corners.json"
    corners = np.array(
        [[10, 20], [800, 30], [810, 1100], [15, 1090]],
        dtype=np.float32,
    )

    save_calibration(path, corners)

    np.testing.assert_allclose(load_calibration(path), corners)


def test_invalid_calibration_is_ignored(tmp_path):
    path = tmp_path / "corners.json"
    path.write_text(json.dumps({"corners": [[1, 2]]}), encoding="utf-8")

    assert load_calibration(path) is None


def test_perspective_matrix_maps_to_requested_warp():
    corners = np.array(
        [[10, 20], [810, 20], [810, 1120], [10, 1120]],
        dtype=np.float32,
    )
    camera_to_warp, _ = build_perspective_matrices(corners, (840, 1188))
    mapped = cv2.perspectiveTransform(corners.reshape(-1, 1, 2), camera_to_warp)

    np.testing.assert_allclose(
        mapped.reshape(-1, 2),
        [[0, 0], [839, 0], [839, 1187], [0, 1187]],
        atol=1e-3,
    )


def test_camera_is_released_when_open_fails(tmp_path):
    fake = FakeCapture(opened=False)

    with pytest.raises(CameraOpenError, match="index=1"):
        capture_piece_observations(
            CameraConfig(calibration_path=tmp_path / "corners.json"),
            capture_factory=lambda *_args: fake,
            destroy_windows=lambda: None,
        )

    assert fake.released


def test_cancel_returns_none_and_releases_camera(tmp_path):
    fake = FakeCapture(frames=[np.zeros((20, 20, 3), dtype=np.uint8)])
    corners = np.array([[0, 0], [19, 0], [19, 19], [0, 19]], np.float32)
    save_calibration(tmp_path / "corners.json", corners)

    result = capture_piece_observations(
        CameraConfig(calibration_path=tmp_path / "corners.json"),
        capture_factory=lambda *_args: fake,
        detect_frame=lambda *_args: ([], np.zeros((20, 20, 3), np.uint8)),
        show_frame=lambda *_args: None,
        read_key=lambda: ord("q"),
        destroy_windows=lambda: None,
    )

    assert result is None
    assert fake.released


def test_space_ignores_empty_detection_then_confirms_nonempty(tmp_path):
    frame = np.zeros((20, 20, 3), dtype=np.uint8)
    fake = FakeCapture(frames=[frame, frame])
    corners = np.array([[0, 0], [19, 0], [19, 19], [0, 19]], np.float32)
    save_calibration(tmp_path / "corners.json", corners)
    detections = iter(
        [
            ([], frame),
            ([_observation()], frame),
        ]
    )
    keys = iter([ord(" "), ord(" ")])

    result = capture_piece_observations(
        CameraConfig(calibration_path=tmp_path / "corners.json"),
        capture_factory=lambda *_args: fake,
        detect_frame=lambda *_args: next(detections),
        show_frame=lambda *_args: None,
        read_key=lambda: next(keys),
        destroy_windows=lambda: None,
    )

    assert result == [_observation()]
    assert fake.released


def test_escape_during_recalibration_returns_to_preview(tmp_path):
    frame = np.zeros((20, 20, 3), dtype=np.uint8)
    fake = FakeCapture(frames=[frame, frame])
    keys = iter([ord("c"), ord("q")])

    result = capture_piece_observations(
        CameraConfig(calibration_path=tmp_path / "corners.json"),
        capture_factory=lambda *_args: fake,
        detect_frame=lambda *_args: ([], frame),
        show_frame=lambda *_args: None,
        read_key=lambda: next(keys),
        select_corners_fn=lambda _frame: (_ for _ in ()).throw(
            RuntimeError("已取消标定")
        ),
        destroy_windows=lambda: None,
    )

    assert result is None
    assert fake.released
