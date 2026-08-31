import json

from puzzle_sim import constants as C
from puzzle_sim.app_config import PuzzleMode, RunConfig
from puzzle_sim import plan_pieces, poker_mode


def test_simulation_pipeline_emits_bottom_right_robot_json(tmp_path, monkeypatch):
    monkeypatch.setattr(poker_mode, "OUTPUT_DIR", tmp_path)

    exit_code = poker_mode.run_poker(
        RunConfig(mode=PuzzleMode.POKER, seed=7, cut_mode="poly")
    )

    assert exit_code == 0
    result = json.loads(
        (tmp_path / "piece_plan.json").read_text(encoding="utf-8")
    )
    assert result["coordinate_system"] == {
        "origin": "A4 bottom-right",
        "x_axis": "up",
        "y_axis": "left",
        "length_unit": "cm",
        "angle_unit": "rad and deg",
        "angle_positive": "counter-clockwise",
        "rotation_delta": (
            "end theta - start theta, normalized to (-pi, pi]"
        ),
    }

    assert len(result["pieces"]) == 4
    assert all(
        piece["start"]["center_cm"][0] > C.A4_MID_Y
        for piece in result["pieces"]
    )
    assert all(
        piece["end"]["center_cm"][0] < C.A4_MID_Y
        for piece in result["pieces"]
    )
    ox, oy = result["target_rect"]["origin_cm"]
    assert 0 <= ox < C.A4_MID_Y
    assert 0 <= oy <= C.A4_W_CM


def test_plan_pieces_entrypoint_emits_swapped_robot_workspace_zones(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(plan_pieces, "OUTPUT_DIR", tmp_path)

    plan_pieces.main()

    result = json.loads(
        (tmp_path / "piece_plan.json").read_text(encoding="utf-8")
    )
    assert all(
        piece["start"]["center_cm"][0] > C.A4_MID_Y
        for piece in result["pieces"]
    )
    assert all(
        piece["end"]["center_cm"][0] < C.A4_MID_Y
        for piece in result["pieces"]
    )
