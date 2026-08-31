#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""拼图识别、搜索、放置与结果生成的内部核心实现。"""

from __future__ import annotations

import itertools
import math
import os
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from .config import (
    A4_APPROX_EPSILONS,
    A4_CANNY_HIGH,
    A4_CANNY_LOW,
    A4_CLOSE_ITERATIONS,
    A4_CLOSE_KERNEL,
    A4_HEIGHT_MM,
    A4_MAX_AREA_RATIO,
    A4_MIN_AREA_RATIO,
    A4_RATIO_MAX,
    A4_RATIO_MIN,
    A4_WIDTH_MM,
    ALLOW_UNVALIDATED_CAMERA_RESULT,
    AUTO_RECTIFY_A4,
    BEAM_WIDTH,
    CAMERA_BACKEND,
    CAMERA_FPS,
    CAMERA_HEIGHT,
    CAMERA_INDEX,
    CAMERA_OVERLAY_PATH,
    CAMERA_USE_MJPG,
    CAMERA_WIDTH,
    CARD_INDEX_AREA_LOG_ERROR_MAX,
    CARD_INDEX_CLUSTER_MAX_COMPONENTS,
    CARD_INDEX_CLUSTER_MAX_MM,
    CARD_INDEX_COMPONENT_MAX_AREA_MM2,
    CARD_INDEX_COMPONENT_MAX_MM,
    CARD_INDEX_COMPONENT_MIN_AREA_MM2,
    CARD_INDEX_COMPONENT_MIN_MM,
    CARD_INDEX_CORNER_ANGLE_DISTANCE_MM_PER_DEG,
    CARD_INDEX_CORNER_ANGLE_MATCH_WEIGHT,
    CARD_INDEX_CORNER_ANGLE_MAX_DEG,
    CARD_INDEX_CORNER_ANGLE_MIN_DEG,
    CARD_INDEX_CORNER_BEVEL_MAX_MM,
    CARD_INDEX_CORNER_BEVEL_MAX_RATIO,
    CARD_INDEX_CORNER_MAX_DISTANCE_MM,
    CARD_INDEX_ORIENTATION_SEARCH_WEIGHT,
    CARD_INDEX_SCORE_WEIGHT,
    CARD_INDEX_SHAPE_MATCH_MAX,
    COMPARISON_OUTPUT_PATH,
    DEBUG_DIRECTORY,
    DIVIDER_CLEARANCE,
    DIVIDER_RATIO,
    DRAW_ASSEMBLY_TEXTURES,
    EPS,
    FALLBACK_BEAM_WIDTH,
    INK_LAB_DISTANCE_MIN,
    INK_MIN_COMPONENT_AREA,
    LENGTH_TOLERANCE,
    LOWER_MARGIN_MM,
    MAX_PAIR_OVERLAP,
    MAX_CARD_INDEX_SCORE,
    MAX_RESULT_AREA_ERROR_RATIO,
    MAX_RESULT_DIMENSION_ERROR_MM,
    MAX_RESULT_XOR_RATIO,
    MASK_OVERLAY_ALPHA,
    MASK_OVERLAY_COLOR_BGR,
    MIN_AREA,
    MIN_EDGE_DETECTION_FACTOR,
    MIN_EDGE_FALLBACK_FACTOR,
    MIN_PIECE_EDGE_MM,
    OUTPUT_PATH,
    PIECE_MASK_PATH,
    RAW_CAPTURE_PATH,
    RECTIFIED_CAPTURE_PATH,
    SEGMENT_THRESHOLD,
    TEXTURE_CONTACT_BAND_PX,
    TEXTURE_GEOMETRY_SCORE_MARGIN,
    TEXTURE_MATCH_DISTANCE_PX,
    TEXTURE_NO_EVIDENCE_SCORE,
    TEXTURE_RERANK_CANDIDATES,
    TEXTURE_SCORE_WEIGHT,
)
from .models import Assembly, Edge, Piece, SearchState
from .image_io import read_image, write_image
from .piece_detection import (
    approximate_straight_polygon,
    detect_piece_candidates,
)


_runtime_a4_fixed_quad: Optional[np.ndarray] = None
ROBOT_TARGET_GAP_MM = 4.0
DISPLAY_TARGET_GAP_MM = 3.0
TARGET_DIVIDER_OFFSET_MM = 10.0
# 保留旧字段名，数值现在表示碎块边界之间的目标间隙。
ROBOT_PLACEMENT_CLEARANCE_MM = ROBOT_TARGET_GAP_MM


def set_runtime_a4_fixed_quad(points: np.ndarray) -> np.ndarray:
    """立即启用手动标定的 A4 四角，供预览和拼接共同使用。"""
    global _runtime_a4_fixed_quad
    quad = np.asarray(points, dtype=np.float32)
    if quad.shape != (4, 2):
        raise ValueError("手动 A4 标定必须恰好包含四个二维点")
    quad = order_quad(quad)
    _runtime_a4_fixed_quad = quad.copy()
    return quad.copy()


def clear_runtime_a4_fixed_quad() -> None:
    """清除当前进程中的手动 A4 标定。"""
    global _runtime_a4_fixed_quad
    _runtime_a4_fixed_quad = None


def camera_backend_code(name: str) -> int:
    name = name.lower()
    if name == "dshow":
        return cv2.CAP_DSHOW
    if name == "msmf":
        return cv2.CAP_MSMF
    if name == "v4l2":
        return cv2.CAP_V4L2
    return cv2.CAP_ANY


def capture_camera_frame(
    camera_index: int,
    width: int,
    height: int,
    fps: int,
    warmup_frames: int,
    backend: str,
    preview: bool,
) -> np.ndarray:
    capture = cv2.VideoCapture(
        camera_index,
        camera_backend_code(backend),
    )
    if not capture.isOpened():
        raise RuntimeError(
            f"无法打开摄像头 {camera_index}，请检查编号或占用状态"
        )
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    capture.set(cv2.CAP_PROP_FPS, fps)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    latest = None
    try:
        for _ in range(max(1, warmup_frames)):
            ok, frame = capture.read()
            if ok:
                latest = frame
        if latest is None:
            raise RuntimeError("摄像头已打开，但没有读取到有效画面")

        if not preview:
            return latest

        while True:
            ok, frame = capture.read()
            if not ok:
                continue
            latest = frame
            display = frame.copy()
            cv2.putText(
                display,
                "SPACE: capture    ESC/Q: cancel",
                (18, 34),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 0, 0),
                4,
                cv2.LINE_AA,
            )
            cv2.putText(
                display,
                "SPACE: capture    ESC/Q: cancel",
                (18, 34),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 255),
                2,
                cv2.LINE_AA,
            )
            cv2.imshow("camera preview", display)
            key = cv2.waitKey(1) & 0xFF
            if key == 32:
                return latest
            if key in (27, ord("q"), ord("Q")):
                raise RuntimeError("用户取消摄像头拍照")
    finally:
        capture.release()
        if preview:
            cv2.destroyWindow("camera preview")


