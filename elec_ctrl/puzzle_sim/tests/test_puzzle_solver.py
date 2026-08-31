import math

import numpy as np
import pytest

from puzzle_sim.puzzle_solver import (
    PiecePlacement,
    PuzzlePieceGeometry,
    PuzzleSolveError,
    ensure_counter_clockwise,
    normalize_angle_degrees,
    polygon_area,
    polygon_centroid,
    solve_puzzle_to_rectangle,
    solve_known_template_pieces,
    validate_rectangular_layout,
)


def _transform(points, angle_deg, translation, piece_id):
    points = np.asarray(points, dtype=float)
    angle = math.radians(angle_deg)
    matrix = np.array(
        [[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]]
    )
    transformed = points @ matrix.T + np.asarray(translation, dtype=float)
    return PuzzlePieceGeometry(
        piece_id=piece_id,
        vertices_cm=transformed,
        center_cm=polygon_centroid(transformed),
        area_cm2=polygon_area(transformed),
    )


def test_normalize_angle_uses_half_open_signed_range():
    assert normalize_angle_degrees(0.0) == pytest.approx(0.0)
    assert normalize_angle_degrees(180.0) == pytest.approx(-180.0)
    assert normalize_angle_degrees(-180.0) == pytest.approx(-180.0)
    assert normalize_angle_degrees(181.0) == pytest.approx(-179.0)
    assert normalize_angle_degrees(-181.0) == pytest.approx(179.0)


def test_polygon_primitives_return_positive_area_and_centroid():
    clockwise = np.array([[0, 0], [0, 2], [4, 2], [4, 0]], dtype=float)
    ccw = ensure_counter_clockwise(clockwise)
    assert polygon_area(ccw) == pytest.approx(8.0)
    np.testing.assert_allclose(polygon_centroid(ccw), [2.0, 1.0])


def test_piece_geometry_rejects_degenerate_polygon():
    with pytest.raises(PuzzleSolveError, match="至少需要3个"):
        PuzzlePieceGeometry(
            piece_id=1,
            vertices_cm=np.array([[0, 0], [1, 0]], dtype=float),
            center_cm=np.array([0.5, 0.0]),
            area_cm2=0.0,
        )


def test_known_figure_two_templates_recover_a_rigid_solution():
    templates = (
        [[0, 6], [2, 6], [3.6, 4.8], [0, 4]],
        [[0, 4], [3.6, 4.8], [7.6, 1.8], [0, 3]],
        [[0, 3], [7.6, 1.8], [10, 0], [0, 0]],
        [[2, 6], [10, 6], [10, 0]],
    )
    pieces = [
        _transform(template, angle, offset, index)
        for index, (template, angle, offset) in enumerate(
            zip(
                templates,
                (27.0, -38.0, 71.0, 143.0),
                ((14, 10), (5, 18), (17, 22), (8, 5)),
            ),
            start=1,
        )
    ]

    solution = solve_puzzle_to_rectangle(pieces)

    assert solution.mode == "known-template"
    assert {item.piece_id for item in solution.placements} == {1, 2, 3, 4}
    assert polygon_area(solution.rectangle_vertices_cm) == pytest.approx(60.0)
    for placement in solution.placements:
        assert -180.0 <= placement.rotation_deg < 180.0
        np.testing.assert_allclose(
            placement.target_center_cm,
            polygon_centroid(placement.target_vertices_cm),
            atol=1e-6,
        )


def test_generic_three_piece_rectangle_uses_every_piece_once():
    target = (
        [[0, 0], [2, 0], [2, 4], [0, 4]],
        [[2, 0], [5, 0], [5, 2], [2, 2]],
        [[2, 2], [5, 2], [5, 4], [2, 4]],
    )
    pieces = [
        _transform(polygon, angle, offset, piece_id)
        for polygon, angle, offset, piece_id in zip(
            target,
            (20.0, -35.0, 88.0),
            ((11, 7), (3, 14), (15, 18)),
            (10, 11, 12),
        )
    ]

    solution = solve_puzzle_to_rectangle(pieces)

    assert solution.mode == "generic"
    assert {item.piece_id for item in solution.placements} == {10, 11, 12}
    target_area = polygon_area(solution.rectangle_vertices_cm)
    pieces_area = sum(polygon_area(item.target_vertices_cm) for item in solution.placements)
    assert target_area == pytest.approx(pieces_area, abs=0.05)


