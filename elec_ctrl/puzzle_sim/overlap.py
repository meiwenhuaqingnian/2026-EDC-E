"""
overlap.py — 凸多边形精确相交 / 边界判定工具（纯 numpy 实现）

设计目标
--------
- 对当前 cutter 产出的凸多边形（矩形 / L 形 / 直角多边形）给出严格正确的
  "是否相交 / 是否在 bbox 内" 判定，替代 scatter 中原来的 AABB 粗判。
- 全部基于 numpy，不引入新依赖；栅格化部分使用项目已依赖的 cv2。

算法
----
- 多边形相交：Separating Axis Theorem (SAT)。
  对凸多边形 a, b：枚举 a、b 所有边的法向量作为候选分离轴，
  把 a、b 在该轴上的投影区间做一维区间重叠判定；
  若任意一条轴上两多边形投影不重叠 ⇒ 两多边形不交。
  对 4 / 5 边形复杂度均为 O(1)。
- bbox 包含：每个顶点 + 每条边的中点都落在给定轴对齐矩形内
  （端点 + 中点对凸多边形足够；对凹多边形仅作初判）。
"""
from __future__ import annotations

import numpy as np

from .geometry import Polygon


_EPS = 1e-9


# ===========================================================================
# 凸性判定 (防御性)
# ===========================================================================
def is_convex(poly: Polygon, atol: float = _EPS) -> bool:
    """
    多边形是否凸。

    判定：所有相邻边 (v1-v0) × (v2-v1) 的 z 分量同号 (CCW: 全 >= 0; CW: 全 <= 0)。
    顶点须为简单多边形, 顶点顺序一致 (ccw 或 cw)。
    """
    v = poly.vertices
    if v.shape[0] < 3:
        return False
    e0 = np.roll(v, -1, axis=0) - v
    e1 = np.roll(v, -2, axis=0) - np.roll(v, -1, axis=0)
    cross = e0[:, 0] * e1[:, 1] - e0[:, 1] * e1[:, 0]
    pos = np.sum(cross > atol)
    neg = np.sum(cross < -atol)
    return pos == 0 or neg == 0


def _point_on_segment(point: np.ndarray, a: np.ndarray, b: np.ndarray) -> bool:
    """点是否在线段 ab 上（含端点）。"""
    ab = b - a
    ap = point - a
    cross = float(ab[0] * ap[1] - ab[1] * ap[0])
    if abs(cross) > _EPS:
        return False
    return (float(np.dot(ap, ab)) >= -_EPS and
            float(np.dot(point - b, ab)) <= _EPS)


def _point_in_polygon_strict(point: np.ndarray, poly: Polygon) -> bool:
    """点是否严格位于简单多边形内部（边界返回 False）。"""
    v = poly.vertices
    for p0, p1 in poly.edges:
        if _point_on_segment(point, p0, p1):
            return False

    x, y = point
    inside = False
    j = len(v) - 1
    for i in range(len(v)):
        xi, yi = v[i]
        xj, yj = v[j]
        if (yi > y) != (yj > y):
            x_at_y = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < x_at_y:
                inside = not inside
        j = i
    return inside


def _proper_segments_cross(a0: np.ndarray, a1: np.ndarray,
                           b0: np.ndarray, b1: np.ndarray) -> bool:
    """两线段是否发生严格的内部交叉（端点/共线接触不算）。"""
    def orient(p: np.ndarray, q: np.ndarray, r: np.ndarray) -> float:
        d1 = q - p
        d2 = r - p
        return float(d1[0] * d2[1] - d1[1] * d2[0])

    o1 = orient(a0, a1, b0)
    o2 = orient(a0, a1, b1)
    o3 = orient(b0, b1, a0)
    o4 = orient(b0, b1, a1)
    return ((o1 > _EPS and o2 < -_EPS or o1 < -_EPS and o2 > _EPS) and
            (o3 > _EPS and o4 < -_EPS or o3 < -_EPS and o4 > _EPS))


