#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
E题拼图装置：标定区域内凸多边形碎片及顶点识别

功能：
1. 按 C 在原始摄像头窗口中重新点击4个标定角点
2. 对标定出的整个区域进行碎片识别，不再只检测A4纸上半部分
3. 识别3～5条直边组成的凸多边形碎片
4. ID按碎片面积从小到大排列
5. 在原始摄像头画面上显示：
   - 青色边框：标定区域
   - 黄色直线轮廓：碎片拟合边缘
   - 红色圆点/十字：碎片面积中心
   - 黄色文字：碎片ID
6. 按 D 输出：
   - ID
   - 面积中心的标定图像像素坐标
   - 多边形全部顶点坐标

输出坐标说明：
    center_x、center_y 是透视校正后的标定区域像素坐标。
    坐标原点位于标定区域左下角：
        x轴向右为正方向
        y轴向上为正方向
    范围约为：
        x: 0 ～ WARP_WIDTH-1
        y: 0 ～ WARP_HEIGHT-1

    OpenCV内部仍使用左上角原点进行图像处理；仅在输出时转换为
    左下角原点坐标，避免影响轮廓绘制和透视反投影。

按键：
    C：重新标定4个角点
    D：输出当前识别结果
    A：循环显示最小面积框 / 最大面积框 / 不显示
    S：保存当前原始画面叠加结果
    Q / ESC：退出

依赖：
    pip install opencv-python numpy
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import cv2
import numpy as np

from .observations import PieceObservation, pixel_piece_to_observation


# ============================================================
# 参数
# ============================================================

CAMERA_INDEX = 1
MAIN_WINDOW_NAME = "Camera"

# 透视校正后的标定区域大小。
# 若标定对象是纵向A4纸，840:1188约等于210:297。
WARP_WIDTH = 840
WARP_HEIGHT = 1188

# ============================================================
# 按题目图2尺寸比例自动计算面积过滤范围
# ============================================================
# 标定区域必须对应完整纵向A4纸。即使相机里A4纸大小变化，
# 透视校正后都会映射到 WARP_WIDTH × WARP_HEIGHT，
# 因此用“碎片实际面积 / A4纸实际面积”的比例换算像素面积。
A4_WIDTH_CM = 21.0
A4_HEIGHT_CM = 29.7
A4_AREA_CM2 = A4_WIDTH_CM * A4_HEIGHT_CM

# 题目图2四块自备碎片的理论面积分别为：
# 4.8、10.8、20.4、24.0 cm²。
SELF_PIECE_MIN_AREA_CM2 = 4.8
SELF_PIECE_MAX_AREA_CM2 = 24.0

CALIBRATED_REGION_AREA_PX = WARP_WIDTH * WARP_HEIGHT

SELF_PIECE_MIN_AREA_RATIO = (
    SELF_PIECE_MIN_AREA_CM2 / A4_AREA_CM2
)
SELF_PIECE_MAX_AREA_RATIO = (
    SELF_PIECE_MAX_AREA_CM2 / A4_AREA_CM2
)

# 没有分割误差时的理论像素面积：840×1188时为7680～38400 px²。
THEORETICAL_MIN_PIECE_AREA_PX = int(round(
    CALIBRATED_REGION_AREA_PX * SELF_PIECE_MIN_AREA_RATIO
))
THEORETICAL_MAX_PIECE_AREA_PX = int(round(
    CALIBRATED_REGION_AREA_PX * SELF_PIECE_MAX_AREA_RATIO
))

# 给阈值、阴影、反光和轮廓拟合留容差。
# 最小面积向下放宽25%，最大面积向上放宽30%。
MIN_AREA_TOLERANCE_FACTOR = 0.75
MAX_AREA_TOLERANCE_FACTOR = 1.30

MIN_PIECE_AREA_PX = int(round(
    THEORETICAL_MIN_PIECE_AREA_PX * MIN_AREA_TOLERANCE_FACTOR
))
MAX_PIECE_AREA_PX = int(round(
    THEORETICAL_MAX_PIECE_AREA_PX * MAX_AREA_TOLERANCE_FACTOR
))

