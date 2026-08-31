from puzzle_sim import constants as C
from verify_no_overlap import audit_one_scene, run_audit


def test_audit_accepts_scattered_pieces_in_internal_upper_region():
    """The audit must validate the swapped upper-half scatter workspace."""
    summary = run_audit(
        seeds=[0],
        cut_modes=("poly", "guillotine", "grid"),
        rect_w=6.3,
        rect_h=9.0,
        save_viz=False,
    )

    assert summary["passed"] == 3
    assert summary["failed"] == 0


def test_audit_creates_target_rectangle_wholly_in_internal_lower_region():
    """The audit scene must place the target rectangle below the divider."""
    result, scene = audit_one_scene(
        seed=0,
        cut_mode="poly",
        n_pieces=4,
        rect_w=6.3,
        rect_h=9.0,
        x_lo=1.0,
        x_hi=C.A4_W_CM - 1.0,
        y_lo=C.A4_MID_Y + 1.0,
        y_hi=C.A4_H_CM - 1.0,
    )

    target_corners = scene.target_rect.world_corners()
    assert target_corners[:, 1].min() >= 1.0
    assert target_corners[:, 1].max() <= C.A4_MID_Y - 1.0
    assert result.target_out_of_bounds == []


def test_audit_accepts_target_inside_a4_and_strictly_below_divider():
    """Target placement does not inherit the scattered-piece 1 cm inset."""
    result, _ = audit_one_scene(
        seed=0,
        cut_mode="poly",
        n_pieces=4,
        rect_w=9.0,
        rect_h=12.0,
        x_lo=1.0,
        x_hi=C.A4_W_CM - 1.0,
        y_lo=C.A4_MID_Y + 1.0,
        y_hi=C.A4_H_CM - 1.0,
        rect_origin=(6.0, 2.0),
    )

    assert result.target_out_of_bounds == []


def test_audit_rejects_target_touching_divider():
    """The target rectangle must remain strictly below the divider."""
    result, _ = audit_one_scene(
        seed=0,
        cut_mode="poly",
        n_pieces=4,
        rect_w=9.0,
        rect_h=12.0,
        x_lo=1.0,
        x_hi=C.A4_W_CM - 1.0,
        y_lo=C.A4_MID_Y + 1.0,
        y_hi=C.A4_H_CM - 1.0,
        rect_origin=(6.0, C.A4_MID_Y - 12.0),
    )

    assert result.target_out_of_bounds == ["target_rect"]


def test_audit_rejects_target_rectangle_outside_internal_lower_region():
    """Target placement outside the lower workspace must fail the audit."""
    result, _ = audit_one_scene(
        seed=0,
        cut_mode="poly",
        n_pieces=4,
        rect_w=6.3,
        rect_h=9.0,
        x_lo=1.0,
        x_hi=C.A4_W_CM - 1.0,
        y_lo=C.A4_MID_Y + 1.0,
        y_hi=C.A4_H_CM - 1.0,
        rect_origin=((C.A4_W_CM - 6.3) / 2.0, C.A4_MID_Y + 2.0),
    )

    assert result.passed is False
    assert result.target_out_of_bounds == ["target_rect"]
