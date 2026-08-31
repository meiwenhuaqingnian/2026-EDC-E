"""
detector.py — 从俯拍图中自动检测 4 片散落碎片

输入
----
scene_rgb: (H, W, 3) uint8 俯拍图；内部下半区为目标区。
检测范围为内部上半区的散落碎片。
输出转换后，散落中心位于机械臂 `14.85 < x <= 29.7 cm` 区域。

输出
----
list[DetectedPiece]:
    polygon_world : Polygon  (cm, 4 个顶点的世界多边形)
    centroid      : (cx, cy) cm
    theta         : 旋转角, 弧度,  范围 [0, 2π)
    area_cm2      : 面积 (cm^2)

设计目标
--------
1. 不依赖真值 — 仅靠图像
2. 处理"白底"碎片 (题目 2-a, 2-b):  走"前景差异"分割
3. 简化假设:  场景背景相对纯净 (后续会加光照/噪声)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

import cv2
import numpy as np

from . import constants as C
from .coordinates import image_to_world_point, image_to_world_points
from .geometry import Polygon


@dataclass
class DetectedPiece:
    polygon: Polygon
    centroid: tuple[float, float]    # cm
    theta: float                     # 弧度
    area_cm2: float

    def __repr__(self) -> str:
        return (f"DetectedPiece(area={self.area_cm2:.2f}cm², "
                f"center=({self.centroid[0]:.2f},{self.centroid[1]:.2f})cm, "
                f"θ={math.degrees(self.theta):.1f}°)")


# ===========================================================================
# 1. 背景估计 + 前景分割
# ===========================================================================
def _estimate_background(rgb: np.ndarray) -> np.ndarray:
    """
    用输入 ROI 四角和外缘的像素中位值估计背景色。
    """
    H, W = rgb.shape[:2]
    pad = int(0.8 * C.PX_PER_CM)
    # 输入 ROI 的上下左右外缘
    half = H // 2
    top = rgb[:pad]
    bottom = rgb[half - pad: half]
    left = rgb[:half, :pad]
    right = rgb[:half, -pad:]
    samples = np.concatenate([
        top.reshape(-1, 3),
        bottom.reshape(-1, 3),
        left.reshape(-1, 3),
        right.reshape(-1, 3),
    ], axis=0)
    bg = np.median(samples, axis=0)
    return bg


def segment_foreground(rgb: np.ndarray,
                       bg_color: np.ndarray | None = None,
                       diff_thresh: float = 18.0
                       ) -> tuple[np.ndarray, np.ndarray]:
    """
    前景二值化 (BGR 空间的欧式距离阈值)。
    返回 (mask, bg_color):
        mask: 与原图同尺寸的 0/255 二值图，仅内部上半区可能为前景
        bg_color  : 估计的背景色 (BGR)

    鲁棒性细节
    ----------
    1. 只处理图像上半部（内部上半区）；输出后对应机械臂散落区
       14.85 < x <= 29.7 cm，x = 14.85 cm 不可作为中心
    2. 上半部底部留 2px 安全带，排除分界线
    """
    H, W = rgb.shape[:2]
    half = H // 2
    upper_end = max(0, half - 2)
    upper = rgb[:upper_end].copy()
    if bg_color is None:
        bg_color = _estimate_background(upper)

    d = np.linalg.norm(upper.astype(np.float32) - bg_color.astype(np.float32), axis=2)
    roi_mask = (d > diff_thresh).astype(np.uint8) * 255
    # 形态学: 闭运算填小洞, 开运算去小噪点
    k = np.ones((5, 5), np.uint8)
    roi_mask = cv2.morphologyEx(roi_mask, cv2.MORPH_CLOSE, k, iterations=2)
    roi_mask = cv2.morphologyEx(roi_mask, cv2.MORPH_OPEN, k, iterations=1)
    mask = np.zeros((H, W), dtype=np.uint8)
    mask[:upper_end] = roi_mask
    return mask, bg_color


# ===========================================================================
# 2. 轮廓 → 最小外接旋转矩形 → 位姿
# ===========================================================================
def _rotated_rect_to_pose(rect, area_px: float) -> tuple[float, float, float, float]:
    """
    cv2.minAreaRect -> (cx, cy, w, h, theta_rad, area_cm2)
    """
    ((cx, cy), (w, h), angle_deg) = rect
    # OpenCV 角度: x 轴顺时针, 范围 [-90, 0)。统一到 [0, 2π)
    theta = math.radians(angle_deg)
    # minAreaRect 返回的是宽≥高, 但 angle 范围不一致;
    # 保留 (w, h, theta) 原始, 后续使用时记得配套。
    return cx, cy, w, h, theta


def extract_pieces(rgb: np.ndarray,
                   min_area_cm2: float = 2.5,
                   max_area_cm2: float = 200.0,
                   bg_color: np.ndarray | None = None,
                   ) -> list[DetectedPiece]:
    """
    提取内部上半区所有碎片（输出后对应机械臂散落区
    14.85 < x <= 29.7 cm）。

    Parameters
    ----------
    rgb  : 整张 A4 俯拍图
    min_area_cm2 : 最小碎片面积, 过滤噪点
                   (默认 2.5cm²: 等边三角形 2cm 边长≈1.73cm², 留余量)
    max_area_cm2 : 最大碎片面积, 过滤背景被误分割的整块
    """
    mask, bg = segment_foreground(rgb, bg_color=bg_color)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    pieces: list[DetectedPiece] = []
    for cnt in contours:
        area_px = cv2.contourArea(cnt)
        image_size = (rgb.shape[1], rgb.shape[0])
        scale_x = (image_size[0] - 1) / C.A4_W_CM
        scale_y = (image_size[1] - 1) / C.A4_H_CM
        area_cm2 = area_px / (scale_x * scale_y)
        if area_cm2 < min_area_cm2 or area_cm2 > max_area_cm2:
            continue

        # 1) 最小旋转矩形 -> 中心 / 长宽 / 角度
        rect = cv2.minAreaRect(cnt)
        cx_px, cy_px, w_px, h_px, theta = _rotated_rect_to_pose(rect, area_px)
        cx_cm, cy_cm = image_to_world_point(
            (cx_px, cy_px),
            image_size,
        )

        # 2) 取多边形近似 (Douglas-Peucker) — 适配非矩形碎片
        # 关键: eps 太小噪点多, 太大把三角形/五边形误简化为 4 顶点
        # 采用"先紧后松"策略: 紧 eps 得到 N 顶点, 验证 N 真实性
        peri = cv2.arcLength(cnt, closed=True)
        # 紧 eps: 保留所有真实顶点 (碎片边长 ≥2cm, 50px/cm 至少 100px)
        approx = cv2.approxPolyDP(cnt, epsilon=0.005 * peri, closed=True).reshape(-1, 2)

        # 验证顶点合理性: 任意相邻顶点距离应 ≥ MIN_EDGE_LEN_CM × PX_PER_CM × 0.7
        # 否则认为是过简化伪顶点, 用更紧 eps 重试
        if len(approx) > C.MAX_PIECE_EDGES:
            # 顶点过多, 可能是噪点, 增大 eps
            approx = cv2.approxPolyDP(cnt, epsilon=0.02 * peri, closed=True).reshape(-1, 2)
        if len(approx) < 3:
            continue

        # 验证相邻顶点距离: 不能有 < 1.5cm 的过近顶点
        _min_edge_px = 1.5 * C.PX_PER_CM
        diffs = np.linalg.norm(np.roll(approx, -1, axis=0) - approx, axis=1)
        while (diffs < _min_edge_px).any() and len(approx) > 3:
            # 合并最近的"非外边"顶点: 找到最短边, 移除端点 (对短边)
            # 简化: 移除最短边的端点 (减小碎片)
            i_min = int(np.argmin(diffs))
            # 移除较短一端 (距另一顶点远的)
            j = (i_min - 1) % len(approx)
            k = (i_min + 1) % len(approx)
            d_to_prev = np.linalg.norm(approx[i_min] - approx[j])
            d_to_next = np.linalg.norm(approx[i_min] - approx[k])
            drop = i_min if d_to_prev > d_to_next else j
            approx = np.delete(approx, drop, axis=0)
            diffs = np.linalg.norm(np.roll(approx, -1, axis=0) - approx, axis=1)

        if len(approx) < 3:
            continue

        polygon_world = Polygon(
            image_to_world_points(approx, image_size)
        )

        # 真实面积(用多边形) vs mask 面积 比值, 过滤高估的过简化
        poly_area_cm2 = polygon_world.area
        if poly_area_cm2 < 0.7 * area_cm2 or poly_area_cm2 > 1.2 * area_cm2:
            # 面积差异大, 多边形顶点可能错, 回退到 4 顶点的 minAreaRect
            # (这种情况仅当碎片真的是矩形且有黑点噪声, 4 顶点更稳)
            box = cv2.boxPoints(rect).astype(np.float64)
            polygon_world = Polygon(
                image_to_world_points(box, image_size)
            )

        pieces.append(DetectedPiece(
            polygon=polygon_world,
            centroid=(cx_cm, cy_cm),
            theta=(-theta) % (2 * math.pi),
            area_cm2=area_cm2,
        ))

    # 过滤掉细长轮廓 (宽高比 > 6:1, 常见于分界线噪声)
    pieces = [p for p in pieces if _aspect_ratio_ok(p.polygon, max_ratio=6.0)]

    # 按 id 序号 (按 x 排序, 模仿 #0/#1/#2/#3 习惯)
    pieces.sort(key=lambda p: (p.centroid[1] // 5, p.centroid[0]))
    return pieces


def _aspect_ratio_ok(poly: Polygon, max_ratio: float = 6.0) -> bool:
    """剔除过细长轮廓 (分界线噪声), 保留 (最高宽高比 <= max_ratio) 的碎片。"""
    x0, y0, x1, y1 = poly.bounding_box()
    w = x1 - x0
    h = y1 - y0
    if w <= 0 or h <= 0:
        return False
    ratio = max(w / h, h / w)
    return ratio <= max_ratio
