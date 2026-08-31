"""
geometry.py — 碎片几何核心数据模型

数据层级
--------
Polygon       单个多边形（碎片/目标矩形的几何），cm 坐标系
Piece         一片碎片 = 几何 + 图像纹理 + 元信息
TargetRect    目标矩形 + 它被怎样切分成若干 Piece
Scene         一次完整测试场景: 下半区目标矩形 + 上半区散落碎片

设计要点
--------
- 所有几何运算基于 numpy，坐标单位 cm
- Piece 自带"局部纹理 image"（一片扑克牌图案的局部）
- Piece 记录自己在 TargetRect 中的【目标位姿】(target_pose) 和【当前位姿】(pose)
  pose = (tx, ty, theta)  平移 + 旋转，方便模拟"散落"和"拼接"
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from . import constants as C
from .coordinates import world_to_image_points


# ===========================================================================
# 2D 位姿变换工具
# ===========================================================================
def transform_points(points: np.ndarray, pose: tuple[float, float, float]) -> np.ndarray:
    """
    对一组点施加位姿变换 (tx, ty, theta)。
    先绕原点旋转 theta (弧度, 逆时针为正)，再平移 (tx, ty)。

    points: (N, 2) array, 单位 cm
    return: (N, 2)
    """
    tx, ty, theta = pose
    c, s = math.cos(theta), math.sin(theta)
    R = np.array([[c, -s], [s, c]], dtype=np.float64)
    return points @ R.T + np.array([tx, ty])


def transform_image_coords(points_cm: np.ndarray, pose: tuple[float, float, float],
                           dpi: int = C.PX_PER_CM) -> np.ndarray:
    """同 transform_points，但输出为像素坐标 (用于绘制)。"""
    pts = transform_points(points_cm, pose)
    return world_to_image_points(
        pts,
        (int(C.A4_W_CM * dpi), int(C.A4_H_CM * dpi)),
    )


# ===========================================================================
# Polygon: 纯几何
# ===========================================================================
@dataclass
class Polygon:
    """
    一个简单多边形，逆时针 (CCW) 顶点序列，单位 cm。

    Attributes
    ----------
    vertices : (N, 2) ndarray  顶点坐标 cm
    """
    vertices: np.ndarray

    def __post_init__(self) -> None:
        self.vertices = np.asarray(self.vertices, dtype=np.float64)
        if self.vertices.ndim != 2 or self.vertices.shape[1] != 2:
            raise ValueError(f"vertices 必须是 (N,2), got {self.vertices.shape}")
        if self.vertices.shape[0] < 3:
            raise ValueError("多边形至少 3 个顶点")

    # ---- 几何查询 ----
    @property
    def n_vertices(self) -> int:
        return self.vertices.shape[0]

    @property
    def edges(self) -> np.ndarray:
        """返回 (N, 2, 2): 每条边的 (起点, 终点)。"""
        v = self.vertices
        return np.stack([v, np.roll(v, -1, axis=0)], axis=1)

    @property
    def edge_lengths(self) -> np.ndarray:
        """每条边长度 (cm)。"""
        e = self.edges
        return np.linalg.norm(e[:, 1] - e[:, 0], axis=1)

    @property
    def area(self) -> float:
        """多边形面积 (cm^2)，Shoelace 公式。"""
        v = self.vertices
        return float(0.5 * abs(np.dot(v[:, 0], np.roll(v[:, 1], -1))
                               - np.dot(v[:, 1], np.roll(v[:, 0], -1))))

    @property
    def centroid(self) -> np.ndarray:
        """重心。"""
        v = self.vertices
        return v.mean(axis=0)

    def bounding_box(self) -> tuple[float, float, float, float]:
        """(xmin, ymin, xmax, ymax) cm。"""
        return (float(self.vertices[:, 0].min()),
                float(self.vertices[:, 1].min()),
                float(self.vertices[:, 0].max()),
                float(self.vertices[:, 1].max()))

    def contains(self, p: np.ndarray) -> bool:
        """点 p 是否在多边形内 (射线法)。"""
        x, y = p
        v = self.vertices
        inside = False
        j = len(v) - 1
        for i in range(len(v)):
            xi, yi = v[i]
            xj, yj = v[j]
            if ((yi > y) != (yj > y)) and \
               (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
                inside = not inside
            j = i
        return inside

    # ---- 题目合规性校验 ----
    def validate_constraints(self,
                             max_edges: int = C.MAX_PIECE_EDGES,
                             min_edge: float = C.MIN_EDGE_LEN_CM) -> list[str]:
        """返回违规信息列表，空列表=合规。"""
        errs: list[str] = []
        if self.n_vertices > max_edges:
            errs.append(f"边数 {self.n_vertices} > {max_edges}")
        short = self.edge_lengths[self.edge_lengths < min_edge]
        if len(short):
            errs.append(f"存在短边 {short.tolist()} < {min_edge}cm")
        return errs

    # ---- 变换 ----
    def transformed(self, pose: tuple[float, float, float]) -> 'Polygon':
        """返回施加 pose 后的新多边形。"""
        return Polygon(transform_points(self.vertices, pose))

    def __repr__(self) -> str:
        return f"Polygon(n={self.n_vertices}, area={self.area:.2f}cm²)"


# ===========================================================================
# Piece: 一片碎片
# ===========================================================================
@dataclass
class Piece:
    """
    一片碎片。

    Attributes
    ----------
    id          : 唯一标识
    polygon     : Polygon 在【目标位姿】下的几何 (即拼好后应在的位置)
    texture     : (H, W, 3) uint8  该碎片的局部纹理图像 (RGB)，以 polygon
                  bounding box 左下角为原点对齐
    target_pose : 在 TargetRect 内的目标位姿 (tx, ty, theta)，相对世界坐标
    pose        : 当前位姿 (散落位姿)。若 None 表示尚未摆放。
    """
    id: int
    polygon: Polygon            # 局部(目标位姿)几何, cm
    texture: np.ndarray         # (H,W,3) uint8
    target_pose: tuple[float, float, float] = (0.0, 0.0, 0.0)
    pose: Optional[tuple[float, float, float]] = None

    def world_polygon(self) -> Polygon:
        """碎片在当前位姿下的世界坐标多边形。"""
        if self.pose is None:
            raise RuntimeError(f"Piece {self.id} 尚未摆放 (pose=None)")
        return self.polygon.transformed(self.pose)

    def target_world_polygon(self) -> Polygon:
        """碎片在目标位姿下的世界坐标多边形。"""
        return self.polygon.transformed(self.target_pose)


# ===========================================================================
# TargetRect: 目标矩形 + 切分方案
# ===========================================================================
@dataclass
class TargetRect:
    """
    目标矩形: 9×5 ~ 12×9 cm 之间的矩形，被切分成若干 Piece。

    Attributes
    ----------
    width, height : cm
    origin        : 目标矩形左下角在 A4 世界坐标的位置（内部下半区某处）
    pieces        : 切分出的碎片列表 (target_pose 已填好)
    """
    width: float
    height: float
    origin: tuple[float, float] = (0.0, 0.0)
    pieces: list[Piece] = field(default_factory=list)

    def world_corners(self) -> np.ndarray:
        """目标矩形四个角的世界坐标 (4,2)。"""
        ox, oy = self.origin
        w, h = self.width, self.height
        return np.array([[ox, oy], [ox + w, oy],
                         [ox + w, oy + h], [ox, oy + h]], dtype=np.float64)

    def as_polygon(self) -> Polygon:
        return Polygon(self.world_corners())

    def validate_size(self) -> list[str]:
        errs: list[str] = []
        if not (C.TARGET_RECT_MIN_W <= self.width <= C.TARGET_RECT_MAX_W):
            errs.append(f"width {self.width} 不在 [{C.TARGET_RECT_MIN_W},{C.TARGET_RECT_MAX_W}]")
        if not (C.TARGET_RECT_MIN_H <= self.height <= C.TARGET_RECT_MAX_H):
            errs.append(f"height {self.height} 不在 [{C.TARGET_RECT_MIN_H},{C.TARGET_RECT_MAX_H}]")
        return errs


# ===========================================================================
# Scene: 一次完整测试场景
# ===========================================================================
@dataclass
class Scene:
    """
    一次完整仿真场景。

    Attributes
    ----------
    target_rect : 目标矩形 + 真值碎片
    scattered_pieces : 散落在内部上半区的碎片副本 (pose 已设为散落位姿)
    ground_truth : 真值: 每片应在的位姿 (id -> pose)，用于评分
    """
    target_rect: TargetRect
    scattered_pieces: list[Piece]
    ground_truth: dict[int, tuple[float, float, float]] = field(default_factory=dict)
    seed: int = 0
