from types import SimpleNamespace

import numpy as np
import pytest

from puzzle_sim import full_solver_bridge
from puzzle_sim.plan_output import solution_plan_data
from 矩形框界定版 import pick_liu_nitian as pick_algorithm


def _reconstruction(plan, solver_info=None, *, mode="unknown-white"):
    return SimpleNamespace(
        mode=mode,
        plan=plan,
        solver_info=solver_info or {"solution_score": 0.91},
    )


def test_reconstruction_to_plan_converts_coordinates_angle_and_rectangle():
    reconstruction = _reconstruction(
        [
            {
                "piece_id": "piece_3",
                "pick_mm": [20.0, 30.0],
                "place_mm": [30.0, 40.0],
                "rotate_deg": 30.0,
                "target_polygon_mm": [
                    [20.0, 30.0],
                    [40.0, 30.0],
                    [40.0, 50.0],
                    [20.0, 50.0],
                ],
            }
        ]
    )

    solution = full_solver_bridge.reconstruction_to_plan(reconstruction)

    assert solution.mode == "unknown-white"
    assert solution.score == pytest.approx(0.91)
    assert len(solution.placements) == 1
    placement = solution.placements[0]
    assert placement.piece_id == 3
    assert placement.start_center_cm == pytest.approx([26.7, 19.0])
    assert placement.target_center_cm == pytest.approx([25.7, 18.0])
    assert placement.rotation_deg == pytest.approx(-30.0)
    assert {
        tuple(np.round(point, 6))
        for point in placement.target_vertices_cm
    } == {
        (26.7, 19.0),
        (26.7, 17.0),
        (24.7, 17.0),
        (24.7, 19.0),
    }
    assert {
        tuple(np.round(point, 6))
        for point in solution.rectangle_vertices_cm
    } == {
        (26.7, 19.0),
        (26.7, 17.0),
        (24.7, 17.0),
        (24.7, 19.0),
    }


def _two_adjacent_square_plan():
    return [
        {
            "piece_id": "piece_1",
            "pick_mm": [30.0, 200.0],
            "place_mm": [30.0, 200.0],
            "rotate_deg": 0.0,
            "target_polygon_mm": [
                [20.0, 190.0],
                [40.0, 190.0],
                [40.0, 210.0],
                [20.0, 210.0],
            ],
        },
        {
            "piece_id": "piece_2",
            "pick_mm": [50.0, 200.0],
            "place_mm": [50.0, 200.0],
            "rotate_deg": 0.0,
            "target_polygon_mm": [
                [40.0, 190.0],
                [60.0, 190.0],
                [60.0, 210.0],
                [40.0, 210.0],
            ],
        },
    ]


def test_unknown_white_adds_five_mm_edge_to_edge_clearance():
    reconstruction = _reconstruction(_two_adjacent_square_plan())

    solution = full_solver_bridge.reconstruction_to_plan(reconstruction)

    first, second = solution.placements
    assert first.target_center_cm == pytest.approx([9.7, 18.25])
    assert second.target_center_cm == pytest.approx([9.7, 15.75])
    assert (
        np.min(first.target_vertices_cm[:, 1])
        - np.max(second.target_vertices_cm[:, 1])
    ) == pytest.approx(0.5)


def test_non_white_mode_keeps_adjacent_edges_touching():
    reconstruction = _reconstruction(
        _two_adjacent_square_plan(),
        mode="unknown-pattern",
    )

    solution = full_solver_bridge.reconstruction_to_plan(reconstruction)

    first, second = solution.placements
    assert first.target_center_cm == pytest.approx([9.7, 18.0])
    assert second.target_center_cm == pytest.approx([9.7, 16.0])
    assert (
        np.min(first.target_vertices_cm[:, 1])
        - np.max(second.target_vertices_cm[:, 1])
    ) == pytest.approx(0.0)


@pytest.mark.parametrize(
    ("plan", "message"),
    [
        ([], "恢复方案不能为空"),
        (
            [
                {
                    "piece_id": "bad-id",
                    "pick_mm": [20.0, 30.0],
                    "place_mm": [30.0, 40.0],
                    "rotate_deg": 0.0,
                    "target_polygon_mm": [[0, 0], [1, 0], [0, 1]],
                }
            ],
            "碎片 ID",
        ),
    ],
)
def test_reconstruction_to_plan_rejects_invalid_plan(plan, message):
    with pytest.raises(ValueError, match=message):
        full_solver_bridge.reconstruction_to_plan(_reconstruction(plan))


def test_reconstruction_to_plan_accepts_real_noisy_fixed_solver_output():
    geometry = __import__(
        "矩形框界定版.pick_rdk_solver_complete.puzzle_vision.geometry",
        fromlist=["polygon_centroid"],
    )
    observations = []
    for index, template in enumerate(
        pick_algorithm.SOLVER_CONFIG["fixed"]["pieces"],
        start=1,
    ):
        polygon = np.asarray(template["vertices_mm"], dtype=np.float64)
        polygon = polygon + [10.0, 20.0]
        polygon[0] += [0.35, -0.2]
        center = geometry.polygon_centroid(polygon)
        lengths = geometry.edge_lengths(polygon)
        observations.append(
            pick_algorithm.PieceObservation(
                id=f"piece_{index}",
                polygon_mm=polygon,
                contour_px=np.empty((0, 1, 2), dtype=np.int32),
                centroid_mm=center,
                pickup_mm=center,
                area_mm2=geometry.polygon_area(polygon),
                perimeter_mm=float(np.sum(lengths)),
                edge_lengths_mm=lengths,
            )
        )

    plan, solver_info = pick_algorithm.solve_fixed(
        observations,
        pick_algorithm.fixed_config_for_source("upper"),
    )
    reconstruction = SimpleNamespace(
        mode="fixed",
        plan=plan,
        solver_info=solver_info,
    )

    solution = full_solver_bridge.reconstruction_to_plan(reconstruction)
    data = solution_plan_data(solution)

    assert len(solution.placements) == 4
    assert data["piece_count"] == 4
