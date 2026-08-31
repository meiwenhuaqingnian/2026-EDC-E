from __future__ import annotations

import math

import numpy as np
import pytest

from puzzle_sim.coordinate_scale import (
    CoordinateScale,
    calculate_coordinate_scale,
    load_coordinate_scale,
    save_coordinate_scale,
    scale_solution_coordinates,
)
from puzzle_sim.puzzle_solver import PiecePlacement, PuzzleSolution


def test_missing_and_invalid_files_fall_back_to_identity(tmp_path):
    assert load_coordinate_scale(tmp_path / "missing.json") == CoordinateScale()
    broken = tmp_path / "broken.json"
    broken.write_text('{"x_scale": 0, "y_scale": 2}', encoding="utf-8")
    assert load_coordinate_scale(broken) == CoordinateScale()


def test_scale_round_trip_and_reference_calculation(tmp_path):
    scale = calculate_coordinate_scale([10.0, 20.0], [11.0, 18.0])
    assert scale == CoordinateScale(1.1, 0.9)
    path = save_coordinate_scale(scale, tmp_path / "scale.json")
    assert load_coordinate_scale(path) == scale


@pytest.mark.parametrize("value", [True, 0, -1, math.nan, math.inf])
def test_coordinate_scale_rejects_invalid_values(value):
    with pytest.raises(ValueError):
        CoordinateScale(value, 1.0)


@pytest.mark.parametrize("raw", [[0.0, 2.0], [2.0, 0.0]])
def test_reference_calculation_rejects_zero_raw_coordinates(raw):
    with pytest.raises(ValueError):
        calculate_coordinate_scale(raw, [1.0, 1.0])


def test_solution_scaling_covers_all_coordinates_and_preserves_metadata():
    solution = PuzzleSolution(
        placements=(
            PiecePlacement(
                piece_id=3,
                start_center_cm=[10.0, 20.0],
                rotation_deg=30.0,
                target_center_cm=[2.0, 3.0],
                target_vertices_cm=[[1, 2], [3, 2], [3, 4], [1, 4]],
                robot_target_cm=[4.0, 5.0],
            ),
        ),
        rectangle_vertices_cm=[[1, 2], [3, 2], [3, 4], [1, 4]],
        score=0.75,
        mode="poker",
    )

    scaled = scale_solution_coordinates(solution, CoordinateScale(1.1, 0.9))

    placement = scaled.placements[0]
    assert placement.start_center_cm == pytest.approx([11.0, 18.0])
    assert placement.target_center_cm == pytest.approx([2.2, 2.7])
    assert placement.robot_target_cm == pytest.approx([4.4, 4.5])
    np.testing.assert_allclose(
        placement.target_vertices_cm,
        [[1.1, 1.8], [3.3, 1.8], [3.3, 3.6], [1.1, 3.6]],
    )
    np.testing.assert_allclose(
        scaled.rectangle_vertices_cm,
        [[1.1, 1.8], [3.3, 1.8], [3.3, 3.6], [1.1, 3.6]],
    )
    assert placement.piece_id == 3
    assert placement.rotation_deg == pytest.approx(30.0)
    assert scaled.score == pytest.approx(0.75)
    assert scaled.mode == "poker"
