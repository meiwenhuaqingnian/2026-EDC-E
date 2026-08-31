"""背景 Lab 色差碎片掩膜与凸多边形识别。

实现来自用户提供的标定区域碎片识别代码，并适配当前拼接器的数据接口。
"""

from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

from .config import (
    A4_HEIGHT_MM,
    A4_WIDTH_MM,
    MAX_AREA_TOLERANCE_FACTOR,
    MAX_PIECE_SIDES,
    MIN_AREA_TOLERANCE_FACTOR,
    MIN_PIECE_SHORT_SIDE_AT_840_PX,
    MIN_PIECE_SIDES,
    POLYGON_COLLINEAR_ANGLE_MIN_DEG,
    POLYGON_EPSILON_RATIO,
    SELF_PIECE_MAX_AREA_CM2,
    SELF_PIECE_MIN_AREA_CM2,
    SHAPE_BACKGROUND_BORDER_RATIO,
    SHAPE_CLOSE_ITERATIONS,
    SHAPE_CLOSE_KERNEL,
    SHAPE_LAB_DISTANCE_MIN,
    SHAPE_LAB_OTSU_SCALE,
    SHAPE_OPEN_KERNEL,
)


A4_AREA_CM2 = (A4_WIDTH_MM / 10.0) * (A4_HEIGHT_MM / 10.0)


def remove_nearly_collinear_vertices(
    polygon: np.ndarray,
) -> np.ndarray:
    """合并把同一条真实直边拆开的近 180° 伪顶点。"""
    points = polygon.reshape(-1, 2).astype(np.float32).tolist()
    while len(points) > MIN_PIECE_SIDES:
        angles = []
        for index in range(len(points)):
            current = np.asarray(points[index], dtype=np.float64)
            previous = np.asarray(
                points[(index - 1) % len(points)],
                dtype=np.float64,
            )
            following = np.asarray(
                points[(index + 1) % len(points)],
                dtype=np.float64,
            )
            first = previous - current
            second = following - current
            denominator = float(
                np.linalg.norm(first) * np.linalg.norm(second)
            )
            if denominator <= 1e-9:
                angle = 180.0
            else:
                cosine = float(
                    np.clip(
                        np.dot(first, second) / denominator,
                        -1.0,
                        1.0,
                    )
                )
                angle = float(np.degrees(np.arccos(cosine)))
            angles.append(angle)
        merge_index = int(np.argmax(angles))
        if (
            angles[merge_index]
            < POLYGON_COLLINEAR_ANGLE_MIN_DEG
        ):
            break
        points.pop(merge_index)
    return np.asarray(points, dtype=np.float32).reshape(-1, 1, 2)


def create_piece_mask(calibrated_region: np.ndarray) -> np.ndarray:
    """按像素与边缘背景的 Lab 色差分割带印刷图案的碎片。

    亮度阈值会把扑克牌上的黑线、红色花色误判为背景，图案一旦碰到
    切边就会把三角形识别成带假短边的四边形。Lab 背景色差能够同时
    保留白纸、红色和黑色印刷。
    """
    height, width = calibrated_region.shape[:2]
    border = max(
        5,
        int(
            round(
                min(height, width)
                * SHAPE_BACKGROUND_BORDER_RATIO
            )
        ),
    )
    samples = np.concatenate(
        [
            calibrated_region[:border].reshape(-1, 3),
            calibrated_region[-border:].reshape(-1, 3),
            calibrated_region[:, :border].reshape(-1, 3),
            calibrated_region[:, -border:].reshape(-1, 3),
        ],
        axis=0,
    )
    background_bgr = np.median(samples, axis=0).astype(np.uint8)
    image_lab = cv2.cvtColor(
        calibrated_region,
        cv2.COLOR_BGR2LAB,
    ).astype(np.float32)
    background_lab = cv2.cvtColor(
        background_bgr.reshape(1, 1, 3),
        cv2.COLOR_BGR2LAB,
    ).reshape(3).astype(np.float32)
    distance = np.linalg.norm(
        image_lab - background_lab,
        axis=2,
    )
    distance_u8 = np.clip(distance, 0, 255).astype(np.uint8)
    threshold_value, _ = cv2.threshold(
        distance_u8,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU,
    )
    effective_threshold = max(
        SHAPE_LAB_DISTANCE_MIN,
        float(threshold_value) * SHAPE_LAB_OTSU_SCALE,
    )
    mask = np.where(
        distance >= effective_threshold,
        255,
        0,
    ).astype(np.uint8)

    open_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (SHAPE_OPEN_KERNEL, SHAPE_OPEN_KERNEL),
    )
    mask = cv2.morphologyEx(
        mask,
        cv2.MORPH_OPEN,
        open_kernel,
        iterations=1,
    )

    close_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (SHAPE_CLOSE_KERNEL, SHAPE_CLOSE_KERNEL),
    )
    return cv2.morphologyEx(
        mask,
        cv2.MORPH_CLOSE,
        close_kernel,
        iterations=SHAPE_CLOSE_ITERATIONS,
    )


