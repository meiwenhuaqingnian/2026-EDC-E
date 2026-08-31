from __future__ import annotations

import json

import numpy as np
import pytest

from puzzle_sim.full_solver_bridge import reconstruction_to_plan
from puzzle_sim.plan_output import write_solution_plan
from puzzle_sim.serial_transport import load_motion_commands
from 矩形框界定版 import pick_liu_nitian


def _current_reconstruction():
    return pick_liu_nitian.ReconstructionResult(
        mode="generic_relaxed",
        source_region="upper",
        plan=[
            {
                "piece_id": "piece_7",
                "pick_mm": [20.0, 30.0],
                "place_mm": [40.0, 200.0],
                "rotate_deg": 37.5,
                "target_polygon_mm": [
                    [30.0, 190.0],
                    [50.0, 190.0],
                    [50.0, 210.0],
                    [30.0, 210.0],
                ],
            }
        ],
        solver_info={
            "solution_accepted": True,
            "solution_score": 0.96,
        },
        pattern_info={},
        elapsed_ms=12.0,
    )


def test_current_reconstruction_converts_to_bottom_right_robot_centimetres():
    solution = reconstruction_to_plan(_current_reconstruction())
    placement = solution.placements[0]

    np.testing.assert_allclose(placement.start_center_cm, [26.7, 19.0])
    np.testing.assert_allclose(placement.target_center_cm, [9.7, 17.0])
    assert placement.rotation_deg == pytest.approx(-37.5)
    assert placement.piece_id == 7
    assert solution.mode == "generic_relaxed"
    assert solution.score == pytest.approx(0.96)


def test_converted_current_solution_writes_serial_compatible_plan(tmp_path):
    path = tmp_path / "piece_plan.json"
    write_solution_plan(reconstruction_to_plan(_current_reconstruction()), path)

    command = load_motion_commands(path)[0]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert command.piece_id == 7
    assert command.rotation_deg == pytest.approx(-37.5)
    assert data["solver"]["mode"] == "generic_relaxed"


def test_bridge_uses_measured_target_polygon_centroid_when_center_drifted():
    reconstruction = _current_reconstruction()
    reconstruction.plan[0]["measured_target_polygon_mm"] = [
        [32.0, 192.0],
        [52.0, 192.0],
        [52.0, 212.0],
        [32.0, 212.0],
    ]

    solution = reconstruction_to_plan(reconstruction)
    placement = solution.placements[0]

    np.testing.assert_allclose(placement.target_center_cm, [9.5, 16.8])
