#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
E题拼图装置：pick_base识别 + 压缩包矩形恢复算法完整版

保留 pick_base 的功能：
1. 手动标定A4四角并保存 a4_corners.json；
2. 不做透视校正，只在四点标定框内部识别3～5边凸多边形碎片；
3. ID按面积从小到大排列；
4. 识别中心、初始位置和目标位置统一使用碎片面积中心；
5. 输出使用原始摄像头像素，以标定方框右下角为原点，图像绝对向上为x、绝对向左为y。

迁移的矩形恢复功能：
1. 固定四片：使用题图固定四片刚体模板匹配，目标像素大小按C键标定A4面积比例自动缩放；
2. 自主纯色：使用边长、切边、矩形边界、面积填充和无镜像刚体搜索；
3. 自主花纹/扑克牌：先尝试竖向扑克牌恢复，再使用轮廓+纹理连续性恢复；
4. 自动模式会先严格检查固定四片，未通过时再自动判断纯色或花纹；
5. 所有恢复只允许旋转和平移，禁止镜像。

按键：
    C：重新标定4个角点
    P：自动判断固定四片 / 纯色 / 花纹并恢复矩形
    F：强制使用固定四片恢复
    W：强制使用自主纯色恢复
    G：强制使用自主花纹/扑克牌恢复
    T：显示/隐藏目标矩形和各碎片目标位置
    D：输出识别结果以及最新恢复方案
    A：循环显示最小面积框 / 最大面积框 / 不显示
    S：保存当前原始画面叠加结果
    Q / ESC：退出

