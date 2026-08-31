"""摄像头和业务算法之间共享的碎片观测数据。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .coordinates import image_to_world_points


Point = tuple[float, float]


@dataclass(frozen=True)
class PieceObservation:
    """一块碎片在 A4 左下角、y 向上坐标系中的检测结果。"""

    piece_id: int
    center_cm: Point
    vertices_cm: tuple[Point, ...]
    area_cm2: float


def pixel_piece_to_observation(
    piece_id: int,
    center_px: tuple[float, float],
    vertices_px: Iterable[tuple[float, float]],
    area_px: float,
    warp_size_px: tuple[float, float] = (840, 1188),
    a4_size_cm: tuple[float, float] = (21.0, 29.7),
) -> PieceObservation:
    """把透视矫正图像中的像素几何转换为 A4 厘米坐标。"""
    warp_width, warp_height = warp_size_px
    a4_width, a4_height = a4_size_cm
    vertices = tuple(vertices_px)

    if warp_width <= 1 or warp_height <= 1:
        raise ValueError("透视矫正图像宽高必须大于 1 像素")
    if a4_width <= 0 or a4_height <= 0:
        raise ValueError("A4 纸尺寸必须为正数")
    if len(vertices) < 3:
        raise ValueError("碎片轮廓至少需要三个顶点")
    if area_px < 0:
        raise ValueError("碎片面积不能为负数")

    points_px = (center_px, *vertices)
    points_cm = image_to_world_points(
        points_px,
        (int(warp_width), int(warp_height)),
        (a4_width, a4_height),
    )
    scale_x = (warp_width - 1) / a4_width
    scale_y = (warp_height - 1) / a4_height

    def rounded(point) -> Point:
        return round(float(point[0]), 6), round(float(point[1]), 6)

    return PieceObservation(
        piece_id=piece_id,
        center_cm=rounded(points_cm[0]),
        vertices_cm=tuple(rounded(point) for point in points_cm[1:]),
        area_cm2=round(float(area_px) / (scale_x * scale_y), 6),
    )
