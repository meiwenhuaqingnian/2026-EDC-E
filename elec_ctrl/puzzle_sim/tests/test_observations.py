import pytest

from puzzle_sim.coordinates import image_to_world_point
from puzzle_sim.observations import pixel_piece_to_observation


def test_pixel_piece_uses_a4_bottom_left_centimetres():
    result = pixel_piece_to_observation(
        piece_id=3,
        center_px=(419.5, 593.5),
        vertices_px=((0, 1187), (839, 1187), (839, 0)),
        area_px=839 * 1187 / 4,
    )

    assert result.piece_id == 3
    assert result.center_cm == (10.5, 14.85)
    assert result.vertices_cm == (
        (0.0, 0.0),
        (21.0, 0.0),
        (21.0, 29.7),
    )
    assert result.area_cm2 == pytest.approx(21.0 * 29.7 / 4)


def test_camera_observation_uses_common_image_world_conversion():
    result = pixel_piece_to_observation(
        piece_id=1,
        center_px=(0, 0),
        vertices_px=((0, 0), (10, 0), (0, 10)),
        area_px=50,
    )

    assert result.center_cm == image_to_world_point((0, 0), (840, 1188))
    assert result.center_cm == (0.0, 29.7)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"warp_size_px": (0, 1188)},
        {"a4_size_cm": (21.0, 0)},
        {"vertices_px": ((0, 0), (1, 1))},
    ],
)
def test_pixel_piece_rejects_invalid_geometry(kwargs):
    defaults = {
        "piece_id": 1,
        "center_px": (10, 10),
        "vertices_px": ((0, 0), (20, 0), (10, 20)),
        "area_px": 100,
    }
    defaults.update(kwargs)

    with pytest.raises(ValueError):
        pixel_piece_to_observation(**defaults)