def _general_polygons_overlap(a: Polygon, b: Polygon) -> bool:
    """任意简单多边形的正面积相交判定（SAT 不适用时的防御性回退）。"""
    # 边界严格交叉 ⇒ 交集含正面积。
    for a0, a1 in a.edges:
        for b0, b1 in b.edges:
            if _proper_segments_cross(a0, a1, b0, b1):
                return True

    # 一个多边形的顶点严格落入另一个内部 ⇒ 正面积相交。
    if any(_point_in_polygon_strict(p, b) for p in a.vertices):
        return True
    if any(_point_in_polygon_strict(p, a) for p in b.vertices):
        return True

    # 完全重合是唯一没有严格交叉/严格包含点但仍有正面积的常见情况。
    if (np.isclose(a.area, b.area, rtol=0.0, atol=1e-8) and
            all(not _point_in_polygon_strict(p, b) for p in a.vertices) and
            all(not _point_in_polygon_strict(p, a) for p in b.vertices)):
        # 顶点集合一致（允许循环移位/反向），避免把两个仅边界相切的多边形当成重合。
        def same_vertex_set(x: Polygon, y: Polygon) -> bool:
            return all(any(np.allclose(px, py, atol=1e-8, rtol=0.0)
                           for py in y.vertices) for px in x.vertices)
        return same_vertex_set(a, b) and same_vertex_set(b, a)
    return False


# ===========================================================================
# SAT: 凸多边形相交
# ===========================================================================
def _polys_project_to_axis(v: np.ndarray, axis: np.ndarray) -> tuple[float, float]:
    """凸多边形顶点 v 在 axis (单位向量) 上的投影区间 (min, max)。"""
    proj = v @ axis
    return float(proj.min()), float(proj.max())


def _sat_overlap(a: Polygon, b: Polygon, margin: float = 0.0) -> bool:
    """凸多边形 SAT 内核；边界接触（margin=0）不算相交。"""
    va = a.vertices
    vb = b.vertices

    # 收集所有候选分离轴: a 的边法向量 + b 的边法向量。
    ea = np.roll(va, -1, axis=0) - va
    eb = np.roll(vb, -1, axis=0) - vb
    axes = np.vstack([
        np.stack([ea[:, 1], -ea[:, 0]], axis=1),
        np.stack([eb[:, 1], -eb[:, 0]], axis=1),
    ])

    for raw in axes:
        norm = float(np.hypot(raw[0], raw[1]))
        if norm < 1e-12:
            continue
        axis = raw / norm
        amin, amax = _polys_project_to_axis(va, axis)
        bmin, bmax = _polys_project_to_axis(vb, axis)
        gap = max(bmin - amax, amin - bmax)
        # margin=0 时 gap=0（共享边/点）必须视为不相交；
        # margin>0 时还会拒绝间距小于该值的候选。
        if gap >= margin - _EPS:
            return False

    return True


def polygons_overlap(a: Polygon, b: Polygon, margin: float = 0.0) -> bool:
    """
    两个多边形是否有正面积相交（边界接触不算）。

    对凸多边形使用 Separating Axis Theorem；若未来传入凹多边形，使用
    无外部依赖的边交叉/点包含回退，避免把凹多边形的凸包误判为相交。

    `margin` 为可选的最小间隔（cm）：传入 0.3 可在随机散落时保留约 3mm
    的安全间隙；默认 0 只禁止实际重叠。
    """
    if margin < 0:
        raise ValueError("margin 不能为负数")
    if is_convex(a) and is_convex(b):
        return _sat_overlap(a, b, margin=margin)
    if margin > 0:
        # 凹多边形的精确膨胀需要额外几何库；当前 cutter 不会走这里。
        # 用 SAT 对应的 AABB 间隔作保守拒绝，宁可少放也不允许漏放。
        ax0, ay0, ax1, ay1 = a.bounding_box()
        bx0, by0, bx1, by1 = b.bounding_box()
        return not (ax1 + margin <= bx0 or bx1 + margin <= ax0 or
                    ay1 + margin <= by0 or by1 + margin <= ay0)
    return _general_polygons_overlap(a, b)


