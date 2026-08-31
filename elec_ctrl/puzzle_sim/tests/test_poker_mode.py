from __future__ import annotations

import pytest

from puzzle_sim.poker_mode import build_text_report


@pytest.mark.parametrize(
    ("start_x", "end_x", "start_mark", "end_mark"),
    [
        (22.0, 7.0, "✓", "✓"),
        (7.0, 7.0, "✗", "✓"),
        (22.0, 22.0, "✓", "✗"),
    ],
)
def test_report_checks_robot_workspace_halves(
    start_x, end_x, start_mark, end_mark
):
    report = build_text_report(
        seed=7,
        cut_mode="poly",
        rect_w=6.3,
        rect_h=9.0,
        rect_origin=(7.35, 2.0),
        detected=[],
        matched=[],
        result={
            "pieces": [
                {
                    "id": 1,
                    "start": {"center_cm": [start_x, 10.5]},
                    "end": {"center_cm": [end_x, 10.5]},
                    "rotation": {"delta_deg": 0.0},
                }
            ]
        },
    )

    assert f"起点全部在散落区   : {start_mark}" in report
    assert f"终点全部在目标区   : {end_mark}" in report