@pytest.mark.parametrize("count", [2, 6])
def test_solver_rejects_piece_count_outside_three_to_five(count):
    pieces = [
        _transform([[0, 0], [1, 0], [1, 1], [0, 1]], 0, (2 * i, 0), i)
        for i in range(count)
    ]
    with pytest.raises(PuzzleSolveError, match="3.*5"):
        solve_puzzle_to_rectangle(pieces)


def test_solver_rejects_duplicate_ids():
    pieces = [
        _transform([[0, 0], [1, 0], [1, 1], [0, 1]], 0, (2 * i, 0), 1)
        for i in range(3)
    ]
    with pytest.raises(PuzzleSolveError, match="ID"):
        solve_puzzle_to_rectangle(pieces)


def test_piece_placement_rejects_target_center_inconsistent_with_polygon():
    with pytest.raises(PuzzleSolveError, match="目标中心"):
        PiecePlacement(
            piece_id=1,
            start_center_cm=np.array([0.5, 0.5]),
            rotation_deg=0.0,
            target_center_cm=np.array([9.0, 9.0]),
            target_vertices_cm=np.array([[0, 0], [1, 0], [1, 1], [0, 1]]),
        )


def test_rectangular_validation_rejects_gap_even_with_high_bounding_fill():
    polygons = {
        1: np.array([[0, 0], [4.9, 0], [4.9, 10], [0, 10]], dtype=float),
        2: np.array([[5.1, 0], [10, 0], [10, 10], [5.1, 10]], dtype=float),
    }
    with pytest.raises(PuzzleSolveError, match="缺口"):
        validate_rectangular_layout(polygons)


def test_rectangular_validation_rejects_overlap():
    polygons = {
        1: np.array([[0, 0], [6, 0], [6, 10], [0, 10]], dtype=float),
        2: np.array([[5, 0], [10, 0], [10, 10], [5, 10]], dtype=float),
    }
    with pytest.raises(PuzzleSolveError, match="重叠"):
        validate_rectangular_layout(polygons)


def test_non_convex_piece_is_rejected():
    with pytest.raises(PuzzleSolveError, match="凸多边形"):
        PuzzlePieceGeometry(
            piece_id=9,
            vertices_cm=np.array([[0, 0], [2, 0], [1, 0.5], [2, 2], [0, 2]]),
            center_cm=np.array([1, 1]),
            area_cm2=3.0,
        )


def test_four_equal_squares_fall_back_to_generic_solver():
    pieces = [
        _transform(
            [[0, 0], [1, 0], [1, 1], [0, 1]],
            angle,
            offset,
            piece_id,
        )
        for piece_id, angle, offset in zip(
            (20, 21, 22, 23),
            (0.0, 25.0, -40.0, 90.0),
            ((1, 1), (4, 2), (7, 3), (10, 4)),
        )
    ]
    solution = solve_puzzle_to_rectangle(pieces)
    assert solution.mode == "generic"
    assert len(solution.placements) == 4


def test_generic_five_square_strip_uses_all_pieces():
    pieces = [
        _transform(
            [[0, 0], [1, 0], [1, 1], [0, 1]],
            13.0 * index,
            (3.0 * index, 2.0 * (index % 2)),
            30 + index,
        )
        for index in range(5)
    ]
    solution = solve_puzzle_to_rectangle(pieces)
    assert solution.mode == "generic"
    assert {item.piece_id for item in solution.placements} == set(range(30, 35))


def test_valid_pieces_without_compatible_shared_edges_are_rejected():
    pieces = [
        _transform(
            [[0, 0], [size, 0], [size, size], [0, size]],
            0.0,
            (5.0 * index, 0.0),
            40 + index,
        )
        for index, size in enumerate((1.0, 2.0, 3.0))
    ]
    with pytest.raises(PuzzleSolveError, match="共享切边"):
        solve_puzzle_to_rectangle(pieces)


def test_noisy_known_template_that_is_not_a_rectangle_falls_back():
    templates = (
        [[0, 6], [2, 6], [3.6, 4.8], [0, 4]],
        [[0, 4], [3.6, 4.8], [7.6, 1.8], [0, 3]],
        [[0, 3], [7.6, 1.8], [10, 0], [0, 0]],
        [[2, 6], [10, 6], [10, 0]],
    )
    distorted = [np.asarray(points, dtype=float).copy() for points in templates]
    distorted[0][1] += np.array([0.55, -0.35])
    pieces = [
        _transform(points, angle, offset, piece_id)
        for piece_id, points, angle, offset in zip(
            (1, 2, 3, 4),
            distorted,
            (17.0, -22.0, 40.0, 91.0),
            ((2, 3), (8, 2), (3, 12), (13, 8)),
        )
    ]
    assert solve_known_template_pieces(pieces) is None
