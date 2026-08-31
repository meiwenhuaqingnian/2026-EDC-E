import numpy as np
import json

from puzzle_sim.plan_output import format_solution_table, write_solution_plan
from puzzle_sim.serial_transport import load_motion_commands
from puzzle_sim.puzzle_solver import PiecePlacement, PuzzleSolution


def _solution():
    return PuzzleSolution(
        placements=(
            PiecePlacement(
                piece_id=2,
                start_center_cm=np.array([4.0, 3.0]),
                rotation_deg=15.0,
                target_center_cm=np.array([2.0, 2.0]),
                target_vertices_cm=np.array([[1, 1], [3, 1], [3, 3], [1, 3]]),
            ),
            PiecePlacement(
                piece_id=1,
                start_center_cm=np.array([1.25, 2.5]),
                rotation_deg=-30.0,
                target_center_cm=np.array([7.0, 8.5]),
                target_vertices_cm=np.array([[6, 8], [8, 8], [8, 9], [6, 9]]),
            ),
        ),
        rectangle_vertices_cm=np.array([[0, 0], [10, 0], [10, 10], [0, 10]]),
        score=0.98,
        mode="generic",
    )


def test_solution_table_has_stable_columns_and_sorted_rows():
    text = format_solution_table(_solution())
    lines = text.splitlines()

    assert "碎片ID" in lines[0]
    assert "起点中心 (cm)" in lines[0]
    assert "旋转角" in lines[0]
    assert "终点中心 (cm)" in lines[0]
    assert "(1.25, 2.50)" in text
    assert "-30.00°" in text
    assert "(7.00, 8.50)" in text
    assert text.index("碎片 1") < text.index("碎片 2")
    assert "求解模式: generic" in text


def test_solution_table_honors_decimal_count_without_mutating_solution():
    solution = _solution()
    before = solution.placements[0].target_vertices_cm.copy()

    text = format_solution_table(solution, decimals=3)

    assert "(4.000, 3.000)" in text
    assert "+15.000°" in text
    np.testing.assert_array_equal(solution.placements[0].target_vertices_cm, before)


def test_write_solution_plan_emits_serial_compatible_json(tmp_path):
    solution = PuzzleSolution(
        placements=(
            PiecePlacement(
                piece_id=1,
                start_center_cm=np.array([22.0, 18.0]),
                rotation_deg=30.0,
                target_center_cm=np.array([7.0, 6.5]),
                target_vertices_cm=np.array(
                    [[6.0, 5.5], [8.0, 5.5], [8.0, 7.5], [6.0, 7.5]]
                ),
            ),
        ),
        rectangle_vertices_cm=np.array(
            [[6.0, 5.5], [8.0, 5.5], [8.0, 7.5], [6.0, 7.5]]
        ),
        score=0.98,
        mode="generic",
    )
    path = tmp_path / "piece_plan.json"

    assert write_solution_plan(solution, path) == path

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["coordinate_system"]["origin"] == "A4 bottom-right"
    assert data["coordinate_system"]["x_axis"] == "up"
    assert data["coordinate_system"]["y_axis"] == "left"
    assert data["solver"]["mode"] == "generic"
    assert data["pieces"][0]["start"]["center_cm"] == [22.0, 18.0]
    assert data["pieces"][0]["rotation"]["delta_deg"] == 30.0
    assert data["pieces"][0]["end"]["center_cm"] == [7.0, 6.5]
    assert load_motion_commands(path)[0].piece_id == 1
