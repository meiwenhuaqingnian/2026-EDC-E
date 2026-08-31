import numpy as np
import pytest

from puzzle_sim.coordinates import (
    image_to_world_point,
    image_to_world_points,
    internal_to_robot_point,
    internal_to_robot_points,
    robot_to_internal_points,
    target_rect_origin,
    world_to_image_point,
    world_to_image_points,
)


IMAGE_SIZE = (1050, 1485)
A4_SIZE = (21.0, 29.7)


def test_internal_a4_corners_map_to_bottom_right_robot_frame():
    assert internal_to_robot_point((0.0, 0.0)) == (0.0, 21.0)
    assert internal_to_robot_point((21.0, 0.0)) == (0.0, 0.0)
    assert internal_to_robot_point((21.0, 29.7)) == (29.7, 0.0)
    assert internal_to_robot_point((0.0, 29.7)) == (29.7, 21.0)


def test_internal_robot_points_round_trip():
    points = np.array(
        [[0.0, 0.0], [10.5, 14.85], [21.0, 29.7]],
        dtype=np.float64,
    )

    restored = robot_to_internal_points(internal_to_robot_points(points))

    np.testing.assert_allclose(restored, points, atol=1e-12)


def test_robot_conversion_rejects_malformed_points():
    with pytest.raises(ValueError, match="形状"):
        internal_to_robot_points(np.zeros((2, 3)))


def test_a4_world_corners_map_to_valid_image_corners():
    assert world_to_image_point((0.0, 0.0), IMAGE_SIZE) == (0.0, 1484.0)
    assert world_to_image_point((21.0, 0.0), IMAGE_SIZE) == (
        1049.0,
        1484.0,
    )
    assert world_to_image_point((21.0, 29.7), IMAGE_SIZE) == (
        1049.0,
        0.0,
    )
    assert world_to_image_point((0.0, 29.7), IMAGE_SIZE) == (0.0, 0.0)


def test_world_image_points_round_trip():
    points = np.array(
        [[0.0, 0.0], [10.5, 14.85], [21.0, 29.7]],
        dtype=np.float64,
    )

    pixels = world_to_image_points(points, IMAGE_SIZE, A4_SIZE)
    restored = image_to_world_points(pixels, IMAGE_SIZE, A4_SIZE)

    np.testing.assert_allclose(restored, points, atol=1e-12)


def test_scalar_image_world_round_trip():
    world = image_to_world_point((524.5, 742.0), IMAGE_SIZE)

    assert world == pytest.approx((10.5, 14.85))
    assert world_to_image_point(world, IMAGE_SIZE) == pytest.approx(
        (524.5, 742.0)
    )


def test_target_rect_origin_is_bottom_left_of_configured_center():
    assert target_rect_origin(
        width_cm=6.0,
        height_cm=9.0,
        center_cm=(10.5, 7.0),
    ) == (7.5, 2.5)


@pytest.mark.parametrize(
    ("image_size", "world_size"),
    [
        ((1, 1485), A4_SIZE),
        (IMAGE_SIZE, (0.0, 29.7)),
    ],
)
def test_coordinate_conversion_rejects_invalid_extents(
    image_size, world_size
):
    with pytest.raises(ValueError):
        world_to_image_point((0.0, 0.0), image_size, world_size)
