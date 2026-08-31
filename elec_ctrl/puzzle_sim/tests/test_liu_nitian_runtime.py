from __future__ import annotations

import importlib
from types import SimpleNamespace

import numpy as np
import pytest

from puzzle_sim.coordinate_scale import CoordinateScale, load_coordinate_scale, save_coordinate_scale


class _Camera:
    def __init__(self) -> None:
        self.released = False

    def isOpened(self):
        return True

    def read(self):
        return True, np.zeros((24, 32, 3), dtype=np.uint8)

    def set(self, _prop, _value):
        return True

    def release(self):
        self.released = True


def test_liu_nitian_module_imports_from_project_root():
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")

    assert callable(module.main)


def test_auto_solve_waits_retries_and_stops_after_delivery_success():
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")
    controller = module.AutoSolveController(
        started_at=10.0,
        initial_delay_seconds=5.0,
        retry_interval_seconds=1.0,
    )

    assert controller.is_due(14.99) is False
    assert controller.is_due(15.0) is True

    controller.record_attempt(now=15.0, succeeded=False)
    assert controller.is_due(15.99) is False
    assert controller.is_due(16.0) is True

    controller.record_attempt(now=16.0, succeeded=True)
    assert controller.is_due(100.0) is False


def test_coordinate_scale_calibration_uses_measured_reference_point(monkeypatch, tmp_path):
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")
    path = tmp_path / "scale.json"
    outputs = []
    inputs = iter(("11", "18"))
    monkeypatch.setattr(
        module,
        "detected_piece_robot_center_cm",
        lambda _piece: np.asarray([10.0, 20.0]),
    )

    completed = module.calibrate_coordinate_scale_from_piece(
        SimpleNamespace(piece_id=7),
        input_fn=lambda _prompt: next(inputs),
        output_fn=outputs.append,
        scale_path=path,
    )

    assert completed is True
    assert load_coordinate_scale(path) == CoordinateScale(1.1, 0.9)
    assert any("10.000" in message and "20.000" in message for message in outputs)


def test_empty_coordinate_inputs_keep_existing_scale(monkeypatch, tmp_path):
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")
    path = tmp_path / "scale.json"
    save_coordinate_scale(CoordinateScale(1.2, 0.8), path)
    monkeypatch.setattr(
        module,
        "detected_piece_robot_center_cm",
        lambda _piece: np.asarray([10.0, 20.0]),
    )
    inputs = iter(("", ""))

    assert module.calibrate_coordinate_scale_from_piece(
        SimpleNamespace(piece_id=1),
        input_fn=lambda _prompt: next(inputs),
        output_fn=lambda _message: None,
        scale_path=path,
    ) is True
    assert load_coordinate_scale(path) == CoordinateScale(1.2, 0.8)


def test_coordinate_calibration_controller_waits_for_one_piece_only():
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")
    controller = module.CoordinateCalibrationController()
    one_piece = [object()]

    controller.start(solver_mode="auto")
    assert controller.pending is False
    controller.start(solver_mode="white")
    assert controller.pending is True
    assert controller.reference_piece([]) is None
    assert controller.reference_piece([object(), object()]) is None
    assert controller.reference_piece(one_piece) is one_piece[0]
    controller.complete()
    assert controller.pending is False


def test_coordinate_preview_draws_raw_coordinates_without_prompting(monkeypatch):
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")
    controller = module.CoordinateCalibrationController(pending=True)
    piece = object()
    drawn_text = []
    monkeypatch.setattr(
        module,
        "detected_piece_robot_center_cm",
        lambda _piece: np.asarray([10.0, 20.0]),
    )
    monkeypatch.setattr(
        module.cv2,
        "putText",
        lambda image, text, *_args, **_kwargs: drawn_text.append(text) or image,
    )

    module.draw_coordinate_calibration_preview(
        np.zeros((80, 120, 3), dtype=np.uint8),
        controller,
        [piece],
    )

    assert any("10.000" in text and "20.000" in text for text in drawn_text)
    assert any("Enter" in text for text in drawn_text)


def test_second_enter_confirms_unique_piece_and_success_completes():
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")
    controller = module.CoordinateCalibrationController(pending=True)
    piece = object()
    calls = []

    handled = module.handle_coordinate_calibration_key(
        controller,
        [piece],
        13,
        calibrate_fn=lambda selected: calls.append(selected) or True,
    )

    assert handled is True
    assert calls == [piece]
    assert controller.pending is False