def calculate_area_center(
    contour: np.ndarray,
) -> Optional[tuple[int, int]]:
    """用原始填充轮廓的图像矩计算面积中心。"""
    moments = cv2.moments(contour)
    if abs(moments["m00"]) < 1e-8:
        return None
    return (
        int(round(moments["m10"] / moments["m00"])),
        int(round(moments["m01"] / moments["m00"])),
    )


def approximate_straight_polygon(
    contour: np.ndarray,
    max_sides: int = MAX_PIECE_SIDES,
) -> Optional[np.ndarray]:
    """先取凸包，再选面积误差最小的 3～5 边直线多边形。"""
    hull = cv2.convexHull(contour)
    perimeter = cv2.arcLength(hull, closed=True)
    if perimeter <= 0:
        return None

    ratios = [
        POLYGON_EPSILON_RATIO,
        0.010,
        0.012,
        0.018,
        0.020,
        0.025,
        0.030,
        0.040,
    ]
    candidates: list[tuple[float, np.ndarray]] = []
    hull_area = max(cv2.contourArea(hull), 1.0)

    for ratio in ratios:
        polygon = cv2.approxPolyDP(
            hull,
            ratio * perimeter,
            closed=True,
        )
        polygon = remove_nearly_collinear_vertices(polygon)
        if not MIN_PIECE_SIDES <= len(polygon) <= max_sides:
            continue
        if not cv2.isContourConvex(polygon):
            continue
        polygon_area = cv2.contourArea(polygon)
        area_error = abs(hull_area - polygon_area) / hull_area
        candidates.append((area_error, polygon))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def piece_area_limits_for_width(
    calibrated_width: int,
) -> tuple[float, float]:
    """按完整纵向 A4 的面积比例换算当前分辨率的过滤范围。"""
    full_height = calibrated_width * A4_HEIGHT_MM / A4_WIDTH_MM
    full_area_px = calibrated_width * full_height
    theoretical_min = (
        full_area_px * SELF_PIECE_MIN_AREA_CM2 / A4_AREA_CM2
    )
    theoretical_max = (
        full_area_px * SELF_PIECE_MAX_AREA_CM2 / A4_AREA_CM2
    )
    return (
        theoretical_min * MIN_AREA_TOLERANCE_FACTOR,
        theoretical_max * MAX_AREA_TOLERANCE_FACTOR,
    )


def detect_piece_candidates(
    calibrated_region: np.ndarray,
    limit: int = 4,
    minimum_area: Optional[float] = None,
    maximum_area: Optional[float] = None,
) -> tuple[list[tuple[float, np.ndarray, np.ndarray]], np.ndarray]:
    """返回按面积排列的轮廓、拟合多边形及重建几何掩膜。

    原始 Lab 掩膜只负责提供外轮廓。候选通过面积和边长检查后，返回的
    掩膜由拟合多边形重新填充，避免切边处的花色或局部阈值缺口继续
    污染碎片几何。
    """
    lab_mask = create_piece_mask(calibrated_region)
    contours, _ = cv2.findContours(
        lab_mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )

    default_minimum, default_maximum = piece_area_limits_for_width(
        calibrated_region.shape[1]
    )
    if minimum_area is None:
        minimum_area = default_minimum
    if maximum_area is None:
        maximum_area = default_maximum
    minimum_short_side = (
        MIN_PIECE_SHORT_SIDE_AT_840_PX
        * calibrated_region.shape[1]
        / 840.0
    )
    candidates: list[
        tuple[float, tuple[int, int], np.ndarray, np.ndarray]
    ] = []
    image_height, image_width = calibrated_region.shape[:2]

    for contour in contours:
        # A4 透视矫正偶尔会在顶部或左右外圈保留一条白色纸边。它与
        # A4 外边界相连，不能是完整放置的碎片；若不先排除，会被
        # 凸包拟合成一个面积很大的三角形或四边形。下边界是人为截取
        # 的上下区分界线，碎片可能靠近它，因此不能按同样规则排除。
        x, y, width, height = cv2.boundingRect(contour)
        if (
            x <= 1
            or y <= 1
            or x + width >= image_width - 1
        ):
            continue

        area = cv2.contourArea(contour)
        if area < minimum_area or area > maximum_area:
            continue

        rect_width, rect_height = cv2.minAreaRect(contour)[1]
        if min(rect_width, rect_height) < minimum_short_side:
            continue

        polygon = approximate_straight_polygon(contour)
        center = calculate_area_center(contour)
        if polygon is None or center is None:
            continue
        candidates.append((area, center, contour, polygon))

    candidates.sort(
        key=lambda item: (
            item[0],
            item[1][1],
            item[1][0],
        )
    )
    selected = candidates[:limit]
    geometry_mask = np.zeros_like(lab_mask)
    for _, _, _, polygon in selected:
        cv2.fillPoly(
            geometry_mask,
            [np.round(polygon).astype(np.int32)],
            255,
        )
    return (
        [
            (area, contour, polygon)
            for area, _, contour, polygon in selected
        ],
        geometry_mask,
    )


__all__ = [
    "approximate_straight_polygon",
    "calculate_area_center",
    "create_piece_mask",
    "detect_piece_candidates",
    "piece_area_limits_for_width",
    "remove_nearly_collinear_vertices",
]