def detect_a4_quad(frame: np.ndarray) -> np.ndarray:
    if _runtime_a4_fixed_quad is not None:
        return _runtime_a4_fixed_quad.copy()

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    kernel = np.ones(
        (A4_CLOSE_KERNEL, A4_CLOSE_KERNEL),
        np.uint8,
    )
    edges = cv2.Canny(
        gray,
        A4_CANNY_LOW,
        A4_CANNY_HIGH,
    )
    edges = cv2.morphologyEx(
        edges,
        cv2.MORPH_CLOSE,
        kernel,
        iterations=A4_CLOSE_ITERATIONS,
    )

    # 明暗分区可在纸张边缘较模糊时补充 Canny 检测。
    _, brightness_mask = cv2.threshold(
        gray,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU,
    )
    brightness_mask = cv2.morphologyEx(
        brightness_mask,
        cv2.MORPH_CLOSE,
        kernel,
        iterations=A4_CLOSE_ITERATIONS,
    )
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    _, saturation_mask = cv2.threshold(
        hsv[:, :, 1],
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU,
    )
    saturation_mask = cv2.morphologyEx(
        saturation_mask,
        cv2.MORPH_CLOSE,
        kernel,
        iterations=A4_CLOSE_ITERATIONS,
    )
    edge_contours, _ = cv2.findContours(
        edges,
        cv2.RETR_LIST,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    region_contours, _ = cv2.findContours(
        brightness_mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    color_contours, _ = cv2.findContours(
        saturation_mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    contour_sources = (
        [(contour, 0.0) for contour in edge_contours]
        + [(contour, -0.04) for contour in region_contours]
        + [(contour, 0.12) for contour in color_contours]
    )
    frame_area = frame.shape[0] * frame.shape[1]
    candidates = []
    border_margin = max(
        4.0,
        min(frame.shape[:2]) * 0.012,
    )
    for contour, source_bonus in contour_sources:
        area = cv2.contourArea(contour)
        area_ratio = area / frame_area
        if not A4_MIN_AREA_RATIO <= area_ratio <= A4_MAX_AREA_RATIO:
            continue
        perimeter = cv2.arcLength(contour, True)
        approx = None
        for epsilon_ratio in A4_APPROX_EPSILONS:
            candidate = cv2.approxPolyDP(
                contour,
                epsilon_ratio * perimeter,
                True,
            )
            if len(candidate) == 4 and cv2.isContourConvex(
                candidate
            ):
                approx = candidate
                break
        if approx is None:
            continue
        quad = order_quad(
            approx.reshape(4, 2).astype(np.float32)
        )
        near_border = (
            (quad[:, 0] <= border_margin)
            | (quad[:, 1] <= border_margin)
            | (quad[:, 0] >= frame.shape[1] - 1 - border_margin)
            | (quad[:, 1] >= frame.shape[0] - 1 - border_margin)
        )
        if int(np.count_nonzero(near_border)) >= 2:
            continue
        top = np.linalg.norm(quad[1] - quad[0])
        bottom = np.linalg.norm(quad[2] - quad[3])
        left = np.linalg.norm(quad[3] - quad[0])
        right = np.linalg.norm(quad[2] - quad[1])
        observed_ratio = (
            (top + bottom) / max(left + right, EPS)
        )
        if not A4_RATIO_MIN <= observed_ratio <= A4_RATIO_MAX:
            continue
        ratio_error = abs(
            math.log(
                max(observed_ratio, EPS)
                / (A4_WIDTH_MM / A4_HEIGHT_MM)
            )
        )
        score = (
            area_ratio
            - ratio_error * 0.06
            + source_bonus
        )
        candidates.append((score, quad))

    if not candidates:
        raise RuntimeError(
            "未检测到纵向 A4 四边形。请保证整张纸位于画面内、"
            "纸张与桌面有明显对比。可继续降低 "
            "A4_MIN_AREA_RATIO/A4_CANNY_LOW，或扩大 "
            "A4_RATIO_MIN～A4_RATIO_MAX。"
        )
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def rectify_camera_a4(
    frame: np.ndarray,
    output_width: int = 1050,
    output_height: int = 1485,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    quad = detect_a4_quad(frame)
    target = np.array(
        [
            [0, 0],
            [output_width - 1, 0],
            [output_width - 1, output_height - 1],
            [0, output_height - 1],
        ],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(quad, target)
    rectified = cv2.warpPerspective(
        frame,
        matrix,
        (output_width, output_height),
        flags=cv2.INTER_LINEAR,
    )
    return rectified, matrix, quad


def signed_polygon_area(poly: np.ndarray) -> float:
    x = poly[:, 0]
    y = poly[:, 1]
    return 0.5 * float(
        np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)
    )


def polygon_centroid(poly: np.ndarray) -> np.ndarray:
    """返回多边形面积中心，与第二问抓取/放置中心算法一致。"""
    polygon = np.asarray(poly, dtype=np.float64).reshape(-1, 2)
    cross = (
        polygon[:, 0] * np.roll(polygon[:, 1], -1)
        - np.roll(polygon[:, 0], -1) * polygon[:, 1]
    )
    denominator = 3.0 * float(np.sum(cross))
    if abs(denominator) < 1e-10:
        return polygon.mean(axis=0)
    return np.array(
        [
            np.sum(
                (polygon[:, 0] + np.roll(polygon[:, 0], -1))
                * cross
            ),
            np.sum(
                (polygon[:, 1] + np.roll(polygon[:, 1], -1))
                * cross
            ),
        ],
        dtype=np.float64,
    ) / denominator


def _closest_point_on_segment(
    point: np.ndarray,
    start: np.ndarray,
    end: np.ndarray,
) -> Tuple[np.ndarray, float]:
    segment = end - start
    denominator = float(segment @ segment)
    if denominator <= EPS:
        closest = start.copy()
    else:
        ratio = float((point - start) @ segment) / denominator
        closest = start + np.clip(ratio, 0.0, 1.0) * segment
    return closest, float(np.linalg.norm(point - closest))


def _closest_polygon_points(
    first: np.ndarray,
    second: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, float]:
    best_first = first[0].copy()
    best_second = second[0].copy()
    best_distance = float("inf")
    for point in first:
        for index in range(len(second)):
            closest, distance = _closest_point_on_segment(
                point,
                second[index],
                second[(index + 1) % len(second)],
            )
            if distance < best_distance:
                best_first = point.copy()
                best_second = closest
                best_distance = distance
    for point in second:
        for index in range(len(first)):
            closest, distance = _closest_point_on_segment(
                point,
                first[index],
                first[(index + 1) % len(first)],
            )
            if distance < best_distance:
                best_first = closest
                best_second = point.copy()
                best_distance = distance
    return best_first, best_second, best_distance


def _polygon_clearance_correction(
    first: np.ndarray,
    second: np.ndarray,
    target_gap_mm: float,
) -> np.ndarray:
    """返回把第二块推离第一块所需的最小近似平移向量。"""
    center_delta = polygon_centroid(second) - polygon_centroid(first)
    best_separation = -float("inf")
    best_axis: Optional[np.ndarray] = None
    separated = False
    for polygon in (first, second):
        for index in range(len(polygon)):
            edge = polygon[(index + 1) % len(polygon)] - polygon[index]
            axis = np.array([-edge[1], edge[0]], dtype=np.float64)
            norm = float(np.linalg.norm(axis))
            if norm <= EPS:
                continue
            axis /= norm
            if float(axis @ center_delta) < 0.0:
                axis = -axis
            separation = float(
                np.min(second @ axis) - np.max(first @ axis)
            )
            if separation > best_separation:
                best_separation = separation
                best_axis = axis
            if separation > EPS:
                separated = True

    if best_axis is None:
        return np.zeros(2, dtype=np.float64)
    if not separated:
        distance = max(0.0, target_gap_mm - best_separation)
        return best_axis * distance

    first_point, second_point, distance = _closest_polygon_points(
        first,
        second,
    )
    if distance >= target_gap_mm - EPS:
        return np.zeros(2, dtype=np.float64)
    direction = second_point - first_point
    if distance <= EPS:
        direction = best_axis
    else:
        direction /= distance
    if float(direction @ center_delta) < 0.0:
        direction = -direction
    return direction * (target_gap_mm - distance)


def add_robot_target_clearance(
    target_polygons_mm: Sequence[np.ndarray],
    target_gap_mm: float = ROBOT_TARGET_GAP_MM,
) -> List[np.ndarray]:
    """只平移已匹配碎块，使相邻边界之间保留目标安全间隙。"""
    polygons = [
        np.asarray(polygon, dtype=np.float64).reshape(-1, 2)
        for polygon in target_polygons_mm
    ]
    if len(polygons) <= 1 or target_gap_mm <= 0.0:
        return [polygon.copy() for polygon in polygons]

    original_center = np.asarray(
        cv2.minAreaRect(np.vstack(polygons).astype(np.float32))[0],
        dtype=np.float64,
    )
    shifted = [polygon.copy() for polygon in polygons]
    for _ in range(64):
        largest_correction = 0.0
        for first_index, second_index in itertools.combinations(
            range(len(shifted)), 2
        ):
            correction = _polygon_clearance_correction(
                shifted[first_index],
                shifted[second_index],
                float(target_gap_mm),
            )
            magnitude = float(np.linalg.norm(correction))
            largest_correction = max(largest_correction, magnitude)
            shifted[first_index] -= correction * 0.5
            shifted[second_index] += correction * 0.5
        if largest_correction <= 1e-5:
            break

    shifted_center = np.asarray(
        cv2.minAreaRect(np.vstack(shifted).astype(np.float32))[0],
        dtype=np.float64,
    )
    center_correction = original_center - shifted_center
    shifted = [polygon + center_correction for polygon in shifted]
    return shifted


def normalize_polygon_order(poly: np.ndarray) -> np.ndarray:
    poly = np.asarray(poly, dtype=np.float32)
    if signed_polygon_area(poly) < 0:
        poly = poly[::-1].copy()
    return poly


def apply_transform(points: np.ndarray, transform: np.ndarray) -> np.ndarray:
    pts = np.asarray(points, dtype=np.float64)
    if (
        abs(float(transform[2, 0])) <= 1e-10
        and abs(float(transform[2, 1])) <= 1e-10
        and abs(float(transform[2, 2]) - 1.0) <= 1e-10
    ):
        return pts @ transform[:2, :2].T + transform[:2, 2]
    homogeneous = np.c_[pts, np.ones(len(pts), dtype=np.float64)]
    projected = (transform @ homogeneous.T).T
    return projected[:, :2] / projected[:, 2:3]


def add_target_gap_to_transforms(
    pieces: Sequence[Piece],
    target_transforms: Dict[int, np.ndarray],
    a4_width_px: int,
    a4_height_px: int,
    target_gap_mm: float,
) -> Dict[int, np.ndarray]:
    """复制目标变换并仅增加平移，使显示轮廓保留指定毫米间隙。"""
    if not pieces or target_gap_mm <= 0.0:
        return {
            index: np.asarray(transform, dtype=np.float64).copy()
            for index, transform in target_transforms.items()
        }
    px_per_mm_x = float(a4_width_px) / A4_WIDTH_MM
    px_per_mm_y = float(a4_height_px) / A4_HEIGHT_MM
    target_polygons_px = [
        apply_transform(piece.polygon, target_transforms[index])
        for index, piece in enumerate(pieces)
    ]
    target_polygons_mm = [
        np.column_stack(
            [
                polygon[:, 0] / px_per_mm_x,
                polygon[:, 1] / px_per_mm_y,
            ]
        )
        for polygon in target_polygons_px
    ]
    shifted_polygons_mm = add_robot_target_clearance(
        target_polygons_mm,
        target_gap_mm=target_gap_mm,
    )

    shifted_transforms = {}
    for index, transform in target_transforms.items():
        shifted = np.asarray(transform, dtype=np.float64).copy()
        shift_mm = (
            shifted_polygons_mm[index][0] - target_polygons_mm[index][0]
        )
        shifted[0, 2] += shift_mm[0] * px_per_mm_x
        shifted[1, 2] += shift_mm[1] * px_per_mm_y
        shifted_transforms[index] = shifted
    return shifted_transforms


def move_target_transforms_near_divider(
    pieces: Sequence[Piece],
    target_transforms: Dict[int, np.ndarray],
    a4_width_px: int,
    a4_height_px: int,
    divider_y: int,
    lower_margin_px: int,
) -> Dict[int, np.ndarray]:
    """整体移动目标，使机械臂轮廓贴近中心线且仍位于下半区。"""
    robot_transforms = add_target_gap_to_transforms(
        pieces,
        target_transforms,
        a4_width_px=a4_width_px,
        a4_height_px=a4_height_px,
        target_gap_mm=ROBOT_TARGET_GAP_MM,
    )
    robot_vertices = np.vstack(
        [
            apply_transform(piece.polygon, robot_transforms[index])
            for index, piece in enumerate(pieces)
        ]
    )
    minimum = np.min(robot_vertices, axis=0)
    maximum = np.max(robot_vertices, axis=0)
    size = maximum - minimum
    divider_offset_px = (
        TARGET_DIVIDER_OFFSET_MM
        * float(a4_height_px)
        / A4_HEIGHT_MM
    )
    target_top_y = float(divider_y) + divider_offset_px
    available_width = float(a4_width_px - 2 * lower_margin_px)
    available_height = float(
        a4_height_px - lower_margin_px - target_top_y
    )
    if size[0] > available_width + EPS or size[1] > available_height + EPS:
        raise RuntimeError(
            "增加机械臂拼接间隙后，目标图形无法放入A4下半区"
        )

    horizontal_shift = (
        float(a4_width_px) * 0.5
        - float(minimum[0] + maximum[0]) * 0.5
    )
    vertical_shift = target_top_y - float(minimum[1])
    positioned = {}
    for index, transform in target_transforms.items():
        moved = np.asarray(transform, dtype=np.float64).copy()
        moved[0, 2] += horizontal_shift
        moved[1, 2] += vertical_shift
        positioned[index] = moved
    return positioned


def make_rigid_transform(angle_rad: float, translation: np.ndarray) -> np.ndarray:
    c = math.cos(angle_rad)
    s = math.sin(angle_rad)
    transform = np.eye(3, dtype=np.float64)
    transform[:2, :2] = [[c, -s], [s, c]]
    transform[:2, 2] = translation
    return transform


def translation_transform(x: float, y: float) -> np.ndarray:
    transform = np.eye(3, dtype=np.float64)
    transform[0, 2] = x
    transform[1, 2] = y
    return transform


def order_quad(points: np.ndarray) -> np.ndarray:
    pts = np.asarray(points, dtype=np.float32)
    result = np.zeros((4, 2), dtype=np.float32)
    sums = pts.sum(axis=1)
    differences = np.diff(pts, axis=1).ravel()
    result[0] = pts[np.argmin(sums)]
    result[2] = pts[np.argmax(sums)]
    result[1] = pts[np.argmin(differences)]
    result[3] = pts[np.argmax(differences)]
    return result


def estimate_background(image: np.ndarray) -> np.ndarray:
    h, w = image.shape[:2]
    border = max(5, int(min(h, w) * 0.02))
    samples = np.concatenate(
        [
            image[:border].reshape(-1, 3),
            image[-border:].reshape(-1, 3),
            image[:, :border].reshape(-1, 3),
            image[:, -border:].reshape(-1, 3),
        ],
        axis=0,
    )
    return np.median(samples, axis=0).astype(np.uint8)


def foreground_mask(
    image: np.ndarray,
    background: np.ndarray,
    threshold: float,
) -> np.ndarray:
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(np.float32)
    bg_lab = cv2.cvtColor(
        background.reshape(1, 1, 3), cv2.COLOR_BGR2LAB
    ).reshape(3).astype(np.float32)
    distance = np.linalg.norm(lab - bg_lab, axis=2)
    mask = np.where(distance >= threshold, 255, 0).astype(np.uint8)

    scale = max(3, int(round(min(image.shape[:2]) / 250)))
    if scale % 2 == 0:
        scale += 1
    kernel = np.ones((scale, scale), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    return mask


def object_bounds(mask: np.ndarray, margin: int) -> Tuple[int, int, int, int]:
    ys, xs = np.where(mask > 0)
    if len(xs) == 0:
        raise ValueError("空掩膜")
    x0 = max(0, int(xs.min()) - margin)
    y0 = max(0, int(ys.min()) - margin)
    x1 = min(mask.shape[1], int(xs.max()) + margin + 1)
    y1 = min(mask.shape[0], int(ys.max()) + margin + 1)
    return x0, y0, x1, y1


def extract_polygon(
    mask: np.ndarray,
    max_vertices: int = 5,
    min_edge_length: float = 0.0,
) -> np.ndarray:
    """使用凸包直边拟合提取 3～5 边多边形。"""
    del min_edge_length
    contours, _ = cv2.findContours(
        mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    if not contours:
        raise ValueError("碎片掩膜中没有轮廓")
    contour = max(contours, key=cv2.contourArea)
    polygon = approximate_straight_polygon(
        contour,
        max_sides=max_vertices,
    )
    if polygon is None:
        raise ValueError("轮廓不能稳定近似为 3～5 边形")
    return normalize_polygon_order(
        polygon.reshape(-1, 2).astype(np.float32)
    )


def extract_piece_texture_features(
    image: np.ndarray,
    piece_mask: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """从完整纸片内部提取印刷花色掩膜和图像边缘。

    纸张亮度会随相机曝光和阴影变化，因此先从当前碎片最亮的一部分
    估计纸张 Lab 颜色，再提取相对纸色差异明显的红黑图案。形状轮廓
    与纹理特征相互独立，花色不会再改变多边形边数。
    """
    geometry_valid = piece_mask > 0
    empty = np.zeros(piece_mask.shape, dtype=np.uint8)
    if int(np.count_nonzero(geometry_valid)) < 16:
        return empty, empty.copy()

    # 腐蚀区域只用于避开阴影/抗锯齿边缘，稳定估计当前碎片的纸张
    # 颜色。真正的花色和线条提取仍使用完整几何掩膜。
    paper_region = cv2.erode(
        piece_mask,
        np.ones((5, 5), np.uint8),
        iterations=1,
    )
    paper_valid = paper_region > 0
    if int(np.count_nonzero(paper_valid)) < 16:
        paper_valid = geometry_valid

    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    values = hsv[:, :, 2][paper_valid]
    bright_cutoff = float(np.percentile(values, 65))
    paper_candidates = paper_valid & (
        hsv[:, :, 2] >= bright_cutoff
    )
    if int(np.count_nonzero(paper_candidates)) < 8:
        paper_candidates = paper_valid
    paper_lab = np.median(
        lab[paper_candidates],
        axis=0,
    ).astype(np.float32)
    distance = np.linalg.norm(lab - paper_lab, axis=2)
    valid_distance = np.clip(
        distance[paper_valid],
        0,
        255,
    ).astype(np.uint8)
    otsu_threshold = 0.0
    if valid_distance.size >= 16:
        otsu_threshold, _ = cv2.threshold(
            valid_distance.reshape(-1, 1),
            0,
            255,
            cv2.THRESH_BINARY + cv2.THRESH_OTSU,
        )
    threshold = max(
        INK_LAB_DISTANCE_MIN,
        float(otsu_threshold),
    )
    ink_mask = np.where(
        geometry_valid & (distance >= threshold),
        255,
        0,
    ).astype(np.uint8)

    component_count, labels, stats, _ = (
        cv2.connectedComponentsWithStats(
            (ink_mask > 0).astype(np.uint8),
            connectivity=8,
        )
    )
    filtered_ink = np.zeros_like(ink_mask)
    for label in range(1, component_count):
        if stats[label, cv2.CC_STAT_AREA] >= INK_MIN_COMPONENT_AREA:
            filtered_ink[labels == label] = 255

    # 用估计出的纸色填充几何区域外部再做 Canny，避免把纸片外轮廓
    # 当成纹理；花色在切边处结束所形成的真实边缘仍会被保留。
    paper_bgr = cv2.cvtColor(
        np.clip(paper_lab, 0, 255)
        .astype(np.uint8)
        .reshape(1, 1, 3),
        cv2.COLOR_LAB2BGR,
    ).reshape(3)
    edge_image = image.copy()
    edge_image[~geometry_valid] = paper_bgr
    gray = cv2.cvtColor(edge_image, cv2.COLOR_BGR2GRAY)
    edge_map = cv2.Canny(gray, 45, 135)
    edge_map[~geometry_valid] = 0
    return filtered_ink, edge_map


def build_piece(
    index: int,
    full_image: np.ndarray,
    full_mask: np.ndarray,
    min_edge_length: float,
) -> Piece:
    x0, y0, x1, y1 = object_bounds(full_mask, margin=6)
    image = full_image[y0:y1, x0:x1].copy()
    mask = full_mask[y0:y1, x0:x1].copy()
    mask = np.where(mask > 127, 255, 0).astype(np.uint8)
    # 与第二问保持一致：机械臂抓取点必须来自原始分割轮廓的
    # 图像矩面积中心，不能使用后续直边拟合多边形的中心代替。
    pickup_moments = cv2.moments(mask, binaryImage=True)
    polygon = extract_polygon(
        mask,
        min_edge_length=min_edge_length,
    )
    # 实拍阴影会扩大原始分割掩膜。后续拼接只使用满足题目边长
    # 约束的多边形作为几何掩膜，避免把阴影面积当成碎片。
    geometry_mask = np.zeros_like(mask)
    cv2.fillPoly(
        geometry_mask,
        [np.round(polygon).astype(np.int32)],
        255,
    )
    mask = geometry_mask
    geometry_moments = cv2.moments(mask, binaryImage=True)
    ink_mask, edge_map = extract_piece_texture_features(
        image,
        geometry_mask,
    )

    edges = []
    for edge_index in range(len(polygon)):
        p0 = polygon[edge_index].astype(np.float64)
        p1 = polygon[(edge_index + 1) % len(polygon)].astype(np.float64)
        edges.append(
            Edge(
                edge_index,
                p0,
                p1,
                float(np.linalg.norm(p1 - p0)),
            )
        )

    if abs(geometry_moments["m00"]) > EPS:
        centroid = np.array(
            [
                geometry_moments["m10"] / geometry_moments["m00"],
                geometry_moments["m01"] / geometry_moments["m00"],
            ],
            dtype=np.float64,
        )
    else:
        centroid = polygon.mean(axis=0).astype(np.float64)
    if abs(pickup_moments["m00"]) > EPS:
        pickup_centroid = np.array(
            [
                pickup_moments["m10"] / pickup_moments["m00"],
                pickup_moments["m01"] / pickup_moments["m00"],
            ],
            dtype=np.float64,
        )
    else:
        pickup_centroid = centroid.copy()

    return Piece(
        index=index,
        image=image,
        mask=mask,
        polygon=polygon,
        edges=edges,
        area=float(cv2.countNonZero(mask)),
        centroid=centroid,
        pickup_centroid=pickup_centroid,
        lab=cv2.cvtColor(image, cv2.COLOR_BGR2LAB),
        ink_mask=ink_mask,
        edge_map=edge_map,
        source_origin=np.array([x0, y0], dtype=np.float64),
        convex=bool(
            cv2.isContourConvex(
                np.round(polygon).astype(np.int32).reshape(-1, 1, 2)
            )
        ),
    )


def segment_pieces(
    upper_image: np.ndarray,
    threshold: float,
    min_area: float,
) -> Tuple[List[Piece], np.ndarray, np.ndarray]:
    del threshold
    background = estimate_background(upper_image)
    candidates, mask = detect_piece_candidates(
        upper_image,
        limit=4,
        minimum_area=min_area,
        maximum_area=upper_image.shape[0] * upper_image.shape[1] * 0.40,
    )

    pieces = []
    px_per_mm = upper_image.shape[1] / A4_WIDTH_MM
    min_edge_length = (
        MIN_PIECE_EDGE_MM
        * px_per_mm
        * MIN_EDGE_DETECTION_FACTOR
    )
    for index, (_, _, polygon) in enumerate(candidates):
        piece_mask = np.zeros_like(mask)
        cv2.fillPoly(
            piece_mask,
            [np.round(polygon).astype(np.int32)],
            255,
        )
        pieces.append(
            build_piece(
                index,
                upper_image,
                piece_mask,
                min_edge_length,
            )
        )

    if not 2 <= len(pieces) <= 4:
        raise RuntimeError(
            f"检测到 {len(pieces)} 个有效碎片，期望 2～4 个。"
            "请检查背景亮度、碎片面积范围或多边形拟合参数。"
        )
    # 返回拟合多边形重建的完整几何掩膜；原始 Lab 掩膜没有进入后续
    # 花色提取、拼接或结果清除路径。
    return pieces, mask, background


def sample_edge_signature(
    piece: Piece,
    edge_index: int,
    samples: int = 32,
    inward: float = 6.0,
    start: float = 0.0,
    end: float = 1.0,
) -> np.ndarray:
    edge = piece.edges[edge_index]
    direction = edge.p1 - edge.p0
    length = np.linalg.norm(direction)
    if length < EPS:
        return np.empty((0, 3), dtype=np.float32)

    normal = np.array(
        [-direction[1], direction[0]], dtype=np.float64
    ) / length
    midpoint = (edge.p0 + edge.p1) * 0.5
    if np.dot(normal, piece.centroid - midpoint) < 0:
        normal = -normal

    span = end - start
    values = np.linspace(
        start + 0.06 * span,
        end - 0.06 * span,
        samples,
    )
    positions = (
        edge.p0[None, :] * (1.0 - values[:, None])
        + edge.p1[None, :] * values[:, None]
        + normal[None, :] * inward
    )
    xs = np.clip(
        np.round(positions[:, 0]).astype(int), 0, piece.image.shape[1] - 1
    )
    ys = np.clip(
        np.round(positions[:, 1]).astype(int), 0, piece.image.shape[0] - 1
    )
    valid = piece.mask[ys, xs] > 0
    signature = piece.lab[ys, xs].astype(np.float32)
    signature[~valid] = np.nan
    return signature


def seam_difference(
    piece_a: Piece,
    edge_a: int,
    piece_b: Piece,
    edge_b: int,
    interval_a: Tuple[float, float] = (0.0, 1.0),
    interval_b: Tuple[float, float] = (0.0, 1.0),
) -> float:
    signature_a = sample_edge_signature(
        piece_a,
        edge_a,
        start=interval_a[0],
        end=interval_a[1],
    )
    signature_b = sample_edge_signature(
        piece_b,
        edge_b,
        start=interval_b[0],
        end=interval_b[1],
    )[::-1]
    count = min(len(signature_a), len(signature_b))
    if count == 0:
        return 0.0
    signature_a = signature_a[:count]
    signature_b = signature_b[:count]
    valid = (
        np.isfinite(signature_a).all(axis=1)
        & np.isfinite(signature_b).all(axis=1)
    )
    if valid.sum() < max(4, count // 3):
        return 0.0
    differences = np.mean(
        np.abs(signature_a[valid] - signature_b[valid]), axis=1
    )
    return float(np.percentile(differences, 70))


def align_piece_to_edge(
    moving_piece: Piece,
    moving_edge_index: int,
    fixed_piece: Piece,
    fixed_edge_index: int,
    fixed_transform: np.ndarray,
    fixed_interval: Tuple[float, float] = (0.0, 1.0),
    moving_interval: Tuple[float, float] = (0.0, 1.0),
) -> np.ndarray:
    moving_edge = moving_piece.edges[moving_edge_index]
    fixed_edge = fixed_piece.edges[fixed_edge_index]
    fixed_local_points = np.vstack(
        [
            fixed_edge.p0
            + (fixed_edge.p1 - fixed_edge.p0) * fixed_interval[0],
            fixed_edge.p0
            + (fixed_edge.p1 - fixed_edge.p0) * fixed_interval[1],
        ]
    )
    fixed_points = apply_transform(
        fixed_local_points, fixed_transform
    )
    target_p0, target_p1 = fixed_points[1], fixed_points[0]

    moving_p0 = moving_edge.p0 + (
        moving_edge.p1 - moving_edge.p0
    ) * moving_interval[0]
    moving_p1 = moving_edge.p0 + (
        moving_edge.p1 - moving_edge.p0
    ) * moving_interval[1]
    source_vector = moving_p1 - moving_p0
    target_vector = target_p1 - target_p0
    source_angle = math.atan2(source_vector[1], source_vector[0])
    target_angle = math.atan2(target_vector[1], target_vector[0])
    angle = target_angle - source_angle

    c = math.cos(angle)
    s = math.sin(angle)
    rotation = np.array([[c, -s], [s, c]], dtype=np.float64)
    source_midpoint = (moving_p0 + moving_p1) * 0.5
    target_midpoint = (target_p0 + target_p1) * 0.5
    translation = target_midpoint - rotation @ source_midpoint
    return make_rigid_transform(angle, translation)


def rigid_transform_from_points(
    source_points: np.ndarray,
    target_points: np.ndarray,
) -> np.ndarray:
    source_center = source_points.mean(axis=0)
    target_center = target_points.mean(axis=0)
    centered_source = source_points - source_center
    centered_target = target_points - target_center
    covariance = centered_source.T @ centered_target
    u, _, vt = np.linalg.svd(covariance)
    rotation = vt.T @ u.T
    if np.linalg.det(rotation) < 0:
        vt[-1] *= -1
        rotation = vt.T @ u.T
    translation = target_center - rotation @ source_center
    transform = np.eye(3, dtype=np.float64)
    transform[:2, :2] = rotation
    transform[:2, 2] = translation
    return transform


def refine_transform_with_secondary_contacts(
    pieces: Sequence[Piece],
    state: SearchState,
    moving_index: int,
    initial_transform: np.ndarray,
    seed_fixed_index: int,
    seed_fixed_edge: Edge,
    seed_moving_edge: Edge,
    fixed_interval: Tuple[float, float],
    moving_interval: Tuple[float, float],
) -> np.ndarray:
    """用已靠近的第二条接缝共同校正最后一片的刚体位姿。"""
    fixed_piece = pieces[seed_fixed_index]
    moving_piece = pieces[moving_index]
    seed_fixed_points = np.vstack(
        [
            seed_fixed_edge.p0
            + (seed_fixed_edge.p1 - seed_fixed_edge.p0)
            * fixed_interval[0],
            seed_fixed_edge.p0
            + (seed_fixed_edge.p1 - seed_fixed_edge.p0)
            * fixed_interval[1],
        ]
    )
    seed_target = apply_transform(
        seed_fixed_points,
        state.transforms[seed_fixed_index],
    )[::-1]
    seed_source = np.vstack(
        [
            seed_moving_edge.p0
            + (seed_moving_edge.p1 - seed_moving_edge.p0)
            * moving_interval[0],
            seed_moving_edge.p0
            + (seed_moving_edge.p1 - seed_moving_edge.p0)
            * moving_interval[1],
        ]
    )
    correspondences = [(seed_source, seed_target)]
    nearby = []
    for fixed_index, fixed_transform in state.transforms.items():
        if fixed_index == seed_fixed_index:
            continue
        for fixed_edge in pieces[fixed_index].edges:
            fixed_world = apply_transform(
                np.vstack([fixed_edge.p0, fixed_edge.p1]),
                fixed_transform,
            )[::-1]
            for moving_edge in moving_piece.edges:
                if moving_edge.index == seed_moving_edge.index:
                    continue
                relative_error = abs(
                    fixed_edge.length - moving_edge.length
                ) / max(fixed_edge.length, moving_edge.length, EPS)
                if relative_error > 0.22:
                    continue
                moving_points = np.vstack(
                    [moving_edge.p0, moving_edge.p1]
                )
                projected = apply_transform(
                    moving_points,
                    initial_transform,
                )
                endpoint_error = float(
                    np.mean(
                        np.linalg.norm(
                            projected - fixed_world,
                            axis=1,
                        )
                    )
                )
                contact_limit = max(
                    20.0,
                    0.16
                    * max(fixed_edge.length, moving_edge.length),
                )
                if endpoint_error <= contact_limit:
                    nearby.append(
                        (
                            endpoint_error,
                            moving_edge.index,
                            moving_points,
                            fixed_world,
                        )
                    )
    nearby.sort(key=lambda item: item[0])
    used_moving_edges = {seed_moving_edge.index}
    for _, edge_index, source, target in nearby:
        if edge_index in used_moving_edges:
            continue
        correspondences.append((source, target))
        used_moving_edges.add(edge_index)
        if len(correspondences) >= 2:
            break
    if len(correspondences) == 1:
        return initial_transform
    source_points = np.vstack(
        [item[0] for item in correspondences]
    )
    target_points = np.vstack(
        [item[1] for item in correspondences]
    )
    return rigid_transform_from_points(
        source_points,
        target_points,
    )


def matching_multi_piece_edge_intervals(
    pieces: Sequence[Piece],
    fixed_index: int,
    fixed_edge: Edge,
    moving_index: int,
    moving_edge: Edge,
    length_tolerance: float,
    protected_outer_edges: Optional[
        Dict[int, frozenset]
    ] = None,
) -> List[
    Tuple[
        Tuple[float, float],
        Tuple[float, float],
        float,
    ]
]:
    """生成整边或一条长边被多片连续占用时的匹配区间。

    普通拼图的公共边通常是一对一的；第一问题型还会出现一条长边
    被另外三片依次贴合，并且其中一片位于长边中段。旧逻辑只生成
    长边两端的部分区间，因此正确布局不在搜索空间中。

    这里从其余碎片中各选一条边组成 2～N 段链。当边长总和接近长
    边时，枚举链的顺序，并返回当前短边在长边上的实际区间。最多
    只有四片、每片最多五条边，枚举规模可控。
    """
    fixed_length = fixed_edge.length
    moving_length = moving_edge.length
    relative_error = abs(fixed_length - moving_length) / max(
        fixed_length,
        moving_length,
        EPS,
    )
    if relative_error <= length_tolerance:
        return [
            (
                (0.0, 1.0),
                (0.0, 1.0),
                relative_error,
            )
        ]

    if fixed_length > moving_length:
        long_piece_index = fixed_index
        long_length = fixed_length
        short_piece_index = moving_index
        short_length = moving_length
        long_is_fixed = True
    else:
        long_piece_index = moving_index
        long_length = moving_length
        short_piece_index = fixed_index
        short_length = fixed_length
        long_is_fixed = False

    if protected_outer_edges is None:
        protected_outer_edges = {}
    remaining_piece_indices = [
        index
        for index in range(len(pieces))
        if index not in (long_piece_index, short_piece_index)
    ]
    if not remaining_piece_indices:
        return []

    # 一条被分段占用的长边至少还需要另一片贡献一段。每片最多贡献
    # 一条接缝边，防止把同一碎片的多条外边误当成连续分段。
    candidates: Dict[
        Tuple[int, int, int, int],
        Tuple[
            Tuple[float, float],
            Tuple[float, float],
            float,
        ],
    ] = {}
    max_additional = min(
        len(remaining_piece_indices),
        max(1, len(pieces) - 2),
    )
    for additional_count in range(1, max_additional + 1):
        for selected_indices in itertools.combinations(
            remaining_piece_indices,
            additional_count,
        ):
            edge_groups = [
                [
                    edge
                    for edge in pieces[piece_index].edges
                    if (
                        edge.length
                        < long_length * (1.0 + length_tolerance)
                        and edge.index
                        not in protected_outer_edges.get(
                            piece_index,
                            frozenset(),
                        )
                    )
                ]
                for piece_index in selected_indices
            ]
            if any(not group for group in edge_groups):
                continue
            for selected_edges in itertools.product(*edge_groups):
                segment_lengths = [short_length] + [
                    edge.length for edge in selected_edges
                ]
                total_length = sum(segment_lengths)
                chain_error = abs(total_length - long_length) / max(
                    long_length,
                    EPS,
                )
                if chain_error > max(0.05, length_tolerance):
                    continue

                # 元素 0 是当前正在匹配的短边。排列后它既可能位于
                # 长边端部，也可能位于任意中间区间。
                segment_ids = tuple(range(len(segment_lengths)))
                for order in itertools.permutations(segment_ids):
                    cursor = 0.0
                    short_interval = None
                    for segment_id in order:
                        segment_length = segment_lengths[segment_id]
                        if segment_id == 0:
                            short_interval = (
                                cursor / long_length,
                                (cursor + short_length) / long_length,
                            )
                        cursor += segment_length
                    if short_interval is None:
                        continue
                    start, end = short_interval
                    if start < -EPS or end > 1.0 + EPS:
                        continue
                    long_interval = (
                        float(np.clip(start, 0.0, 1.0)),
                        float(np.clip(end, 0.0, 1.0)),
                    )
                    penalty = 0.02 + chain_error * 0.25
                    if long_is_fixed:
                        match = (
                            long_interval,
                            (0.0, 1.0),
                            penalty,
                        )
                    else:
                        match = (
                            (0.0, 1.0),
                            long_interval,
                            penalty,
                        )
                    key = (
                        int(round(match[0][0] * 10000)),
                        int(round(match[0][1] * 10000)),
                        int(round(match[1][0] * 10000)),
                        int(round(match[1][1] * 10000)),
                    )
                    previous = candidates.get(key)
                    if previous is None or penalty < previous[2]:
                        candidates[key] = match
    return list(candidates.values())


def interval_token(
    piece_index: int,
    edge_index: int,
    interval: Tuple[float, float],
) -> Tuple[int, int, int, int]:
    return (
        piece_index,
        edge_index,
        int(round(interval[0] * 10000)),
        int(round(interval[1] * 10000)),
    )


def interval_is_available(
    used_intervals: frozenset,
    piece_index: int,
    edge_index: int,
    interval: Tuple[float, float],
) -> bool:
    start, end = interval
    for used_piece, used_edge, used_start_i, used_end_i in used_intervals:
        if used_piece != piece_index or used_edge != edge_index:
            continue
        used_start = used_start_i / 10000.0
        used_end = used_end_i / 10000.0
        overlap = min(end, used_end) - max(start, used_start)
        if overlap > 0.015:
            return False
    return True


def polygon_overlap_ratio(
    poly_a: np.ndarray,
    poly_b: np.ndarray,
    convex: bool = False,
) -> float:
    if convex:
        # 四位小数量化通常能稳定公共边，并保持原有多片搜索顺序。
        # 但少数实拍轮廓恰好会因此进入 OpenCV 的数值退化分支，把
        # “仅共边”错误返回为整片重叠。因此快速结果只有在可能淘汰
        # 候选时，才继续使用未量化坐标及像素掩膜复核。
        a = np.round(np.asarray(poly_a, dtype=np.float32), 4)
        b = np.round(np.asarray(poly_b, dtype=np.float32), 4)
        intersection_area, _ = cv2.intersectConvexConvex(a, b)
        boundary_tolerance_area = 2.5 * min(
            float(cv2.arcLength(a.reshape(-1, 1, 2), True)),
            float(cv2.arcLength(b.reshape(-1, 1, 2), True)),
        )
        effective_intersection = max(
            0.0,
            float(intersection_area) - boundary_tolerance_area,
        )
        denominator = max(
            1.0,
            min(
                abs(float(cv2.contourArea(a))),
                abs(float(cv2.contourArea(b))),
            ),
        )
        fast_ratio = effective_intersection / denominator
        if fast_ratio <= 0.05:
            return fast_ratio

        raw_a = np.asarray(poly_a, dtype=np.float32)
        raw_b = np.asarray(poly_b, dtype=np.float32)
        raw_intersection_area, _ = cv2.intersectConvexConvex(
            raw_a,
            raw_b,
        )
        raw_boundary_tolerance_area = 2.5 * min(
            float(cv2.arcLength(raw_a.reshape(-1, 1, 2), True)),
            float(cv2.arcLength(raw_b.reshape(-1, 1, 2), True)),
        )
        raw_effective_intersection = max(
            0.0,
            float(raw_intersection_area)
            - raw_boundary_tolerance_area,
        )
        raw_denominator = max(
            1.0,
            min(
                abs(float(cv2.contourArea(raw_a))),
                abs(float(cv2.contourArea(raw_b))),
            ),
        )
        raw_ratio = raw_effective_intersection / raw_denominator
        if raw_ratio <= 0.05:
            return raw_ratio

        # 对可能导致候选被删除的结果走下面的栅格复核。腐蚀后的掩膜
        # 会忽略公共边及亚像素窄条，但能稳定保留真实的面积重叠。

    min_xy = np.floor(
        np.minimum(poly_a.min(axis=0), poly_b.min(axis=0))
    ).astype(int) - 2
    max_xy = np.ceil(
        np.maximum(poly_a.max(axis=0), poly_b.max(axis=0))
    ).astype(int) + 2
    width, height = (max_xy - min_xy + 1).tolist()
    if width <= 0 or height <= 0:
        return 0.0

    scale = 1.0
    if width * height > 8_000_000:
        scale = math.sqrt(8_000_000 / float(width * height))
    canvas_size = (
        max(4, int(math.ceil(width * scale)) + 3),
        max(4, int(math.ceil(height * scale)) + 3),
    )
    a = np.round((poly_a - min_xy) * scale).astype(np.int32)
    b = np.round((poly_b - min_xy) * scale).astype(np.int32)
    mask_a = np.zeros((canvas_size[1], canvas_size[0]), dtype=np.uint8)
    mask_b = np.zeros_like(mask_a)
    cv2.fillPoly(mask_a, [a], 1)
    cv2.fillPoly(mask_b, [b], 1)
    inner_a = cv2.erode(mask_a, np.ones((3, 3), np.uint8))
    inner_b = cv2.erode(mask_b, np.ones((3, 3), np.uint8))
    intersection = int(np.count_nonzero(inner_a & inner_b))
    denominator = max(
        1, min(np.count_nonzero(mask_a), np.count_nonzero(mask_b))
    )
    return intersection / denominator


def vector_angle_degrees(
    first: np.ndarray,
    second: np.ndarray,
) -> float:
    """返回两个非零向量之间的 0～180 度夹角。"""
    denominator = float(
        np.linalg.norm(first) * np.linalg.norm(second)
    )
    if denominator <= EPS:
        return 180.0
    cosine = float(
        np.clip(
            np.dot(first, second) / denominator,
            -1.0,
            1.0,
        )
    )
    return math.degrees(math.acos(cosine))


def infinite_line_intersection(
    first_start: np.ndarray,
    first_end: np.ndarray,
    second_start: np.ndarray,
    second_end: np.ndarray,
) -> Optional[np.ndarray]:
    """返回两条无限直线的交点；近似平行时返回 ``None``。"""
    first_direction = first_end - first_start
    second_direction = second_end - second_start
    denominator = float(
        first_direction[0] * second_direction[1]
        - first_direction[1] * second_direction[0]
    )
    if abs(denominator) <= EPS:
        return None
    offset = second_start - first_start
    distance = float(
        (
            offset[0] * second_direction[1]
            - offset[1] * second_direction[0]
        )
        / denominator
    )
    return first_start + first_direction * distance


def infer_card_index_corner(
    piece: Piece,
    feature_center: np.ndarray,
    px_per_mm: float,
) -> Optional[Tuple[np.ndarray, Tuple[int, ...], float]]:
    """由角标位置推断牌角及不能参与拼缝的矩形外边。

    普通直角顶点保护它相邻的两条边。若圆角被拟合成短倒角，则保护
    倒角两侧的两条长边以及中间倒角，避免任意一段牌外边被当成拼缝。
    """
    polygon = piece.polygon.astype(np.float64)
    vertex_count = len(polygon)
    if vertex_count < 3:
        return None

    edge_lengths = np.array(
        [
            np.linalg.norm(
                polygon[(index + 1) % vertex_count]
                - polygon[index]
            )
            for index in range(vertex_count)
        ],
        dtype=np.float64,
    )
    median_edge_length = float(np.median(edge_lengths))
    candidates: List[
        Tuple[
            float,
            float,
            np.ndarray,
            Tuple[int, ...],
            float,
        ]
    ] = []

    def add_candidate(
        corner_point: np.ndarray,
        outer_edges: Tuple[int, ...],
        angle_degrees: float,
    ) -> None:
        if not (
            CARD_INDEX_CORNER_ANGLE_MIN_DEG
            <= angle_degrees
            <= CARD_INDEX_CORNER_ANGLE_MAX_DEG
        ):
            return
        distance = float(
            np.linalg.norm(feature_center - corner_point)
        )
        if (
            distance
            > CARD_INDEX_CORNER_MAX_DISTANCE_MM * px_per_mm
        ):
            return
        angle_error = abs(angle_degrees - 90.0)
        score = distance + (
            angle_error
            * CARD_INDEX_CORNER_ANGLE_DISTANCE_MM_PER_DEG
            * px_per_mm
        )
        candidates.append(
            (
                score,
                distance,
                corner_point,
                outer_edges,
                angle_degrees,
            )
        )

    # 未被圆角拆分的正常牌角。
    for vertex_index, vertex in enumerate(polygon):
        previous_vertex = polygon[
            (vertex_index - 1) % vertex_count
        ]
        next_vertex = polygon[
            (vertex_index + 1) % vertex_count
        ]
        angle_degrees = vector_angle_degrees(
            previous_vertex - vertex,
            next_vertex - vertex,
        )
        add_candidate(
            vertex,
            (
                (vertex_index - 1) % vertex_count,
                vertex_index,
            ),
            angle_degrees,
        )

    # 圆角常被拟合成一条很短的倒角边。此时用倒角前后的长边求虚拟
    # 牌角，并把三段边都保留在成品外轮廓上。
    maximum_bevel_length = min(
        CARD_INDEX_CORNER_BEVEL_MAX_MM * px_per_mm,
        median_edge_length * CARD_INDEX_CORNER_BEVEL_MAX_RATIO,
    )
    for bevel_edge in range(vertex_count):
        if edge_lengths[bevel_edge] > maximum_bevel_length:
            continue
        start_index = bevel_edge
        end_index = (bevel_edge + 1) % vertex_count
        before_index = (start_index - 1) % vertex_count
        after_index = (end_index + 1) % vertex_count
        start = polygon[start_index]
        end = polygon[end_index]
        before = polygon[before_index]
        after = polygon[after_index]
        angle_degrees = vector_angle_degrees(
            before - start,
            after - end,
        )
        virtual_corner = infinite_line_intersection(
            before,
            start,
            end,
            after,
        )
        if virtual_corner is None:
            virtual_corner = (start + end) * 0.5
        # 数值不稳定的远端交点不能被当成实际牌角。
        if (
            np.linalg.norm(
                virtual_corner - (start + end) * 0.5
            )
            > max(2.5 * edge_lengths[bevel_edge], px_per_mm)
        ):
            virtual_corner = (start + end) * 0.5
        add_candidate(
            virtual_corner,
            (
                (bevel_edge - 1) % vertex_count,
                bevel_edge,
                (bevel_edge + 1) % vertex_count,
            ),
            angle_degrees,
        )

    if not candidates:
        return None
    _, _, corner_point, outer_edges, angle_degrees = min(
        candidates,
        key=lambda item: (item[0], item[1]),
    )
    return corner_point, outer_edges, angle_degrees


def card_index_outer_edge_constraints(
    pieces: Sequence[Piece],
    index_pairs: Sequence[
        Tuple[
            int,
            np.ndarray,
            int,
            np.ndarray,
            float,
            float,
        ]
    ],
    px_per_mm: float,
) -> Dict[int, frozenset]:
    """返回两个角标牌角上必须留在矩形外轮廓的边。"""
    if len(index_pairs) < 2:
        return {}
    center_pair = index_pairs[0]
    constraints: Dict[int, frozenset] = {}
    for piece_index, center in (
        (center_pair[0], center_pair[1]),
        (center_pair[2], center_pair[3]),
    ):
        corner = infer_card_index_corner(
            pieces[piece_index],
            center,
            px_per_mm,
        )
        if corner is None:
            return {}
        constraints[piece_index] = frozenset(corner[1])
    return constraints


def partial_rectangle_priority(
    pieces: Sequence[Piece],
    transforms: Dict[int, np.ndarray],
    px_per_mm: float,
) -> Tuple[float, float]:
    """用不可逆的越界和渐进矩形完整度给中间状态排序。

    已放置轮廓的外接矩形只会在后续扩张，不会缩小。因此超过题目
    最大尺寸、或已经远大于全部碎片总面积的状态可以尽早降权。
    对尚未放完的凹形组合保留较宽容的紧致度阈值，避免误删正确解。
    """
    transformed = [
        apply_transform(pieces[index].polygon, transform)
        for index, transform in transforms.items()
    ]
    all_points = np.vstack(transformed).astype(np.float32)
    rectangle = cv2.minAreaRect(all_points)
    side_a = float(rectangle[1][0])
    side_b = float(rectangle[1][1])
    long_side_mm = max(side_a, side_b) / max(px_per_mm, EPS)
    short_side_mm = min(side_a, side_b) / max(px_per_mm, EPS)

    oversize_mm = (
        max(0.0, long_side_mm - 121.5)
        + max(0.0, short_side_mm - 91.5)
    )
    rectangle_area = max(1.0, side_a * side_b)
    all_piece_area = max(
        1.0,
        sum(
            abs(
                float(
                    cv2.contourArea(
                        piece.polygon.astype(np.float32)
                    )
                )
            )
            for piece in pieces
        ),
    )
    impossible_area_excess = max(
        0.0,
        rectangle_area / all_piece_area - 1.10,
    )

    placed_area = max(
        1.0,
        sum(
            abs(
                float(
                    cv2.contourArea(
                        polygon.astype(np.float32)
                    )
                )
            )
            for polygon in transformed
        ),
    )
    shape_compactness = rectangle_area / placed_area
    completion = len(transforms) / max(1, len(pieces))
    allowed_compactness = 1.0 + (1.0 - completion) * 2.2
    compactness_excess = max(
        0.0,
        shape_compactness - allowed_compactness,
    )
    return (
        (
            oversize_mm * 18.0
            + impossible_area_excess * 260.0
            + compactness_excess * 45.0 * completion
        ),
        shape_compactness,
    )


def card_index_orientation_priority(
    transforms: Dict[int, np.ndarray],
    index_pairs: Sequence[
        Tuple[
            int,
            np.ndarray,
            int,
            np.ndarray,
            float,
            float,
        ]
    ],
) -> float:
    """角标碎片均已放置时，优先保留相差 180° 的中间状态。"""
    if len(index_pairs) < 2:
        return 0.0
    first_pair = index_pairs[0]
    second_pair = index_pairs[1]
    first_piece = first_pair[0]
    second_piece = first_pair[2]
    if (
        first_piece not in transforms
        or second_piece not in transforms
    ):
        return 0.0
    first_vector = second_pair[1] - first_pair[1]
    second_vector = second_pair[3] - first_pair[3]
    transformed_first = (
        transforms[first_piece][:2, :2] @ first_vector
    )
    transformed_second = (
        transforms[second_piece][:2, :2] @ second_vector
    )
    denominator = (
        np.linalg.norm(transformed_first)
        * np.linalg.norm(transformed_second)
    )
    if denominator <= EPS:
        return 0.0
    cosine = float(
        np.clip(
            np.dot(transformed_first, transformed_second)
            / denominator,
            -1.0,
            1.0,
        )
    )
    return (
        0.5
        * (cosine + 1.0)
        * CARD_INDEX_ORIENTATION_SEARCH_WEIGHT
    )


def complete_card_index_priority(
    pieces: Sequence[Piece],
    transforms: Dict[int, np.ndarray],
    index_pairs: Sequence[
        Tuple[
            int,
            np.ndarray,
            int,
            np.ndarray,
            float,
            float,
        ]
    ],
) -> float:
    """用快速多边形外接矩形评价完整搜索状态的角标对称性。"""
    if len(index_pairs) < 2:
        return 0.0
    all_points = np.vstack(
        [
            apply_transform(
                pieces[index].polygon,
                transform,
            )
            for index, transform in transforms.items()
        ]
    ).astype(np.float32)
    rectangle = cv2.minAreaRect(all_points)
    source_box = order_quad(
        cv2.boxPoints(rectangle).astype(np.float32)
    )
    width = max(
        np.linalg.norm(source_box[1] - source_box[0]),
        np.linalg.norm(source_box[2] - source_box[3]),
    )
    height = max(
        np.linalg.norm(source_box[2] - source_box[1]),
        np.linalg.norm(source_box[3] - source_box[0]),
    )
    output_width = max(1, int(round(width)))
    output_height = max(1, int(round(height)))
    target_box = np.array(
        [
            [0, 0],
            [output_width - 1, 0],
            [output_width - 1, output_height - 1],
            [0, output_height - 1],
        ],
        dtype=np.float32,
    )
    perspective = cv2.getPerspectiveTransform(
        source_box,
        target_box,
    )
    normalized_transforms = {
        index: perspective @ transform
        for index, transform in transforms.items()
    }
    score, confidence = card_index_symmetry_score(
        index_pairs,
        normalized_transforms,
        (output_width, output_height),
    )
    return CARD_INDEX_SCORE_WEIGHT * score * confidence


def search_arrangements(
    pieces: Sequence[Piece],
    length_tolerance: float,
    max_pair_overlap: float,
    beam_width: int,
    px_per_mm: float,
    card_index_pairs: Sequence[
        Tuple[
            int,
            np.ndarray,
            int,
            np.ndarray,
            float,
            float,
        ]
    ] = (),
) -> List[SearchState]:
    protected_outer_edges = card_index_outer_edge_constraints(
        pieces,
        card_index_pairs,
        px_per_mm,
    )
    seam_cache: Dict[Tuple[int, ...], float] = {}
    interval_cache: Dict[
        Tuple[int, int, int, int],
        List[
            Tuple[
                Tuple[float, float],
                Tuple[float, float],
                float,
            ]
        ],
    ] = {}
    states = [
        SearchState(
            transforms={0: np.eye(3, dtype=np.float64)},
            used_edges=frozenset(),
            edge_cost=0.0,
            seam_cost=0.0,
            overlap_cost=0.0,
        )
    ]

    for _ in range(len(pieces) - 1):
        expanded = []
        for state in states:
            placed = set(state.transforms)
            unplaced = [
                index for index in range(len(pieces)) if index not in placed
            ]
            for moving_index in unplaced:
                moving_piece = pieces[moving_index]
                for fixed_index in placed:
                    fixed_piece = pieces[fixed_index]
                    for fixed_edge in fixed_piece.edges:
                        if (
                            fixed_edge.index
                            in protected_outer_edges.get(
                                fixed_index,
                                frozenset(),
                            )
                        ):
                            continue
                        for moving_edge in moving_piece.edges:
                            if (
                                moving_edge.index
                                in protected_outer_edges.get(
                                    moving_index,
                                    frozenset(),
                                )
                            ):
                                continue
                            interval_key = (
                                fixed_index,
                                fixed_edge.index,
                                moving_index,
                                moving_edge.index,
                            )
                            interval_matches = interval_cache.get(
                                interval_key
                            )
                            if interval_matches is None:
                                interval_matches = (
                                    matching_multi_piece_edge_intervals(
                                        pieces,
                                        fixed_index,
                                        fixed_edge,
                                        moving_index,
                                        moving_edge,
                                        length_tolerance,
                                        protected_outer_edges,
                                    )
                                )
                                interval_cache[interval_key] = (
                                    interval_matches
                                )
                            for (
                                fixed_interval,
                                moving_interval,
                                relative_error,
                            ) in interval_matches:
                                if not interval_is_available(
                                    state.used_edges,
                                    fixed_index,
                                    fixed_edge.index,
                                    fixed_interval,
                                ):
                                    continue
                                if not interval_is_available(
                                    state.used_edges,
                                    moving_index,
                                    moving_edge.index,
                                    moving_interval,
                                ):
                                    continue

                                moving_transform = align_piece_to_edge(
                                    moving_piece,
                                    moving_edge.index,
                                    fixed_piece,
                                    fixed_edge.index,
                                    state.transforms[fixed_index],
                                    fixed_interval=fixed_interval,
                                    moving_interval=moving_interval,
                                )
                                moving_polygon = apply_transform(
                                    moving_piece.polygon, moving_transform
                                )
                                overlap = 0.0
                                valid = True
                                for other_index, other_transform in (
                                    state.transforms.items()
                                ):
                                    other_polygon = apply_transform(
                                        pieces[other_index].polygon,
                                        other_transform,
                                    )
                                    pair_overlap = polygon_overlap_ratio(
                                        moving_polygon,
                                        other_polygon,
                                        convex=(
                                            moving_piece.convex
                                            and pieces[other_index].convex
                                        ),
                                    )
                                    overlap += pair_overlap
                                    if pair_overlap > max_pair_overlap:
                                        valid = False
                                        break
                                if not valid:
                                    continue

                                seam_key = (
                                    interval_token(
                                        fixed_index,
                                        fixed_edge.index,
                                        fixed_interval,
                                    )
                                    + interval_token(
                                        moving_index,
                                        moving_edge.index,
                                        moving_interval,
                                    )
                                )
                                seam = seam_cache.get(seam_key)
                                if seam is None:
                                    seam = seam_difference(
                                        fixed_piece,
                                        fixed_edge.index,
                                        moving_piece,
                                        moving_edge.index,
                                        interval_a=fixed_interval,
                                        interval_b=moving_interval,
                                    )
                                    seam_cache[seam_key] = seam
                                transforms = dict(state.transforms)
                                transforms[moving_index] = moving_transform
                                used_edges = set(state.used_edges)
                                used_edges.add(
                                    interval_token(
                                        fixed_index,
                                        fixed_edge.index,
                                        fixed_interval,
                                    )
                                )
                                used_edges.add(
                                    interval_token(
                                        moving_index,
                                        moving_edge.index,
                                        moving_interval,
                                    )
                                )
                                new_state = SearchState(
                                    transforms=transforms,
                                    used_edges=frozenset(used_edges),
                                    edge_cost=(
                                        state.edge_cost + relative_error
                                    ),
                                    seam_cost=state.seam_cost + seam,
                                    overlap_cost=state.overlap_cost + overlap,
                                )
                                (
                                    rectangle_priority,
                                    shape_compactness,
                                ) = partial_rectangle_priority(
                                    pieces,
                                    transforms,
                                    px_per_mm,
                                )
                                priority = (
                                    new_state.edge_cost * 15.0
                                    + new_state.seam_cost * 0.035
                                    + new_state.overlap_cost * 180.0
                                    + rectangle_priority
                                    + card_index_orientation_priority(
                                        transforms,
                                        card_index_pairs,
                                    )
                                )
                                if len(transforms) == len(pieces):
                                    priority += (
                                        abs(shape_compactness - 1.0)
                                        * 500.0
                                        + complete_card_index_priority(
                                            pieces,
                                            transforms,
                                            card_index_pairs,
                                        )
                                    )
                                expanded.append(
                                    (priority, new_state)
                                )

        if not expanded:
            raise RuntimeError(
                "没有找到可继续拼接的等长边。"
                "请检查分割轮廓或增大 --length-tolerance。"
            )
        expanded.sort(key=lambda item: item[0])

        unique_states = []
        seen = set()
        for _, state in expanded:
            signature = []
            for index in sorted(state.transforms):
                transform = state.transforms[index]
                center = apply_transform(
                    pieces[index].centroid[None, :], transform
                )[0]
                angle = math.atan2(transform[1, 0], transform[0, 0])
                signature.extend(
                    [
                        index,
                        int(round(center[0] / 3.0)),
                        int(round(center[1] / 3.0)),
                        int(round(angle / math.radians(1.5))),
                    ]
                )
            key = tuple(signature)
            if key in seen:
                continue
            seen.add(key)
            unique_states.append(state)
            if len(unique_states) >= beam_width:
                break
        states = unique_states
    return states


def render_state_masks(
    pieces: Sequence[Piece],
    transforms: Dict[int, np.ndarray],
    margin: int = 20,
) -> Tuple[np.ndarray, List[np.ndarray], np.ndarray]:
    all_points = np.vstack(
        [
            apply_transform(pieces[index].polygon, transform)
            for index, transform in transforms.items()
        ]
    )
    min_xy = np.floor(all_points.min(axis=0)).astype(int) - margin
    max_xy = np.ceil(all_points.max(axis=0)).astype(int) + margin
    width = int(max_xy[0] - min_xy[0] + 1)
    height = int(max_xy[1] - min_xy[1] + 1)
    if width <= 0 or height <= 0 or width * height > 25_000_000:
        raise RuntimeError("拼接坐标异常")

    shift = translation_transform(-min_xy[0], -min_xy[1])
    accumulation = np.zeros((height, width), dtype=np.uint16)
    warped_masks = []
    for index, piece in enumerate(pieces):
        transform = shift @ transforms[index]
        warped = cv2.warpPerspective(
            piece.mask,
            transform.astype(np.float32),
            (width, height),
            flags=cv2.INTER_NEAREST,
            borderValue=0,
        )
        binary = (warped > 0).astype(np.uint8)
        warped_masks.append(binary)
        accumulation += binary.astype(np.uint16)
    return accumulation, warped_masks, shift


def texture_alignment_score(
    pieces: Sequence[Piece],
    state: SearchState,
) -> Tuple[float, float]:
    """评价完整候选中所有真实接缝的花色和线条连续性。

    返回 ``(score, confidence)``。score 约为 -100～100，越小表示
    红黑花色和图像边缘越连续；confidence 为 0～1，表示真实接缝中
    有多少得到足量纹理证据。没有证据时返回 ``(0, 0)``，由调用方
    按保守的“未知”代价排序。
    """
    accumulation, warped_masks, shift = render_state_masks(
        pieces,
        state.transforms,
    )
    height, width = accumulation.shape
    warped_inks: List[np.ndarray] = []
    warped_edges: List[np.ndarray] = []
    for index, piece in enumerate(pieces):
        transform = shift @ state.transforms[index]
        warped_inks.append(
            (
                cv2.warpPerspective(
                    piece.ink_mask,
                    transform.astype(np.float32),
                    (width, height),
                    flags=cv2.INTER_NEAREST,
                    borderValue=0,
                )
                > 0
            ).astype(np.uint8)
        )
        warped_edges.append(
            (
                cv2.warpPerspective(
                    piece.edge_map,
                    transform.astype(np.float32),
                    (width, height),
                    flags=cv2.INTER_NEAREST,
                    borderValue=0,
                )
                > 0
            ).astype(np.uint8)
        )

    band_radius = max(2, int(TEXTURE_CONTACT_BAND_PX))
    band_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (band_radius * 2 + 1, band_radius * 2 + 1),
    )
    near_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (5, 5),
    )
    boundary_kernel = np.ones((3, 3), np.uint8)
    boundaries = [
        mask
        - cv2.erode(mask, boundary_kernel, iterations=1)
        for mask in warped_masks
    ]
    near_dilations = [
        cv2.dilate(mask, near_kernel, iterations=1)
        for mask in warped_masks
    ]
    band_dilations = [
        cv2.dilate(mask, band_kernel, iterations=1)
        for mask in warped_masks
    ]

    feature_sets = (warped_inks, warped_edges)
    feature_weights = (0.78, 0.22)
    distance_maps = [
        [
            cv2.distanceTransform(
                (feature == 0).astype(np.uint8),
                cv2.DIST_L2,
                3,
            )
            for feature in features
        ]
        for features in feature_sets
    ]
    match_distance = max(2.0, float(TEXTURE_MATCH_DISTANCE_PX))
    clipped_distance = match_distance * 2.0
    weighted_cost = 0.0
    total_weight = 0.0
    total_contact_weight = 0.0

    for first in range(len(pieces)):
        first_mask = warped_masks[first]
        for second in range(first + 1, len(pieces)):
            second_mask = warped_masks[second]
            contact = (
                boundaries[first] & near_dilations[second]
            ) | (
                boundaries[second] & near_dilations[first]
            )
            contact_length = int(np.count_nonzero(contact))
            if contact_length < 10:
                continue
            contact_weight = math.sqrt(float(contact_length))
            total_contact_weight += contact_weight

            first_band = first_mask & band_dilations[second]
            second_band = second_mask & band_dilations[first]
            component_costs = []
            evidence_count = 0
            for feature_index, (
                features,
                component_weight,
            ) in enumerate(zip(feature_sets, feature_weights)):
                first_feature = features[first] & first_band
                second_feature = features[second] & second_band
                first_count = int(np.count_nonzero(first_feature))
                second_count = int(np.count_nonzero(second_feature))
                feature_count = first_count + second_count
                if feature_count < 3:
                    continue

                distances = np.concatenate(
                    [
                        distance_maps[feature_index][second][
                            first_feature > 0
                        ],
                        distance_maps[feature_index][first][
                            second_feature > 0
                        ],
                    ]
                )
                if distances.size == 0:
                    continue
                matched_fraction = float(
                    np.mean(distances <= match_distance)
                )
                mean_distance = float(
                    np.mean(
                        np.minimum(
                            distances,
                            clipped_distance,
                        )
                        / clipped_distance
                    )
                )
                mismatch_cost = (
                    0.65 * (1.0 - matched_fraction)
                    + 0.35 * mean_distance
                )
                # 0.5 是无证据基线；低于它代表两侧图案确实接上，
                # 高于它代表花色只出现在一侧或沿接缝错位。
                signed_cost = 2.0 * mismatch_cost - 1.0
                component_costs.append(
                    (component_weight, signed_cost)
                )
                evidence_count += feature_count

            if not component_costs:
                continue
            pair_cost = sum(
                weight * cost
                for weight, cost in component_costs
            ) / sum(weight for weight, _ in component_costs)
            pair_confidence = min(1.0, evidence_count / 40.0)
            pair_weight = pair_confidence * contact_weight
            weighted_cost += pair_cost * pair_weight
            total_weight += pair_weight

    if total_weight <= EPS or total_contact_weight <= EPS:
        return 0.0, 0.0
    score = float(
        np.clip(
            100.0 * weighted_cost / total_weight,
            -100.0,
            100.0,
        )
    )
    confidence = float(
        np.clip(
            total_weight / total_contact_weight,
            0.0,
            1.0,
        )
    )
    return score, confidence


def confidence_adjusted_texture_score(
    score: float,
    confidence: float,
) -> float:
    """把纹理分数和证据置信度融合成候选排序代价。

    置信度为零表示未知，而不是完美匹配。未知接缝使用最保守代价，
    因此 0 对 0 的无证据情况不会优于 0 对 N 的单侧花色。
    """
    confidence = float(np.clip(confidence, 0.0, 1.0))
    return float(
        confidence * score
        + (1.0 - confidence) * TEXTURE_NO_EVIDENCE_SCORE
    )


def extract_card_index_feature_pairs(
    pieces: Sequence[Piece],
    px_per_mm: float,
) -> List[
    Tuple[
        int,
        np.ndarray,
        int,
        np.ndarray,
        float,
        float,
    ]
]:
    """在不同碎片中寻找两组相同的扑克牌角标组件。

    角标通常由数字/字母和较小的花色组成。实拍模糊会把 ``10`` 等
    字符拆成多个不闭合笔画，因此这里直接在完整花色掩膜中聚类相邻
    小组件，而不要求字符轮廓闭合。按物理面积排除中央大花色后，匹配
    两个碎片上的角标簇，并用角标中心到最近牌角的方向构造 180° 约束。
    """
    minimum_dimension = CARD_INDEX_COMPONENT_MIN_MM * px_per_mm
    maximum_dimension = CARD_INDEX_COMPONENT_MAX_MM * px_per_mm
    minimum_area = (
        CARD_INDEX_COMPONENT_MIN_AREA_MM2
        * px_per_mm
        * px_per_mm
    )
    maximum_area = (
        CARD_INDEX_COMPONENT_MAX_AREA_MM2
        * px_per_mm
        * px_per_mm
    )
    cluster_limit = CARD_INDEX_CLUSTER_MAX_MM * px_per_mm
    clusters = []

    for piece in pieces:
        (
            component_count,
            component_labels,
            stats,
            centroids,
        ) = cv2.connectedComponentsWithStats(
            (piece.ink_mask > 0).astype(np.uint8),
            connectivity=8,
        )
        components = []
        for label in range(1, component_count):
            x = int(stats[label, cv2.CC_STAT_LEFT])
            y = int(stats[label, cv2.CC_STAT_TOP])
            width = int(stats[label, cv2.CC_STAT_WIDTH])
            height = int(stats[label, cv2.CC_STAT_HEIGHT])
            area = float(stats[label, cv2.CC_STAT_AREA])
            dimension = max(width, height)
            if (
                area < minimum_area
                or area > maximum_area
                or dimension < minimum_dimension
                or dimension > maximum_dimension
            ):
                continue
            components.append(
                (
                    label,
                    centroids[label].astype(np.float64),
                    area,
                    (x, y, width, height),
                    np.column_stack(
                        np.where(component_labels == label)[::-1]
                    ).astype(np.float32),
                )
            )

        # 枚举相邻组件的局部子簇。若只取距离图的最大连通组，小花色
        # 可能通过距离链把中央牌面图案也并入角标，导致两端描述失配。
        maximum_members = min(
            len(components),
            CARD_INDEX_CLUSTER_MAX_COMPONENTS,
        )
        for member_count in range(2, maximum_members + 1):
            for member_indices in itertools.combinations(
                range(len(components)),
                member_count,
            ):
                centers = np.vstack(
                    [
                        components[index][1]
                        for index in member_indices
                    ]
                )
                connected = {0}
                while True:
                    newly_connected = {
                        candidate
                        for candidate in range(member_count)
                        if (
                            candidate not in connected
                            and any(
                                np.linalg.norm(
                                    centers[candidate]
                                    - centers[existing]
                                )
                                <= cluster_limit
                                for existing in connected
                            )
                        )
                    }
                    if not newly_connected:
                        break
                    connected.update(newly_connected)
                if len(connected) != member_count:
                    continue
                members = [
                    components[index] for index in member_indices
                ]
                weights = np.array(
                    [member[2] for member in members],
                    dtype=np.float64,
                )
                center = np.average(
                    centers,
                    axis=0,
                    weights=weights,
                )
                cluster_points = np.vstack(
                    [member[4] for member in members]
                )
                (
                    _,
                    (cluster_width, cluster_height),
                    _,
                ) = cv2.minAreaRect(cluster_points)
                short_side = max(
                    1.0,
                    min(cluster_width, cluster_height),
                )
                aspect_ratio = max(
                    cluster_width,
                    cluster_height,
                ) / short_side
                corner = infer_card_index_corner(
                    piece,
                    center,
                    px_per_mm,
                )
                if corner is None:
                    continue
                corner_point, _, corner_angle = corner
                direction = center - corner_point
                direction_length = float(np.linalg.norm(direction))
                if direction_length <= EPS:
                    continue
                clusters.append(
                    (
                        piece.index,
                        center,
                        direction / direction_length,
                        float(weights.sum()),
                        aspect_ratio,
                        len(members),
                        corner_angle,
                    )
                )

    best_match = None
    for first_index in range(len(clusters)):
        first = clusters[first_index]
        for second in clusters[first_index + 1 :]:
            if first[0] == second[0]:
                continue
            area_error = abs(
                math.log(
                    max(first[3], 1.0) / max(second[3], 1.0)
                )
            )
            shape_error = abs(
                math.log(
                    max(first[4], 1.0) / max(second[4], 1.0)
                )
            )
            component_error = abs(first[5] - second[5])
            if (
                area_error > CARD_INDEX_AREA_LOG_ERROR_MAX
                or shape_error > CARD_INDEX_SHAPE_MATCH_MAX
                or component_error > 2
            ):
                continue
            quality = (
                area_error
                + shape_error
                + 0.18 * component_error
                + CARD_INDEX_CORNER_ANGLE_MATCH_WEIGHT
                * (
                    abs(first[6] - 90.0)
                    + abs(second[6] - 90.0)
                )
            )
            if best_match is None or quality < best_match[0]:
                best_match = (
                    quality,
                    first,
                    second,
                    shape_error,
                    area_error,
                )

    if best_match is None:
        return []
    _, first, second, shape_error, area_error = best_match
    # 第二组虚拟点编码“牌角 -> 角标簇”的方向，使搜索能检查两端
    # 角标是否真正相差 180°，而不仅是中心碰巧落在对角。
    direction_scale = 10.0 * px_per_mm
    first_direction_point = (
        first[1] + first[2] * direction_scale
    )
    second_direction_point = (
        second[1] + second[2] * direction_scale
    )
    return [
        (
            first[0],
            first[1],
            second[0],
            second[1],
            shape_error,
            area_error,
        ),
        (
            first[0],
            first_direction_point,
            second[0],
            second_direction_point,
            shape_error,
            area_error,
        ),
    ]


def candidate_normalized_transforms(
    pieces: Sequence[Piece],
    state: SearchState,
    shift: np.ndarray,
) -> Tuple[Dict[int, np.ndarray], Tuple[int, int]]:
    """返回候选矩形归一化后的逐片变换和输出尺寸。"""
    accumulation, _, _ = render_state_masks(
        pieces,
        state.transforms,
    )
    union = np.where(accumulation > 0, 255, 0).astype(np.uint8)
    contours, _ = cv2.findContours(
        union,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    if not contours:
        raise RuntimeError("候选拼接没有有效外轮廓")
    largest = max(contours, key=cv2.contourArea)
    rectangle = cv2.minAreaRect(largest)
    source_box = order_quad(
        cv2.boxPoints(rectangle).astype(np.float32)
    )
    width = max(
        np.linalg.norm(source_box[1] - source_box[0]),
        np.linalg.norm(source_box[2] - source_box[3]),
    )
    height = max(
        np.linalg.norm(source_box[2] - source_box[1]),
        np.linalg.norm(source_box[3] - source_box[0]),
    )
    output_width = max(1, int(round(width)))
    output_height = max(1, int(round(height)))
    target_box = np.array(
        [
            [0, 0],
            [output_width - 1, 0],
            [output_width - 1, output_height - 1],
            [0, output_height - 1],
        ],
        dtype=np.float32,
    )
    perspective = cv2.getPerspectiveTransform(
        source_box,
        target_box,
    )
    normalized_transforms = {
        index: perspective @ shift @ state.transforms[index]
        for index in state.transforms
    }
    return (
        normalized_transforms,
        (output_width, output_height),
    )


def card_index_symmetry_score(
    index_pairs: Sequence[
        Tuple[
            int,
            np.ndarray,
            int,
            np.ndarray,
            float,
            float,
        ]
    ],
    normalized_transforms: Dict[int, np.ndarray],
    rectangle_size: Tuple[int, int],
) -> Tuple[float, float]:
    """评价两份相同角标是否位于矩形对角。

    返回 ``(score, confidence)``；分数越小越符合扑克牌的 180° 对称
    角标布局。没有可靠角标组件时返回 ``(0, 0)``，不影响普通拼图。
    """
    if len(index_pairs) < 2:
        return 0.0, 0.0
    width, height = rectangle_size
    corners = np.array(
        [
            [0.0, 0.0],
            [1.0, 0.0],
            [1.0, 1.0],
            [0.0, 1.0],
        ],
        dtype=np.float64,
    )
    pair_scores = []
    pair_weights = []
    for (
        first_piece,
        first_point,
        second_piece,
        second_point,
        shape_error,
        area_error,
    ) in index_pairs:
        normalized_points = []
        for piece_index, point in (
            (first_piece, first_point),
            (second_piece, second_point),
        ):
            transformed = (
                normalized_transforms[piece_index]
                @ np.array(
                    [point[0], point[1], 1.0],
                    dtype=np.float64,
                )
            )
            normalized_points.append(
                np.array(
                    [
                        transformed[0]
                        / transformed[2]
                        / max(width - 1, 1),
                        transformed[1]
                        / transformed[2]
                        / max(height - 1, 1),
                    ],
                    dtype=np.float64,
                )
            )
        first, second = normalized_points
        symmetry_error = float(
            np.linalg.norm(first + second - 1.0) / math.sqrt(2.0)
        )
        first_distances = np.linalg.norm(
            corners - first,
            axis=1,
        )
        second_distances = np.linalg.norm(
            corners - second,
            axis=1,
        )
        first_corner = int(np.argmin(first_distances))
        second_corner = int(np.argmin(second_distances))
        opposite = (
            (first_corner + 2) % 4 == second_corner
        )
        corner_error = float(
            (
                first_distances[first_corner]
                + second_distances[second_corner]
            )
            / (2.0 * math.sqrt(2.0))
        )
        pair_scores.append(
            100.0 * symmetry_error
            + 65.0 * corner_error
            + (0.0 if opposite else 80.0)
        )
        pair_weights.append(
            1.0
            / (
                1.0
                + 3.0 * shape_error
                + 2.0 * area_error
            )
        )

    if not pair_weights:
        return 0.0, 0.0
    score = float(
        np.average(pair_scores, weights=pair_weights)
    )
    confidence = float(
        np.clip(sum(pair_weights), 0.0, 1.0)
    )
    return score, confidence


def evaluate_state(
    pieces: Sequence[Piece],
    state: SearchState,
    px_per_mm: float,
) -> Tuple[float, Dict[str, float], np.ndarray]:
    accumulation, warped_masks, shift = render_state_masks(
        pieces, state.transforms
    )
    union = np.where(accumulation > 0, 255, 0).astype(np.uint8)
    union_closed = cv2.morphologyEx(
        union,
        cv2.MORPH_CLOSE,
        np.ones((3, 3), np.uint8),
    )
    contours, _ = cv2.findContours(
        union_closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    if not contours:
        return float("inf"), {}, shift
    largest = max(contours, key=cv2.contourArea)
    rect = cv2.minAreaRect(largest)
    side_a_mm = float(rect[1][0]) / px_per_mm
    side_b_mm = float(rect[1][1]) / px_per_mm
    long_side_mm = max(side_a_mm, side_b_mm)
    short_side_mm = min(side_a_mm, side_b_mm)

    def range_distance(value: float, minimum: float, maximum: float) -> float:
        if value < minimum:
            return minimum - value
        if value > maximum:
            return value - maximum
        return 0.0

    dimension_error_mm = (
        range_distance(long_side_mm, 90.0, 120.0)
        + range_distance(short_side_mm, 50.0, 90.0)
    )
    polygon_area = max(
        1.0,
        sum(
            abs(float(cv2.contourArea(piece.polygon)))
            for piece in pieces
        ),
    )
    geometric_rect_area = max(
        1.0,
        float(rect[1][0] * rect[1][1]),
    )
    area_error_ratio = abs(
        geometric_rect_area - polygon_area
    ) / polygon_area
    box = cv2.boxPoints(rect).astype(np.float32)
    rect_mask = np.zeros_like(union)
    cv2.fillConvexPoly(
        rect_mask, np.round(box).astype(np.int32), 255
    )

    rect_area = max(1, cv2.countNonZero(rect_mask))
    missing = cv2.countNonZero(
        cv2.bitwise_and(rect_mask, cv2.bitwise_not(union_closed))
    )
    outside = cv2.countNonZero(
        cv2.bitwise_and(union_closed, cv2.bitwise_not(rect_mask))
    )
    xor_ratio = (missing + outside) / rect_area

    overlap_pixels = int(np.count_nonzero(accumulation > 1))
    total_pixels = max(
        1, int(sum(np.count_nonzero(mask) for mask in warped_masks))
    )
    overlap_ratio = overlap_pixels / total_pixels
    component_count, _ = cv2.connectedComponents(
        (union_closed > 0).astype(np.uint8)
    )
    components = max(0, component_count - 1)

    score = (
        xor_ratio * 100.0
        + overlap_ratio * 280.0
        + max(0, components - 1) * 18.0
        + state.edge_cost * 8.0
        + dimension_error_mm * 25.0
        + area_error_ratio * 500.0
    )
    metrics = {
        "xor_ratio": float(xor_ratio),
        "overlap_ratio": float(overlap_ratio),
        "components": float(components),
        "edge_cost": float(state.edge_cost),
        "seam_cost": float(state.seam_cost),
        "long_side_mm": float(long_side_mm),
        "short_side_mm": float(short_side_mm),
        "dimension_error_mm": float(dimension_error_mm),
        "area_error_ratio": float(area_error_ratio),
    }
    return score, metrics, shift


def assembly_geometry_metrics_are_acceptable(
    metrics: Dict[str, float],
) -> bool:
    """检查与候选纹理、角标无关的矩形几何质量。"""
    return (
        metrics.get("xor_ratio", 1.0) <= MAX_RESULT_XOR_RATIO
        and metrics.get("overlap_ratio", 1.0) <= MAX_PAIR_OVERLAP
        and metrics.get("components", 2.0) <= 1.0
        and metrics.get("dimension_error_mm", 999.0)
        <= MAX_RESULT_DIMENSION_ERROR_MM
        and metrics.get("area_error_ratio", 1.0)
        <= MAX_RESULT_AREA_ERROR_RATIO
    )


def assembly_metrics_are_acceptable(
    metrics: Dict[str, float],
) -> bool:
    """检查完整候选的几何质量和扑克牌角标质量。"""
    card_index_acceptable = (
        metrics.get("card_index_confidence", 0.0) < 0.5
        or metrics.get("card_index_score", 0.0)
        <= MAX_CARD_INDEX_SCORE
    )
    return (
        assembly_geometry_metrics_are_acceptable(metrics)
        and card_index_acceptable
    )


def normalize_assembly(
    pieces: Sequence[Piece],
    state: SearchState,
    shift: np.ndarray,
    score: float,
    metrics: Dict[str, float],
) -> Assembly:
    normalized_transforms, rectangle_size = (
        candidate_normalized_transforms(
            pieces,
            state,
            shift,
        )
    )
    output_width, output_height = rectangle_size
    canvas = np.zeros(
        (output_height, output_width, 3), dtype=np.uint8
    )
    target_mask = np.zeros((output_height, output_width), dtype=np.uint8)
    for index, piece in enumerate(pieces):
        transform = normalized_transforms[index]
        warped_image = cv2.warpPerspective(
            piece.image,
            transform.astype(np.float32),
            (output_width, output_height),
            flags=cv2.INTER_LINEAR,
            borderValue=0,
        )
        warped_mask = cv2.warpPerspective(
            piece.mask,
            transform.astype(np.float32),
            (output_width, output_height),
            flags=cv2.INTER_NEAREST,
            borderValue=0,
        )
        selected = warped_mask > 0
        canvas[selected] = warped_image[selected]
        target_mask[selected] = 255

    return Assembly(
        score=score,
        metrics=metrics,
        transforms=state.transforms,
        normalized_transforms=normalized_transforms,
        image=canvas,
        mask=target_mask,
        rectangle_size=rectangle_size,
    )


def assemble_pieces(
    pieces: Sequence[Piece],
    length_tolerance: float,
    max_pair_overlap: float,
    beam_width: int,
    px_per_mm: float,
) -> Assembly:
    card_index_pairs = extract_card_index_feature_pairs(
        pieces,
        px_per_mm,
    )
    protected_outer_edges = card_index_outer_edge_constraints(
        pieces,
        card_index_pairs,
        px_per_mm,
    )
    states = search_arrangements(
        pieces,
        length_tolerance=length_tolerance,
        max_pair_overlap=max_pair_overlap,
        beam_width=beam_width,
        px_per_mm=px_per_mm,
        card_index_pairs=card_index_pairs,
    )
    evaluated = []
    for state in states:
        geometry_score, metrics, shift = evaluate_state(
            pieces, state, px_per_mm
        )
        evaluated.append(
            (geometry_score, metrics, shift, state)
        )
    if not evaluated:
        raise RuntimeError("没有得到完整拼接结果")
    evaluated.sort(key=lambda item: item[0])
    best_geometry_score = evaluated[0][0]
    shortlist = [
        item
        for item in evaluated[:TEXTURE_RERANK_CANDIDATES]
        if (
            item[0]
            <= best_geometry_score + TEXTURE_GEOMETRY_SCORE_MARGIN
            or assembly_geometry_metrics_are_acceptable(item[1])
        )
    ]

    best = None
    for geometry_score, metrics, shift, state in shortlist:
        texture_score, texture_confidence = texture_alignment_score(
            pieces,
            state,
        )
        texture_ranking_score = confidence_adjusted_texture_score(
            texture_score,
            texture_confidence,
        )
        if card_index_pairs:
            normalized_transforms, rectangle_size = (
                candidate_normalized_transforms(
                    pieces,
                    state,
                    shift,
                )
            )
            (
                card_index_score,
                card_index_confidence,
            ) = card_index_symmetry_score(
                card_index_pairs,
                normalized_transforms,
                rectangle_size,
            )
        else:
            card_index_score = 0.0
            card_index_confidence = 0.0
        combined_score = (
            geometry_score
            + TEXTURE_SCORE_WEIGHT * texture_ranking_score
            + CARD_INDEX_SCORE_WEIGHT
            * card_index_score
            * card_index_confidence
        )
        candidate_metrics = dict(metrics)
        candidate_metrics["geometry_score"] = float(
            geometry_score
        )
        candidate_metrics["texture_score"] = float(texture_score)
        candidate_metrics["texture_confidence"] = float(
            texture_confidence
        )
        candidate_metrics["texture_ranking_score"] = float(
            texture_ranking_score
        )
        candidate_metrics["card_index_score"] = float(
            card_index_score
        )
        candidate_metrics["card_index_confidence"] = float(
            card_index_confidence
        )
        candidate_metrics["card_index_outer_edge_count"] = float(
            sum(
                len(edge_indices)
                for edge_indices in protected_outer_edges.values()
            )
        )
        candidate_metrics["combined_score"] = float(combined_score)
        candidate_is_acceptable = (
            assembly_metrics_are_acceptable(candidate_metrics)
        )
        candidate = (
            0 if candidate_is_acceptable else 1,
            combined_score,
            candidate_metrics,
            shift,
            state,
        )
        if (
            best is None
            or candidate[:2] < best[:2]
        ):
            best = candidate
    if best is None:
        raise RuntimeError("没有得到可进行花色排序的完整拼接结果")
    _, score, metrics, shift, state = best
    return normalize_assembly(
        pieces, state, shift, score, metrics
    )


def assembly_needs_fallback(assembly: Assembly) -> bool:
    """矩形质量或扑克牌对角角标失败时扩大束宽重试。"""
    metrics = assembly.metrics
    card_index_failed = (
        metrics.get("card_index_confidence", 0.0) >= 0.5
        and metrics.get("card_index_score", 0.0)
        > MAX_CARD_INDEX_SCORE
    )
    return not assembly_is_acceptable(assembly) or card_index_failed


def assembly_is_acceptable(assembly: Assembly) -> bool:
    return assembly_metrics_are_acceptable(assembly.metrics)


def normalize_angle_degrees(angle: float) -> float:
    return (angle + 180.0) % 360.0 - 180.0


def place_in_lower_center(
    a4_image: np.ndarray,
    pieces: Sequence[Piece],
    source_mask: np.ndarray,
    background: np.ndarray,
    assembly: Assembly,
    divider_y: int,
    lower_margin_px: int,
) -> Tuple[
    np.ndarray,
    Dict[int, np.ndarray],
    Dict[int, np.ndarray],
    Tuple[int, int],
]:
    height, width = a4_image.shape[:2]
    target_width, _ = assembly.rectangle_size
    x0 = int(round((width - target_width) / 2))

    result = a4_image.copy()
    placement = translation_transform(x0, divider_y)
    target_transforms = {}
    for index in range(len(pieces)):
        target_transforms[index] = (
            placement @ assembly.normalized_transforms[index]
        )
    target_transforms = move_target_transforms_near_divider(
        pieces,
        target_transforms,
        a4_width_px=width,
        a4_height_px=height,
        divider_y=divider_y,
        lower_margin_px=lower_margin_px,
    )
    raw_target_vertices = np.vstack(
        [
            apply_transform(piece.polygon, target_transforms[index])
            for index, piece in enumerate(pieces)
        ]
    )
    raw_target_minimum = np.min(raw_target_vertices, axis=0)
    target_top_left = tuple(
        np.round(raw_target_minimum).astype(int).tolist()
    )
    display_target_transforms = add_target_gap_to_transforms(
        pieces,
        target_transforms,
        a4_width_px=width,
        a4_height_px=height,
        target_gap_mm=DISPLAY_TARGET_GAP_MM,
    )

    if DRAW_ASSEMBLY_TEXTURES:
        removal_mask = cv2.dilate(
            source_mask,
            np.ones((5, 5), np.uint8),
            iterations=1,
        )
        upper_result = result[: source_mask.shape[0]]
        upper_result[removal_mask > 0] = background
        for index, piece in enumerate(pieces):
            transform = display_target_transforms[index]
            warped_image = cv2.warpPerspective(
                piece.image,
                transform.astype(np.float32),
                (width, height),
                flags=cv2.INTER_LINEAR,
                borderValue=0,
            )
            warped_mask = cv2.warpPerspective(
                piece.mask,
                transform.astype(np.float32),
                (width, height),
                flags=cv2.INTER_NEAREST,
                borderValue=0,
            )
            selected = warped_mask > 0
            result[selected] = warped_image[selected]
    else:
        # 几何显示模式：保留上半区原始画面，只在下半区绘制由碎块
        # 掩膜多边形计算出的目标轮廓，不再旋转和粘贴原始纹理。
        colors = [
            (40, 40, 255),
            (40, 210, 40),
            (255, 120, 30),
            (220, 40, 220),
        ]
        geometry_layer = result.copy()
        target_polygons = []
        for index, piece in enumerate(pieces):
            polygon = apply_transform(
                piece.polygon,
                display_target_transforms[index],
            )
            polygon_i = np.round(polygon).astype(np.int32)
            target_polygons.append(polygon_i)
            cv2.fillConvexPoly(
                geometry_layer,
                polygon_i,
                colors[index % len(colors)],
                cv2.LINE_AA,
            )
        result = cv2.addWeighted(
            geometry_layer,
            0.72,
            result,
            0.28,
            0,
        )
        for index, polygon_i in enumerate(target_polygons):
            cv2.polylines(
                result,
                [polygon_i],
                True,
                colors[index % len(colors)],
                3,
                cv2.LINE_AA,
            )
        display_vertices = np.vstack(target_polygons)
        display_minimum = np.min(display_vertices, axis=0)
        display_maximum = np.max(display_vertices, axis=0)
        cv2.rectangle(
            result,
            tuple(display_minimum.astype(int)),
            tuple(display_maximum.astype(int)),
            (255, 255, 255),
            3,
            cv2.LINE_AA,
        )
        cv2.line(
            result,
            (0, divider_y),
            (width - 1, divider_y),
            (0, 255, 255),
            2,
            cv2.LINE_AA,
        )
    return (
        result,
        target_transforms,
        display_target_transforms,
        target_top_left,
    )


def draw_label(
    image: np.ndarray,
    text: str,
    position: Tuple[int, int],
    color: Tuple[int, int, int],
    scale: float = 0.45,
) -> None:
    """绘制带黑色描边的标签，保证白色和扑克牌纹理上都清晰。"""
    (text_width, text_height), baseline = cv2.getTextSize(
        text,
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        1,
    )
    x = int(
        np.clip(
            position[0],
            3,
            max(3, image.shape[1] - text_width - 4),
        )
    )
    y = int(
        np.clip(
            position[1],
            text_height + 4,
            max(text_height + 4, image.shape[0] - baseline - 4),
        )
    )
    cv2.putText(
        image,
        text,
        (x, y),
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        (0, 0, 0),
        3,
        cv2.LINE_AA,
    )
    cv2.putText(
        image,
        text,
        (x, y),
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        color,
        1,
        cv2.LINE_AA,
    )


def annotate_piece_pose(
    image: np.ndarray,
    piece_index: int,
    vertices: np.ndarray,
    center: np.ndarray,
    color: Tuple[int, int, int],
    center_text: Optional[str] = None,
) -> None:
    points = np.round(vertices).astype(np.int32)
    cv2.polylines(
        image,
        [points],
        True,
        color,
        2,
        cv2.LINE_AA,
    )
    for vertex_index, point in enumerate(points, start=1):
        point_tuple = (int(point[0]), int(point[1]))
        cv2.circle(image, point_tuple, 6, (0, 0, 0), -1, cv2.LINE_AA)
        cv2.circle(image, point_tuple, 4, color, -1, cv2.LINE_AA)
        outward = point.astype(np.float64) - center.astype(np.float64)
        outward_length = float(np.linalg.norm(outward))
        if outward_length > EPS:
            outward /= outward_length
        else:
            outward = np.array([1.0, -1.0])
        label_biases = [
            np.array([-28.0, -22.0]),
            np.array([28.0, -22.0]),
            np.array([28.0, 22.0]),
            np.array([-28.0, 22.0]),
        ]
        label_bias = label_biases[piece_index % len(label_biases)]
        label_position = (
            int(
                round(
                    point_tuple[0]
                    + outward[0] * 12
                    + label_bias[0]
                )
            ),
            int(
                round(
                    point_tuple[1]
                    + outward[1] * 12
                    + label_bias[1]
                )
            ),
        )
        draw_label(
            image,
            f"P{piece_index + 1}-V{vertex_index}",
            label_position,
            color,
            scale=0.38,
        )

    center_point = tuple(np.round(center).astype(int))
    cv2.circle(image, center_point, 9, (0, 0, 0), 2, cv2.LINE_AA)
    cv2.drawMarker(
        image,
        center_point,
        color,
        cv2.MARKER_CROSS,
        18,
        3,
        cv2.LINE_AA,
    )
    draw_label(
        image,
        center_text or f"P{piece_index + 1}-C",
        (center_point[0] + 10, center_point[1] + 18),
        color,
        scale=0.44,
    )


def pixel_to_a4_cm(
    point_px: np.ndarray,
    a4_width_px: int,
    a4_height_px: int,
) -> np.ndarray:
    """将图像点转换为用户指定的A4实际坐标 ``(X, Y)``。

    原点为A4左上角，X轴沿纸张向下，Y轴沿纸张向右，单位为厘米。
    因此物理X来自图像纵坐标，物理Y来自图像横坐标。
    """
    point = np.asarray(point_px, dtype=np.float64).reshape(2)
    return np.array(
        [
            point[1]
            * (A4_HEIGHT_MM / 10.0)
            / max(float(a4_height_px), 1.0),
            point[0]
            * (A4_WIDTH_MM / 10.0)
            / max(float(a4_width_px), 1.0),
        ],
        dtype=np.float64,
    )


def create_annotated_comparison(
    a4_image: np.ndarray,
    restored_image: np.ndarray,
    pieces: Sequence[Piece],
    target_transforms: Dict[int, np.ndarray],
    divider_y: int,
) -> np.ndarray:
    """上半区显示原碎片，下半区显示拼接结果，并标注顶点和中心。"""
    a4_view = restored_image.copy()
    a4_view[:divider_y] = a4_image[:divider_y]
    colors = [
        (0, 40, 255),
        (0, 190, 0),
        (255, 100, 0),
        (190, 0, 190),
    ]
    for index, piece in enumerate(pieces):
        color = colors[index % len(colors)]
        source_vertices = (
            piece.polygon + piece.source_origin[None, :]
        )
        pickup_centroid = getattr(
            piece, "pickup_centroid", piece.centroid
        )
        source_center = pickup_centroid + piece.source_origin
        target_vertices = apply_transform(
            piece.polygon,
            target_transforms[index],
        )
        target_center = apply_transform(
            pickup_centroid[None, :],
            target_transforms[index],
        )[0]
        image_rotation_deg = normalize_angle_degrees(
            math.degrees(
                math.atan2(
                    target_transforms[index][1, 0],
                    target_transforms[index][0, 0],
                )
            )
        )
        robot_ccw_rotation_deg = normalize_angle_degrees(
            -image_rotation_deg
        )
        source_center_cm = pixel_to_a4_cm(
            source_center,
            a4_view.shape[1],
            a4_view.shape[0],
        )
        target_center_cm = pixel_to_a4_cm(
            target_center,
            a4_view.shape[1],
            a4_view.shape[0],
        )
        annotate_piece_pose(
            a4_view,
            index,
            source_vertices,
            source_center,
            color,
            center_text=f"P{index + 1}-S",
        )
        annotate_piece_pose(
            a4_view,
            index,
            target_vertices,
            target_center,
            color,
            center_text=f"P{index + 1}-T",
        )
        draw_label(
            a4_view,
            (
                f"S_cm=({source_center_cm[0]:.2f},"
                f"{source_center_cm[1]:.2f})"
            ),
            (
                int(round(source_center[0] + 12)),
                int(round(source_center[1] + 42)),
            ),
            color,
            scale=0.38,
        )
        draw_label(
            a4_view,
            (
                f"T_cm=({target_center_cm[0]:.2f},"
                f"{target_center_cm[1]:.2f})"
            ),
            (
                int(round(target_center[0] + 12)),
                int(round(target_center[1] + 42)),
            ),
            color,
            scale=0.38,
        )
        draw_label(
            a4_view,
            f"Rccw={robot_ccw_rotation_deg:+.1f}deg",
            (
                int(round(target_center[0] + 12)),
                int(round(target_center[1] + 64)),
            ),
            color,
            scale=0.38,
        )

    draw_label(
        a4_view,
        "ORIGINAL PIECES",
        (18, divider_y - 22),
        (255, 255, 255),
        scale=0.72,
    )
    draw_label(
        a4_view,
        "ASSEMBLED RESULT",
        (18, divider_y + 38),
        (255, 255, 255),
        scale=0.72,
    )

    panel_width = 520
    comparison = np.full(
        (a4_view.shape[0], a4_view.shape[1] + panel_width, 3),
        (38, 38, 38),
        dtype=np.uint8,
    )
    comparison[:, : a4_view.shape[1]] = a4_view
    panel_x = a4_view.shape[1] + 24
    draw_label(
        comparison,
        "A4 COORDINATES (CM)",
        (panel_x, 42),
        (255, 255, 255),
        scale=0.72,
    )
    draw_label(
        comparison,
        "origin: top-left | +X down | +Y right",
        (panel_x, 72),
        (200, 200, 200),
        scale=0.48,
    )
    for index, piece in enumerate(pieces):
        color = colors[index % len(colors)]
        pickup_centroid = getattr(
            piece, "pickup_centroid", piece.centroid
        )
        source_center = pickup_centroid + piece.source_origin
        target_center = apply_transform(
            pickup_centroid[None, :],
            target_transforms[index],
        )[0]
        image_rotation_deg = normalize_angle_degrees(
            math.degrees(
                math.atan2(
                    target_transforms[index][1, 0],
                    target_transforms[index][0, 0],
                )
            )
        )
        robot_ccw_rotation_deg = normalize_angle_degrees(
            -image_rotation_deg
        )
        source_center_cm = pixel_to_a4_cm(
            source_center,
            a4_view.shape[1],
            a4_view.shape[0],
        )
        target_center_cm = pixel_to_a4_cm(
            target_center,
            a4_view.shape[1],
            a4_view.shape[0],
        )
        movement_cm = target_center_cm - source_center_cm
        row_y = 135 + index * 165
        cv2.rectangle(
            comparison,
            (panel_x, row_y - 30),
            (panel_x + 26, row_y - 4),
            color,
            -1,
        )
        draw_label(
            comparison,
            f"PIECE {index + 1}",
            (panel_x + 38, row_y - 8),
            color,
            scale=0.64,
        )
        draw_label(
            comparison,
            (
                f"PICK (X,Y): ({source_center_cm[0]:.2f}, "
                f"{source_center_cm[1]:.2f})"
            ),
            (panel_x, row_y + 28),
            (255, 255, 255),
            scale=0.52,
        )
        draw_label(
            comparison,
            (
                f"PLACE(X,Y): ({target_center_cm[0]:.2f}, "
                f"{target_center_cm[1]:.2f})"
            ),
            (panel_x, row_y + 58),
            (255, 255, 255),
            scale=0.52,
        )
        draw_label(
            comparison,
            (
                f"MOVE(dX,dY): ({movement_cm[0]:+.2f}, "
                f"{movement_cm[1]:+.2f})"
            ),
            (panel_x, row_y + 88),
            (255, 255, 255),
            scale=0.52,
        )
        draw_label(
            comparison,
            f"ROTATE CCW: {robot_ccw_rotation_deg:+.2f} deg",
            (panel_x, row_y + 118),
            color,
            scale=0.52,
        )
        cv2.line(
            comparison,
            (panel_x, row_y + 142),
            (
                comparison.shape[1] - 20,
                row_y + 142,
            ),
            (90, 90, 90),
            1,
            cv2.LINE_AA,
        )
    return comparison


def build_action_plan(
    input_path: Path,
    output_path: Path,
    a4_image: np.ndarray,
    pieces: Sequence[Piece],
    assembly: Assembly,
    target_transforms: Dict[int, np.ndarray],
    target_top_left: Tuple[int, int],
) -> dict:
    height, width = a4_image.shape[:2]
    px_per_mm_x = width / A4_WIDTH_MM
    px_per_mm_y = height / A4_HEIGHT_MM

    raw_target_vertices_mm = []
    for index, piece in enumerate(pieces):
        raw_target_vertices_px = apply_transform(
            piece.polygon,
            target_transforms[index],
        )
        raw_target_vertices_mm.append(
            np.column_stack(
                [
                    raw_target_vertices_px[:, 0] / px_per_mm_x,
                    raw_target_vertices_px[:, 1] / px_per_mm_y,
                ]
            )
        )
    robot_target_vertices_mm = add_robot_target_clearance(
        raw_target_vertices_mm
    )

    actions = []
    order = sorted(
        range(len(pieces)),
        key=lambda index: pieces[index].area,
        reverse=True,
    )
    for sequence, index in enumerate(order, start=1):
        piece = pieces[index]
        pickup_centroid = getattr(
            piece, "pickup_centroid", piece.centroid
        )
        pick_px = piece.source_origin + pickup_centroid
        raw_target_transform = target_transforms[index]
        raw_place_px = apply_transform(
            pickup_centroid[None, :], raw_target_transform
        )[0]
        raw_place_mm = np.array(
            [
                raw_place_px[0] / px_per_mm_x,
                raw_place_px[1] / px_per_mm_y,
            ],
            dtype=np.float64,
        )
        clearance_shift_mm = (
            robot_target_vertices_mm[index][0]
            - raw_target_vertices_mm[index][0]
        )
        place_mm = raw_place_mm + clearance_shift_mm
        place_px = np.array(
            [
                place_mm[0] * px_per_mm_x,
                place_mm[1] * px_per_mm_y,
            ],
            dtype=np.float64,
        )
        target_vertices_mm = robot_target_vertices_mm[index]
        target_vertices_px = np.column_stack(
            [
                target_vertices_mm[:, 0] * px_per_mm_x,
                target_vertices_mm[:, 1] * px_per_mm_y,
            ]
        )
        target_transform = raw_target_transform.copy()
        target_transform[0, 2] += place_px[0] - raw_place_px[0]
        target_transform[1, 2] += place_px[1] - raw_place_px[1]
        pick_a4_cm = pixel_to_a4_cm(
            pick_px,
            width,
            height,
        )
        place_a4_cm = pixel_to_a4_cm(
            place_px,
            width,
            height,
        )
        move_delta_a4_cm = place_a4_cm - pick_a4_cm
        source_vertices_px = (
            piece.polygon + piece.source_origin[None, :]
        )
        image_rotation_deg = normalize_angle_degrees(
            math.degrees(
                math.atan2(
                    target_transform[1, 0],
                    target_transform[0, 0],
                )
            )
        )
        robot_ccw_rotation_deg = normalize_angle_degrees(
            -image_rotation_deg
        )
        actions.append(
            {
                "sequence": sequence,
                "piece": index + 1,
                "pick_center_px": [
                    round(float(pick_px[0]), 2),
                    round(float(pick_px[1]), 2),
                ],
                "pick_center_mm": [
                    round(float(pick_px[0] / px_per_mm_x), 2),
                    round(float(pick_px[1] / px_per_mm_y), 2),
                ],
                "place_center_px": [
                    round(float(place_px[0]), 2),
                    round(float(place_px[1]), 2),
                ],
                "place_center_mm": [
                    round(float(place_mm[0]), 2),
                    round(float(place_mm[1]), 2),
                ],
                "pick_center_a4_cm": [
                    round(float(pick_a4_cm[0]), 3),
                    round(float(pick_a4_cm[1]), 3),
                ],
                "place_center_a4_cm": [
                    round(float(place_a4_cm[0]), 3),
                    round(float(place_a4_cm[1]), 3),
                ],
                "move_delta_a4_cm": [
                    round(float(move_delta_a4_cm[0]), 3),
                    round(float(move_delta_a4_cm[1]), 3),
                ],
                "move_distance_cm": round(
                    float(np.linalg.norm(move_delta_a4_cm)),
                    3,
                ),
                "source_vertices_px": [
                    [round(float(point[0]), 2), round(float(point[1]), 2)]
                    for point in source_vertices_px
                ],
                "source_vertices_mm": [
                    [
                        round(float(point[0] / px_per_mm_x), 2),
                        round(float(point[1] / px_per_mm_y), 2),
                    ]
                    for point in source_vertices_px
                ],
                "source_vertices_a4_cm": [
                    [
                        round(
                            float(
                                pixel_to_a4_cm(
                                    point,
                                    width,
                                    height,
                                )[0]
                            ),
                            3,
                        ),
                        round(
                            float(
                                pixel_to_a4_cm(
                                    point,
                                    width,
                                    height,
                                )[1]
                            ),
                            3,
                        ),
                    ]
                    for point in source_vertices_px
                ],
                "target_vertices_px": [
                    [round(float(point[0]), 2), round(float(point[1]), 2)]
                    for point in target_vertices_px
                ],
                "target_vertices_mm": [
                    [
                        round(float(point[0]), 2),
                        round(float(point[1]), 2),
                    ]
                    for point in target_vertices_mm
                ],
                "target_vertices_a4_cm": [
                    [
                        round(
                            float(
                                pixel_to_a4_cm(
                                    point,
                                    width,
                                    height,
                                )[0]
                            ),
                            3,
                        ),
                        round(
                            float(
                                pixel_to_a4_cm(
                                    point,
                                    width,
                                    height,
                                )[1]
                            ),
                            3,
                        ),
                    ]
                    for point in target_vertices_px
                ],
                "rotation_delta_deg_ccw": round(
                    robot_ccw_rotation_deg, 2
                ),
                "rotation_delta_deg_image_clockwise": round(
                    image_rotation_deg, 2
                ),
                "target_transform": [
                    [round(float(value), 8) for value in row]
                    for row in target_transform
                ],
            }
        )

    target_width, target_height = assembly.rectangle_size
    return {
        "input": str(input_path),
        "output": str(output_path),
        "coordinate_system": {
            "origin": "A4 top-left",
            "unit": "cm",
            "X_direction": "down",
            "Y_direction": "right",
            "physical_coordinate_order": "[X_down, Y_right]",
            "pixel_coordinate_order": "[u_right, v_down]",
            "rotation_delta_deg_ccw": (
                "mathematical counter-clockwise; suitable for a robot "
                "whose positive angle is counter-clockwise"
            ),
            "image_transform_positive": (
                "clockwise because image y points downward"
            ),
            "a4_size_mm": [A4_WIDTH_MM, A4_HEIGHT_MM],
            "a4_size_a4_cm": [
                A4_HEIGHT_MM / 10.0,
                A4_WIDTH_MM / 10.0,
            ],
            "a4_size_px": [width, height],
            "pixels_per_mm": [
                round(px_per_mm_x, 6),
                round(px_per_mm_y, 6),
            ],
        },
        "piece_count": len(pieces),
        "robot_target_gap_mm": ROBOT_TARGET_GAP_MM,
        "target_divider_offset_mm": TARGET_DIVIDER_OFFSET_MM,
        "robot_placement_clearance_mm": ROBOT_PLACEMENT_CLEARANCE_MM,
        "assembly_score": round(float(assembly.score), 6),
        "assembly_metrics": {
            key: round(float(value), 6)
            for key, value in assembly.metrics.items()
        },
        "target_rectangle": {
            "top_left_px": list(target_top_left),
            "top_left_a4_cm": [
                round(
                    float(
                        pixel_to_a4_cm(
                            np.asarray(target_top_left),
                            width,
                            height,
                        )[0]
                    ),
                    3,
                ),
                round(
                    float(
                        pixel_to_a4_cm(
                            np.asarray(target_top_left),
                            width,
                            height,
                        )[1]
                    ),
                    3,
                ),
            ],
            "size_px": [target_width, target_height],
            "size_mm": [
                round(target_width / px_per_mm_x, 2),
                round(target_height / px_per_mm_y, 2),
            ],
            "size_a4_cm": [
                round(target_height / px_per_mm_y / 10.0, 3),
                round(target_width / px_per_mm_x / 10.0, 3),
            ],
        },
        "actions": actions,
    }


def print_action_plan(plan: dict) -> None:
    """逐片输出A4厘米坐标、实际位移、像素中心及旋转角。"""
    print(
        "实际动作参数（A4左上角原点，+X向下，+Y向右，单位：cm）："
    )
    print(
        "sequence piece   pick_X   pick_Y  place_X  place_Y  "
        "move_dX  move_dY  rotate_ccw_deg"
    )
    for action in plan["actions"]:
        pick_x, pick_y = action["pick_center_a4_cm"]
        place_x, place_y = action["place_center_a4_cm"]
        move_x, move_y = action["move_delta_a4_cm"]
        rotation = action["rotation_delta_deg_ccw"]
        print(
            f"{action['sequence']:>8} "
            f"{action['piece']:>5}  "
            f"{pick_x:>7.3f} {pick_y:>7.3f}  "
            f"{place_x:>7.3f} {place_y:>7.3f}  "
            f"{move_x:>+7.3f} {move_y:>+7.3f}  "
            f"{rotation:>+14.2f}"
        )

    print("像素中心（u向右，v向下，单位：px）：")
    print(
        "sequence  piece  source_center_px       "
        "target_center_px"
    )
    for action in plan["actions"]:
        source_x, source_y = action["pick_center_px"]
        target_x, target_y = action["place_center_px"]
        print(
            f"{action['sequence']:>8}  "
            f"{action['piece']:>5}  "
            f"({source_x:>8.2f}, {source_y:>8.2f})  "
            f"({target_x:>8.2f}, {target_y:>8.2f})"
        )


def save_debug(
    directory: Path,
    upper_image: np.ndarray,
    segmentation_mask: np.ndarray,
    pieces: Sequence[Piece],
    assembly: Assembly,
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    write_image(directory / "upper_input.png", upper_image)
    write_image(directory / "segmentation_mask.png", segmentation_mask)
    write_image(directory / "assembled_rectangle.png", assembly.image)
    write_image(directory / "assembled_mask.png", assembly.mask)
    for piece in pieces:
        preview = piece.image.copy()
        cv2.polylines(
            preview,
            [np.round(piece.polygon).astype(np.int32)],
            True,
            (0, 0, 255),
            2,
        )
        for edge in piece.edges:
            midpoint = np.round((edge.p0 + edge.p1) / 2).astype(int)
            cv2.putText(
                preview,
                f"{edge.index}:{edge.length:.0f}",
                tuple(midpoint),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                (255, 0, 0),
                1,
                cv2.LINE_AA,
            )
        write_image(
            directory / f"piece_{piece.index + 1}_edges.png",
            preview,
        )


def process_a4_image(
    a4_image: np.ndarray,
    output_path: Path = OUTPUT_PATH,
    comparison_output_path: Path = COMPARISON_OUTPUT_PATH,
    mask_output_path: Optional[Path] = PIECE_MASK_PATH,
    allow_unvalidated: bool = False,
) -> Tuple[np.ndarray, np.ndarray, dict, float]:
    """识别一张已校正的 A4 图，保存并返回拼接图与标注图。

    ``allow_unvalidated`` 仅供离线图片调试。默认保持严格质量检查，
    以免摄像头入口把不可靠的放置坐标交给机械机构。
    """
    processing_start = time.perf_counter()
    height, width = a4_image.shape[:2]
    divider_y = int(round(height * DIVIDER_RATIO))
    upper_end = max(
        1,
        divider_y - int(round(height * DIVIDER_CLEARANCE)),
    )
    upper_image = a4_image[:upper_end].copy()

    pieces, source_mask, background = segment_pieces(
        upper_image,
        threshold=SEGMENT_THRESHOLD,
        min_area=MIN_AREA,
    )
    if mask_output_path is not None:
        a4_piece_mask = np.zeros((height, width), dtype=np.uint8)
        a4_piece_mask[:upper_end] = source_mask
        write_image(mask_output_path, a4_piece_mask)
    px_per_mm = width / A4_WIDTH_MM
    print("碎片轮廓：")
    for piece in pieces:
        lengths_mm = [
            round(edge.length / px_per_mm, 1)
            for edge in piece.edges
        ]
        print(
            f"  P{piece.index + 1}: {len(piece.edges)} 边，"
            f"边长(mm)={lengths_mm}"
        )
    used_beam_width = BEAM_WIDTH
    try:
        assembly = assemble_pieces(
            pieces,
            length_tolerance=LENGTH_TOLERANCE,
            max_pair_overlap=MAX_PAIR_OVERLAP,
            beam_width=BEAM_WIDTH,
            px_per_mm=px_per_mm,
        )
    except RuntimeError:
        if FALLBACK_BEAM_WIDTH <= BEAM_WIDTH:
            raise
        used_beam_width = FALLBACK_BEAM_WIDTH
        assembly = assemble_pieces(
            pieces,
            length_tolerance=LENGTH_TOLERANCE,
            max_pair_overlap=MAX_PAIR_OVERLAP,
            beam_width=used_beam_width,
            px_per_mm=px_per_mm,
        )
    else:
        if (
            FALLBACK_BEAM_WIDTH > BEAM_WIDTH
            and assembly_needs_fallback(assembly)
        ):
            retry = assemble_pieces(
                pieces,
                length_tolerance=LENGTH_TOLERANCE,
                max_pair_overlap=MAX_PAIR_OVERLAP,
                beam_width=FALLBACK_BEAM_WIDTH,
                px_per_mm=px_per_mm,
            )
            if (
                assembly_is_acceptable(retry)
                and not assembly_is_acceptable(assembly)
            ) or retry.score < assembly.score:
                assembly = retry
                used_beam_width = FALLBACK_BEAM_WIDTH
    assembly.metrics["beam_width"] = float(used_beam_width)
    quality_passed = assembly_is_acceptable(assembly)
    if not quality_passed:
        metrics = assembly.metrics
        quality_message = (
            "拼接候选未通过质量检查："
            f"缺口率={metrics.get('xor_ratio', 1.0):.3f}，"
            f"面积误差={metrics.get('area_error_ratio', 1.0):.3f}，"
            f"重叠率={metrics.get('overlap_ratio', 1.0):.3f}，"
            f"尺寸误差={metrics.get('dimension_error_mm', 999.0):.1f}mm，"
            "对角角标="
            f"{metrics.get('card_index_score', 0.0):.1f}"
            f"/{metrics.get('card_index_confidence', 0.0):.2f}。"
            "请检查碎片是否属于同一目标矩形，并改善边缘对比和阴影。"
        )
        if not allow_unvalidated:
            raise RuntimeError(quality_message)
        print(f"警告：{quality_message}")
        print(
            "当前仅输出未经验证的调试候选；"
            "本次中心坐标和旋转角不可用于机械执行。"
        )
    lower_margin_px = int(round(LOWER_MARGIN_MM * px_per_mm))
    (
        restored,
        target_transforms,
        display_target_transforms,
        target_top_left,
    ) = place_in_lower_center(
        a4_image,
        pieces,
        source_mask,
        background,
        assembly,
        divider_y,
        lower_margin_px,
    )
    write_image(output_path, restored)
    comparison = create_annotated_comparison(
        a4_image,
        restored,
        pieces,
        display_target_transforms,
        divider_y,
    )
    write_image(comparison_output_path, comparison)

    plan = build_action_plan(
        Path(f"camera_{CAMERA_INDEX}"),
        output_path,
        a4_image,
        pieces,
        assembly,
        target_transforms,
        target_top_left,
    )
    plan["comparison_output"] = str(comparison_output_path)
    plan["display_target_gap_mm"] = DISPLAY_TARGET_GAP_MM
    if mask_output_path is not None:
        plan["piece_mask_output"] = str(mask_output_path)
    plan["quality_passed"] = quality_passed
    processing_seconds = time.perf_counter() - processing_start
    plan["processing_seconds"] = round(processing_seconds, 4)
    if DEBUG_DIRECTORY is not None:
        save_debug(
            DEBUG_DIRECTORY,
            upper_image,
            source_mask,
            pieces,
            assembly,
        )

    target_mm = plan["target_rectangle"]["size_mm"]
    print(f"完成：检测到 {len(pieces)} 片碎片")
    print(
        "目标矩形："
        f"{target_mm[0]:.2f} mm × {target_mm[1]:.2f} mm"
    )
    print(f"拼接评分（越小越好）：{assembly.score:.4f}")
    print(
        "评分分解："
        f"几何={assembly.metrics.get('geometry_score', 0.0):.4f}，"
        "花色连续性="
        f"{assembly.metrics.get('texture_score', 0.0):.4f}，"
        "花色证据置信度="
        f"{assembly.metrics.get('texture_confidence', 0.0):.3f}，"
        "花色排序代价="
        f"{assembly.metrics.get('texture_ranking_score', 0.0):.4f}，"
        "对角角标="
        f"{assembly.metrics.get('card_index_score', 0.0):.4f}，"
        "角标置信度="
        f"{assembly.metrics.get('card_index_confidence', 0.0):.3f}，"
        "角标外边约束="
        f"{int(assembly.metrics.get('card_index_outer_edge_count', 0.0))}"
    )
    print(
        f"处理耗时：{processing_seconds:.3f} 秒"
        f"（束宽 {used_beam_width}）"
    )
    print_action_plan(plan)
    print(f"结果图：{output_path}")
    print(f"标注对照图：{comparison_output_path}")
    if mask_output_path is not None:
        print(f"碎片掩码图：{mask_output_path}")
    return restored, comparison, plan, processing_seconds


def fit_for_display(
    image: np.ndarray,
    max_width: int = 1500,
    max_height: int = 900,
) -> np.ndarray:
    height, width = image.shape[:2]
    scale = min(max_width / width, max_height / height, 1.0)
    if scale >= 1.0:
        return image
    return cv2.resize(
        image,
        (
            max(1, int(round(width * scale))),
            max(1, int(round(height * scale))),
        ),
        interpolation=cv2.INTER_AREA,
    )


def open_configured_camera(
    camera_index: int = CAMERA_INDEX,
    *,
    platform_name: Optional[str] = None,
    capture_factory=None,
) -> cv2.VideoCapture:
    """按平台后端依次打开指定摄像头，并验证实际分辨率。"""
    platform_name = os.name if platform_name is None else platform_name
    capture_factory = (
        cv2.VideoCapture
        if capture_factory is None
        else capture_factory
    )
    if platform_name == "nt":
        candidates: List[Optional[int]] = [
            cv2.CAP_DSHOW,
            cv2.CAP_MSMF,
            None,
        ]
    else:
        configured_backend = camera_backend_code(CAMERA_BACKEND)
        candidates = [configured_backend]
        if configured_backend != cv2.CAP_ANY:
            candidates.append(None)

    failures = []
    for backend in candidates:
        capture = (
            capture_factory(camera_index)
            if backend is None
            else capture_factory(camera_index, backend)
        )
        if not capture.isOpened():
            capture.release()
            failures.append(f"backend={backend}: 无法打开")
            continue

        if CAMERA_USE_MJPG:
            # 部分 OpenCV 后端即使格式已生效也会返回 False，实际读取结果
            # 和分辨率校验比 set() 的布尔返回值更可靠。
            capture.set(
                cv2.CAP_PROP_FOURCC,
                cv2.VideoWriter_fourcc(*"MJPG"),
            )
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
        capture.set(cv2.CAP_PROP_FPS, CAMERA_FPS)
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        ok, frame = capture.read()
        if not ok or frame is None:
            capture.release()
            failures.append(f"backend={backend}: 无法读取首帧")
            continue
        actual_height, actual_width = frame.shape[:2]
        if actual_width != CAMERA_WIDTH or actual_height != CAMERA_HEIGHT:
            capture.release()
            failures.append(
                f"backend={backend}: 实际 "
                f"{actual_width}x{actual_height}"
            )
            continue

        print(
            "摄像头视频流："
            f"backend={capture.getBackendName()}，"
            f"{actual_width}x{actual_height}@"
            f"{capture.get(cv2.CAP_PROP_FPS):.1f}，"
            f"MJPEG={CAMERA_USE_MJPG}"
        )
        return capture

    details = "；".join(failures)
    raise RuntimeError(
        f"无法以 {CAMERA_WIDTH}x{CAMERA_HEIGHT}@{CAMERA_FPS} "
        f"打开摄像头 {camera_index}。{details}"
    )


def process_camera_frame(
    raw_frame: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, dict]:
    """处理当前帧，并返回对照图、摄像头叠加图和动作规划。"""
    write_image(RAW_CAPTURE_PATH, raw_frame)
    if AUTO_RECTIFY_A4:
        a4_image, raw_to_a4, detected_quad = rectify_camera_a4(
            raw_frame
        )
        detected_preview = raw_frame.copy()
        cv2.polylines(
            detected_preview,
            [np.round(detected_quad).astype(np.int32)],
            True,
            (0, 255, 0),
            4,
            cv2.LINE_AA,
        )
        detected_path = RAW_CAPTURE_PATH.with_name(
            f"{RAW_CAPTURE_PATH.stem}_a4_detected"
            f"{RAW_CAPTURE_PATH.suffix}"
        )
        write_image(detected_path, detected_preview)
    else:
        a4_image = raw_frame
        raw_to_a4 = np.eye(3, dtype=np.float64)
        detected_quad = np.array(
            [
                [0, 0],
                [raw_frame.shape[1] - 1, 0],
                [raw_frame.shape[1] - 1, raw_frame.shape[0] - 1],
                [0, raw_frame.shape[0] - 1],
            ],
            dtype=np.float32,
        )
    write_image(RECTIFIED_CAPTURE_PATH, a4_image)

    _, comparison, plan, _ = process_a4_image(
        a4_image,
        allow_unvalidated=ALLOW_UNVALIDATED_CAMERA_RESULT,
    )
    if not plan.get("quality_passed", False):
        warning_text = "UNVALIDATED ASSEMBLY CANDIDATE"
        draw_label(
            comparison,
            warning_text,
            (18, 145),
            (0, 0, 255),
            scale=0.72,
        )
        write_image(COMPARISON_OUTPUT_PATH, comparison)
    annotated_a4 = comparison[:, : a4_image.shape[1]].copy()

    # 把二值碎片掩码直接叠加到摄像头视角的结果中。使用半透明青色，
    # 既能看出掩码范围，又不会完全遮住碎片纹理和顶点标注。
    piece_mask_image = read_image(PIECE_MASK_PATH)
    piece_mask = piece_mask_image[:, :, 0] > 127
    if piece_mask.shape != annotated_a4.shape[:2]:
        piece_mask = cv2.resize(
            piece_mask.astype(np.uint8),
            (annotated_a4.shape[1], annotated_a4.shape[0]),
            interpolation=cv2.INTER_NEAREST,
        ) > 0
    overlay_color = np.asarray(
        MASK_OVERLAY_COLOR_BGR,
        dtype=np.float32,
    )
    original_pixels = annotated_a4[piece_mask].astype(np.float32)
    annotated_a4[piece_mask] = np.clip(
        original_pixels * (1.0 - MASK_OVERLAY_ALPHA)
        + overlay_color * MASK_OVERLAY_ALPHA,
        0,
        255,
    ).astype(np.uint8)
    mask_contours, _ = cv2.findContours(
        piece_mask.astype(np.uint8) * 255,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    cv2.drawContours(
        annotated_a4,
        mask_contours,
        -1,
        MASK_OVERLAY_COLOR_BGR,
        3,
        cv2.LINE_AA,
    )
    draw_label(
        annotated_a4,
        "CYAN: PIECE MASK",
        (18, 110),
        MASK_OVERLAY_COLOR_BGR,
        scale=0.58,
    )
    a4_to_raw = np.linalg.inv(raw_to_a4)
    raw_size = (raw_frame.shape[1], raw_frame.shape[0])
    warped = cv2.warpPerspective(
        annotated_a4,
        a4_to_raw,
        raw_size,
        flags=cv2.INTER_LINEAR,
    )
    mask = cv2.warpPerspective(
        np.full(a4_image.shape[:2], 255, dtype=np.uint8),
        a4_to_raw,
        raw_size,
        flags=cv2.INTER_NEAREST,
    )
    camera_overlay = raw_frame.copy()
    camera_overlay[mask > 0] = warped[mask > 0]
    cv2.polylines(
        camera_overlay,
        [np.round(detected_quad).astype(np.int32)],
        True,
        (0, 255, 0),
        4,
        cv2.LINE_AA,
    )
    write_image(CAMERA_OVERLAY_PATH, camera_overlay)
    return comparison, camera_overlay, plan


def draw_camera_preview(
    frame: np.ndarray,
    detected_quad: Optional[np.ndarray],
    message: str,
) -> np.ndarray:
    preview = frame.copy()
    if detected_quad is not None:
        cv2.polylines(
            preview,
            [np.round(detected_quad).astype(np.int32)],
            True,
            (0, 255, 0),
            4,
            cv2.LINE_AA,
        )
        status = "A4 DETECTED"
        color = (0, 255, 0)
    else:
        status = "A4 NOT DETECTED"
        color = (0, 0, 255)
    lines = [
        f"{status}   C: calibrate   SPACE/R: assemble   Q/ESC: exit",
        message,
    ]
    for index, text in enumerate(lines):
        if not text:
            continue
        position = (18, 38 + index * 36)
        cv2.putText(
            preview,
            text,
            position,
            cv2.FONT_HERSHEY_SIMPLEX,
            0.78,
            (0, 0, 0),
            5,
            cv2.LINE_AA,
        )
        cv2.putText(
            preview,
            text,
            position,
            cv2.FONT_HERSHEY_SIMPLEX,
            0.78,
            color if index == 0 else (0, 255, 255),
            2,
            cv2.LINE_AA,
        )
    return preview


def main() -> int:
    capture = open_configured_camera()
    print(f"已打开摄像头 {CAMERA_INDEX}")
    print("空格/R：识别并拼接；Q/Esc：退出")
    cv2.namedWindow("Live Camera", cv2.WINDOW_NORMAL)
    last_quad: Optional[np.ndarray] = None
    message = "Ready"
    frame_number = 0
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                message = "CAMERA READ FAILED"
                continue
            frame_number += 1
            if AUTO_RECTIFY_A4 and frame_number % 3 == 1:
                try:
                    last_quad = detect_a4_quad(frame)
                except RuntimeError:
                    last_quad = None
            elif not AUTO_RECTIFY_A4:
                last_quad = np.array(
                    [
                        [0, 0],
                        [frame.shape[1] - 1, 0],
                        [frame.shape[1] - 1, frame.shape[0] - 1],
                        [0, frame.shape[0] - 1],
                    ],
                    dtype=np.float32,
                )
            preview = draw_camera_preview(frame, last_quad, message)
            cv2.imshow("Live Camera", fit_for_display(preview))
            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q"), ord("Q")):
                break
            if key in (32, ord("r"), ord("R")):
                message = "PROCESSING..."
                cv2.imshow(
                    "Live Camera",
                    fit_for_display(
                        draw_camera_preview(frame, last_quad, message)
                    ),
                )
                cv2.waitKey(1)
                try:
                    comparison, camera_overlay = process_camera_frame(
                        frame.copy()
                    )
                    cv2.namedWindow(
                        "Puzzle Result",
                        cv2.WINDOW_NORMAL,
                    )
                    cv2.imshow(
                        "Puzzle Result",
                        fit_for_display(comparison),
                    )
                    cv2.namedWindow(
                        "Camera Overlay",
                        cv2.WINDOW_NORMAL,
                    )
                    cv2.imshow(
                        "Camera Overlay",
                        fit_for_display(camera_overlay),
                    )
                    message = "DONE - SPACE/R TO RUN AGAIN"
                except Exception as error:
                    message = "PROCESS FAILED - SEE TERMINAL"
                    print(f"处理失败：{error}")
    finally:
        capture.release()
        cv2.destroyAllWindows()
    return 0
