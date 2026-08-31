"""A4 笛卡尔世界坐标与 OpenCV 图像坐标之间的唯一转换边界。"""
from __future__ import annotations

from collections.abc import Iterable

import numpy as np


Point = tuple[float, float]
A4_INTERNAL_WIDTH_CM = 21.0


def _validated_scales(
    image_size_px: tuple[int, int],
    world_size_cm: tuple[float, float],
) -> tuple[float, float, int]:
    width_px, height_px = image_size_px
    width_cm, height_cm = world_size_cm
    if width_px <= 1 or height_px <= 1:
        raise ValueError("图像宽高必须大于 1 像素")
    if width_cm <= 0 or height_cm <= 0:
        raise ValueError("世界坐标范围必须为正数")
    return (
        (width_px - 1) / width_cm,
        (height_px - 1) / height_cm,
        height_px,
    )


def _points_array(points: Iterable[tuple[float, float]]) -> np.ndarray:
    array = np.asarray(points, dtype=np.float64)
    if array.ndim != 2 or array.shape[1] != 2:
        raise ValueError("点数组形状必须为 (N, 2)")
    return array


def internal_to_robot_points(
    points_cm: Iterable[tuple[float, float]],
) -> np.ndarray:
    """左下角/x右/y上内部坐标转右下角/x上/y左机械臂坐标。"""
    points = _points_array(points_cm)
    if not np.all(np.isfinite(points)):
        raise ValueError("坐标必须为有限数")
    result = points.copy()
    result[:, 0] = points[:, 1]
    result[:, 1] = A4_INTERNAL_WIDTH_CM - points[:, 0]
    return result


def robot_to_internal_points(
    points_cm: Iterable[tuple[float, float]],
) -> np.ndarray:
    """右下角/x上/y左机械臂坐标转内部坐标。"""
    points = _points_array(points_cm)
    if not np.all(np.isfinite(points)):
        raise ValueError("坐标必须为有限数")
    result = points.copy()
    result[:, 0] = A4_INTERNAL_WIDTH_CM - points[:, 1]
    result[:, 1] = points[:, 0]
    return result


def internal_to_robot_point(point_cm: tuple[float, float]) -> Point:
    point = internal_to_robot_points([point_cm])[0]
    return float(point[0]), float(point[1])


def robot_to_internal_point(point_cm: tuple[float, float]) -> Point:
    point = robot_to_internal_points([point_cm])[0]
    return float(point[0]), float(point[1])


def world_to_image_points(
    points_cm: Iterable[tuple[float, float]],
    image_size_px: tuple[int, int],
    world_size_cm: tuple[float, float] = (21.0, 29.7),
) -> np.ndarray:
    """把左下角/y 向上的世界点转换为左上角/y 向下的图像点。"""
    scale_x, scale_y, height_px = _validated_scales(
        image_size_px,
        world_size_cm,
    )
    points = _points_array(points_cm)
    result = points.copy()
    result[:, 0] *= scale_x
    result[:, 1] = (height_px - 1) - result[:, 1] * scale_y
    return result


def image_to_world_points(
    points_px: Iterable[tuple[float, float]],
    image_size_px: tuple[int, int],
    world_size_cm: tuple[float, float] = (21.0, 29.7),
) -> np.ndarray:
    """把左上角/y 向下的图像点转换为左下角/y 向上的世界点。"""
    scale_x, scale_y, height_px = _validated_scales(
        image_size_px,
        world_size_cm,
    )
    points = _points_array(points_px)
    result = points.copy()
    result[:, 0] /= scale_x
    result[:, 1] = ((height_px - 1) - result[:, 1]) / scale_y
    return result


def world_to_image_point(
    point_cm: tuple[float, float],
    image_size_px: tuple[int, int],
    world_size_cm: tuple[float, float] = (21.0, 29.7),
) -> Point:
    point = world_to_image_points([point_cm], image_size_px, world_size_cm)[0]
    return float(point[0]), float(point[1])


def image_to_world_point(
    point_px: tuple[float, float],
    image_size_px: tuple[int, int],
    world_size_cm: tuple[float, float] = (21.0, 29.7),
) -> Point:
    point = image_to_world_points([point_px], image_size_px, world_size_cm)[0]
    return float(point[0]), float(point[1])


def target_rect_origin(
    width_cm: float,
    height_cm: float,
    center_cm: tuple[float, float],
) -> Point:
    """由目标矩形中心计算其左下角世界坐标。"""
    if width_cm <= 0 or height_cm <= 0:
        raise ValueError("目标矩形宽高必须为正数")
    return (
        center_cm[0] - width_cm / 2.0,
        center_cm[1] - height_cm / 2.0,
    )