def polygons_overlap_exact(a: Polygon, b: Polygon) -> bool:
    """无 margin 严格版; 调用 polygons_overlap(margin=0)。"""
    return polygons_overlap(a, b, margin=0.0)


# ===========================================================================
# bbox 包含判定
# ===========================================================================
def polygon_within_bbox(poly: Polygon,
                        xmin: float, ymin: float,
                        xmax: float, ymax: float,
                        margin: float = 0.0) -> bool:
    """
    凸多边形是否完全位于给定轴对齐矩形内 (含 margin 内缩/外扩)。

    判定: 顶点和每条边的中点都落在 [xmin+margin, xmax-margin] × [ymin+margin, ymax-margin] 内。
    对凸多边形, 端点+中点足以保证整条边不出矩形 (边是线段, 单调性)。

    注: margin > 0 等价于把矩形内缩; margin < 0 等价于外扩 (允许凸多边形略微越界)。
    """
    x0, x1 = xmin + margin, xmax - margin
    y0, y1 = ymin + margin, ymax - margin
    if x1 < x0 or y1 < y0:
        return False  # 退化矩形

    v = poly.vertices
    # 顶点
    if np.any(v[:, 0] < x0) or np.any(v[:, 0] > x1):
        return False
    if np.any(v[:, 1] < y0) or np.any(v[:, 1] > y1):
        return False
    # 边中点
    mid = 0.5 * (v + np.roll(v, -1, axis=0))
    if np.any(mid[:, 0] < x0) or np.any(mid[:, 0] > x1):
        return False
    if np.any(mid[:, 1] < y0) or np.any(mid[:, 1] > y1):
        return False
    return True


# ===========================================================================
# 栅格化: 返回两个凸多边形相交区域的 mask (用于可视化)
# ===========================================================================
def polygons_overlap_region_mask(a: Polygon, b: Polygon,
                                 dpi: int,
                                 canvas_shape: tuple[int, int] | None = None,
                                 origin_cm: tuple[float, float] = (0.0, 0.0)) -> np.ndarray | None:
    """
    把 a、b 在 world cm 坐标下栅格化到 dpi 像素 (cv2.fillPoly),
    按位与得到交集 mask (uint8, 0/255)。

    canvas_shape : (H_px, W_px) 可显式给定; 缺省按两多边形 bbox 并自动扩 1cm 余量。
    origin_cm    : world 坐标原点对应的像素左上角 (cm)。一般 (0,0)。

    Returns
    -------
    np.ndarray | None : 交集 mask; 若 mask 全 0 返回 None。
    """
    import cv2

    # 自动 canvas
    if canvas_shape is None:
        ax0, ay0, ax1, ay1 = a.bounding_box()
        bx0, by0, bx1, by1 = b.bounding_box()
        x0 = min(ax0, bx0) - 1.0
        y0 = min(ay0, by0) - 1.0
        x1 = max(ax1, bx1) + 1.0
        y1 = max(ay1, by1) + 1.0
        ox_cm, oy_cm = origin_cm
        H = int(np.ceil((y1 - y0) * dpi))
        W = int(np.ceil((x1 - x0) * dpi))
    else:
        H, W = canvas_shape
        ox_cm, oy_cm = origin_cm
        x0, y0 = ox_cm, oy_cm
        x1, y1 = ox_cm + W / dpi, oy_cm + H / dpi

    def _to_px(poly: Polygon) -> np.ndarray:
        return ((poly.vertices - np.array([x0, y0])) * dpi).astype(np.int32)

    mask_a = np.zeros((H, W), dtype=np.uint8)
    mask_b = np.zeros((H, W), dtype=np.uint8)
    cv2.fillPoly(mask_a, [_to_px(a).reshape(-1, 1, 2)], 255)
    cv2.fillPoly(mask_b, [_to_px(b).reshape(-1, 1, 2)], 255)
    inter = cv2.bitwise_and(mask_a, mask_b)
    if not inter.any():
        return None
    return inter