# 只识别3～5条直边的凸多边形。
MIN_SIDES = 3
MAX_SIDES = 5

# 多边形拟合基础系数。
# 如果实际轮廓顶点偏多，可适当增大；丢角时适当减小。
POLYGON_EPSILON_RATIO = 0.015

# 过滤中间分界线、细长反光等目标。
# 旋转外接矩形的短边小于此值时不认为是碎片。
MIN_PIECE_SHORT_SIDE_PX = 24.0

# 标定点保存文件。
CALIBRATION_FILE = Path(__file__).resolve().parents[1] / "a4_corners.json"


class CameraError(RuntimeError):
    """真实摄像头采集失败。"""


class CameraOpenError(CameraError):
    """指定摄像头设备无法打开。"""


@dataclass(frozen=True)
class CameraConfig:
    """一次真实摄像头采集使用的可调参数。"""

    index: int = CAMERA_INDEX
    width: int = 1920
    height: int = 1080
    warp_width: int = WARP_WIDTH
    warp_height: int = WARP_HEIGHT
    calibration_path: Path = CALIBRATION_FILE

    def __post_init__(self) -> None:
        if self.index < 0:
            raise ValueError("摄像头索引不能为负数")
        if min(self.width, self.height, self.warp_width, self.warp_height) <= 0:
            raise ValueError("摄像头和标定图像尺寸必须为正数")


# ============================================================
# 数据结构
# ============================================================

@dataclass
class DetectedPiece:
    piece_id: int
    # 对外输出坐标：标定区域左下角为原点，x向右，y向上。
    center_x: int
    center_y: int
    # OpenCV内部坐标：标定区域左上角为原点，y向下，仅用于绘图反投影。
    center_y_image: int
    area_px: float
    # 对外输出顶点：标定区域左下角为原点，x向右，y向上。
    # 顶点按逆时针排列，并从最靠左、再最靠下的顶点开始。
    vertices: list[tuple[int, int]]
    contour: np.ndarray
    polygon: np.ndarray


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