运行目录必须同时包含 puzzle_vision 文件夹和 puzzle_solver_config.json。
依赖：opencv-python、numpy。
"""

from __future__ import annotations

import json
import math
import os
import time
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np

from puzzle_sim.coordinate_scale import (
    DEFAULT_COORDINATE_SCALE_FILE,
    calculate_coordinate_scale,
    load_coordinate_scale,
    save_coordinate_scale,
)

if __package__:
    from .pick_rdk_solver_complete.puzzle_vision.card_recognition import (
        recognize_card_marks,
    )
    from .pick_rdk_solver_complete.puzzle_vision.config import load_config
    from .pick_rdk_solver_complete.puzzle_vision.detector import PieceObservation
    from .pick_rdk_solver_complete.puzzle_vision.geometry import (
        edge_lengths,
        normalize_winding,
        polygon_area,
    )
    from .pick_rdk_solver_complete.puzzle_vision.solver import (
        SolveError,
        solve_card,
        solve_fixed,
        solve_unknown,
    )
else:
    from pick_rdk_solver_complete.puzzle_vision.card_recognition import (
        recognize_card_marks,
    )
    from pick_rdk_solver_complete.puzzle_vision.config import load_config
    from pick_rdk_solver_complete.puzzle_vision.detector import PieceObservation
    from pick_rdk_solver_complete.puzzle_vision.geometry import (
        edge_lengths,
        normalize_winding,
        polygon_area,
    )
    from pick_rdk_solver_complete.puzzle_vision.solver import (
        SolveError,
        solve_card,
        solve_fixed,
        solve_unknown,
    )


# ============================================================
# 参数
# ============================================================

CAMERA_INDEX = 2
MAIN_WINDOW_NAME = "Camera"

# 不再创建透视校正图。WARP_WIDTH/WARP_HEIGHT只保留为求解器内部的
# 等面积A4参考尺寸，不会用于改变、拉伸或裁剪摄像头原始图像。
DEFAULT_WARP_WIDTH = 840
DEFAULT_WARP_HEIGHT = 1188
WARP_WIDTH = DEFAULT_WARP_WIDTH
WARP_HEIGHT = DEFAULT_WARP_HEIGHT

# 四点标定只承担两个作用：
# 1. 生成识别掩膜；
# 2. 提供对外坐标原点。
# 坐标轴始终固定在原始图像方向，不跟随标定框边缘旋转。
CALIBRATION_CORNERS_PX = np.array(
    [[0.0, 0.0], [839.0, 0.0], [839.0, 1187.0], [0.0, 1187.0]],
    dtype=np.float64,
)
CALIBRATION_ORIGIN_PX = CALIBRATION_CORNERS_PX[2].copy()
CALIBRATION_SOLVER_TOP_LEFT_PX = np.array([0.0, 0.0], dtype=np.float64)

# ============================================================
# A4实际尺寸与第一问固定目标矩形
# ============================================================
A4_WIDTH_CM = 21.0
A4_HEIGHT_CM = 29.7
A4_AREA_CM2 = A4_WIDTH_CM * A4_HEIGHT_CM
A4_WIDTH_MM = A4_WIDTH_CM * 10.0
A4_HEIGHT_MM = A4_HEIGHT_CM * 10.0
A4_AREA_MM2 = A4_WIDTH_MM * A4_HEIGHT_MM

# 题目图2外框：宽度=2cm+8cm=10cm，高度=2cm+1cm+3cm=6cm。
# 目标形状和真实尺寸比例写死，但像素大小由C键标定出的A4实际面积自动计算。
FIRST_TARGET_WIDTH_MM = 100.0
FIRST_TARGET_HEIGHT_MM = 60.0
FIRST_TARGET_AREA_MM2 = FIRST_TARGET_WIDTH_MM * FIRST_TARGET_HEIGHT_MM
FIRST_TARGET_ASPECT_RATIO = FIRST_TARGET_WIDTH_MM / FIRST_TARGET_HEIGHT_MM

# 第一问目标矩形相对于真实A4纸的比例。
FIRST_TARGET_WIDTH_RATIO = FIRST_TARGET_WIDTH_MM / A4_WIDTH_MM
FIRST_TARGET_HEIGHT_RATIO = FIRST_TARGET_HEIGHT_MM / A4_HEIGHT_MM
FIRST_TARGET_AREA_RATIO = FIRST_TARGET_AREA_MM2 / A4_AREA_MM2

# 题目图2四块自备碎片的理论面积分别为：
# 4.8、10.8、20.4、24.0 cm²。
SELF_PIECE_MIN_AREA_CM2 = 4.8
SELF_PIECE_MAX_AREA_CM2 = 24.0
SELF_PIECE_MIN_AREA_RATIO = SELF_PIECE_MIN_AREA_CM2 / A4_AREA_CM2
SELF_PIECE_MAX_AREA_RATIO = SELF_PIECE_MAX_AREA_CM2 / A4_AREA_CM2

# 给阈值、阴影、反光和轮廓拟合留容差。
MIN_AREA_TOLERANCE_FACTOR = 0.75
MAX_AREA_TOLERANCE_FACTOR = 1.30

# 高级题允许的实际面积范围，随后按当前标定比例换算成像素面积。
ADVANCED_MIN_AREA_MM2 = 100.0
ADVANCED_MAX_AREA_MM2 = 6500.0
MIN_PIECE_SHORT_SIDE_MM = 6.0

# 以下量会在每次读取或重新标定A4四角后自动更新。
CALIBRATED_CAMERA_AREA_PX = float(DEFAULT_WARP_WIDTH * DEFAULT_WARP_HEIGHT)
CALIBRATED_REGION_AREA_PX = DEFAULT_WARP_WIDTH * DEFAULT_WARP_HEIGHT
PIXELS_PER_MM_X = WARP_WIDTH / A4_WIDTH_MM
PIXELS_PER_MM_Y = WARP_HEIGHT / A4_HEIGHT_MM
PIXELS_PER_MM = min(PIXELS_PER_MM_X, PIXELS_PER_MM_Y)
FIRST_TARGET_AREA_PX = CALIBRATED_REGION_AREA_PX * FIRST_TARGET_AREA_RATIO
FIRST_TARGET_WIDTH_PX = math.sqrt(
    FIRST_TARGET_AREA_PX * FIRST_TARGET_ASPECT_RATIO
)
FIRST_TARGET_HEIGHT_PX = math.sqrt(
    FIRST_TARGET_AREA_PX / FIRST_TARGET_ASPECT_RATIO
)
THEORETICAL_MIN_PIECE_AREA_PX = int(round(
    CALIBRATED_REGION_AREA_PX * SELF_PIECE_MIN_AREA_RATIO
))
THEORETICAL_MAX_PIECE_AREA_PX = int(round(
    CALIBRATED_REGION_AREA_PX * SELF_PIECE_MAX_AREA_RATIO
))
FIXED_MIN_PIECE_AREA_PX = int(round(
    THEORETICAL_MIN_PIECE_AREA_PX * MIN_AREA_TOLERANCE_FACTOR
))
FIXED_MAX_PIECE_AREA_PX = int(round(
    THEORETICAL_MAX_PIECE_AREA_PX * MAX_AREA_TOLERANCE_FACTOR
))
MIN_PIECE_AREA_PX = int(round(
    ADVANCED_MIN_AREA_MM2 * PIXELS_PER_MM_X * PIXELS_PER_MM_Y
))
MAX_PIECE_AREA_PX = int(round(
    ADVANCED_MAX_AREA_MM2 * PIXELS_PER_MM_X * PIXELS_PER_MM_Y
))
MIN_PIECE_SHORT_SIDE_PX = MIN_PIECE_SHORT_SIDE_MM * PIXELS_PER_MM

# 只识别3～5条直边的凸多边形。
MIN_SIDES = 3
MAX_SIDES = 5

# 多边形拟合基础系数。
POLYGON_EPSILON_RATIO = 0.015

# 标定点保存文件。
CALIBRATION_FILE = Path("a4_corners.json")


# ============================================================
# 压缩包恢复算法配置
# ============================================================

SCRIPT_DIR = Path(__file__).resolve().parent
SOLVER_CONFIG_FILE = SCRIPT_DIR / "puzzle_solver_config.json"
SOLVER_CONFIG = load_config(
    SOLVER_CONFIG_FILE if SOLVER_CONFIG_FILE.exists() else None
)


def update_runtime_geometry_from_corners(corners: np.ndarray) -> None:
    """
    根据四点标定框更新面积阈值和求解器内部比例。

    重要：这里不对摄像头图像或碎片坐标做透视、旋转、缩放、裁剪。
    碎片轮廓和面积中心始终使用摄像头原始像素坐标。

    标定框右下角（排序后的第3点）作为对外坐标原点：
        x = origin_v - v   # 图像绝对向上
        y = origin_u - u   # 图像绝对向左

    求解器仍需要毫米单位，因此仅根据标定四边形面积计算一个统一的
    px/mm比例。该比例只用于内部物理量换算，不会修改原始像素坐标。
    """
    global WARP_WIDTH, WARP_HEIGHT
    global CALIBRATED_CAMERA_AREA_PX, CALIBRATED_REGION_AREA_PX
    global PIXELS_PER_MM_X, PIXELS_PER_MM_Y, PIXELS_PER_MM
    global FIRST_TARGET_AREA_PX, FIRST_TARGET_WIDTH_PX, FIRST_TARGET_HEIGHT_PX
    global THEORETICAL_MIN_PIECE_AREA_PX, THEORETICAL_MAX_PIECE_AREA_PX
    global FIXED_MIN_PIECE_AREA_PX, FIXED_MAX_PIECE_AREA_PX
    global MIN_PIECE_AREA_PX, MAX_PIECE_AREA_PX, MIN_PIECE_SHORT_SIDE_PX
    global CALIBRATION_CORNERS_PX, CALIBRATION_ORIGIN_PX
    global CALIBRATION_SOLVER_TOP_LEFT_PX

    ordered = order_corners(np.asarray(corners, dtype=np.float32))
    camera_area = abs(float(cv2.contourArea(ordered)))
    if not math.isfinite(camera_area) or camera_area < 1000.0:
        raise ValueError(
            f"A4标定区域面积无效：{camera_area:.1f}px²，请重新标定完整四角"
        )

    CALIBRATION_CORNERS_PX = ordered.astype(np.float64)
    # order_corners固定顺序：左上、右上、右下、左下。
    # 原点使用真实点击/排序得到的右下角，不使用边方向建立斜坐标轴。
    CALIBRATION_ORIGIN_PX = CALIBRATION_CORNERS_PX[2].copy()

    CALIBRATED_CAMERA_AREA_PX = camera_area
    CALIBRATED_REGION_AREA_PX = camera_area

    # 统一比例只用于面积阈值和拼接求解，禁止x/y分别拉伸。
    PIXELS_PER_MM = math.sqrt(camera_area / A4_AREA_MM2)
    PIXELS_PER_MM_X = PIXELS_PER_MM
    PIXELS_PER_MM_Y = PIXELS_PER_MM

    # 这是求解器内部的轴对齐参考范围，不会创建对应图像。
    WARP_WIDTH = max(64, int(round(A4_WIDTH_MM * PIXELS_PER_MM)))
    WARP_HEIGHT = max(64, int(round(A4_HEIGHT_MM * PIXELS_PER_MM)))
    CALIBRATION_SOLVER_TOP_LEFT_PX = CALIBRATION_ORIGIN_PX - np.array(
        [A4_WIDTH_MM * PIXELS_PER_MM, A4_HEIGHT_MM * PIXELS_PER_MM],
        dtype=np.float64,
    )

    FIRST_TARGET_AREA_PX = camera_area * FIRST_TARGET_AREA_RATIO
    FIRST_TARGET_WIDTH_PX = FIRST_TARGET_WIDTH_MM * PIXELS_PER_MM
    FIRST_TARGET_HEIGHT_PX = FIRST_TARGET_HEIGHT_MM * PIXELS_PER_MM

    THEORETICAL_MIN_PIECE_AREA_PX = int(round(
        camera_area * SELF_PIECE_MIN_AREA_RATIO
    ))
    THEORETICAL_MAX_PIECE_AREA_PX = int(round(
        camera_area * SELF_PIECE_MAX_AREA_RATIO
    ))
    FIXED_MIN_PIECE_AREA_PX = int(round(
        THEORETICAL_MIN_PIECE_AREA_PX * MIN_AREA_TOLERANCE_FACTOR
    ))
    FIXED_MAX_PIECE_AREA_PX = int(round(
        THEORETICAL_MAX_PIECE_AREA_PX * MAX_AREA_TOLERANCE_FACTOR
    ))

    pixel_area_per_mm2 = PIXELS_PER_MM * PIXELS_PER_MM
    MIN_PIECE_AREA_PX = max(1, int(round(
        ADVANCED_MIN_AREA_MM2 * pixel_area_per_mm2
    )))
    MAX_PIECE_AREA_PX = max(MIN_PIECE_AREA_PX + 1, int(round(
        ADVANCED_MAX_AREA_MM2 * pixel_area_per_mm2
    )))
    MIN_PIECE_SHORT_SIDE_PX = max(
        3.0,
        MIN_PIECE_SHORT_SIDE_MM * PIXELS_PER_MM,
    )

def print_runtime_geometry() -> None:
    origin_u, origin_v = CALIBRATION_ORIGIN_PX
    print(
        "A4面积比例标定："
        f"原图标定面积={CALIBRATED_CAMERA_AREA_PX:.1f}px²，"
        f"统一比例={PIXELS_PER_MM:.5f}px/mm"
    )
    print(
        "原图坐标："
        f"右下角原点=(u={origin_u:.1f}, v={origin_v:.1f})，"
        "x为图像绝对向上，y为图像绝对向左；不做透视/拉伸"
    )
    print(
        "第一问目标矩形："
        f"面积比例={FIRST_TARGET_AREA_RATIO:.8f}，"
        f"目标面积={FIRST_TARGET_AREA_PX:.1f}px²，"
        f"目标大小={FIRST_TARGET_WIDTH_PX:.1f}×"
        f"{FIRST_TARGET_HEIGHT_PX:.1f}px"
    )
    print(
        "当前识别面积范围："
        f"{MIN_PIECE_AREA_PX}～{MAX_PIECE_AREA_PX}px²，"
        f"最短边阈值={MIN_PIECE_SHORT_SIDE_PX:.1f}px"
    )

# 自动模式只有固定模板最大轮廓匹配误差不超过该值，才判定为固定四片。
# 压缩包服务端的严格验收同样使用8 mm。
FIXED_AUTO_ACCEPT_ERROR_MM = 8.0

# 自动判断花纹时使用碎片内部灰度标准差和边缘比例。
PATTERN_STD_THRESHOLD = 15.0
PATTERN_EDGE_RATIO_THRESHOLD = 0.010

# 自主拼接允许1～4片；1片时直接摆正为矩形，2～4片进行边匹配搜索。
MIN_RECONSTRUCTION_PIECES = 1
MAX_RECONSTRUCTION_PIECES = 4


# ============================================================
# 数据结构
# ============================================================

@dataclass
class DetectedPiece:
    piece_id: int
    # 对外输出坐标：标定区域右下角为原点，x向上，y向左。
    # 因此范围由当前A4标定面积自动决定。
    center_x: int
    center_y: int
    # OpenCV内部坐标：摄像头原图左上角为原点，u向右、v向下。
    # 坐标不经过透视、缩放或裁剪。
    center_x_image: int
    center_y_image: int
    area_px: float
    # 对外输出顶点：标定区域右下角为原点，x向上，y向左。
    # 顶点按逆时针排列，并从x最小、再y最小的顶点开始。
    vertices: list[tuple[int, int]]
    contour: np.ndarray
    polygon: np.ndarray


@dataclass
class ReconstructionResult:
    """一次矩形恢复结果，内部坐标为A4左上角原点、单位mm。"""

    mode: str
    source_region: str
    plan: list[dict[str, Any]]
    solver_info: dict[str, Any]
    pattern_info: dict[str, Any]
    elapsed_ms: float

    @property
    def accepted(self) -> bool:
        return bool(self.solver_info.get("solution_accepted", False))


@dataclass
class AutoSolveController:
    """控制首次延时、失败重试以及成功后停止自动恢复。"""

    started_at: float
    initial_delay_seconds: float = 5.0
    retry_interval_seconds: float = 1.0
    completed: bool = False

    def __post_init__(self) -> None:
        self.next_attempt_at = (
            self.started_at + self.initial_delay_seconds
        )

    def is_due(self, now: float) -> bool:
        return not self.completed and now >= self.next_attempt_at

    def record_attempt(self, *, now: float, succeeded: bool) -> None:
        self.completed = succeeded
        if not succeeded:
            self.next_attempt_at = now + self.retry_interval_seconds


@dataclass
class CoordinateCalibrationController:
    """C 标定后等待模式二画面中唯一的比例参考碎片。"""

    pending: bool = False

    def start(self, *, solver_mode: str) -> None:
        self.pending = solver_mode == "white"

    def reference_piece(self, pieces: list[DetectedPiece]):
        if not self.pending or len(pieces) != 1:
            return None
        return pieces[0]

    def complete(self) -> None:
        self.pending = False


# ============================================================
# 标定区域处理
# ============================================================

def order_corners(points: np.ndarray) -> np.ndarray:
    """
    把4个点自动排列成：左上、右上、右下、左下。
    """
    points = np.asarray(points, dtype=np.float32)

    if points.shape != (4, 2):
        raise ValueError("必须提供4个角点")

    ordered = np.zeros((4, 2), dtype=np.float32)

    coordinate_sum = points.sum(axis=1)
    coordinate_diff = np.diff(points, axis=1).reshape(-1)

    ordered[0] = points[np.argmin(coordinate_sum)]   # 左上
    ordered[1] = points[np.argmin(coordinate_diff)]  # 右上
    ordered[2] = points[np.argmax(coordinate_sum)]   # 右下
    ordered[3] = points[np.argmax(coordinate_diff)]  # 左下

    return ordered


def select_calibration_corners(frame: np.ndarray) -> np.ndarray:
    """
    直接在原始摄像头窗口中点击4个角点，不新开窗口。

    点击顺序不限：
        R：清空重选
        Enter：确认
        ESC：取消
    """
    selected_points: list[tuple[int, int]] = []

    def mouse_callback(
        event: int,
        x: int,
        y: int,
        flags: int,
        userdata: object,
    ) -> None:
        del flags, userdata

        if event == cv2.EVENT_LBUTTONDOWN and len(selected_points) < 4:
            selected_points.append((x, y))

    cv2.setMouseCallback(MAIN_WINDOW_NAME, mouse_callback)

    try:
        while True:
            display = frame.copy()

            # 已点击点及连线。
            for index, point in enumerate(selected_points):
                cv2.circle(display, point, 7, (0, 0, 255), -1)
                cv2.putText(
                    display,
                    str(index + 1),
                    (point[0] + 10, point[1] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 255, 255),
                    2,
                )

            if len(selected_points) >= 2:
                cv2.polylines(
                    display,
                    [np.asarray(selected_points, dtype=np.int32)],
                    False,
                    (255, 255, 0),
                    2,
                    cv2.LINE_AA,
                )

            if len(selected_points) == 4:
                ordered_preview = order_corners(
                    np.asarray(selected_points, dtype=np.float32)
                )
                cv2.polylines(
                    display,
                    [np.round(ordered_preview).astype(np.int32)],
                    True,
                    (255, 255, 0),
                    3,
                    cv2.LINE_AA,
                )

            cv2.putText(
                display,
                f"Select 4 corners: {len(selected_points)}/4",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 255),
                2,
            )
            cv2.putText(
                display,
                "R: reset   Enter: confirm   ESC: cancel",
                (20, 70),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.65,
                (0, 255, 255),
                2,
            )

            cv2.imshow(MAIN_WINDOW_NAME, display)
            key = cv2.waitKey(20) & 0xFF

            if key in (ord("r"), ord("R")):
                selected_points.clear()

            elif key in (13, 10):
                if len(selected_points) == 4:
                    return order_corners(
                        np.asarray(selected_points, dtype=np.float32)
                    )

            elif key == 27:
                raise RuntimeError("已取消标定")

    finally:
        # 恢复为空回调，避免正常运行时继续记录鼠标点击。
        cv2.setMouseCallback(
            MAIN_WINDOW_NAME,
            lambda event, x, y, flags, userdata: None,
        )


def save_corners(corners: np.ndarray) -> None:
    data = {"corners": corners.tolist()}
    CALIBRATION_FILE.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8",
    )


def load_corners() -> Optional[np.ndarray]:
    if not CALIBRATION_FILE.exists():
        return None

    try:
        data = json.loads(
            CALIBRATION_FILE.read_text(encoding="utf-8")
        )
        corners = np.asarray(data["corners"], dtype=np.float32)

        if corners.shape != (4, 2):
            return None

        return corners

    except (OSError, KeyError, ValueError, json.JSONDecodeError):
        return None


def build_perspective_matrices(
    corners: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """兼容旧调用：无透视模式下返回两个单位矩阵。"""
    _ = corners
    identity = np.eye(3, dtype=np.float32)
    return identity.copy(), identity.copy()


def perspective_correct(
    frame: np.ndarray,
    camera_to_warp: np.ndarray,
) -> np.ndarray:
    """兼容旧调用：直接返回原始摄像头图像副本，不做任何变换。"""
    _ = camera_to_warp
    return frame.copy()


# ============================================================
# 碎片分割
# ============================================================

def create_piece_mask(calibrated_region: np.ndarray) -> np.ndarray:
    """
    在原始摄像头图像中分割碎片，并把四点标定框作为唯一识别区域。

    标定框外像素始终清零；图像不裁剪、不拉伸、不做透视校正。
    """
    height, width = calibrated_region.shape[:2]
    region_mask = np.zeros((height, width), dtype=np.uint8)
    calibration_polygon = np.round(
        CALIBRATION_CORNERS_PX
    ).astype(np.int32)
    cv2.fillPoly(region_mask, [calibration_polygon], 255)

    hsv = cv2.cvtColor(calibrated_region, cv2.COLOR_BGR2HSV)
    value_channel = hsv[:, :, 2]
    blurred = cv2.GaussianBlur(value_channel, (5, 5), 0)

    inside_values = blurred[region_mask > 0]
    if inside_values.size == 0:
        return np.zeros((height, width), dtype=np.uint8)

    threshold_value, _ = cv2.threshold(
        inside_values.reshape(-1, 1),
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU,
    )

    if threshold_value < 30:
        threshold_value = 30

    mask = np.zeros((height, width), dtype=np.uint8)
    mask[(blurred > threshold_value) & (region_mask > 0)] = 255

    open_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (3, 3),
    )
    mask = cv2.morphologyEx(
        mask,
        cv2.MORPH_OPEN,
        open_kernel,
        iterations=1,
    )

    close_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (5, 5),
    )
    mask = cv2.morphologyEx(
        mask,
        cv2.MORPH_CLOSE,
        close_kernel,
        iterations=1,
    )

    # 形态学操作后再次限制在标定多边形内部。
    return cv2.bitwise_and(mask, region_mask)


# ============================================================
# 碎片识别
# ============================================================

def calculate_area_center(
    contour: np.ndarray,
) -> Optional[tuple[int, int]]:
    """
    通过填充轮廓的图像矩计算面积中心。
    """
    moments = cv2.moments(contour)

    if abs(moments["m00"]) < 1e-8:
        return None

    center_x = int(round(moments["m10"] / moments["m00"]))
    center_y = int(round(moments["m01"] / moments["m00"]))

    return center_x, center_y


def approximate_straight_polygon(
    contour: np.ndarray,
) -> Optional[np.ndarray]:
    """
    将轮廓拟合成由直线组成的3～5边凸多边形。

    先取凸包消除轮廓小凹坑，再尝试不同拟合系数。
    返回形状为(N, 1, 2)的顶点数组。
    """
    hull = cv2.convexHull(contour)
    perimeter = cv2.arcLength(hull, closed=True)

    if perimeter <= 0:
        return None

    # 先尝试基础系数，再逐渐放宽，适应不同清晰度的直边轮廓。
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

        side_count = len(polygon)

        if not MIN_SIDES <= side_count <= MAX_SIDES:
            continue

        if not cv2.isContourConvex(polygon):
            continue

        polygon_area = cv2.contourArea(polygon)
        area_error = abs(hull_area - polygon_area) / hull_area

        # 面积误差越小，拟合越贴近真实碎片边缘。
        candidates.append((area_error, polygon))

    if not candidates:
        return None

    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


def convert_polygon_vertices_to_output(
    polygon: np.ndarray,
) -> list[tuple[int, int]]:
    """
    原始摄像头像素点(u, v)转换为机械坐标。

    原点：四点标定框排序后的右下角；
    x轴：整张图像绝对向上；
    y轴：整张图像绝对向左。

    不沿标定边投影，也不做透视、缩放或裁剪坐标变换：
        x = origin_v - v
        y = origin_u - u
    """
    image_points = np.asarray(
        polygon,
        dtype=np.int32,
    ).reshape(-1, 2)

    origin_u, origin_v = CALIBRATION_ORIGIN_PX
    output_points = [
        (
            int(round(float(origin_v) - float(point[1]))),
            int(round(float(origin_u) - float(point[0]))),
        )
        for point in image_points
    ]

    if len(output_points) < 3:
        return output_points

    signed_area_twice = 0.0
    for index, current in enumerate(output_points):
        next_point = output_points[(index + 1) % len(output_points)]
        signed_area_twice += (
            current[0] * next_point[1]
            - next_point[0] * current[1]
        )

    if signed_area_twice < 0:
        output_points.reverse()

    start_index = min(
        range(len(output_points)),
        key=lambda index: (
            output_points[index][0],
            output_points[index][1],
        ),
    )

    return (
        output_points[start_index:]
        + output_points[:start_index]
    )

def detect_pieces(
    calibrated_region: np.ndarray,
) -> tuple[list[DetectedPiece], np.ndarray]:
    """
    仅在A4散落区（机械坐标x > 14.85 cm）进行碎片识别。
    """
    mask = create_piece_mask(calibrated_region)
    scatter_end = (mask.shape[0] + 1) // 2
    mask[scatter_end:] = 0

    contours, _ = cv2.findContours(
        mask,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )

    candidates: list[dict] = []

    for contour in contours:
        area = cv2.contourArea(contour)

        if area < MIN_PIECE_AREA_PX or area > MAX_PIECE_AREA_PX:
            continue

        # 过滤细长分界线、反光线等目标。
        rotated_rect = cv2.minAreaRect(contour)
        rect_width, rect_height = rotated_rect[1]
        short_side = min(rect_width, rect_height)

        if short_side < MIN_PIECE_SHORT_SIDE_PX:
            continue

        polygon = approximate_straight_polygon(contour)

        if polygon is None:
            continue

        center = calculate_area_center(contour)

        if center is None:
            continue

        vertices = convert_polygon_vertices_to_output(polygon)

        if len(vertices) != len(polygon):
            continue

        candidates.append(
            {
                "area": area,
                "center": center,
                "vertices": vertices,
                "contour": contour,
                "polygon": polygon,
            }
        )

    # ID按照面积从小到大排序；面积完全相同时按中心位置稳定排序。
    candidates.sort(
        key=lambda item: (
            item["area"],
            item["center"][1],
            item["center"][0],
        )
    )

    pieces: list[DetectedPiece] = []

    for index, candidate in enumerate(candidates, start=1):
        center_x_image, center_y_image = candidate["center"]

        # 坐标系转换：
        # OpenCV内部：(u, v)，左上角原点，u向右、v向下；
        # 对外输出：(x, y)，右下角原点，x向上、y向左。
        origin_u, origin_v = CALIBRATION_ORIGIN_PX
        center_x_output = int(round(float(origin_v) - center_y_image))
        center_y_output = int(round(float(origin_u) - center_x_image))

        pieces.append(
            DetectedPiece(
                piece_id=index,
                center_x=center_x_output,
                center_y=center_y_output,
                center_x_image=center_x_image,
                center_y_image=center_y_image,
                area_px=candidate["area"],
                vertices=candidate["vertices"],
                contour=candidate["contour"],
                polygon=candidate["polygon"],
            )
        )

    return pieces, mask


# ============================================================
# pick_base识别结果 -> 压缩包求解器输入
# ============================================================

def _piece_solver_id(piece_id: int) -> str:
    return f"piece_{piece_id}"


def _piece_id_from_solver_id(value: str) -> int:
    try:
        return int(str(value).rsplit("_", 1)[-1])
    except (TypeError, ValueError):
        return -1


def warp_px_to_a4_mm(points_px: np.ndarray) -> np.ndarray:
    """原始摄像头像素坐标 -> 求解器内部A4毫米坐标。"""
    points = np.asarray(points_px, dtype=np.float64).copy()
    points[..., 0] = (
        points[..., 0] - CALIBRATION_SOLVER_TOP_LEFT_PX[0]
    ) / PIXELS_PER_MM
    points[..., 1] = (
        points[..., 1] - CALIBRATION_SOLVER_TOP_LEFT_PX[1]
    ) / PIXELS_PER_MM
    return points


def detected_piece_robot_center_cm(piece: DetectedPiece) -> np.ndarray:
    """把实时面积中心转换成右下角原点的未校正机械坐标。"""
    center_mm = warp_px_to_a4_mm(
        np.asarray([piece.center_x_image, piece.center_y_image], dtype=np.float64)
    )
    return np.asarray(
        [
            (A4_HEIGHT_MM - center_mm[1]) / 10.0,
            (A4_WIDTH_MM - center_mm[0]) / 10.0,
        ],
        dtype=np.float64,
    )


def calibrate_coordinate_scale_from_piece(
    piece: DetectedPiece,
    *,
    input_fn=input,
    output_fn=print,
    scale_path: Path = DEFAULT_COORDINATE_SCALE_FILE,
) -> bool:
    """读取参考碎片实测坐标，计算并保存整个区域的 x/y 比例。"""
    raw = detected_piece_robot_center_cm(piece)
    output_fn(
        f"比例参考碎片 ID={piece.piece_id}，"
        f"当前视觉坐标 x={raw[0]:.3f} cm, y={raw[1]:.3f} cm"
    )
    x_text = input_fn("请输入实测 x(cm)，x/y 都留空则保持当前比例：").strip()
    y_text = input_fn("请输入实测 y(cm)，x/y 都留空则保持当前比例：").strip()
    if not x_text and not y_text:
        current = load_coordinate_scale(scale_path)
        output_fn(
            f"保持当前比例：x={current.x_scale:.6f}, y={current.y_scale:.6f}"
        )
        return True
    if not x_text or not y_text:
        output_fn("比例标定失败：x、y 必须同时输入或同时留空")
        return False
    try:
        measured = np.asarray([float(x_text), float(y_text)], dtype=np.float64)
        scale = calculate_coordinate_scale(raw, measured)
        save_coordinate_scale(scale, scale_path)
    except (OSError, TypeError, ValueError) as error:
        output_fn(f"比例标定失败：{error}")
        return False
    output_fn(
        f"比例标定完成：x_scale={scale.x_scale:.6f}, "
        f"y_scale={scale.y_scale:.6f}"
    )
    return True


def draw_coordinate_calibration_preview(
    frame: np.ndarray,
    controller: CoordinateCalibrationController,
    pieces: list[DetectedPiece],
) -> np.ndarray:
    """在输入实测值前持续显示当前比例参考点。"""
    if not controller.pending:
        return frame
    reference = controller.reference_piece(pieces)
    if reference is None:
        text = (
            "Scale calibration: keep exactly one piece in the frame"
        )
    else:
        raw = detected_piece_robot_center_cm(reference)
        text = (
            f"Scale reference: x={raw[0]:.3f}cm y={raw[1]:.3f}cm; "
            "Enter to confirm"
        )
    cv2.putText(
        frame,
        text,
        (20, 70),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        (0, 255, 0),
        2,
        cv2.LINE_AA,
    )
    return frame


def handle_coordinate_calibration_key(
    controller: CoordinateCalibrationController,
    pieces: list[DetectedPiece],
    key: int,
    *,
    calibrate_fn=calibrate_coordinate_scale_from_piece,
) -> bool:
    """第二次 Enter 确认当前唯一参考碎片并进入终端输入。"""
    if not controller.pending or key not in (10, 13):
        return False
    reference = controller.reference_piece(pieces)
    if reference is None:
        print("比例标定：请确保识别区域内恰好只有一块参考碎片")
        return True
    if calibrate_fn(reference):
        controller.complete()
    return True


def auto_solve_is_due(
    auto_solve: Optional[AutoSolveController],
    coordinate_calibration: CoordinateCalibrationController,
    now: float,
) -> bool:
    """比例预览期间暂停自动恢复。"""
    return bool(
        auto_solve is not None
        and not coordinate_calibration.pending
        and auto_solve.is_due(now)
    )


def a4_mm_to_warp_px(points_mm: np.ndarray) -> np.ndarray:
    """求解器内部A4毫米坐标 -> 原始摄像头像素坐标。"""
    points = np.asarray(points_mm, dtype=np.float64).copy()
    points[..., 0] = (
        CALIBRATION_SOLVER_TOP_LEFT_PX[0]
        + points[..., 0] * PIXELS_PER_MM
    )
    points[..., 1] = (
        CALIBRATION_SOLVER_TOP_LEFT_PX[1]
        + points[..., 1] * PIXELS_PER_MM
    )
    return points

def first_question_target_rect_mm(
    source_region: str = "upper",
) -> tuple[float, float, float, float]:
    """
    返回第一问写死目标矩形(x, y, width, height)，单位mm。

    题目规定碎片从上半区移动到下半区，因此正常情况下source_region=upper，
    目标矩形固定放在A4下半区中央。保留lower分支仅用于调试反向摆放。
    """
    target_x = (A4_WIDTH_MM - FIRST_TARGET_WIDTH_MM) / 2.0
    half_height = A4_HEIGHT_MM / 2.0
    local_y = (half_height - FIRST_TARGET_HEIGHT_MM) / 2.0

    if source_region == "lower":
        target_y = local_y
    else:
        target_y = half_height + local_y

    return (
        target_x,
        target_y,
        FIRST_TARGET_WIDTH_MM,
        FIRST_TARGET_HEIGHT_MM,
    )


def pieces_to_observations(
    pieces: list[DetectedPiece],
) -> list[PieceObservation]:
    """把pick_base识别轮廓转换成压缩包求解器的毫米坐标观测。"""

    observations: list[PieceObservation] = []

    for piece in pieces:
        polygon_px = np.asarray(piece.polygon, dtype=np.float64).reshape(-1, 2)
        polygon_mm = warp_px_to_a4_mm(polygon_px)
        polygon_mm = normalize_winding(polygon_mm, positive=True)

        contour_px = np.asarray(piece.contour, dtype=np.int32)
        # 面积中心必须与识别输出、初始位置和目标位置完全一致。
        # 这里不用safe_interior_point；直接使用轮廓图像矩得到的面积中心。
        centroid_mm = warp_px_to_a4_mm(
            np.array(
                [piece.center_x_image, piece.center_y_image],
                dtype=np.float64,
            )
        )
        pickup_mm = centroid_mm.copy()
        lengths_mm = edge_lengths(polygon_mm)

        observations.append(
            PieceObservation(
                id=_piece_solver_id(piece.piece_id),
                polygon_mm=polygon_mm,
                contour_px=contour_px,
                centroid_mm=centroid_mm,
                pickup_mm=pickup_mm,
                area_mm2=polygon_area(polygon_mm),
                perimeter_mm=float(np.sum(lengths_mm)),
                edge_lengths_mm=lengths_mm,
            )
        )

    return observations


def infer_source_region(pieces: list[DetectedPiece]) -> str:
    if not pieces:
        return "upper"

    centers_px = np.array(
        [[piece.center_x_image, piece.center_y_image] for piece in pieces],
        dtype=np.float64,
    )
    centers_mm = warp_px_to_a4_mm(centers_px)
    mean_a4_y_mm = float(np.mean(centers_mm[:, 1]))
    return "upper" if mean_a4_y_mm < A4_HEIGHT_MM / 2.0 else "lower"

def fixed_config_for_source(source_region: str) -> dict[str, Any]:
    """
    第一问固定四片配置。

    目标形状仍按题目图2固定为10cm×6cm；其像素面积不写死，
    而是由C键标定出的A4像素面积乘以(10×6)/(21×29.7)自动得到，
    然后放到标定区域的另一半中央。
    """
    cfg = deepcopy(SOLVER_CONFIG["fixed"])
    target_x, target_y, target_width, target_height = (
        first_question_target_rect_mm(source_region)
    )
    cfg["target_size_mm"] = [target_width, target_height]
    cfg["target_origin_mm"] = [target_x, target_y]
    return cfg


def unknown_config_for_source(
    source_region: str,
    pattern_mode: bool,
) -> dict[str, Any]:
    cfg = deepcopy(SOLVER_CONFIG["unknown"])
    cfg["use_taught_layout"] = False
    cfg["target_orientation"] = "portrait" if pattern_mode else "landscape"

    if source_region == "upper":
        cfg["target_zone_mm"] = [0.0, 148.5, 210.0, 297.0]
    else:
        cfg["target_zone_mm"] = [0.0, 0.0, 210.0, 148.5]

    return cfg


def estimate_pattern_information(
    calibrated_region: np.ndarray,
    pieces: list[DetectedPiece],
    observations: list[PieceObservation],
) -> dict[str, Any]:
    """判断碎片内部是否有可用花纹；同时调用压缩包扑克牌信息识别。"""

    gray = cv2.cvtColor(calibrated_region, cv2.COLOR_BGR2GRAY)
    per_piece: list[dict[str, Any]] = []

    for piece in pieces:
        mask = np.zeros(gray.shape, dtype=np.uint8)
        cv2.drawContours(mask, [piece.contour], -1, 255, cv2.FILLED)
        erosion = max(2, int(round(1.0 * PIXELS_PER_MM)))
        kernel = np.ones((erosion * 2 + 1, erosion * 2 + 1), np.uint8)
        interior = cv2.erode(mask, kernel, iterations=1)
        values = gray[interior > 0]

        if values.size < 50:
            std_gray = 0.0
            edge_ratio = 0.0
        else:
            std_gray = float(np.std(values))
            edges = cv2.Canny(gray, 45, 135)
            edge_ratio = float(np.count_nonzero(edges[interior > 0])) / float(
                max(1, np.count_nonzero(interior))
            )

        visible = bool(
            std_gray >= PATTERN_STD_THRESHOLD
            or edge_ratio >= PATTERN_EDGE_RATIO_THRESHOLD
        )
        per_piece.append(
            {
                "piece_id": piece.piece_id,
                "std_gray": round(std_gray, 3),
                "edge_ratio": round(edge_ratio, 5),
                "pattern_visible": visible,
            }
        )

    try:
        card_info = recognize_card_marks(
            calibrated_region,
            observations,
            PIXELS_PER_MM,
            deepcopy(SOLVER_CONFIG["unknown"]),
        )
    except Exception as error:
        card_info = {"recognition_error": str(error)}

    visible_count = sum(1 for item in per_piece if item["pattern_visible"])
    card_visible = int(card_info.get("pattern_visible_pieces", 0) or 0)
    rank_detected = bool(card_info.get("rank_detected", False))
    is_pattern = bool(visible_count > 0 or card_visible > 0 or rank_detected)

    return {
        "is_pattern": is_pattern,
        "visible_piece_count": visible_count,
        "piece_count": len(pieces),
        "per_piece": per_piece,
        "card_recognition": card_info,
    }


def _make_result(
    mode: str,
    source_region: str,
    plan: list[dict[str, Any]],
    solver_info: dict[str, Any],
    pattern_info: dict[str, Any],
    started: float,
) -> ReconstructionResult:
    return ReconstructionResult(
        mode=mode,
        source_region=source_region,
        plan=plan,
        solver_info=solver_info,
        pattern_info=pattern_info,
        elapsed_ms=(time.perf_counter() - started) * 1000.0,
    )


def solve_fixed_reconstruction(
    pieces: list[DetectedPiece],
    calibrated_region: np.ndarray,
    strict_auto: bool,
) -> ReconstructionResult:
    started = time.perf_counter()
    if len(pieces) != 4:
        raise SolveError(f"固定四片模式要求4片，当前识别到{len(pieces)}片")

    observations = pieces_to_observations(pieces)
    source_region = infer_source_region(pieces)
    pattern_info = estimate_pattern_information(
        calibrated_region, pieces, observations
    )
    fixed_cfg = fixed_config_for_source(source_region)
    plan, solver_info = solve_fixed(
        observations,
        fixed_cfg,
    )

    target_x, target_y = map(float, fixed_cfg["target_origin_mm"])
    target_width, target_height = map(float, fixed_cfg["target_size_mm"])
    solver_info["fixed_target_rect_mm"] = [
        target_x, target_y, target_width, target_height
    ]
    solver_info["calibrated_a4_camera_area_px"] = CALIBRATED_CAMERA_AREA_PX
    solver_info["calibrated_warp_area_px"] = CALIBRATED_REGION_AREA_PX
    solver_info["fixed_target_area_ratio_to_a4"] = FIRST_TARGET_AREA_RATIO
    solver_info["fixed_target_area_px"] = FIRST_TARGET_AREA_PX
    solver_info["fixed_target_size_px"] = [
        FIRST_TARGET_WIDTH_PX,
        FIRST_TARGET_HEIGHT_PX,
    ]
    solver_info["fixed_target_ratio_to_a4"] = [
        target_width / A4_WIDTH_MM,
        target_height / A4_HEIGHT_MM,
    ]

    maximum_error = float(solver_info.get("max_match_error_mm", math.inf))
    assignment_cost = float(solver_info.get("assignment_cost", math.inf))
    observed_total_area = float(sum(item.area_mm2 for item in observations))
    fixed_target_area = target_width * target_height
    total_area_ratio = observed_total_area / max(fixed_target_area, 1e-9)
    solver_info["observed_total_area_ratio"] = round(total_area_ratio, 5)

    if strict_auto and (
        maximum_error > FIXED_AUTO_ACCEPT_ERROR_MM
        or not 0.88 <= total_area_ratio <= 1.12
        or assignment_cost > 20.0
    ):
        raise SolveError(
            "四片数量满足，但未通过固定模板严格检查："
            f"最大匹配误差={maximum_error:.2f} mm，"
            f"总面积比例={total_area_ratio:.3f}，"
            f"分配代价={assignment_cost:.2f}"
        )

    return _make_result(
        "fixed", source_region, plan, solver_info, pattern_info, started
    )


def solve_white_reconstruction(
    pieces: list[DetectedPiece],
    calibrated_region: np.ndarray,
) -> ReconstructionResult:
    started = time.perf_counter()
    observations = pieces_to_observations(pieces)
    source_region = infer_source_region(pieces)
    pattern_info = estimate_pattern_information(
        calibrated_region, pieces, observations
    )
    cfg = unknown_config_for_source(source_region, pattern_mode=False)
    plan, solver_info = solve_unknown(
        observations,
        cfg,
        calibrated_region,
        PIXELS_PER_MM,
        use_texture=False,
    )
    if not solver_info.get("solution_accepted", False):
        raise SolveError(
            str(solver_info.get("solve_error", "纯色自主拼接结果未通过验收"))
        )
    return _make_result(
        "unknown-white", source_region, plan, solver_info, pattern_info, started
    )


def solve_pattern_reconstruction(
    pieces: list[DetectedPiece],
    calibrated_region: np.ndarray,
) -> ReconstructionResult:
    """先走压缩包扑克牌恢复，失败后走通用轮廓+纹理自主恢复。"""

    started = time.perf_counter()
    observations = pieces_to_observations(pieces)
    source_region = infer_source_region(pieces)
    pattern_info = estimate_pattern_information(
        calibrated_region, pieces, observations
    )
    cfg = unknown_config_for_source(source_region, pattern_mode=True)
    card_error: Optional[str] = None
    card_attempt: Optional[dict[str, Any]] = None

    if 2 <= len(observations) <= 4:
        try:
            card_plan, card_solver = solve_card(
                observations,
                cfg,
                calibrated_region,
                PIXELS_PER_MM,
            )
            card_attempt = card_solver
            if card_solver.get("solution_accepted", False):
                return _make_result(
                    "unknown-pattern-card",
                    source_region,
                    card_plan,
                    card_solver,
                    pattern_info,
                    started,
                )
            card_error = str(
                card_solver.get("solve_error", "扑克牌矩形验收未通过")
            )
        except SolveError as error:
            card_error = str(error)

    # 非标准扑克牌花纹，或扑克牌专用恢复失败时，保留纹理连续性评分，
    # 使用压缩包通用自主拼接算法继续恢复。
    generic_cfg = unknown_config_for_source(source_region, pattern_mode=False)
    plan, solver_info = solve_unknown(
        observations,
        generic_cfg,
        calibrated_region,
        PIXELS_PER_MM,
        use_texture=True,
    )
    if card_error is not None:
        solver_info["card_solver_fallback_reason"] = card_error
    if card_attempt is not None:
        solver_info["card_solver_attempt"] = card_attempt
    if not solver_info.get("solution_accepted", False):
        raise SolveError(
            str(solver_info.get("solve_error", "花纹自主拼接结果未通过验收"))
        )
    return _make_result(
        "unknown-pattern", source_region, plan, solver_info, pattern_info, started
    )


def reconstruct_rectangle(
    pieces: list[DetectedPiece],
    calibrated_region: np.ndarray,
    requested_mode: str = "auto",
) -> ReconstructionResult:
    """统一恢复入口：auto / fixed / white / pattern。"""

    if not MIN_RECONSTRUCTION_PIECES <= len(pieces) <= MAX_RECONSTRUCTION_PIECES:
        raise SolveError(
            "矩形恢复只支持1～4片，"
            f"当前识别到{len(pieces)}片；请先检查识别轮廓"
        )

    if requested_mode == "fixed":
        return solve_fixed_reconstruction(
            pieces, calibrated_region, strict_auto=False
        )
    if requested_mode == "white":
        return solve_white_reconstruction(pieces, calibrated_region)
    if requested_mode == "pattern":
        return solve_pattern_reconstruction(pieces, calibrated_region)
    if requested_mode != "auto":
        raise ValueError(f"不支持的恢复模式：{requested_mode}")

    fixed_error: Optional[str] = None
    if len(pieces) == 4:
        try:
            return solve_fixed_reconstruction(
                pieces, calibrated_region, strict_auto=True
            )
        except SolveError as error:
            fixed_error = str(error)

    observations = pieces_to_observations(pieces)
    pattern_info = estimate_pattern_information(
        calibrated_region, pieces, observations
    )
    preferred = "pattern" if pattern_info["is_pattern"] else "white"
    fallback = "white" if preferred == "pattern" else "pattern"
    errors: list[str] = []
    if fixed_error:
        errors.append(f"固定四片：{fixed_error}")

    for mode in (preferred, fallback):
        try:
            if mode == "pattern":
                result = solve_pattern_reconstruction(
                    pieces, calibrated_region
                )
            else:
                result = solve_white_reconstruction(
                    pieces, calibrated_region
                )
            result.solver_info["auto_preferred_mode"] = preferred
            if errors:
                result.solver_info["auto_previous_failures"] = errors
            return result
        except SolveError as error:
            errors.append(f"{mode}：{error}")

    raise SolveError("；".join(errors))


def solver_mm_to_output_px(point_mm: list[float] | np.ndarray) -> tuple[int, int]:
    """求解器毫米坐标 -> 以标定框右下角为原点的原图像素坐标。"""
    point_px = a4_mm_to_warp_px(np.asarray(point_mm, dtype=np.float64))
    u_image_px = float(point_px[0])
    v_image_px = float(point_px[1])
    origin_u, origin_v = CALIBRATION_ORIGIN_PX
    x_output_px = int(round(float(origin_v) - v_image_px))
    y_output_px = int(round(float(origin_u) - u_image_px))
    return x_output_px, y_output_px


def solver_mm_to_warp_px(points_mm: np.ndarray) -> np.ndarray:
    """兼容旧命名：返回原始摄像头像素坐标，不返回透视平面坐标。"""
    return a4_mm_to_warp_px(points_mm)

def _final_output_overlay(
    reconstruction: Optional[ReconstructionResult],
) -> Optional[dict[str, Any]]:
    if reconstruction is None:
        return None
    solver_info = getattr(reconstruction, "solver_info", None)
    if not isinstance(solver_info, dict):
        return None
    overlay = solver_info.get("final_output_overlay")
    if not isinstance(overlay, dict):
        return None
    pieces = overlay.get("pieces")
    if not isinstance(pieces, list) or not pieces:
        return None
    return overlay


def _closest_display_polygon_points(
    first: np.ndarray,
    second: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """返回两个显示多边形边界的最近像素点，仅用于画间隙标尺。"""
    first = np.asarray(first, dtype=np.float64).reshape(-1, 2)
    second = np.asarray(second, dtype=np.float64).reshape(-1, 2)
    best_first = first[0].copy()
    best_second = second[0].copy()
    best_distance = float("inf")

    def point_to_segment(point, start, end):
        segment = end - start
        length_sq = float(segment @ segment)
        if length_sq <= 1e-12:
            closest = start
        else:
            ratio = float((point - start) @ segment) / length_sq
            closest = start + np.clip(ratio, 0.0, 1.0) * segment
        return closest, float(np.linalg.norm(point - closest))

    for point in first:
        for index in range(len(second)):
            closest, distance = point_to_segment(
                point, second[index], second[(index + 1) % len(second)]
            )
            if distance < best_distance:
                best_first = point.copy()
                best_second = closest.copy()
                best_distance = distance
    for point in second:
        for index in range(len(first)):
            closest, distance = point_to_segment(
                point, first[index], first[(index + 1) % len(first)]
            )
            if distance < best_distance:
                best_first = closest.copy()
                best_second = point.copy()
                best_distance = distance
    return best_first, best_second


def draw_reconstruction_on_original(
    result_image: np.ndarray,
    reconstruction: Optional[ReconstructionResult],
    warp_to_camera: np.ndarray,
    show_overlay: bool,
) -> np.ndarray:
    if reconstruction is None or not show_overlay:
        return result_image

    output = result_image.copy()
    all_target_points: list[np.ndarray] = []
    target_polygons_by_id: dict[int, np.ndarray] = {}
    final_overlay = _final_output_overlay(reconstruction)

    if final_overlay is not None:
        draw_items = final_overlay["pieces"]
    else:
        draw_items = reconstruction.plan

    for item in draw_items:
        polygon_mm = np.asarray(
            item["target_polygon_mm"], dtype=np.float64
        ).reshape(-1, 2)
        polygon_warp = solver_mm_to_warp_px(polygon_mm)
        polygon_camera = np.round(
            warp_points_to_camera(polygon_warp, warp_to_camera)
        ).astype(np.int32)
        all_target_points.append(polygon_camera)

        cv2.polylines(
            output,
            [polygon_camera],
            True,
            (0, 255, 0),
            3,
            cv2.LINE_AA,
        )

        place_warp = solver_mm_to_warp_px(
            np.asarray(item["place_mm"], dtype=np.float64)[None, :]
        )
        place_camera = warp_points_to_camera(
            place_warp, warp_to_camera
        )[0]
        place_point = (
            int(round(float(place_camera[0]))),
            int(round(float(place_camera[1]))),
        )
        cv2.drawMarker(
            output,
            place_point,
            (255, 0, 255),
            cv2.MARKER_TILTED_CROSS,
            24,
            3,
            cv2.LINE_AA,
        )

        piece_id = _piece_id_from_solver_id(item.get("piece_id", ""))
        target_polygons_by_id[piece_id] = polygon_camera
        rotate_output = float(item.get("rotation_deg", item.get("rotate_deg", 0.0)))
        cv2.putText(
            output,
            f"T{piece_id} R:{rotate_output:+.1f}",
            (place_point[0] + 8, place_point[1] - 8),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.60,
            (255, 0, 255),
            2,
            cv2.LINE_AA,
        )

    if final_overlay is not None:
        # 用青色标尺直接画出每一对原相邻碎片的实际边界间隙。
        for gap_record in final_overlay.get("adjacent_gaps_cm", []):
            try:
                first_id, second_id = map(int, gap_record["piece_ids"])
                actual_gap_cm = float(gap_record["actual_gap_cm"])
                first_polygon = target_polygons_by_id[first_id]
                second_polygon = target_polygons_by_id[second_id]
            except (KeyError, TypeError, ValueError):
                continue
            first_point, second_point = _closest_display_polygon_points(
                first_polygon, second_polygon
            )
            first_pixel = tuple(np.round(first_point).astype(int))
            second_pixel = tuple(np.round(second_point).astype(int))
            cv2.line(
                output, first_pixel, second_pixel, (255, 255, 0), 2, cv2.LINE_AA
            )
            midpoint = np.round((first_point + second_point) * 0.5).astype(int)
            cv2.putText(
                output,
                f"{actual_gap_cm:.2f}cm",
                (int(midpoint[0]) + 4, int(midpoint[1]) - 4),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                (255, 255, 0),
                1,
                cv2.LINE_AA,
            )

        rectangle_mm = np.asarray(
            final_overlay.get("rectangle_mm", []), dtype=np.float64
        ).reshape(-1, 2)
        if len(rectangle_mm) == 4:
            rectangle_camera = np.round(
                warp_points_to_camera(
                    solver_mm_to_warp_px(rectangle_mm),
                    warp_to_camera,
                )
            ).astype(np.int32)
            cv2.polylines(
                output,
                [rectangle_camera],
                True,
                (255, 0, 0),
                3,
                cv2.LINE_AA,
            )
    elif (
        reconstruction.mode == "fixed"
        and "fixed_target_rect_mm" in reconstruction.solver_info
    ):
        # 没有统一输出回传时，保留原固定模式绘制作为兼容回退。
        x_mm, y_mm, width_mm, height_mm = map(
            float, reconstruction.solver_info["fixed_target_rect_mm"]
        )
        fixed_rect_mm = np.array(
            [
                [x_mm, y_mm],
                [x_mm + width_mm, y_mm],
                [x_mm + width_mm, y_mm + height_mm],
                [x_mm, y_mm + height_mm],
            ],
            dtype=np.float64,
        )
        fixed_rect_camera = np.round(
            warp_points_to_camera(
                solver_mm_to_warp_px(fixed_rect_mm),
                warp_to_camera,
            )
        ).astype(np.int32)
        cv2.polylines(
            output,
            [fixed_rect_camera],
            True,
            (255, 0, 0),
            3,
            cv2.LINE_AA,
        )
    elif all_target_points:
        merged = np.vstack(all_target_points)
        rectangle = cv2.minAreaRect(merged.astype(np.float32))
        box = np.round(cv2.boxPoints(rectangle)).astype(np.int32)
        cv2.polylines(
            output,
            [box],
            True,
            (255, 0, 0),
            2,
            cv2.LINE_AA,
        )

    cv2.putText(
        output,
        f"Restore: {reconstruction.mode}",
        (20, 70),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.72,
        (0, 255, 0),
        2,
        cv2.LINE_AA,
    )
    if final_overlay is not None:
        target_gap_cm = float(final_overlay.get("target_gap_cm", 0.0))
        cv2.putText(
            output,
            f"FINAL gap: {target_gap_cm:.2f} cm",
            (20, 102),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.72,
            (0, 255, 0),
            2,
            cv2.LINE_AA,
        )
    return output


def print_reconstruction_result(
    reconstruction: Optional[ReconstructionResult],
) -> None:
    if reconstruction is None:
        print("当前没有矩形恢复方案，请先按P/F/W/G")
        return

    print("\n矩形恢复方案：")
    print(f"  mode={reconstruction.mode}")
    print(f"  source_region={reconstruction.source_region}")
    print(f"  solve_time={reconstruction.elapsed_ms:.1f} ms")
    print(
        "  quality="
        f"{reconstruction.solver_info.get('solution_quality', 'unknown')}"
    )
    if reconstruction.mode == "fixed":
        print(
            "  A4面积比例缩放="
            f"{float(reconstruction.solver_info.get('fixed_target_area_ratio_to_a4', FIRST_TARGET_AREA_RATIO)):.8f}, "
            "目标像素面积="
            f"{float(reconstruction.solver_info.get('fixed_target_area_px', FIRST_TARGET_AREA_PX)):.1f}px²"
        )
        size_px = reconstruction.solver_info.get("fixed_target_size_px", [])
        if len(size_px) == 2:
            print(
                "  第一问目标像素大小="
                f"{float(size_px[0]):.1f}×{float(size_px[1]):.1f}px"
            )

    if "max_match_error_mm" in reconstruction.solver_info:
        print(
            "  max_match_error_mm="
            f"{float(reconstruction.solver_info['max_match_error_mm']):.3f}"
        )
    if "fill_ratio" in reconstruction.solver_info:
        print(
            "  fill_ratio="
            f"{float(reconstruction.solver_info['fill_ratio']):.4f}"
        )
    if "fixed_target_rect_mm" in reconstruction.solver_info:
        rect = reconstruction.solver_info["fixed_target_rect_mm"]
        size_px = reconstruction.solver_info.get("fixed_target_size_px", [])
        print(
            "  第一问固定目标矩形："
            f"{float(rect[2]):.1f}mm×{float(rect[3]):.1f}mm，"
            f"标定平面约{float(size_px[0]):.1f}px×{float(size_px[1]):.1f}px"
        )

    final_overlay = _final_output_overlay(reconstruction)
    if final_overlay is not None:
        gap_cm = float(final_overlay.get("target_gap_cm", 0.0))
        print(
            "  最终输出：画面叠加、D键、piece_plan.json和STM32使用同一方案"
        )
        print(f"  最终相邻碎片边界目标间隙={gap_cm:.2f} cm")
        adjacent_records = final_overlay.get("adjacent_gaps_cm", [])
        if adjacent_records:
            actual_text = ", ".join(
                f"ID{int(record['piece_ids'][0])}-ID{int(record['piece_ids'][1])}"
                f"={float(record['actual_gap_cm']):.3f} cm"
                for record in adjacent_records
            )
            print(f"  最终相邻碎片边界实测间隙：{actual_text}")
        print("  位置基准：初始位置和目标位置均为碎片面积中心")
        print("  输出坐标：右下角原点，x向上、y向左，单位cm")
        for item in sorted(
            final_overlay["pieces"],
            key=lambda value: int(value.get("piece_id", -1)),
        ):
            piece_id = int(item.get("piece_id", -1))
            start_cm = np.asarray(
                item["start_center_robot_cm"], dtype=np.float64
            )
            target_cm = np.asarray(
                item["target_center_robot_cm"], dtype=np.float64
            )
            rotate_output = float(item.get("rotation_deg", 0.0))
            print(
                f"  ID={piece_id}: "
                f"初始面积中心=({start_cm[0]:.3f}, {start_cm[1]:.3f}) cm, "
                f"目标面积中心=({target_cm[0]:.3f}, {target_cm[1]:.3f}) cm, "
                f"旋转={rotate_output:+.3f}°"
            )

        rectangle_cm = np.asarray(
            final_overlay.get("rectangle_vertices_robot_cm", []),
            dtype=np.float64,
        ).reshape(-1, 2)
        if len(rectangle_cm) == 4:
            rectangle_center = rectangle_cm.mean(axis=0)
            side_lengths = sorted(
                float(
                    np.linalg.norm(
                        rectangle_cm[(index + 1) % 4] - rectangle_cm[index]
                    )
                )
                for index in range(4)
            )
            print(
                "  最终大矩形："
                f"中心=({rectangle_center[0]:.3f}, "
                f"{rectangle_center[1]:.3f}) cm, "
                f"短边={side_lengths[0]:.3f} cm, "
                f"长边={side_lengths[-1]:.3f} cm"
            )
        return

    print("  位置基准：初始位置和目标位置均为碎片面积中心")
    print("  输出坐标：右下角原点，x向上、y向左，旋转逆时针为负、顺时针为正")
    for item in sorted(
        reconstruction.plan,
        key=lambda value: _piece_id_from_solver_id(value.get("piece_id", "")),
    ):
        piece_id = _piece_id_from_solver_id(item.get("piece_id", ""))
        initial_px = solver_mm_to_output_px(item["pick_mm"])
        target_px = solver_mm_to_output_px(item["place_mm"])
        rotate_output = float(item.get("rotate_deg", 0.0))
        print(
            f"  ID={piece_id}: "
            f"初始面积中心=({initial_px[0]}, {initial_px[1]}), "
            f"目标面积中心=({target_px[0]}, {target_px[1]}), "
            f"旋转={rotate_output:+.3f}°"
        )


# ============================================================
# 坐标反投影与原图绘制
# ============================================================

def warp_points_to_camera(
    points: np.ndarray,
    warp_to_camera: np.ndarray,
) -> np.ndarray:
    """兼容旧绘图接口：输入本身已经是原始摄像头像素，直接返回。"""
    _ = warp_to_camera
    return np.asarray(points, dtype=np.float32).reshape(-1, 2).copy()

def draw_results_on_original(
    frame: np.ndarray,
    corners: np.ndarray,
    pieces: list[DetectedPiece],
    warp_to_camera: np.ndarray,
    area_display_mode: int,
) -> np.ndarray:
    """
    所有标定边框和识别结果都绘制在原始摄像头画面上。
    """
    result = frame.copy()

    # 青色：标定范围。
    cv2.polylines(
        result,
        [np.round(corners).astype(np.int32)],
        True,
        (255, 255, 0),
        2,
        cv2.LINE_AA,
    )

    for piece in pieces:
        # 使用拟合后的多边形，不使用带噪声的原始轮廓，确保黄色边是直线。
        polygon_camera = warp_points_to_camera(
            piece.polygon,
            warp_to_camera,
        )
        polygon_camera_int = np.round(
            polygon_camera
        ).astype(np.int32)

        cv2.polylines(
            result,
            [polygon_camera_int],
            True,
            (0, 255, 255),
            3,
            cv2.LINE_AA,
        )

        center_camera = warp_points_to_camera(
            np.array(
                [[[piece.center_x_image, piece.center_y_image]]],
                dtype=np.float32,
            ),
            warp_to_camera,
        )[0]

        center_camera_int = (
            int(round(float(center_camera[0]))),
            int(round(float(center_camera[1]))),
        )

        # 红色面积中心。
        cv2.circle(
            result,
            center_camera_int,
            7,
            (0, 0, 255),
            -1,
        )
        cv2.drawMarker(
            result,
            center_camera_int,
            (0, 0, 255),
            cv2.MARKER_CROSS,
            22,
            2,
        )

        # 画面只显示ID，坐标通过D键在控制台输出。
        cv2.putText(
            result,
            f"ID:{piece.piece_id}",
            (
                center_camera_int[0] + 12,
                center_camera_int[1] - 12,
            ),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (0, 255, 255),
            2,
            cv2.LINE_AA,
        )

    cv2.putText(
        result,
        f"Pieces: {len(pieces)}",
        (20, 35),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (0, 255, 255),
        2,
        cv2.LINE_AA,
    )

    # A键三段循环：
    # 0：不显示
    # 1：显示最小可识别面积对应的等面积正方形
    # 2：显示最大可识别面积对应的等面积正方形
    #
    # 面积本身无法唯一决定长宽，因此这里用“等面积正方形”
    # 直观展示面积大小，并将正方形从校正平面反投影到原始画面。
    if area_display_mode in (1, 2):
        if area_display_mode == 1:
            display_area_px = MIN_PIECE_AREA_PX
            box_color = (0, 255, 0)
            box_name = "MIN AREA"
        else:
            display_area_px = MAX_PIECE_AREA_PX
            box_color = (255, 0, 255)
            box_name = "MAX AREA"

        square_side_px = float(np.sqrt(display_area_px))

        # 将参考框放在标定区域的内部A4参考中心；仍使用原始像素坐标。
        center_x_warp, center_y_warp = a4_mm_to_warp_px(
            np.array([A4_WIDTH_MM / 2.0, A4_HEIGHT_MM / 2.0], dtype=np.float64)
        )
        half_side = square_side_px / 2.0

        reference_square_warp = np.array(
            [
                [center_x_warp - half_side, center_y_warp - half_side],
                [center_x_warp + half_side, center_y_warp - half_side],
                [center_x_warp + half_side, center_y_warp + half_side],
                [center_x_warp - half_side, center_y_warp + half_side],
            ],
            dtype=np.float32,
        )

        reference_square_camera = warp_points_to_camera(
            reference_square_warp,
            warp_to_camera,
        )
        reference_square_camera_int = np.round(
            reference_square_camera
        ).astype(np.int32)

        # 粗线框显示对应面积。
        cv2.polylines(
            result,
            [reference_square_camera_int],
            True,
            box_color,
            4,
            cv2.LINE_AA,
        )

        # 四个角加圆点，增强可见性。
        for point in reference_square_camera_int:
            cv2.circle(
                result,
                (int(point[0]), int(point[1])),
                6,
                box_color,
                -1,
                cv2.LINE_AA,
            )

        # 标签放在框的第一条边上方。
        label_anchor = reference_square_camera_int[0]
        label_x = max(10, int(label_anchor[0]))
        label_y = max(30, int(label_anchor[1]) - 12)

        cv2.putText(
            result,
            f"{box_name}: {display_area_px} px^2",
            (label_x, label_y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            box_color,
            2,
            cv2.LINE_AA,
        )

    return result


def print_results(pieces: list[DetectedPiece]) -> None:
    """只输出ID和面积中心；多边形顶点仅供内部求解，不向外输出。"""
    print("\n识别结果（右下角为原点，x向上，y向左）：")

    if not pieces:
        print("没有识别到有效碎片")
        return

    for piece in pieces:
        print(
            f"ID={piece.piece_id}, "
            f"面积中心=({piece.center_x}, {piece.center_y})"
        )


# ============================================================
# 主程序
# ============================================================

def open_camera(
    camera_index: int,
    *,
    platform_name: Optional[str] = None,
    capture_factory=None,
):
    """按平台选择摄像头后端；Windows 回退 DSHOW/MSMF/默认后端。"""
    platform_name = os.name if platform_name is None else platform_name
    capture_factory = (
        cv2.VideoCapture if capture_factory is None else capture_factory
    )
    if platform_name == "nt":
        for backend in (cv2.CAP_DSHOW, cv2.CAP_MSMF):
            camera = capture_factory(camera_index, backend)
            if camera.isOpened():
                if backend == cv2.CAP_DSHOW:
                    camera.set(
                        cv2.CAP_PROP_FOURCC,
                        cv2.VideoWriter_fourcc(*"MJPG"),
                    )
                    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                    camera.set(cv2.CAP_PROP_FPS, 30)
                return camera
            camera.release()
        return capture_factory(camera_index)

    camera = capture_factory(camera_index, cv2.CAP_V4L2)
    if camera.isOpened():
        camera.set(
            cv2.CAP_PROP_FOURCC,
            cv2.VideoWriter_fourcc(*"MJPG"),
        )
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        camera.set(cv2.CAP_PROP_FPS, 30)
        camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return camera


def main(
    *,
    camera_index: int = CAMERA_INDEX,
    solver_mode: str = "auto",
    solution_callback: Optional[
        Callable[[ReconstructionResult], bool | None]
    ] = None,
    auto_solve_delay_seconds: float | None = None,
    auto_solve_retry_seconds: float = 1.0,
    monotonic_fn: Callable[[], float] = time.monotonic,
) -> None:
    """运行识别会话，并把每次成功恢复交给统一规划/串口链路。"""
    if solver_mode not in {"auto", "fixed", "white", "pattern"}:
        raise ValueError(f"不支持的恢复模式：{solver_mode}")
    camera = open_camera(camera_index)

    if not camera.isOpened():
        raise RuntimeError(
            f"无法打开摄像头，camera_index={camera_index}"
        )


    cv2.namedWindow(MAIN_WINDOW_NAME, cv2.WINDOW_NORMAL)

    corners = load_corners()
    if corners is not None:
        try:
            update_runtime_geometry_from_corners(corners)
        except ValueError as error:
            print(f"已保存的A4标定无效：{error}")
            corners = None

    latest_pieces: list[DetectedPiece] = []
    latest_result: Optional[np.ndarray] = None
    latest_calibrated_region: Optional[np.ndarray] = None
    latest_reconstruction: Optional[ReconstructionResult] = None
    latest_warp_to_camera: Optional[np.ndarray] = None
    show_target_overlay = True
    auto_solve = (
        AutoSolveController(
            started_at=monotonic_fn(),
            initial_delay_seconds=auto_solve_delay_seconds,
            retry_interval_seconds=auto_solve_retry_seconds,
        )
        if auto_solve_delay_seconds is not None
        else None
    )
    coordinate_calibration = CoordinateCalibrationController()

    # A键三段循环状态：
    # 0=不显示，1=最小面积框，2=最大面积框。
    area_display_mode = 0

    print("按键说明：")
    print("C：重新标定4个角点")
    print("P：自动判断固定四片 / 纯色 / 花纹并恢复矩形")
    print("F：强制固定四片恢复")
    print("W：强制自主纯色恢复")
    print("G：强制自主花纹/扑克牌恢复")
    print("T：显示/隐藏目标位置叠加")
    print("D：输出识别结果和最新恢复方案")
    print("A：循环显示最小面积框 / 最大面积框 / 不显示")
    print("S：保存原始画面叠加结果")
    print("Q或ESC：退出")
    print(
        "输出坐标系：使用摄像头原始像素；标定框右下角为原点，"
        "x为图像绝对向上，y为图像绝对向左；不做透视或缩放"
    )
    if corners is not None:
        print_runtime_geometry()
    else:
        print("尚未标定A4；按C后将按A4面积比例自动生成坐标尺度")

    while True:
        success, frame = camera.read()

        if not success:
            print("摄像头画面读取失败")
            break

        if corners is None:
            display = frame.copy()
            cv2.putText(
                display,
                "Press C to calibrate 4 corners",
                (30, 50),
                cv2.FONT_HERSHEY_SIMPLEX,
                1.0,
                (0, 0, 255),
                2,
                cv2.LINE_AA,
            )
            latest_pieces = []
            latest_calibrated_region = None
            latest_warp_to_camera = None
            latest_result = display

        else:
            # 不做透视校正：直接在原始摄像头画面中识别。
            # create_piece_mask会把标定四边形外部全部清零。
            warp_to_camera = np.eye(3, dtype=np.float32)
            calibrated_region = frame.copy()

            pieces, _mask = detect_pieces(calibrated_region)

            display = draw_results_on_original(
                frame,
                corners,
                pieces,
                warp_to_camera,
                area_display_mode,
            )

            display = draw_reconstruction_on_original(
                display,
                latest_reconstruction,
                warp_to_camera,
                show_target_overlay,
            )

            display = draw_coordinate_calibration_preview(
                display,
                coordinate_calibration,
                pieces,
            )

            latest_pieces = pieces
            latest_calibrated_region = calibrated_region.copy()
            latest_warp_to_camera = warp_to_camera
            latest_result = display

        # 始终只显示原始摄像头窗口，不显示校正图或Mask窗口。
        cv2.imshow(MAIN_WINDOW_NAME, latest_result)

        key = cv2.waitKey(20) & 0xFF
        now = monotonic_fn()
        auto_triggered = auto_solve_is_due(
            auto_solve,
            coordinate_calibration,
            now,
        )

        if key in (ord("q"), ord("Q"), 27):
            break

        if handle_coordinate_calibration_key(
            coordinate_calibration,
            latest_pieces,
            key,
        ):
            continue

        if key in (ord("c"), ord("C")):
            try:
                corners = select_calibration_corners(frame)
                update_runtime_geometry_from_corners(corners)
                save_corners(corners)
                coordinate_calibration.start(solver_mode=solver_mode)
                latest_reconstruction = None
                latest_pieces = []
                latest_calibrated_region = None
                print("标定完成：仅更新识别掩膜、面积阈值和右下角坐标原点；旧恢复方案已清空")
                origin_u, origin_v = CALIBRATION_ORIGIN_PX
                print(
                    f"新坐标原点（原图像素）=(u={origin_u:.1f}, v={origin_v:.1f})，"
                    "x绝对向上，y绝对向左"
                )
                print_runtime_geometry()
            except (RuntimeError, ValueError) as error:
                print(error)

        elif auto_triggered or key in (ord("p"), ord("P"), ord("f"), ord("F"), ord("w"), ord("W"), ord("g"), ord("G")):
            if latest_calibrated_region is None or not latest_pieces:
                print("无法恢复：当前没有有效标定画面或碎片")
                if auto_triggered:
                    auto_solve.record_attempt(now=now, succeeded=False)
                continue

            if auto_triggered:
                requested_mode = solver_mode
                print("自动触发矩形恢复。")
            elif key in (ord("f"), ord("F")):
                requested_mode = "fixed"
            elif key in (ord("w"), ord("W")):
                requested_mode = "white"
            elif key in (ord("g"), ord("G")):
                requested_mode = "pattern"
            else:
                requested_mode = solver_mode

            try:
                print(
                    f"开始矩形恢复：requested_mode={requested_mode}, "
                    f"pieces={len(latest_pieces)}"
                )
                latest_reconstruction = reconstruct_rectangle(
                    latest_pieces,
                    latest_calibrated_region,
                    requested_mode=requested_mode,
                )
                print("矩形恢复成功")
                delivery_succeeded = True
                if solution_callback is not None:
                    delivery_succeeded = (
                        solution_callback(latest_reconstruction) is not False
                    )
                # 回调会把比例修正、间隙处理后的最终方案挂回
                # latest_reconstruction；因此这里最后再输出，保证终端、
                # 画面、JSON 和 STM32 的目标坐标完全一致。
                print_reconstruction_result(latest_reconstruction)
                if auto_solve is not None:
                    auto_solve.record_attempt(
                        now=now,
                        succeeded=delivery_succeeded,
                    )
                    if delivery_succeeded:
                        print("识别和交付成功，自动重试已停止。")
                    else:
                        print("交付未成功，稍后自动重试。")
            except (SolveError, ValueError) as error:
                latest_reconstruction = None
                print(f"矩形恢复失败：{error}")
                if auto_solve is not None:
                    auto_solve.record_attempt(now=now, succeeded=False)

        elif key in (ord("t"), ord("T")):
            show_target_overlay = not show_target_overlay
            print(
                "目标位置叠加："
                + ("显示" if show_target_overlay else "隐藏")
            )

        elif key in (ord("d"), ord("D")):
            print_results(latest_pieces)
            print_reconstruction_result(latest_reconstruction)

        elif key in (ord("a"), ord("A")):
            # 0 -> 1 -> 2 -> 0
            area_display_mode = (area_display_mode + 1) % 3

            if area_display_mode == 1:
                print(
                    "当前显示：最小可识别面积框，"
                    f"面积={MIN_PIECE_AREA_PX} px²，"
                    f"等面积正方形边长约={np.sqrt(MIN_PIECE_AREA_PX):.1f} px"
                )
            elif area_display_mode == 2:
                print(
                    "当前显示：最大可识别面积框，"
                    f"面积={MAX_PIECE_AREA_PX} px²，"
                    f"等面积正方形边长约={np.sqrt(MAX_PIECE_AREA_PX):.1f} px"
                )
            else:
                print("当前显示：关闭面积参考框")

        elif key in (ord("s"), ord("S")):
            if latest_result is not None:
                output_path = "piece_detection_result.png"
                cv2.imwrite(output_path, latest_result)
                print(f"识别结果已保存：{output_path}")

    camera.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
