from __future__ import annotations

import numpy as np
import pytest

from puzzle_sim.app_config import PuzzleMode
from puzzle_sim.observations import PieceObservation
from puzzle_sim.puzzle_solver import (
    PiecePlacement,
    PuzzleSolution,
    polygon_centroid,
)


def _observations():
    return [
        PieceObservation(
            piece_id=1,
            center_cm=(4.0, 22.0),
            vertices_cm=((3.0, 21.0), (5.0, 21.0), (5.0, 23.0), (3.0, 23.0)),
            area_cm2=4.0,
        ),
        PieceObservation(
            piece_id=2,
            center_cm=(9.0, 22.0),
            vertices_cm=((8.0, 21.0), (10.0, 21.0), (10.0, 23.0), (8.0, 23.0)),
            area_cm2=4.0,
        ),
        PieceObservation(
            piece_id=3,
            center_cm=(14.0, 22.0),
            vertices_cm=((13.0, 21.0), (15.0, 21.0), (15.0, 23.0), (13.0, 23.0)),
            area_cm2=4.0,
        ),
    ]


def _raw_solution():
    polygons = (
        np.array([[0, 0], [2, 0], [2, 2], [0, 2]], dtype=float),
        np.array([[2, 0], [4, 0], [4, 2], [2, 2]], dtype=float),
        np.array([[4, 0], [6, 0], [6, 2], [4, 2]], dtype=float),
    )
    return PuzzleSolution(
        placements=tuple(
            PiecePlacement(
                piece_id=index,
                start_center_cm=np.array([index * 5.0 - 1.0, 22.0]),
                rotation_deg=10.0 * index,
                target_center_cm=polygon_centroid(polygon),
                target_vertices_cm=polygon,
            )
            for index, polygon in enumerate(polygons, start=1)
        ),
        rectangle_vertices_cm=np.array(
            [[0, 0], [6, 0], [6, 2], [0, 2]], dtype=float
        ),
        score=0.99,
        mode="generic",
    )


def test_mode_one_prefers_known_template_and_centres_target():
    from puzzle_sim.camera_planning import solve_camera_observations

    calls = []

    def known(geometries):
        calls.append(("known", geometries))
        return _raw_solution()

    def generic(_geometries):
        raise AssertionError("固定模板成功后不得调用通用求解")

    solution = solve_camera_observations(
        _observations(),
        PuzzleMode.SELF_PREPARED,
        target_center_cm=(10.5, 7.0),
        known_solver=known,
        generic_solver=generic,
    )

    assert [name for name, _ in calls] == ["known"]
    np.testing.assert_allclose(
        polygon_centroid(solution.rectangle_vertices_cm),
        [10.5, 7.0],
    )
    assert all(item.start_center_cm[1] > 14.85 for item in solution.placements)
    assert all(item.target_center_cm[1] < 14.85 for item in solution.placements)


def test_mode_one_falls_back_to_generic_when_template_does_not_match():
    from puzzle_sim.camera_planning import solve_camera_observations

    calls = []

    def known(geometries):
        calls.append(("known", geometries))
        return None

    def generic(geometries):
        calls.append(("generic", geometries))
        return _raw_solution()

    solution = solve_camera_observations(
        _observations(),
        PuzzleMode.SELF_PREPARED,
        known_solver=known,
        generic_solver=generic,
    )

    assert [name for name, _ in calls] == ["known", "generic"]
    assert solution.mode == "generic"


@pytest.mark.parametrize("mode", [PuzzleMode.ONSITE_WHITE, PuzzleMode.POKER])
def test_unknown_modes_use_generic_solver_directly(mode):
    from puzzle_sim.camera_planning import solve_camera_observations

    calls = []

    solution = solve_camera_observations(
        _observations(),
        mode,
        known_solver=lambda _geometries: pytest.fail(
            "未知模式不得调用固定模板"
        ),
        generic_solver=lambda geometries: calls.append(geometries)
        or _raw_solution(),
    )

    assert len(calls) == 1
    assert solution.mode == "generic"


def test_observations_are_copied_into_solver_geometry():
    from puzzle_sim.camera_planning import observations_to_geometries

    observations = _observations()
    geometries = observations_to_geometries(observations)

    assert [item.piece_id for item in geometries] == [1, 2, 3]
    np.testing.assert_allclose(geometries[0].center_cm, [4.0, 22.0])
    assert not geometries[0].vertices_cm.flags.writeable