def save_calibration(path: Path, corners: np.ndarray) -> None:
    """保存四个有序 A4 角点。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"corners": corners.tolist()}
    path.write_text(
        json.dumps(data, indent=2),
        encoding="utf-8",
    )


def load_calibration(path: Path) -> Optional[np.ndarray]:
    """读取四个 A4 角点；文件无效时返回 None。"""
    path = Path(path)
    if not path.exists():
        return None

    try:
        data = json.loads(
            path.read_text(encoding="utf-8")
        )
        corners = np.asarray(data["corners"], dtype=np.float32)

        if corners.shape != (4, 2):
            return None

        return corners

    except (OSError, KeyError, ValueError, json.JSONDecodeError):
        return None


def save_corners(corners: np.ndarray) -> None:
    """兼容原 `pick.py` 的标定保存接口。"""
    save_calibration(CALIBRATION_FILE, corners)


def load_corners() -> Optional[np.ndarray]:
    """兼容原 `pick.py` 的标定读取接口。"""
    return load_calibration(CALIBRATION_FILE)


def build_perspective_matrices(
    corners: np.ndarray,
    warp_size: tuple[int, int] = (WARP_WIDTH, WARP_HEIGHT),
) -> tuple[np.ndarray, np.ndarray]:
    """
    返回：
        camera_to_warp：原始摄像头 -> 标定平面
        warp_to_camera：标定平面 -> 原始摄像头
    """
    warp_width, warp_height = warp_size
    destination = np.array(
        [
            [0, 0],
            [warp_width - 1, 0],
            [warp_width - 1, warp_height - 1],
            [0, warp_height - 1],
        ],
        dtype=np.float32,
    )

    camera_to_warp = cv2.getPerspectiveTransform(
        corners.astype(np.float32),
        destination,
    )

    warp_to_camera = cv2.getPerspectiveTransform(
        destination,
        corners.astype(np.float32),
    )

    return camera_to_warp, warp_to_camera


def perspective_correct(
    frame: np.ndarray,
    camera_to_warp: np.ndarray,
) -> np.ndarray:
    return cv2.warpPerspective(
        frame,
        camera_to_warp,
        (WARP_WIDTH, WARP_HEIGHT),
    )


# ============================================================
# 碎片分割
# ============================================================

def create_piece_mask(calibrated_region: np.ndarray) -> np.ndarray:
    """
    在黑色背景上分割白色或较亮的彩色碎片。
    使用HSV亮度通道，以提升对彩色碎片的兼容性。
    """
    hsv = cv2.cvtColor(calibrated_region, cv2.COLOR_BGR2HSV)
    value_channel = hsv[:, :, 2]

    blurred = cv2.GaussianBlur(value_channel, (5, 5), 0)

    threshold_value, mask = cv2.threshold(
        blurred,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU,
    )

    # 防止极暗画面下Otsu阈值过低，把黑纸噪声识别为碎片。
    if threshold_value < 30:
        _, mask = cv2.threshold(
            blurred,
            30,
            255,
            cv2.THRESH_BINARY,
        )

    # 去掉孤立噪声。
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

    # 连接碎片边缘上的小缺口。
    close_kernel = cv2.getStructuringElement(
        cv2.MORPH_ELLIPSE,
        (7, 7),
    )
    mask = cv2.morphologyEx(
        mask,
        cv2.MORPH_CLOSE,
        close_kernel,
        iterations=2,
    )

    return mask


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
    将OpenCV左上角图像坐标转换为左下角笛卡尔坐标。

    输出规则：
        1. 原点位于标定区域左下角
        2. x向右为正，y向上为正
        3. 顶点按逆时针排列
        4. 从x最小、x相同时y最小的顶点开始

    保留多边形原有相邻关系，不对顶点按坐标直接排序。
    """
    image_points = np.asarray(
        polygon,
        dtype=np.int32,
    ).reshape(-1, 2)

    output_points = [
        (
            int(point[0]),
            int((WARP_HEIGHT - 1) - point[1]),
        )
        for point in image_points
    ]

    if len(output_points) < 3:
        return output_points

    # 笛卡尔坐标下的有向面积：正值表示逆时针。
    signed_area_twice = 0.0
    for index, current in enumerate(output_points):
        next_point = output_points[(index + 1) % len(output_points)]
        signed_area_twice += (
            current[0] * next_point[1]
            - next_point[0] * current[1]
        )

    if signed_area_twice < 0:
        output_points.reverse()

    # 循环平移起点，不破坏逆时针相邻顺序。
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
    对整个标定区域进行碎片识别。
    """
    mask = create_piece_mask(calibrated_region)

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
        # OpenCV图像坐标以左上角为原点，y向下；
        # 对外输出改为标定区域左下角为原点，y向上。
        center_x_output = center_x_image
        center_y_output = (WARP_HEIGHT - 1) - center_y_image

        pieces.append(
            DetectedPiece(
                piece_id=index,
                center_x=center_x_output,
                center_y=center_y_output,
                center_y_image=center_y_image,
                area_px=candidate["area"],
                vertices=candidate["vertices"],
                contour=candidate["contour"],
                polygon=candidate["polygon"],
            )
        )

    return pieces, mask


# ============================================================
# 坐标反投影与原图绘制
# ============================================================

def warp_points_to_camera(
    points: np.ndarray,
    warp_to_camera: np.ndarray,
) -> np.ndarray:
    """
    把校正平面中的点映射回原始摄像头图像。

    输入可为(N, 1, 2)或(N, 2)。
    返回(N, 2)浮点坐标。
    """
    reshaped = np.asarray(points, dtype=np.float32).reshape(-1, 1, 2)
    mapped = cv2.perspectiveTransform(reshaped, warp_to_camera)
    return mapped.reshape(-1, 2)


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
                [[[piece.center_x, piece.center_y_image]]],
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

        # 将参考框放在标定平面中央。
        center_x_warp = WARP_WIDTH / 2.0
        center_y_warp = WARP_HEIGHT / 2.0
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
    """
    输出ID、左下角原点的面积中心坐标和多边形顶点坐标。
    """
    print("\n识别结果（左下角为原点，x向右，y向上）：")

    if not pieces:
        print("没有识别到有效碎片")
        return

    for piece in pieces:
        print(
            f"ID={piece.piece_id}, "
            f"center_x={piece.center_x}, "
            f"center_y={piece.center_y}"
        )

        vertices_text = ", ".join(
            f"P{index}=({x}, {y})"
            for index, (x, y) in enumerate(
                piece.vertices,
                start=1,
            )
        )

        print(f"  vertices=[{vertices_text}]")


# ============================================================
# 主流程可复用采集接口
# ============================================================

def _observations_from_detected(
    pieces: list[DetectedPiece],
    config: CameraConfig,
) -> list[PieceObservation]:
    """把内部 OpenCV 检测结果转换为统一的 A4 左下角厘米坐标。"""
    observations = []
    for piece in pieces:
        polygon_px = np.asarray(piece.polygon).reshape(-1, 2)
        observations.append(
            pixel_piece_to_observation(
                piece_id=piece.piece_id,
                center_px=(piece.center_x, piece.center_y_image),
                vertices_px=tuple(map(tuple, polygon_px.tolist())),
                area_px=piece.area_px,
                warp_size_px=(config.warp_width, config.warp_height),
                a4_size_cm=(A4_WIDTH_CM, A4_HEIGHT_CM),
            )
        )
    return observations


def _detect_observations_in_frame(
    frame: np.ndarray,
    corners: np.ndarray,
    config: CameraConfig,
) -> tuple[list[PieceObservation], np.ndarray]:
    """校正并检测一帧，同时返回原图上的可视化结果。"""
    camera_to_warp, warp_to_camera = build_perspective_matrices(
        corners,
        (config.warp_width, config.warp_height),
    )
    calibrated_region = cv2.warpPerspective(
        frame,
        camera_to_warp,
        (config.warp_width, config.warp_height),
    )
    pieces, _ = detect_pieces(calibrated_region)
    display = draw_results_on_original(
        frame,
        corners,
        pieces,
        warp_to_camera,
        area_display_mode=0,
    )
    return _observations_from_detected(pieces, config), display


def _open_camera(
    config: CameraConfig,
    capture_factory: Callable[..., object],
):
    """Windows 实机优先 DirectShow；测试工厂和其他平台走默认后端。"""
    if os.name == "nt" and capture_factory is cv2.VideoCapture:
        camera = capture_factory(config.index, cv2.CAP_DSHOW)
        if camera.isOpened():
            return camera
        camera.release()
    return capture_factory(config.index)


def capture_piece_observations(
    config: CameraConfig,
    *,
    capture_factory: Callable[..., object] = cv2.VideoCapture,
    detect_frame: Callable[
        [np.ndarray, np.ndarray, CameraConfig],
        tuple[list[PieceObservation], np.ndarray],
    ] = _detect_observations_in_frame,
    show_frame: Callable[[str, np.ndarray], None] | None = None,
    read_key: Callable[[], int] | None = None,
    select_corners_fn: Callable[[np.ndarray], np.ndarray] = select_calibration_corners,
    destroy_windows: Callable[[], None] = cv2.destroyAllWindows,
) -> list[PieceObservation] | None:
    """交互采集碎片；空格确认非空结果，Q/Escape 取消。"""
    camera = _open_camera(config, capture_factory)
    try:
        if not camera.isOpened():
            raise CameraOpenError(f"无法打开摄像头，index={config.index}")

        camera.set(cv2.CAP_PROP_FRAME_WIDTH, config.width)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, config.height)

        if show_frame is None:
            cv2.namedWindow(MAIN_WINDOW_NAME, cv2.WINDOW_NORMAL)
            show_frame = cv2.imshow
        if read_key is None:
            read_key = lambda: cv2.waitKey(20) & 0xFF

        corners = load_calibration(config.calibration_path)
        latest: list[PieceObservation] = []

        while True:
            success, frame = camera.read()
            if not success or frame is None:
                raise CameraError("摄像头画面读取失败")

            if corners is None:
                display = frame.copy()
                cv2.putText(
                    display,
                    "Press C to calibrate A4 corners",
                    (30, 50),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    1.0,
                    (0, 0, 255),
                    2,
                    cv2.LINE_AA,
                )
                latest = []
            else:
                latest, display = detect_frame(frame, corners, config)

            show_frame(MAIN_WINDOW_NAME, display)
            key = read_key() & 0xFF

            if key in (ord("q"), ord("Q"), 27):
                return None
            if key in (ord("c"), ord("C")):
                try:
                    new_corners = select_corners_fn(frame)
                except RuntimeError as exc:
                    if str(exc) != "已取消标定":
                        raise
                else:
                    corners = new_corners
                    save_calibration(config.calibration_path, corners)
            elif key == ord(" ") and latest:
                return latest
    finally:
        camera.release()
        destroy_windows()


# ============================================================
# 主程序
# ============================================================

def main() -> None:
    camera = cv2.VideoCapture(CAMERA_INDEX)

    if not camera.isOpened():
        raise RuntimeError(
            f"无法打开摄像头，CAMERA_INDEX={CAMERA_INDEX}"
        )

    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)

    cv2.namedWindow(MAIN_WINDOW_NAME, cv2.WINDOW_NORMAL)

    corners = load_corners()
    latest_pieces: list[DetectedPiece] = []
    latest_result: Optional[np.ndarray] = None

    # A键三段循环状态：
    # 0=不显示，1=最小面积框，2=最大面积框。
    area_display_mode = 0

    print("按键说明：")
    print("C：重新标定4个角点")
    print("D：输出ID、中心坐标和多边形顶点坐标")
    print("A：循环显示最小面积框 / 最大面积框 / 不显示")
    print("S：保存原始画面叠加结果")
    print("Q或ESC：退出")
    print(
        f"输出坐标系：标定平面 {WARP_WIDTH}x{WARP_HEIGHT}，"
        "原点位于标定区域左下角，x向右，y向上"
    )
    print(
        "题目图2自备碎片理论面积范围："
        f"{THEORETICAL_MIN_PIECE_AREA_PX}～"
        f"{THEORETICAL_MAX_PIECE_AREA_PX} px²"
    )
    print(
        "当前带容差的识别面积范围："
        f"{MIN_PIECE_AREA_PX}～{MAX_PIECE_AREA_PX} px²"
    )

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
            latest_result = display

        else:
            camera_to_warp, warp_to_camera = build_perspective_matrices(
                corners
            )

            calibrated_region = perspective_correct(
                frame,
                camera_to_warp,
            )

            # 对整个标定范围识别，不再截取上半部分。
            pieces, _mask = detect_pieces(calibrated_region)

            display = draw_results_on_original(
                frame,
                corners,
                pieces,
                warp_to_camera,
                area_display_mode,
            )

            latest_pieces = pieces
            latest_result = display

        # 始终只显示原始摄像头窗口，不显示校正图或Mask窗口。
        cv2.imshow(MAIN_WINDOW_NAME, latest_result)

        key = cv2.waitKey(20) & 0xFF

        if key in (ord("q"), ord("Q"), 27):
            break

        if key in (ord("c"), ord("C")):
            try:
                corners = select_calibration_corners(frame)
                save_corners(corners)
                print("标定完成，已保存4个角点")
            except RuntimeError as error:
                print(error)

        elif key in (ord("d"), ord("D")):
            print_results(latest_pieces)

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
