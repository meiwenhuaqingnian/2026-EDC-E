#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""E题第一问：固定模板 OpenCV 单文件程序（面积排序版）。

直接运行本文件即可打开摄像头。程序不执行碎片身份排列匹配，而是：
1. 低频检测并校正纵向 A4；
2. A4 连续稳定后，从多帧中保留清晰度最高的一张；
3. 识别上半区的 4 片纯色固定碎片；
4. 按轮廓面积从小到大直接编号为 P1、P2、P3、P4；
5. 固定模板只用于计算每片旋转角和轮廓误差，不参与身份分配；
6. 在 A4 下半区中央按真实比例绘制 10 cm × 6 cm 拼图；
7. 以 A4 左上角为厘米坐标原点，输出抓取、放置坐标和旋转角。

依赖：opencv-python、numpy。
"""

from __future__ import annotations

import itertools
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np


# ---------------------------------------------------------------------------
# 现场参数：均集中在本文件顶部，不需要命令行参数。
# ---------------------------------------------------------------------------

CAMERA_INDEX = 1
CAMERA_WIDTH = 2500
CAMERA_HEIGHT = 1600
# 第一问不需要 60 FPS。30 FPS 可减少 USB 带宽、解码和显示压力。
CAMERA_FPS = 30
CAMERA_BACKEND = "dshow"  # dshow / msmf / auto
CAMERA_USE_MJPG = True

# None：自动检测 A4。固定相机后可填写原相机画面中的四角，速度和稳定性更高。
# 顺序为：左上、右上、右下、左下。
A4_CORNERS: Optional[list[tuple[float, float]]] = None
A4_WIDTH_PX = 1050
A4_HEIGHT_PX = 1485
A4_WIDTH_CM = 21.0
A4_HEIGHT_CM = 29.7
DIVIDER_RATIO = 0.50
DIVIDER_CLEARANCE = 0.015

# A4 自动检测。
A4_DETECT_MAX_WIDTH = 960
A4_CANNY_LOW = 25
A4_CANNY_HIGH = 110
A4_MIN_AREA_RATIO = 0.035
A4_MAX_AREA_RATIO = 0.96
A4_RATIO_MIN = 0.28
A4_RATIO_MAX = 1.35
A4_APPROX_EPSILONS = (0.015, 0.025, 0.035, 0.05)
A4_CLOSE_KERNEL = 9
A4_CLOSE_ITERATIONS = 2

# 纯色碎片掩码。
# background_distance 对“深色碎片/浅色底纸”和“浅色碎片/深色底纸”都适用。
# 如果现场采用深色 A4 + 浅色碎片，也可改成 otsu_bright。
MASK_MODE = "otsu_bright"  # background_distance / otsu_bright
MASK_BACKGROUND_MIN_DISTANCE = 12.0
MASK_OTSU_MIN_VALUE = 30
MASK_OPEN_KERNEL = 3
MASK_CLOSE_KERNEL = 7
MASK_CLOSE_ITERATIONS = 2

# 第一问四片的理论面积依次为 4.8、10.8、20.4、24.0 cm²。
MIN_PIECE_AREA_CM2 = 4.8
MAX_PIECE_AREA_CM2 = 24.0
MIN_AREA_FACTOR = 0.55
MAX_AREA_FACTOR = 1.35
POLYGON_MAX_AREA_ERROR = 0.20

# 面积编号后，固定模板仅用于旋转角计算和轮廓质量校验。
MAX_VERTEX_RMS_CM = 0.6
MAX_EDGE_RMS_CM = 0.6
MAX_AREA_ERROR_RATIO = 0.35

# 启动后检测到稳定 A4 时自动执行一次；空格或 R 可随时重新执行。
AUTO_PROCESS_ONCE = True
AUTO_RETRY_SECONDS = 0.80

# 摄像头 30 FPS 时，每 15 帧检测一次 A4，约为每秒 2 次。
# “稳定次数”指 A4 检测次数，不是视频帧数。
A4_DETECT_EVERY_N_FRAMES = 15
AUTO_STABLE_A4_DETECTIONS = 4
A4_STABLE_MAX_CORNER_SHIFT_PX = 18.0
A4_QUAD_SMOOTH_ALPHA = 0.30

# A4 至少稳定两次后开始挑选清晰帧；每两帧评估一次清晰度。
BEST_FRAME_START_DETECTIONS = 2
BEST_FRAME_SCORE_EVERY_N_FRAMES = 2
SHARPNESS_A4_WIDTH = 420

DISPLAY_MAX_WIDTH = 1500
DISPLAY_MAX_HEIGHT = 900

OUTPUT_DIR = Path("output/question1")
RAW_OUTPUT_PATH = OUTPUT_DIR / "q1_camera_raw.png"
A4_OUTPUT_PATH = OUTPUT_DIR / "q1_a4_rectified.png"
MASK_OUTPUT_PATH = OUTPUT_DIR / "q1_piece_mask.png"
RESULT_OUTPUT_PATH = OUTPUT_DIR / "q1_fixed_result.png"
CAMERA_OVERLAY_PATH = OUTPUT_DIR / "q1_camera_overlay.png"

PIECE_COLORS = (
    (40, 40, 255),
    (40, 210, 40),
    (255, 120, 30),
    (220, 40, 220),
)


# ---------------------------------------------------------------------------
# 图2固定几何
# ---------------------------------------------------------------------------

# 目标矩形局部坐标，单位 cm，原点在目标矩形左上角。
# 图2：宽 2+8=10 cm，高 2+1+3=6 cm。
# 对角线 B(2,0) -> D(10,6) 长 10 cm。
# H 距 B 2 cm；I 距 D 3 cm。
FIXED_VERTICES_CM = {
    "A": (0.0, 0.0),
    "B": (2.0, 0.0),
    "C": (10.0, 0.0),
    "D": (10.0, 6.0),
    "E": (0.0, 6.0),
    "F": (0.0, 3.0),
    "G": (0.0, 2.0),
    "H": (3.6, 1.2),
    "I": (7.6, 4.2),
}

# 三个四边形和一个三角形，顶点按图像坐标中的正向顺序排列。
FIXED_PIECE_VERTEX_NAMES = (
    ("A", "B", "H", "G"),
    ("G", "H", "I", "F"),
    ("F", "I", "D", "E"),
    ("B", "C", "D"),
)

EPS = 1e-9


@dataclass
class PieceObservation:
    """在校正 A4 上识别到的一片碎片。"""

    source_index: int
    area: float
    contour: np.ndarray
    polygon: np.ndarray
    center: np.ndarray


@dataclass
class FixedTemplate:
    """第一问中位置固定的一片目标碎片。"""

    piece_id: int
    vertex_names: tuple[str, ...]
    polygon: np.ndarray
    center: np.ndarray
    area: float


@dataclass
class AlignmentFit:
    """面积编号确定后，观测轮廓到对应固定模板的刚体对齐结果。"""

    score: float
    angle_rad: float
    translation: np.ndarray
    vertex_rms_cm: float
    edge_rms_cm: float
    area_error_ratio: float
    cyclic_shift: int


@dataclass
class ActionItem:
    """一块碎片的抓取、放置及旋转信息。"""

    observation: PieceObservation
    template: FixedTemplate
    fit: AlignmentFit


@dataclass
class ActionPlan:
    """按面积顺序生成的四片固定动作计划。"""

    items: list[ActionItem]
    score: float
    quality_passed: bool

def signed_polygon_area(points: np.ndarray) -> float:
    points = np.asarray(points, dtype=np.float64)
    x_values = points[:, 0]
    y_values = points[:, 1]
    return 0.5 * float(
        np.sum(
            x_values * np.roll(y_values, -1)
            - np.roll(x_values, -1) * y_values
        )
    )


def polygon_area(points: np.ndarray) -> float:
    return abs(signed_polygon_area(points))


def normalize_polygon_order(points: np.ndarray) -> np.ndarray:
    result = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if signed_polygon_area(result) < 0:
        result = result[::-1].copy()
    return result


def polygon_centroid(points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=np.float64)
    cross_values = (
        points[:, 0] * np.roll(points[:, 1], -1)
        - np.roll(points[:, 0], -1) * points[:, 1]
    )
    denominator = 3.0 * float(np.sum(cross_values))
    if abs(denominator) < EPS:
        return np.mean(points, axis=0)
    center_x = float(
        np.sum(
            (points[:, 0] + np.roll(points[:, 0], -1))
            * cross_values
        )
        / denominator
    )
    center_y = float(
        np.sum(
            (points[:, 1] + np.roll(points[:, 1], -1))
            * cross_values
        )
        / denominator
    )
    return np.array([center_x, center_y], dtype=np.float64)


def edge_lengths(points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=np.float64)
    return np.linalg.norm(
        np.roll(points, -1, axis=0) - points,
        axis=1,
    )


def normalize_degrees(value: float) -> float:
    return (value + 180.0) % 360.0 - 180.0


def a4_pixel_to_top_left_cm(point: np.ndarray) -> np.ndarray:
    """校正图像像素坐标 -> A4 左上角原点、x 右、y 下的厘米坐标。"""
    pixels_per_cm = A4_WIDTH_PX / A4_WIDTH_CM
    return np.array(
        [
            float(point[0]) / pixels_per_cm,
            float(point[1]) / pixels_per_cm,
        ],
        dtype=np.float64,
    )


def order_quad(points: np.ndarray) -> np.ndarray:
    points = np.asarray(points, dtype=np.float32)
    result = np.zeros((4, 2), dtype=np.float32)
    sums = points.sum(axis=1)
    differences = np.diff(points, axis=1).ravel()
    result[0] = points[np.argmin(sums)]
    result[2] = points[np.argmax(sums)]
    result[1] = points[np.argmin(differences)]
    result[3] = points[np.argmax(differences)]
    return result


# ---------------------------------------------------------------------------
# A4 检测与校正
# ---------------------------------------------------------------------------

def detect_a4_quad_full(frame: np.ndarray) -> np.ndarray:
    """在输入画面中检测纵向 A4 四边形。"""
    if A4_CORNERS is not None:
        return order_quad(np.asarray(A4_CORNERS, dtype=np.float32))

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    kernel = np.ones(
        (A4_CLOSE_KERNEL, A4_CLOSE_KERNEL),
        dtype=np.uint8,
    )
    edges = cv2.Canny(gray, A4_CANNY_LOW, A4_CANNY_HIGH)
    edges = cv2.morphologyEx(
        edges,
        cv2.MORPH_CLOSE,
        kernel,
        iterations=A4_CLOSE_ITERATIONS,
    )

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
    border_margin = max(4.0, min(frame.shape[:2]) * 0.012)
    candidates: list[tuple[float, np.ndarray]] = []
    for contour, source_bonus in contour_sources:
        area = cv2.contourArea(contour)
        area_ratio = area / max(frame_area, 1)
        if not A4_MIN_AREA_RATIO <= area_ratio <= A4_MAX_AREA_RATIO:
            continue
        perimeter = cv2.arcLength(contour, True)
        approximation = None
        for epsilon_ratio in A4_APPROX_EPSILONS:
            candidate = cv2.approxPolyDP(
                contour,
                epsilon_ratio * perimeter,
                True,
            )
            if len(candidate) == 4 and cv2.isContourConvex(candidate):
                approximation = candidate
                break
        if approximation is None:
            continue

        quad = order_quad(
            approximation.reshape(4, 2).astype(np.float32)
        )
        near_border = (
            (quad[:, 0] <= border_margin)
            | (quad[:, 1] <= border_margin)
            | (
                quad[:, 0]
                >= frame.shape[1] - 1 - border_margin
            )
            | (
                quad[:, 1]
                >= frame.shape[0] - 1 - border_margin
            )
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
                / (A4_WIDTH_CM / A4_HEIGHT_CM)
            )
        )
        score = area_ratio - ratio_error * 0.06 + source_bonus
        candidates.append((score, quad))

    if not candidates:
        raise RuntimeError("未检测到纵向 A4")
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def detect_a4_quad(frame: np.ndarray) -> np.ndarray:
    """缩小画面检测 A4，再映射回原始摄像头像素以提高帧率。"""
    height, width = frame.shape[:2]
    if (
        A4_CORNERS is not None
        or width <= A4_DETECT_MAX_WIDTH
    ):
        return detect_a4_quad_full(frame)
    scale = A4_DETECT_MAX_WIDTH / float(width)
    resized = cv2.resize(
        frame,
        (
            A4_DETECT_MAX_WIDTH,
            max(1, int(round(height * scale))),
        ),
        interpolation=cv2.INTER_AREA,
    )
    quad = detect_a4_quad_full(resized)
    return (quad / scale).astype(np.float32)


def rectify_a4(
    frame: np.ndarray,
    quad: Optional[np.ndarray] = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if quad is None:
        quad = detect_a4_quad(frame)
    target = np.array(
        [
            [0, 0],
            [A4_WIDTH_PX - 1, 0],
            [A4_WIDTH_PX - 1, A4_HEIGHT_PX - 1],
            [0, A4_HEIGHT_PX - 1],
        ],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(
        quad.astype(np.float32),
        target,
    )
    rectified = cv2.warpPerspective(
        frame,
        matrix,
        (A4_WIDTH_PX, A4_HEIGHT_PX),
        flags=cv2.INTER_LINEAR,
    )
    return rectified, matrix, quad


# ---------------------------------------------------------------------------
# 纯色碎片掩码与凸多边形
# ---------------------------------------------------------------------------

def estimate_border_background(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    border = max(8, int(round(min(height, width) * 0.025)))
    samples = np.concatenate(
        (
            image[:border].reshape(-1, 3),
            image[-border:].reshape(-1, 3),
            image[:, :border].reshape(-1, 3),
            image[:, -border:].reshape(-1, 3),
        ),
        axis=0,
    )
    return np.median(samples, axis=0).astype(np.uint8)


def create_piece_mask(image: np.ndarray) -> np.ndarray:
    """生成上半区碎片掩码，白色代表碎片。"""
    if MASK_MODE == "otsu_bright":
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        value_channel = cv2.GaussianBlur(
            hsv[:, :, 2],
            (5, 5),
            0,
        )
        threshold_value, mask = cv2.threshold(
            value_channel,
            0,
            255,
            cv2.THRESH_BINARY + cv2.THRESH_OTSU,
        )
        if threshold_value < MASK_OTSU_MIN_VALUE:
            _, mask = cv2.threshold(
                value_channel,
                MASK_OTSU_MIN_VALUE,
                255,
                cv2.THRESH_BINARY,
            )
    else:
        background = estimate_border_background(image)
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(
            np.float32
        )
        background_lab = cv2.cvtColor(
            background.reshape(1, 1, 3),
            cv2.COLOR_BGR2LAB,
        ).reshape(3).astype(np.float32)
        distance = np.linalg.norm(
            lab - background_lab,
            axis=2,
        )
        distance_u8 = np.clip(
            distance * 3.0,
            0,
            255,
        ).astype(np.uint8)
        otsu_value, _ = cv2.threshold(
            distance_u8,
            0,
            255,
            cv2.THRESH_BINARY + cv2.THRESH_OTSU,
        )
        threshold_distance = max(
            MASK_BACKGROUND_MIN_DISTANCE,
            otsu_value / 3.0,
        )
        mask = np.where(
            distance >= threshold_distance,
            255,
            0,
        ).astype(np.uint8)

    open_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (MASK_OPEN_KERNEL, MASK_OPEN_KERNEL),
    )
    close_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (MASK_CLOSE_KERNEL, MASK_CLOSE_KERNEL),
    )
    mask = cv2.morphologyEx(
        mask,
        cv2.MORPH_OPEN,
        open_kernel,
        iterations=1,
    )
    return cv2.morphologyEx(
        mask,
        cv2.MORPH_CLOSE,
        close_kernel,
        iterations=MASK_CLOSE_ITERATIONS,
    )


def reduce_convex_polygon(
    points: np.ndarray,
    target_count: int,
) -> np.ndarray:
    result = [point.copy() for point in points]
    while len(result) > target_count:
        best_index = 0
        best_cost = float("inf")
        for index in range(len(result)):
            previous = result[(index - 1) % len(result)]
            current = result[index]
            following = result[(index + 1) % len(result)]
            first = current - previous
            second = following - current
            cost = abs(
                first[0] * second[1]
                - first[1] * second[0]
            )
            if cost < best_cost:
                best_cost = float(cost)
                best_index = index
        result.pop(best_index)
    return normalize_polygon_order(np.asarray(result))


def approximate_fixed_polygon(
    contour: np.ndarray,
) -> Optional[np.ndarray]:
    """把轮廓稳定拟合成第一问需要的三边形或四边形。"""
    hull = cv2.convexHull(contour).reshape(-1, 2)
    hull = normalize_polygon_order(hull)
    hull_area = max(polygon_area(hull), 1.0)
    perimeter = cv2.arcLength(
        hull.astype(np.float32).reshape(-1, 1, 2),
        True,
    )
    candidates: list[tuple[float, np.ndarray]] = []
    for ratio in (
        0.008,
        0.010,
        0.012,
        0.015,
        0.018,
        0.020,
        0.025,
        0.030,
        0.040,
    ):
        polygon = cv2.approxPolyDP(
            hull.astype(np.float32).reshape(-1, 1, 2),
            ratio * perimeter,
            True,
        ).reshape(-1, 2)
        if len(polygon) not in (3, 4):
            continue
        polygon = normalize_polygon_order(polygon)
        error = abs(
            hull_area - polygon_area(polygon)
        ) / hull_area
        candidates.append((error, polygon))

    for count in (3, 4):
        if len(hull) >= count:
            polygon = reduce_convex_polygon(hull, count)
            error = abs(
                hull_area - polygon_area(polygon)
            ) / hull_area
            candidates.append((error, polygon))

    candidates = [
        item
        for item in candidates
        if item[0] <= POLYGON_MAX_AREA_ERROR
    ]
    if not candidates:
        return None
    # 极小的顶点数惩罚可避免三角形因轮廓像素锯齿被稳定拟合成四边形；
    # 对真正含 1 cm 短边的 P2，删除该顶点造成的面积误差远大于此惩罚。
    candidates.sort(
        key=lambda item: (
            item[0] + len(item[1]) * 0.012
        )
    )
    return candidates[0][1]


def approximate_polygon_with_count(
    contour: np.ndarray,
    target_count: int,
) -> Optional[np.ndarray]:
    """把轮廓强制拟合成指定边数，第一问使用 4、4、4、3。"""
    hull = cv2.convexHull(contour).reshape(-1, 2)
    hull = normalize_polygon_order(hull)
    if len(hull) < target_count:
        return None

    hull_area = max(polygon_area(hull), 1.0)
    perimeter = cv2.arcLength(
        hull.astype(np.float32).reshape(-1, 1, 2),
        True,
    )
    candidates: list[tuple[float, np.ndarray]] = []
    for ratio in (
        0.004,
        0.006,
        0.008,
        0.010,
        0.012,
        0.015,
        0.018,
        0.020,
        0.025,
        0.030,
        0.040,
        0.050,
    ):
        polygon = cv2.approxPolyDP(
            hull.astype(np.float32).reshape(-1, 1, 2),
            ratio * perimeter,
            True,
        ).reshape(-1, 2)
        if len(polygon) != target_count:
            continue
        polygon = normalize_polygon_order(polygon)
        area_error = abs(
            hull_area - polygon_area(polygon)
        ) / hull_area
        candidates.append((area_error, polygon))

    reduced = reduce_convex_polygon(hull, target_count)
    reduced_error = abs(
        hull_area - polygon_area(reduced)
    ) / hull_area
    candidates.append((reduced_error, reduced))

    candidates.sort(key=lambda item: item[0])
    if not candidates:
        return None
    return candidates[0][1]


def contour_center(contour: np.ndarray) -> Optional[np.ndarray]:
    moments = cv2.moments(contour)
    if abs(moments["m00"]) < EPS:
        return None
    return np.array(
        [
            moments["m10"] / moments["m00"],
            moments["m01"] / moments["m00"],
        ],
        dtype=np.float64,
    )


def detect_pieces(
    a4_image: np.ndarray,
) -> tuple[list[PieceObservation], np.ndarray, int]:
    upper_end = max(
        1,
        int(
            round(
                A4_HEIGHT_PX
                * (DIVIDER_RATIO - DIVIDER_CLEARANCE)
            )
        ),
    )
    upper_image = a4_image[:upper_end]
    upper_mask = create_piece_mask(upper_image)
    contours, _ = cv2.findContours(
        upper_mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )

    pixels_per_cm = A4_WIDTH_PX / A4_WIDTH_CM
    minimum_area = (
        MIN_PIECE_AREA_CM2
        * pixels_per_cm
        * pixels_per_cm
        * MIN_AREA_FACTOR
    )
    maximum_area = (
        MAX_PIECE_AREA_CM2
        * pixels_per_cm
        * pixels_per_cm
        * MAX_AREA_FACTOR
    )
    candidates: list[
        tuple[float, np.ndarray, np.ndarray, np.ndarray]
    ] = []
    for contour in contours:
        area = cv2.contourArea(contour)
        if area < minimum_area or area > maximum_area:
            continue
        center = contour_center(contour)
        if center is None:
            continue
        polygon = approximate_fixed_polygon(contour)
        if polygon is None:
            continue
        candidates.append((area, center, contour, polygon))

    # 四片理论面积严格递增。如果出现额外的大噪声轮廓，不是简单取
    # 最小四个，而是选择面积和边数最接近图2模板的一组。
    candidates.sort(key=lambda item: item[0])
    if len(candidates) > 4:
        theoretical_areas = np.array(
            [4.8, 10.8, 20.4, 24.0],
            dtype=np.float64,
        ) * pixels_per_cm * pixels_per_cm
        theoretical_sides = (4, 4, 4, 3)
        best_subset = None
        best_subset_cost = float("inf")
        for subset in itertools.combinations(candidates, 4):
            ordered_subset = sorted(
                subset,
                key=lambda item: item[0],
            )
            cost = 0.0
            for item_index, item in enumerate(ordered_subset):
                cost += abs(
                    item[0] - theoretical_areas[item_index]
                ) / theoretical_areas[item_index]
                if len(item[3]) != theoretical_sides[item_index]:
                    cost += 2.0
            if cost < best_subset_cost:
                best_subset_cost = cost
                best_subset = ordered_subset
        if best_subset is not None:
            candidates = list(best_subset)
    # 身份不再通过排列匹配确定，而是严格按面积升序：
    # P1=最小，P2=第二小，P3=第三小，P4=最大。
    expected_sides = (4, 4, 4, 3)
    observations: list[PieceObservation] = []
    for source_index, candidate in enumerate(candidates[:4]):
        area, center, contour, fallback_polygon = candidate
        polygon = approximate_polygon_with_count(
            contour,
            expected_sides[source_index],
        )
        if polygon is None:
            polygon = fallback_polygon
        observations.append(
            PieceObservation(
                source_index=source_index,
                area=float(area),
                contour=contour,
                polygon=polygon,
                center=center,
            )
        )
    full_mask = np.zeros(
        (A4_HEIGHT_PX, A4_WIDTH_PX),
        dtype=np.uint8,
    )
    full_mask[:upper_end] = upper_mask
    return observations, full_mask, upper_end


# ---------------------------------------------------------------------------
# 固定模板与刚体配准
# ---------------------------------------------------------------------------

def make_fixed_templates() -> list[FixedTemplate]:
    pixels_per_cm = A4_WIDTH_PX / A4_WIDTH_CM
    target_width_px = 10.0 * pixels_per_cm
    target_height_px = 6.0 * pixels_per_cm
    target_left = (A4_WIDTH_PX - target_width_px) * 0.5
    lower_top = A4_HEIGHT_PX * DIVIDER_RATIO
    lower_center_y = (lower_top + A4_HEIGHT_PX) * 0.5
    target_top = lower_center_y - target_height_px * 0.5
    offset = np.array([target_left, target_top], dtype=np.float64)

    templates: list[FixedTemplate] = []
    for piece_index, names in enumerate(
        FIXED_PIECE_VERTEX_NAMES
    ):
        local_cm = np.array(
            [FIXED_VERTICES_CM[name] for name in names],
            dtype=np.float64,
        )
        polygon = normalize_polygon_order(
            local_cm * pixels_per_cm + offset
        )
        templates.append(
            FixedTemplate(
                piece_id=piece_index + 1,
                vertex_names=names,
                polygon=polygon,
                center=polygon_centroid(polygon),
                area=polygon_area(polygon),
            )
        )
    return templates


def rigid_fit(
    source: np.ndarray,
    target: np.ndarray,
) -> tuple[float, np.ndarray, float]:
    """返回 source -> target 的旋转、平移和顶点 RMS 像素误差。"""
    source = np.asarray(source, dtype=np.float64)
    target = np.asarray(target, dtype=np.float64)
    source_mean = np.mean(source, axis=0)
    target_mean = np.mean(target, axis=0)
    source_centered = source - source_mean
    target_centered = target - target_mean
    dot_sum = float(
        np.sum(source_centered * target_centered)
    )
    cross_sum = float(
        np.sum(
            source_centered[:, 0] * target_centered[:, 1]
            - source_centered[:, 1] * target_centered[:, 0]
        )
    )
    angle = math.atan2(cross_sum, dot_sum)
    cosine = math.cos(angle)
    sine = math.sin(angle)
    rotation = np.array(
        [[cosine, -sine], [sine, cosine]],
        dtype=np.float64,
    )
    translation = target_mean - source_mean @ rotation.T
    transformed = source @ rotation.T + translation
    rms = math.sqrt(
        float(np.mean(np.sum((transformed - target) ** 2, axis=1)))
    )
    return angle, translation, rms


def align_observation_to_template(
    observation: PieceObservation,
    template: FixedTemplate,
) -> Optional[AlignmentFit]:
    """已知 P 编号后，对齐对应模板，只计算旋转角和质量误差。"""
    source = normalize_polygon_order(observation.polygon)
    target = normalize_polygon_order(template.polygon)
    if len(source) != len(target):
        return None

    pixels_per_cm = A4_WIDTH_PX / A4_WIDTH_CM
    best: Optional[AlignmentFit] = None
    for shift in range(len(target)):
        ordered_target = np.array(
            [
                target[(index + shift) % len(target)]
                for index in range(len(target))
            ],
            dtype=np.float64,
        )
        angle, translation, vertex_rms_px = rigid_fit(
            source,
            ordered_target,
        )
        source_edges = edge_lengths(source)
        target_edges = edge_lengths(ordered_target)
        edge_rms_px = math.sqrt(
            float(np.mean((source_edges - target_edges) ** 2))
        )
        area_error = abs(
            observation.area - template.area
        ) / max(template.area, 1.0)
        vertex_rms_cm = vertex_rms_px / pixels_per_cm
        edge_rms_cm = edge_rms_px / pixels_per_cm
        score = (
            vertex_rms_cm
            + edge_rms_cm * 0.35
            + area_error * 0.8
        )
        candidate = AlignmentFit(
            score=score,
            angle_rad=angle,
            translation=translation,
            vertex_rms_cm=vertex_rms_cm,
            edge_rms_cm=edge_rms_cm,
            area_error_ratio=area_error,
            cyclic_shift=shift,
        )
        if best is None or candidate.score < best.score:
            best = candidate
    return best


def build_area_action_plan(
    observations: list[PieceObservation],
    templates: list[FixedTemplate],
) -> Optional[ActionPlan]:
    """按面积从小到大直接分配 P1～P4，不执行排列组合匹配。"""
    if len(observations) != 4 or len(templates) != 4:
        return None

    ordered_observations = sorted(
        observations,
        key=lambda observation: observation.area,
    )
    ordered_templates = sorted(
        templates,
        key=lambda template: template.piece_id,
    )

    items: list[ActionItem] = []
    for observation, template in zip(
        ordered_observations,
        ordered_templates,
    ):
        fit = align_observation_to_template(
            observation,
            template,
        )
        if fit is None:
            return None
        items.append(
            ActionItem(
                observation=observation,
                template=template,
                fit=fit,
            )
        )

    total_score = float(sum(item.fit.score for item in items))
    quality_passed = all(
        item.fit.vertex_rms_cm <= MAX_VERTEX_RMS_CM
        and item.fit.edge_rms_cm <= MAX_EDGE_RMS_CM
        and item.fit.area_error_ratio <= MAX_AREA_ERROR_RATIO
        for item in items
    )
    return ActionPlan(
        items=items,
        score=total_score,
        quality_passed=quality_passed,
    )

# ---------------------------------------------------------------------------
# 绘制、坐标输出和保存
# ---------------------------------------------------------------------------

def draw_label(
    image: np.ndarray,
    text: str,
    position: tuple[int, int],
    color: tuple[int, int, int],
    scale: float = 0.48,
) -> None:
    x_value = int(
        np.clip(position[0], 2, max(2, image.shape[1] - 4))
    )
    y_value = int(
        np.clip(position[1], 14, max(14, image.shape[0] - 4))
    )
    cv2.putText(
        image,
        text,
        (x_value, y_value),
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        (0, 0, 0),
        4,
        cv2.LINE_AA,
    )
    cv2.putText(
        image,
        text,
        (x_value, y_value),
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        color,
        2,
        cv2.LINE_AA,
    )


def draw_polygon_annotations(
    image: np.ndarray,
    polygon: np.ndarray,
    center: np.ndarray,
    prefix: str,
    color: tuple[int, int, int],
) -> None:
    polygon_i = np.round(polygon).astype(np.int32)
    cv2.polylines(
        image,
        [polygon_i],
        True,
        color,
        3,
        cv2.LINE_AA,
    )
    for vertex_index, vertex in enumerate(polygon_i):
        point = tuple(int(value) for value in vertex)
        cv2.circle(image, point, 6, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.circle(image, point, 4, color, -1, cv2.LINE_AA)
        draw_label(
            image,
            f"{prefix}-V{vertex_index + 1}",
            (point[0] + 7, point[1] - 7),
            color,
            0.38,
        )
    center_i = tuple(np.round(center).astype(int))
    cv2.drawMarker(
        image,
        center_i,
        color,
        cv2.MARKER_CROSS,
        20,
        3,
        cv2.LINE_AA,
    )
    draw_label(
        image,
        f"{prefix}-C",
        (center_i[0] + 10, center_i[1] + 20),
        color,
        0.43,
    )


def detected_fill_color(
    a4_image: np.ndarray,
    mask: np.ndarray,
) -> tuple[int, int, int]:
    valid = mask > 0
    if not np.any(valid):
        return (80, 180, 240)
    mean = np.mean(a4_image[valid], axis=0)
    return tuple(int(np.clip(value, 0, 255)) for value in mean)


def render_fixed_result(
    a4_image: np.ndarray,
    observations: list[PieceObservation],
    full_mask: np.ndarray,
    templates: list[FixedTemplate],
    plan: Optional[ActionPlan],
) -> np.ndarray:
    result = a4_image.copy()
    divider_y = int(round(A4_HEIGHT_PX * DIVIDER_RATIO))
    cv2.line(
        result,
        (0, divider_y),
        (A4_WIDTH_PX - 1, divider_y),
        (0, 255, 255),
        3,
        cv2.LINE_AA,
    )

    item_by_source: dict[int, ActionItem] = {}
    if plan is not None:
        item_by_source = {
            item.observation.source_index: item
            for item in plan.items
        }

    for observation in observations:
        item = item_by_source.get(observation.source_index)
        piece_id = observation.source_index + 1
        if item is not None:
            piece_id = item.template.piece_id
        color = PIECE_COLORS[(piece_id - 1) % len(PIECE_COLORS)]
        draw_polygon_annotations(
            result,
            observation.polygon,
            observation.center,
            f"P{piece_id}",
            color,
        )
        if item is not None:
            rotation_delta = normalize_degrees(
                math.degrees(item.fit.angle_rad)
            )
            center_i = tuple(np.round(observation.center).astype(int))
            draw_label(
                result,
                f"R={rotation_delta:+.1f}deg",
                (center_i[0] + 10, center_i[1] + 42),
                color,
                0.40,
            )

    fill_color = detected_fill_color(a4_image, full_mask)
    overlay = result.copy()
    for template in templates:
        cv2.fillConvexPoly(
            overlay,
            np.round(template.polygon).astype(np.int32),
            fill_color,
            cv2.LINE_AA,
        )
    cv2.addWeighted(overlay, 0.62, result, 0.38, 0, result)

    for template in templates:
        color = PIECE_COLORS[
            (template.piece_id - 1) % len(PIECE_COLORS)
        ]
        draw_polygon_annotations(
            result,
            template.polygon,
            template.center,
            f"T{template.piece_id}",
            color,
        )

    all_target_points = np.vstack(
        [template.polygon for template in templates]
    )
    target_left = int(round(np.min(all_target_points[:, 0])))
    target_top = int(round(np.min(all_target_points[:, 1])))
    target_right = int(round(np.max(all_target_points[:, 0])))
    target_bottom = int(round(np.max(all_target_points[:, 1])))
    cv2.rectangle(
        result,
        (target_left, target_top),
        (target_right, target_bottom),
        (255, 255, 255),
        3,
        cv2.LINE_AA,
    )

    if plan is None:
        status = f"AREA ORDER - detected {len(observations)}/4"
        status_color = (0, 0, 255)
    elif plan.quality_passed:
        status = f"AREA ORDER PASS  check={plan.score:.2f}"
        status_color = (0, 255, 0)
    else:
        status = f"AREA ORDER / UNVERIFIED  check={plan.score:.2f}"
        status_color = (0, 0, 255)
    draw_label(result, status, (18, 42), status_color, 0.72)
    draw_label(
        result,
        "P1..P4: ascending area | TARGET: 10cm x 6cm",
        (18, divider_y + 38),
        (255, 255, 255),
        0.56,
    )
    return result

def print_actions(
    observations: list[PieceObservation],
    templates: list[FixedTemplate],
    plan: Optional[ActionPlan],
    elapsed_seconds: float,
    raw_to_a4: Optional[np.ndarray] = None,
    sharpness_score: Optional[float] = None,
) -> None:
    pixels_per_cm = A4_WIDTH_PX / A4_WIDTH_CM
    print("\n" + "=" * 76)
    print("E题第一问：固定模板动作输出（按面积编号）")
    print(
        "坐标系：A4 左上角为原点，x 向右，y 向下，长度单位 cm；"
        "正旋转使用同一图像坐标约定，画面上表现为顺时针。"
    )
    print(
        f"A4={A4_WIDTH_PX}x{A4_HEIGHT_PX}px，"
        f"{pixels_per_cm:.3f}px/cm，实际尺寸="
        f"{A4_WIDTH_CM:.2f}x{A4_HEIGHT_CM:.2f}cm"
    )
    sharpness_text = (
        f"，清晰度={sharpness_score:.2f}"
        if sharpness_score is not None
        else ""
    )
    print(
        f"检测碎片={len(observations)}/4，"
        f"处理时间={elapsed_seconds:.4f}s{sharpness_text}"
    )

    target_points = np.vstack(
        [template.polygon for template in templates]
    )
    target_left = float(np.min(target_points[:, 0]))
    target_top = float(np.min(target_points[:, 1]))
    target_right = float(np.max(target_points[:, 0]))
    target_bottom = float(np.max(target_points[:, 1]))
    target_top_left_cm = a4_pixel_to_top_left_cm(
        np.array([target_left, target_top], dtype=np.float64)
    )
    print(
        "固定目标矩形："
        f"image_top_left_px=({target_left:.2f}, {target_top:.2f}), "
        f"size_px=({target_right - target_left:.2f}, "
        f"{target_bottom - target_top:.2f}), "
        f"top_left_cm=({target_top_left_cm[0]:.4f}, "
        f"{target_top_left_cm[1]:.4f}), "
        "size_cm=(10.0000, 6.0000)"
    )

    if plan is None:
        print("未检测到完整四片，暂不输出机械臂动作。")
        print("=" * 76)
        return

    a4_to_raw = (
        np.linalg.inv(raw_to_a4)
        if raw_to_a4 is not None
        else None
    )
    print(
        "身份分配：面积从小到大直接对应 P1、P2、P3、P4。"
    )
    print(
        f"轮廓校验：{'PASS' if plan.quality_passed else 'UNVERIFIED'}，"
        f"check_score={plan.score:.3f}"
    )

    for sequence, item in enumerate(plan.items, start=1):
        source = item.observation.center
        target = item.template.center
        source_cm = a4_pixel_to_top_left_cm(source)
        target_cm = a4_pixel_to_top_left_cm(target)
        rotation_delta = normalize_degrees(
            math.degrees(item.fit.angle_rad)
        )
        measured_area_cm2 = (
            item.observation.area
            / (pixels_per_cm * pixels_per_cm)
        )
        print(
            f"{sequence}. P{item.template.piece_id}: "
            f"area_cm2={measured_area_cm2:.2f}, "
            f"start_px=({source[0]:.2f}, {source[1]:.2f}), "
            f"place_px=({target[0]:.2f}, {target[1]:.2f}), "
            f"start_cm=({source_cm[0]:.4f}, {source_cm[1]:.4f}), "
            f"place_cm=({target_cm[0]:.4f}, {target_cm[1]:.4f}), "
            f"rotation_delta_deg={rotation_delta:+.3f}, "
            f"vertex_rms_cm={item.fit.vertex_rms_cm:.4f}, "
            f"edge_rms_cm={item.fit.edge_rms_cm:.4f}, "
            f"area_error={item.fit.area_error_ratio:.1%}"
        )
        if a4_to_raw is not None:
            camera_points = cv2.perspectiveTransform(
                np.array([[source, target]], dtype=np.float32),
                a4_to_raw.astype(np.float64),
            )[0]
            print(
                "   camera_px: "
                f"start=({camera_points[0, 0]:.2f}, "
                f"{camera_points[0, 1]:.2f}), "
                f"place=({camera_points[1, 0]:.2f}, "
                f"{camera_points[1, 1]:.2f})"
            )

    if not plan.quality_passed:
        print(
            "警告：身份仍按面积确定，但至少一块轮廓与理论模板偏差过大；"
            "旋转角不可直接驱动机械臂，请检查掩码、阴影和顶点拟合。"
        )
    print("=" * 76)

def warp_result_to_camera(
    raw_frame: np.ndarray,
    a4_result: np.ndarray,
    raw_to_a4: np.ndarray,
    quad: np.ndarray,
) -> np.ndarray:
    inverse = np.linalg.inv(raw_to_a4)
    raw_height, raw_width = raw_frame.shape[:2]
    warped = cv2.warpPerspective(
        a4_result,
        inverse,
        (raw_width, raw_height),
        flags=cv2.INTER_LINEAR,
    )
    coverage_source = np.full(
        (A4_HEIGHT_PX, A4_WIDTH_PX),
        255,
        dtype=np.uint8,
    )
    coverage = cv2.warpPerspective(
        coverage_source,
        inverse,
        (raw_width, raw_height),
        flags=cv2.INTER_NEAREST,
    )
    result = raw_frame.copy()
    valid = coverage > 0
    result[valid] = warped[valid]
    cv2.polylines(
        result,
        [np.round(quad).astype(np.int32)],
        True,
        (0, 255, 0),
        4,
        cv2.LINE_AA,
    )
    return result


def ensure_output_directory() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def save_outputs(
    raw_frame: np.ndarray,
    a4_image: np.ndarray,
    full_mask: np.ndarray,
    result: np.ndarray,
    camera_overlay: np.ndarray,
) -> None:
    ensure_output_directory()
    cv2.imwrite(str(RAW_OUTPUT_PATH), raw_frame)
    cv2.imwrite(str(A4_OUTPUT_PATH), a4_image)
    cv2.imwrite(str(MASK_OUTPUT_PATH), full_mask)
    cv2.imwrite(str(RESULT_OUTPUT_PATH), result)
    cv2.imwrite(str(CAMERA_OVERLAY_PATH), camera_overlay)


def process_question1_frame(
    raw_frame: np.ndarray,
    quad: Optional[np.ndarray] = None,
    sharpness_score: Optional[float] = None,
) -> tuple[
    np.ndarray,
    np.ndarray,
    np.ndarray,
    Optional[ActionPlan],
    np.ndarray,
]:
    started = time.perf_counter()
    a4_image, raw_to_a4, detected_quad = rectify_a4(
        raw_frame,
        quad,
    )
    observations, full_mask, _ = detect_pieces(a4_image)
    templates = make_fixed_templates()
    plan = build_area_action_plan(observations, templates)
    result = render_fixed_result(
        a4_image,
        observations,
        full_mask,
        templates,
        plan,
    )
    camera_overlay = warp_result_to_camera(
        raw_frame,
        result,
        raw_to_a4,
        detected_quad,
    )
    elapsed = time.perf_counter() - started
    print_actions(
        observations,
        templates,
        plan,
        elapsed,
        raw_to_a4,
        sharpness_score,
    )
    save_outputs(
        raw_frame,
        a4_image,
        full_mask,
        result,
        camera_overlay,
    )
    return result, full_mask, camera_overlay, plan, detected_quad

# ---------------------------------------------------------------------------
# 零参数摄像头入口
# ---------------------------------------------------------------------------

def camera_backend_code(name: str) -> int:
    name = name.lower()
    if name == "dshow":
        return cv2.CAP_DSHOW
    if name == "msmf":
        return cv2.CAP_MSMF
    return cv2.CAP_ANY


def open_camera() -> cv2.VideoCapture:
    capture = cv2.VideoCapture(
        CAMERA_INDEX,
        camera_backend_code(CAMERA_BACKEND),
    )
    if not capture.isOpened() and CAMERA_BACKEND != "auto":
        capture.release()
        capture = cv2.VideoCapture(CAMERA_INDEX, cv2.CAP_ANY)
    if not capture.isOpened():
        raise RuntimeError(
            f"无法打开摄像头 {CAMERA_INDEX}，请修改文件顶部 CAMERA_INDEX"
        )
    if CAMERA_USE_MJPG:
        capture.set(
            cv2.CAP_PROP_FOURCC,
            cv2.VideoWriter_fourcc(*"MJPG"),
        )
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
    capture.set(cv2.CAP_PROP_FPS, CAMERA_FPS)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return capture


def fit_for_display(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[:2]
    scale = min(
        DISPLAY_MAX_WIDTH / width,
        DISPLAY_MAX_HEIGHT / height,
        1.0,
    )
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


def calculate_a4_sharpness(
    frame: np.ndarray,
    quad: np.ndarray,
) -> float:
    """将 A4 缩小透视校正后，用拉普拉斯方差评价清晰度。"""
    width = SHARPNESS_A4_WIDTH
    height = max(
        1,
        int(round(width * A4_HEIGHT_CM / A4_WIDTH_CM)),
    )
    target = np.array(
        [
            [0, 0],
            [width - 1, 0],
            [width - 1, height - 1],
            [0, height - 1],
        ],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(
        quad.astype(np.float32),
        target,
    )
    a4_small = cv2.warpPerspective(
        frame,
        matrix,
        (width, height),
        flags=cv2.INTER_AREA,
    )
    gray = cv2.cvtColor(a4_small, cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def mean_quad_shift(
    first: np.ndarray,
    second: np.ndarray,
) -> float:
    """两次 A4 四角检测的平均像素位移。"""
    return float(
        np.mean(np.linalg.norm(first - second, axis=1))
    )


def draw_camera_status(
    frame: np.ndarray,
    quad: Optional[np.ndarray],
    message: str,
) -> np.ndarray:
    result = frame.copy()
    if quad is not None:
        cv2.polylines(
            result,
            [np.round(quad).astype(np.int32)],
            True,
            (0, 255, 0),
            4,
            cv2.LINE_AA,
        )
        a4_text = "A4 DETECTED"
        color = (0, 255, 0)
    else:
        a4_text = "A4 NOT DETECTED"
        color = (0, 0, 255)
    lines = (
        f"Q1 FIXED TEMPLATE | {a4_text}",
        message,
        "SPACE/R: run  A: auto re-arm  L: live  Q/ESC: exit",
    )
    for index, text in enumerate(lines):
        draw_label(
            result,
            text,
            (18, 38 + index * 36),
            color if index == 0 else (0, 255, 255),
            0.72,
        )
    return result


def empty_mask_view(message: str) -> np.ndarray:
    image = np.zeros(
        (A4_HEIGHT_PX, A4_WIDTH_PX, 3),
        dtype=np.uint8,
    )
    draw_label(image, message, (18, 42), (0, 0, 255), 0.72)
    return image


def run_camera() -> int:
    capture = open_camera()
    print(
        f"第一问摄像头已打开：index={CAMERA_INDEX}, "
        f"requested={CAMERA_WIDTH}x{CAMERA_HEIGHT}@{CAMERA_FPS}"
    )
    print(
        "程序低频检测 A4；A4 连续稳定后，从多帧中选择最清晰的一张识别。"
    )
    print(
        "空格/R/A：重新开始稳定检测并选择新的最清晰帧；"
        "L：返回实时画面；Q/Esc：退出。"
    )
    cv2.namedWindow("Q1 Camera", cv2.WINDOW_NORMAL)
    cv2.namedWindow("Q1 Piece Mask", cv2.WINDOW_NORMAL)
    cv2.namedWindow("Q1 Fixed Result", cv2.WINDOW_NORMAL)

    last_quad: Optional[np.ndarray] = None
    previous_detected_quad: Optional[np.ndarray] = None
    last_overlay: Optional[np.ndarray] = None
    last_result: Optional[np.ndarray] = None
    last_mask: np.ndarray = empty_mask_view("WAITING FOR Q1")

    best_frame: Optional[np.ndarray] = None
    best_quad: Optional[np.ndarray] = None
    best_sharpness = float("-inf")

    message = "READY"
    frame_number = 0
    stable_a4_detections = 0
    auto_armed = AUTO_PROCESS_ONCE
    last_attempt_time = 0.0

    def reset_best_frame() -> None:
        nonlocal best_frame, best_quad, best_sharpness
        best_frame = None
        best_quad = None
        best_sharpness = float("-inf")

    # 丢弃启动初期旧帧，让自动曝光、白平衡和缓冲区先稳定。
    for _ in range(12):
        capture.read()

    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                message = "CAMERA READ FAILED"
                if cv2.waitKey(1) & 0xFF in (27, ord("q"), ord("Q")):
                    break
                continue
            frame_number += 1
            now = time.monotonic()

            # 低频检测 A4，避免每几帧都执行完整边缘和轮廓分析。
            if frame_number % max(1, A4_DETECT_EVERY_N_FRAMES) == 0:
                try:
                    detected_quad = detect_a4_quad(frame)
                    if previous_detected_quad is None:
                        stable_a4_detections = 1
                        reset_best_frame()
                    else:
                        shift = mean_quad_shift(
                            detected_quad,
                            previous_detected_quad,
                        )
                        if shift <= A4_STABLE_MAX_CORNER_SHIFT_PX:
                            stable_a4_detections += 1
                        else:
                            stable_a4_detections = 1
                            reset_best_frame()
                    previous_detected_quad = detected_quad.copy()

                    if last_quad is None:
                        last_quad = detected_quad.copy()
                    else:
                        alpha = float(
                            np.clip(A4_QUAD_SMOOTH_ALPHA, 0.0, 1.0)
                        )
                        last_quad = (
                            last_quad * (1.0 - alpha)
                            + detected_quad * alpha
                        ).astype(np.float32)
                except RuntimeError:
                    last_quad = None
                    previous_detected_quad = None
                    stable_a4_detections = 0
                    reset_best_frame()

            # A4 初步稳定后，从后续视频帧中持续保留清晰度最高的一张。
            if (
                last_quad is not None
                and stable_a4_detections >= BEST_FRAME_START_DETECTIONS
                and frame_number
                % max(1, BEST_FRAME_SCORE_EVERY_N_FRAMES)
                == 0
            ):
                try:
                    sharpness = calculate_a4_sharpness(
                        frame,
                        last_quad,
                    )
                    if sharpness > best_sharpness:
                        best_sharpness = sharpness
                        best_frame = frame.copy()
                        best_quad = last_quad.copy()
                except cv2.error:
                    pass

            if last_quad is None:
                live_message = "SEARCHING A4"
            elif stable_a4_detections < AUTO_STABLE_A4_DETECTIONS:
                live_message = (
                    "STABILIZING A4 "
                    f"{stable_a4_detections}/"
                    f"{AUTO_STABLE_A4_DETECTIONS}"
                )
            elif best_frame is None:
                live_message = "A4 STABLE - SELECTING SHARP FRAME"
            else:
                live_message = (
                    "A4 STABLE - BEST SHARPNESS "
                    f"{best_sharpness:.1f}"
                )

            # 处理完成后保留 DONE 信息；实时阶段显示当前稳定状态。
            if last_overlay is None or auto_armed:
                message = live_message

            auto_trigger = (
                auto_armed
                and last_quad is not None
                and stable_a4_detections
                >= AUTO_STABLE_A4_DETECTIONS
                and best_frame is not None
                and best_quad is not None
                and now - last_attempt_time >= AUTO_RETRY_SECONDS
            )

            display_frame = (
                last_overlay
                if last_overlay is not None
                else frame
            )
            cv2.imshow(
                "Q1 Camera",
                fit_for_display(
                    draw_camera_status(
                        display_frame,
                        last_quad,
                        message,
                    )
                ),
            )
            cv2.imshow(
                "Q1 Piece Mask",
                fit_for_display(last_mask),
            )
            if last_result is not None:
                cv2.imshow(
                    "Q1 Fixed Result",
                    fit_for_display(last_result),
                )

            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q"), ord("Q")):
                break
            if key in (ord("l"), ord("L")):
                last_overlay = None
                message = "LIVE"
                continue
            rearm_key = key in (
                32,
                ord("r"),
                ord("R"),
                ord("a"),
                ord("A"),
            )
            if rearm_key:
                # 手动按键不是立即处理旧图，而是重新开始一次完整的
                # “A4 稳定 -> 多帧选清晰图 -> 单次识别”流程。
                auto_armed = True
                stable_a4_detections = 0
                previous_detected_quad = None
                last_overlay = None
                reset_best_frame()
                message = "CAPTURE RE-ARMED"
                continue

            if not auto_trigger:
                continue
            if last_quad is None or best_frame is None or best_quad is None:
                message = "WAITING FOR STABLE SHARP FRAME"
                continue

            selected_frame = best_frame.copy()
            selected_quad = best_quad.copy()
            selected_sharpness = best_sharpness

            last_attempt_time = now
            message = (
                "PROCESSING BEST FRAME "
                f"sharpness={selected_sharpness:.1f}"
            )
            cv2.imshow(
                "Q1 Camera",
                fit_for_display(
                    draw_camera_status(
                        selected_frame,
                        selected_quad,
                        message,
                    )
                ),
            )
            cv2.waitKey(1)

            try:
                (
                    result,
                    mask,
                    overlay,
                    plan,
                    detected_quad,
                ) = process_question1_frame(
                    selected_frame,
                    selected_quad,
                    selected_sharpness,
                )
                last_result = result
                last_mask = mask
                last_overlay = overlay
                last_quad = detected_quad

                if plan is None:
                    message = "DETECTED PIECES != 4 - AUTO RETRY"
                    # 返回实时画面并清除失败图片，等待下一张清晰帧。
                    last_overlay = None
                    reset_best_frame()
                else:
                    auto_armed = False
                    reset_best_frame()
                    message = (
                        "DONE - AREA ORDER PASS"
                        if plan.quality_passed
                        else "DONE - AREA ORDER UNVERIFIED"
                    )
            except Exception as error:
                message = "Q1 PROCESS FAILED - SEE TERMINAL"
                last_overlay = None
                reset_best_frame()
                print(f"第一问处理失败：{error}")
    finally:
        capture.release()
        cv2.destroyAllWindows()
    return 0

def main() -> int:
    return run_camera()


if __name__ == "__main__":
    raise SystemExit(main())