def test_coordinate_preview_blocks_auto_solve_until_completed():
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")
    auto = module.AutoSolveController(started_at=0.0, initial_delay_seconds=5.0)
    coordinate = module.CoordinateCalibrationController(pending=True)

    assert module.auto_solve_is_due(auto, coordinate, 10.0) is False
    coordinate.complete()
    assert module.auto_solve_is_due(auto, coordinate, 10.0) is True


def test_detection_ignores_target_half_of_calibrated_a4(monkeypatch):
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")
    mask = np.zeros((100, 80), dtype=np.uint8)
    module.cv2.rectangle(mask, (10, 10), (30, 30), 255, thickness=-1)
    module.cv2.rectangle(mask, (45, 65), (65, 85), 255, thickness=-1)

    monkeypatch.setattr(module, "WARP_HEIGHT", 100)
    monkeypatch.setattr(module, "WARP_WIDTH", 80)
    monkeypatch.setattr(module, "MIN_PIECE_AREA_PX", 100)
    monkeypatch.setattr(module, "MAX_PIECE_AREA_PX", 1000)
    monkeypatch.setattr(module, "MIN_PIECE_SHORT_SIDE_PX", 5)
    monkeypatch.setattr(module, "create_piece_mask", lambda _image: mask.copy())

    pieces, filtered_mask = module.detect_pieces(
        np.zeros((100, 80, 3), dtype=np.uint8)
    )

    assert len(pieces) == 1
    assert pieces[0].center_y_image < 50
    assert np.count_nonzero(filtered_mask[50:]) == 0


@pytest.mark.parametrize("solver_mode", ["auto", "white"])
def test_p_key_uses_requested_mode_and_delivers_reconstruction(
    monkeypatch,
    solver_mode,
):
    module = importlib.import_module("矩形框界定版.pick_liu_nitian")
    camera = _Camera()
    camera_indices = []
    requested_modes = []
    delivered = []
    expected = object()
    keys = iter((ord("p"), ord("q")))
    corners = np.array(
        [[0, 0], [31, 0], [31, 23], [0, 23]],
        dtype=np.float32,
    )

    monkeypatch.setattr(
        module.cv2,
        "VideoCapture",
        lambda index, *_args: camera_indices.append(index) or camera,
    )
    monkeypatch.setattr(module.cv2, "namedWindow", lambda *_args: None)
    monkeypatch.setattr(module.cv2, "imshow", lambda *_args: None)
    monkeypatch.setattr(module.cv2, "waitKey", lambda _delay: next(keys))
    monkeypatch.setattr(module.cv2, "destroyAllWindows", lambda: None)
    monkeypatch.setattr(module, "load_corners", lambda: corners)
    monkeypatch.setattr(
        module,
        "update_runtime_geometry_from_corners",
        lambda _corners: None,
    )
    monkeypatch.setattr(
        module,
        "build_perspective_matrices",
        lambda _corners: (np.eye(3), np.eye(3)),
    )
    monkeypatch.setattr(
        module,
        "perspective_correct",
        lambda frame, _matrix: frame,
    )
    monkeypatch.setattr(
        module,
        "detect_pieces",
        lambda frame: ([object()], np.zeros(frame.shape[:2], dtype=np.uint8)),
    )
    monkeypatch.setattr(
        module,
        "draw_results_on_original",
        lambda frame, *_args: frame,
    )
    monkeypatch.setattr(
        module,
        "draw_reconstruction_on_original",
        lambda frame, *_args: frame,
    )
    monkeypatch.setattr(
        module,
        "reconstruct_rectangle",
        lambda _pieces, _region, requested_mode: requested_modes.append(
            requested_mode
        )
        or expected,
    )
    monkeypatch.setattr(module, "print_runtime_geometry", lambda: None)
    monkeypatch.setattr(module, "print_reconstruction_result", lambda _result: None)

    module.main(
        camera_index=4,
        solver_mode=solver_mode,
        solution_callback=delivered.append,
    )

    assert camera_indices == [4]
    assert requested_modes == [solver_mode]
    assert delivered == [expected]
    assert camera.released is True
