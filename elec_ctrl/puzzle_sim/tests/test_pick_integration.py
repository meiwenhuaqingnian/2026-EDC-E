import numpy as np

import pick
from puzzle_sim.puzzle_solver import PuzzleSolveError


def _piece(piece_id=1):
    return pick.DetectedPiece(
        piece_id=piece_id,
        center_x=420,
        center_y=594,
        center_y_image=594,
        area_px=10_000.0,
        vertices=[(320, 494), (520, 494), (520, 694), (320, 694)],
        contour=np.zeros((4, 1, 2), dtype=np.int32),
        polygon=np.zeros((4, 1, 2), dtype=np.int32),
    )


def test_camera_index_preserves_current_local_choice():
    assert pick.CAMERA_INDEX == 1


def test_non_p_key_does_not_invoke_solver():
    calls = []
    previous = object()

    solution, message = pick.handle_puzzle_key(
        ord("x"),
        [_piece()],
        previous,
        solve_fn=lambda pieces: calls.append(pieces),
    )

    assert solution is previous
    assert message is None
    assert calls == []


def test_p_key_snapshots_centimetre_geometry_and_invokes_once():
    calls = []
    expected = object()
    detected = _piece()

    solution, message = pick.handle_puzzle_key(
        ord("P"),
        [detected],
        None,
        solve_fn=lambda pieces: calls.append(pieces) or expected,
    )

    assert solution is expected
    assert message is None
    assert len(calls) == 1
    geometry = calls[0][0]
    expected_vertices = np.array(detected.vertices, dtype=float)
    expected_vertices[:, 0] *= 21.0 / (pick.WARP_WIDTH - 1)
    expected_vertices[:, 1] *= 29.7 / (pick.WARP_HEIGHT - 1)
    np.testing.assert_allclose(
        geometry.center_cm,
        pick.polygon_centroid(expected_vertices),
    )
    detected.vertices[0] = (0, 0)
    assert geometry.vertices_cm[0, 0] != 0


def test_cartesian_boundary_maps_to_last_valid_warp_pixel():
    converted = pick.cartesian_cm_to_warp_image(
        np.array([[0.0, 0.0], [21.0, 29.7]])
    )
    np.testing.assert_allclose(
        converted,
        [[0.0, pick.WARP_HEIGHT - 1], [pick.WARP_WIDTH - 1, 0.0]],
    )


def test_p_without_pieces_returns_message_and_clears_old_solution():
    old = object()
    solution, message = pick.handle_puzzle_key(
        ord("p"), [], old, solve_fn=lambda pieces: object()
    )
    assert solution is None
    assert "没有" in message


def test_solver_failure_returns_reason_and_clears_old_solution():
    def fail(_pieces):
        raise PuzzleSolveError("固定失败原因")

    solution, message = pick.handle_puzzle_key(ord("p"), [_piece()], object(), fail)

    assert solution is None
    assert message == "固定失败原因"
