import math

import numpy as np

from puzzle_sim import constants as C
from puzzle_sim.detector import segment_foreground
from puzzle_sim.geometry import transform_points
from puzzle_sim.scatter import build_scene
from puzzle_sim.texture import make_card_face


def _scene(seed: int = 7):
    rect_w, rect_h = C.CARD_WIDTH_CM, C.CARD_HEIGHT_CM
    rect_origin = (
        (C.A4_W_CM - rect_w) / 2.0,
        2.0,
    )
    card = make_card_face(
        width_cm=rect_w,
        height_cm=rect_h,
        rank="A",
        suit="spade",
    )
    scene, _ = build_scene(
        card_img=card,
        rect_w=rect_w,
        rect_h=rect_h,
        rect_origin=rect_origin,
        cut_mode="poly",
        n_pieces=4,
        seed=seed,
    )
    return scene


def test_scattered_pieces_are_wholly_in_internal_upper_zone():
    scene = _scene()

    for piece in scene.scattered_pieces:
        _, y_min, _, y_max = piece.world_polygon().bounding_box()
        assert C.A4_MID_Y < y_min <= y_max <= C.A4_H_CM


def test_target_rectangle_is_wholly_in_internal_lower_zone():
    scene = _scene()
    ox, oy = scene.target_rect.origin
    corners = scene.target_rect.world_corners()

    assert (ox, oy) == (corners[:, 0].min(), corners[:, 1].min())
    assert 0.0 <= oy
    assert oy + scene.target_rect.height < C.A4_MID_Y


def test_segment_foreground_only_processes_image_rows_for_internal_upper_half():
    image = np.full((40, 30, 3), 235, dtype=np.uint8)
    image[3:12, 5:20] = 20
    image[26:35, 5:20] = 20

    mask, _ = segment_foreground(
        image,
        bg_color=np.array([235, 235, 235], dtype=np.uint8),
    )

    upper_end = image.shape[0] // 2 - 2
    assert np.any(mask[:upper_end])
    assert np.all(mask[upper_end:] == 0)


def test_positive_ninety_degrees_is_counter_clockwise():
    transformed = transform_points(
        np.array([[1.0, 0.0]]),
        (0.0, 0.0, math.pi / 2),
    )

    np.testing.assert_allclose(transformed, [[0.0, 1.0]], atol=1e-12)
