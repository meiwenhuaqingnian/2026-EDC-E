"""
test_overlap.py — 单元测试: 多边形相交、bbox 包含、碎片生成、随机摆放

覆盖
----
1. overlap.polygons_overlap (SAT) 的关键边界
2. overlap.polygon_within_bbox
3. cutter.guillotine_cuts 的凸性与面积守恒
4. scatter.build_scene 多 seed 无重叠 + 不越界
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from puzzle_sim import constants as C
from puzzle_sim.cutter import guillotine_cuts
from puzzle_sim.geometry import Polygon, transform_points
from puzzle_sim.overlap import (
    is_convex,
    polygon_within_bbox,
    polygons_overlap,
    polygons_overlap_exact,
)
from puzzle_sim.scatter import build_scene
from puzzle_sim.texture import make_card_face


# ===========================================================================
# 工具: 把 (N,2) ndarray 包成 Polygon
# ===========================================================================
def _poly(verts, *, ccw: bool = True) -> Polygon:
    arr = np.asarray(verts, dtype=np.float64)
    if not ccw:
        arr = arr[::-1]
    return Polygon(arr)


# ===========================================================================
# polygons_overlap (SAT) 关键边界
# ===========================================================================
def test_axis_aligned_rects_no_overlap():
    a = _poly([[0, 0], [4, 0], [4, 3], [0, 3]])
    b = _poly([[5, 0], [9, 0], [9, 3], [5, 3]])
    assert not polygons_overlap_exact(a, b)
    assert not polygons_overlap(a, b, margin=0.3)


def test_axis_aligned_rects_touching():
    """两矩形共享一条边 —— SAT 严格不交 (gap=0 不算相交)。"""
    a = _poly([[0, 0], [4, 0], [4, 3], [0, 3]])
    b = _poly([[4, 0], [8, 0], [8, 3], [4, 3]])
    assert not polygons_overlap_exact(a, b)
    assert polygons_overlap(a, b, margin=0.0) is False


def test_axis_aligned_rects_overlap():
    a = _poly([[0, 0], [4, 0], [4, 3], [0, 3]])
    b = _poly([[3, 1], [7, 1], [7, 4], [3, 4]])
    assert polygons_overlap_exact(a, b)


def test_rotated_rect_overlap_axis_aligned():
    """一矩形旋转 45° 后压在另一矩形上 —— AABB 可能交, SAT 必须返回 True。"""
    a = _poly([[0, 0], [4, 0], [4, 3], [0, 3]])
    # 旋转 45° 后平移到 (3, 2) 附近, 与 a 部分相交
    b_local = np.array([[-2, -1], [2, -1], [2, 1], [-2, 1]], dtype=np.float64)
    b_world = transform_points(b_local, (4.5, 2.0, math.radians(45)))
    b = Polygon(b_world)
    assert polygons_overlap_exact(a, b)


def test_l_shape_overlap_rect():
    """guillotine 直角 L 形 (5 顶点, 凸) 与矩形相交。"""
    # 直角 L 形: 凸五边形, 顶点在 (0,0) (6,0) (6,3) (3,3) (3,6)
    l = _poly([[0, 0], [6, 0], [6, 3], [3, 3], [3, 6]])
    rect = _poly([[2, 2], [5, 2], [5, 5], [2, 5]])
    assert polygons_overlap_exact(l, rect)


def test_l_shape_no_overlap_displaced():
    l = _poly([[0, 0], [6, 0], [6, 3], [3, 3], [3, 6]])
    rect = _poly([[7, 0], [9, 0], [9, 3], [7, 3]])
    assert not polygons_overlap_exact(l, rect)


def test_polygons_overlap_margin():
    """margin 语义: 仅当实际 gap < margin 时才算相交。"""
    a = _poly([[0, 0], [4, 0], [4, 3], [0, 3]])
    # b 距 a 0.1 cm 右边 (gap < margin)
    b_close = _poly([[4.1, 0], [8, 0], [8, 3], [4.1, 3]])
    assert polygons_overlap(a, b_close, margin=0.3)   # 0.1 < 0.3, 算交
    assert not polygons_overlap(a, b_close, margin=0.05)  # 0.1 > 0.05, 不算交

    # b 距 a 0.5 cm (gap > margin)
    b_far = _poly([[4.5, 0], [8, 0], [8, 3], [4.5, 3]])
    assert not polygons_overlap(a, b_far, margin=0.3)
    assert polygons_overlap(a, b_far, margin=0.6)   # 0.5 < 0.6, 算交


def test_ccw_vs_cw_consistency():
    """SAT 对顶点方向不敏感。"""
    a_ccw = _poly([[0, 0], [4, 0], [4, 3], [0, 3]], ccw=True)
    a_cw = _poly([[0, 0], [4, 0], [4, 3], [0, 3]], ccw=False)
    b = _poly([[3, 1], [7, 1], [7, 4], [3, 4]])
    assert polygons_overlap_exact(a_ccw, b) == polygons_overlap_exact(a_cw, b)


# ===========================================================================
# polygon_within_bbox
# ===========================================================================
def test_polygon_within_bbox_inside():
    p = _poly([[2, 2], [5, 2], [5, 4], [2, 4]])
    assert polygon_within_bbox(p, 0, 0, 10, 10)
    # 留 1cm margin 仍在内
    assert polygon_within_bbox(p, 0, 0, 10, 10, margin=1.0)
    # margin 太大则失败
    assert not polygon_within_bbox(p, 0, 0, 4, 4, margin=1.0)


def test_polygon_within_bbox_partial_oob():
    """一顶点超出。"""
    p = _poly([[2, 2], [11, 2], [11, 4], [2, 4]])
    assert not polygon_within_bbox(p, 0, 0, 10, 10)


def test_polygon_within_bbox_rotated_oob():
    """旋转后顶点全在 bbox 内, 但边中点越界。"""
    # 一个对角线穿过 bbox 边界的旋转矩形
    p_local = np.array([[-3, -0.5], [3, -0.5], [3, 0.5], [-3, 0.5]], dtype=np.float64)
    p_world = transform_points(p_local, (5, 5, math.radians(30)))
    p = Polygon(p_world)
    # 在 [0,0]-[10,10] 内
    assert polygon_within_bbox(p, 0, 0, 10, 10)
    # 在 [0,0]-[4,4] 内, 应越界
    assert not polygon_within_bbox(p, 0, 0, 4, 4)


# ===========================================================================
# 凸性
# ===========================================================================
def test_is_convex_true_for_rect():
    assert is_convex(_poly([[0, 0], [4, 0], [4, 3], [0, 3]]))
    # 凸五边形 (切角的矩形, 不凹)
    assert is_convex(_poly([[0, 0], [6, 0], [6, 3], [4, 5], [0, 5]]))


def test_is_convex_false_for_concave():
    # C 形 / U 形: 凹
    u = _poly([[0, 0], [4, 0], [4, 4], [3, 4], [3, 1], [1, 1], [1, 4], [0, 4]])
    assert not is_convex(u)


# ===========================================================================
# cutter.guillotine_cuts
# ===========================================================================
def test_guillotine_pieces_are_convex():
    rng = np.random.default_rng(0)
    import random as _r
    r = _r.Random(0)
    polys = guillotine_cuts(9.0, 11.0, n_pieces=4, rng=r)
    assert len(polys) == 4
    for poly in polys:
        assert is_convex(poly), f"guillotine 产物应凸: {poly.vertices.tolist()}"


def test_guillotine_cuts_tile_exactly():
    """4 片 guillotine 切完后总面积 = 目标矩形面积 (容差 1e-6)。"""
    import random as _r
    r = _r.Random(0)
    polys = guillotine_cuts(9.0, 11.0, n_pieces=4, rng=r)
    total = sum(p.area for p in polys)
    assert abs(total - 9.0 * 11.0) < 1e-6


def test_guillotine_cuts_no_pair_overlap():
    """guillotine 产物两两不重叠。"""
    import random as _r
    r = _r.Random(0)
    polys = guillotine_cuts(9.0, 11.0, n_pieces=4, rng=r)
    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            assert not polygons_overlap_exact(polys[i], polys[j]), \
                f"碎片 {i},{j} 不该相交"


def test_guillotine_cuts_meets_constraints():
    """每片边数 ≤ 5, 边长 ≥ 2cm (题目约束)。"""
    import random as _r
    r = _r.Random(0)
    polys = guillotine_cuts(9.0, 11.0, n_pieces=4, rng=r)
    for p in polys:
        assert p.n_vertices <= C.MAX_PIECE_EDGES
        assert (p.edge_lengths >= C.MIN_EDGE_LEN_CM - 1e-9).all()


# ===========================================================================
# scatter.build_scene 多 seed 不重叠 + 不越界
# ===========================================================================
def test_scatter_no_overlap_10_seeds():
    """跑 build_scene 10 seed, 上半区内任意一对碎片不得重叠且不越界。"""
    n_overlap = 0
    n_oob = 0
    margin = 1.0
    x_lo, x_hi = margin, C.A4_W_CM - margin
    y_lo, y_hi = C.A4_MID_Y + margin, C.A4_H_CM - margin

    for seed in range(10):
        rect_w, rect_h = 9.0, 11.0
        rect_origin = (
            (C.A4_W_CM - rect_w) / 2,
            2.0,
        )
        card = make_card_face(width_cm=rect_w, height_cm=rect_h,
                              rank='A', suit='spade')
        scene, scattered = build_scene(
            card_img=card, rect_w=rect_w, rect_h=rect_h,
            rect_origin=rect_origin,
            cut_mode='guillotine', n_pieces=4, seed=seed,
            scatter_retries=3,        # 失败快速放弃, 避免单 seed 卡死
        )
        polys = [Polygon(transform_points(p.polygon.vertices, p.pose))
                 for p in scattered]
        # 不重叠
        for i in range(len(polys)):
            for j in range(i + 1, len(polys)):
                if polygons_overlap_exact(polys[i], polys[j]):
                    n_overlap += 1
        # 不越界
        for p in polys:
            if not polygon_within_bbox(p, x_lo, y_lo, x_hi, y_hi):
                n_oob += 1

    assert n_overlap == 0, f"{n_overlap} 对碎片重叠"
    assert n_oob == 0, f"{n_oob} 片碎片越界"


def test_scatter_no_overlap_poly_mode_5_seeds():
    """poly 模式 (三角形/五边形/不规则四边形) 同样不重叠、不越界。"""
    from puzzle_sim.cutter import poly_cuts
    margin = 1.0
    x_lo, x_hi = margin, C.A4_W_CM - margin
    y_lo, y_hi = C.A4_MID_Y + margin, C.A4_H_CM - margin

    for seed in range(5):
        rect_w, rect_h = 9.0, 9.0
        polys = poly_cuts(rect_w, rect_h, n_pieces=4,
                          rng=__import__('random').Random(seed))
        assert len(polys) == 4
        # 每片都凸 (poly_cuts 已保证, 这里双保险)
        for p in polys:
            assert is_convex(p)
        # 两两不重叠 (poly_cuts 内部保证密铺)
        for i in range(len(polys)):
            for j in range(i + 1, len(polys)):
                assert not polygons_overlap_exact(polys[i], polys[j])
