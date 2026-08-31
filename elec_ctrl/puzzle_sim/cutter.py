"""
cutter.py — 把一张目标矩形扑克牌切割成满足题目约束的多边形碎片

题目硬约束
-----------
- 每片边数 ≤ 5
- 每条边长 ≥ 2 cm
- 每片至少 1 条边位于目标矩形的外边上
- 碎片数量 ≤ 4 (默认切成 4 片以最大化覆盖约束)

切割策略 (本模块提供两种)
--------------------------
1. grid_cuts()       : 田字格/网格切割 —— 最简单, 每片 4 条边,
                       全部满足"外边约束"几乎不可能 (仅角片满足),
                       用于快速验证
2. guillotine_cuts() : 顺序直线切割 (guillotine) —— 模拟"剪刀剪牌",
                       通过水平/垂直直线依次切割, 每片仍是矩形或 L 形,
                       更贴近真实切牌, 且便于保证 ≥2cm 边长

约束校验
--------
所有切割结果必须通过 Polygon.validate_constraints() + 外边约束检查。
"""
from __future__ import annotations

import math
import random
from typing import Literal

import numpy as np
from PIL import Image

from . import constants as C
from .geometry import Piece, Polygon, TargetRect


CutMode = Literal['grid', 'guillotine', 'guillotine_strict', 'poly']

# 弦切割产物最小面积 (cm²)。
# 题目要求每条边 ≥ 2cm, 等边三角形最小面积 ≈ √3/4 * 2² ≈ 1.73 cm²;
# 但 detector 视觉检测需要稳定信噪比, 取 5 cm² 留出安全余量,
# 同时也避免切出真实硬件无法抓取的极小碎片。
CHORD_MIN_AREA_CM2: float = 5.0


# ===========================================================================
# 公共: 从多边形 + 源图像裁剪出碎片纹理
# ===========================================================================
def _crop_texture(source_img: Image.Image, polygon: Polygon,
                  dpi: int = C.PX_PER_CM) -> np.ndarray:
    """
    从源图像中按 polygon 的 bounding box 裁剪纹理, 返回 (H,W,3) uint8。
    多边形外区域填白色 (255,255,255) —— 模拟铁片背景的白色纸片。

    polygon 坐标为 cm, 相对于 source_img 的左上原点。
    """
    xmin, ymin, xmax, ymax = polygon.bounding_box()
    # 留 1px 余量防止裁剪边界
    x0 = max(0, int(math.floor(xmin * dpi)) - 1)
    y0 = max(0, int(math.floor(ymin * dpi)) - 1)
    x1 = min(source_img.width, int(math.ceil(xmax * dpi)) + 1)
    y1 = min(source_img.height, int(math.ceil(ymax * dpi)) + 1)

    crop = source_img.crop((x0, y0, x1, y1))
    arr = np.array(crop, dtype=np.uint8)        # (H, W, 3)
    # 默认全白 -> 多边形内填源图像素
    mask_img = Image.new('L', (x1 - x0, y1 - y0), 0)
    from PIL import ImageDraw
    draw = ImageDraw.Draw(mask_img)
    pts_px = [(float((vx - xmin) * dpi + (x0 / dpi - xmin) * dpi),
               float((vy - ymin) * dpi + (y0 / dpi - ymin) * dpi))
              for vx, vy in polygon.vertices]
    # 上面坐标转换繁琐, 直接用绝对像素:
    pts_px = [(float(vx * dpi - x0), float(vy * dpi - y0))
              for vx, vy in polygon.vertices]
    draw.polygon(pts_px, fill=255)
    mask = np.array(mask_img, dtype=np.uint8)
    out = np.full_like(arr, 255)
    out[mask > 0] = arr[mask > 0]
    return out


# ===========================================================================
# 切割模式 1: 田字格 / 网格
# ===========================================================================
def grid_cuts(width_cm: float, height_cm: float,
              rows: int = 2, cols: int = 2) -> list[Polygon]:
    """
    田字格切割。每片为矩形, 边数=4。

    要求: 每行/每列尺寸 ≥ 2cm (即 rows, cols 不能太密)
    """
    if width_cm / cols < C.MIN_EDGE_LEN_CM:
        raise ValueError(f"列数 {cols} 太多, 单列宽 {width_cm/cols:.2f}cm < 2cm")
    if height_cm / rows < C.MIN_EDGE_LEN_CM:
        raise ValueError(f"行数 {rows} 太多, 单行高 {height_cm/rows:.2f}cm < 2cm")

    dx = width_cm / cols
    dy = height_cm / rows
    polys: list[Polygon] = []
    for r in range(rows):
        for c in range(cols):
            x0, y0 = c * dx, r * dy
            poly = Polygon(np.array([
                [x0, y0], [x0 + dx, y0], [x0 + dx, y0 + dy], [x0, y0 + dy]
            ], dtype=np.float64))
            polys.append(poly)
    return polys


def nonuniform_grid_cuts(width_cm: float, height_cm: float,
                         n_pieces: int = 4, rng: random.Random | None = None,
                         min_unit_cm: float = 2.0) -> list[Polygon]:
    """
    非均匀矩形切割: 先随机切 1 刀垂直线 (col), 再随机切 1 刀水平线 (row),
    把矩形分成 4 个不等分矩形。确保每片 ≥ min_unit_cm, 边数 = 4.

    与 grid 的区别: 行/列宽不均等, 4 片有差异 (match 可识别)
    """
    if rng is None:
        rng = random.Random()

    # 切垂直线 (col 位置)
    col = rng.uniform(min_unit_cm, width_cm - min_unit_cm)
    # 切水平线 (row 位置)
    row = rng.uniform(min_unit_cm, height_cm - min_unit_cm)
    # 4 片: 左上 (0,0)-(col,row), 右上 (col,0)-(w,row), 左下 (0,row)-(col,h), 右下 (col,row)-(w,h)
    polys = [
        Polygon(np.array([[0, 0], [col, 0], [col, row], [0, row]])),
        Polygon(np.array([[col, 0], [width_cm, 0], [width_cm, row], [col, row]])),
        Polygon(np.array([[0, row], [col, row], [col, height_cm], [0, height_cm]])),
        Polygon(np.array([[col, row], [width_cm, row], [width_cm, height_cm], [col, height_cm]])),
    ]
    return polys[:n_pieces]


# ===========================================================================
# 切割模式 2: 顺序直线切割 (guillotine)  ★ 推荐
# ===========================================================================
def guillotine_cuts_strict(width_cm: float, height_cm: float,
                            n_pieces: int = 4, rng: random.Random | None = None,
                            min_unit_cm: float = 2.0,
                            ) -> list[Polygon]:
    """
    严格版 guillotine: 保证每片至少 1 条边 == target width 或 height,
    这样 match.py 用边长匹配更简单。

    切割策略
    --------
    每刀: 选最大矩形, 优先沿短边切 (保留 1 条长边);
    若短边 < 2*min_unit, 改沿长边切。
    实际效果: 大多数情况得到 4 片: 3 片 "w 宽" + 1 片 "h 高",  或对称情形。
    """
    if rng is None:
        rng = random.Random()

    pieces: list[Polygon] = [Polygon(np.array([
        [0, 0], [width_cm, 0], [width_cm, height_cm], [0, height_cm]
    ], dtype=np.float64))]

    attempts = 0
    while len(pieces) < n_pieces and attempts < 200:
        attempts += 1
        pieces.sort(key=lambda p: p.area, reverse=True)
        big = pieces.pop(0)
        xmin, ymin, xmax, ymax = big.bounding_box()
        w, h = xmax - xmin, ymax - ymin

        # 选择切割方向
        # 优先: 短边 >= 2*min_unit (能切), 沿短边切 -> 保留长边
        if min(w, h) >= 2 * min_unit_cm:
            if w >= h:
                # 水平切 (沿 y), 切两片都是 w 宽
                cut_y = rng.uniform(ymin + min_unit_cm, ymax - min_unit_cm)
                p1 = Polygon(np.array([[xmin, ymin], [xmax, ymin],
                                       [xmax, cut_y], [xmin, cut_y]]))
                p2 = Polygon(np.array([[xmin, cut_y], [xmax, cut_y],
                                       [xmax, ymax], [xmin, ymax]]))
            else:
                # 垂直切 (沿 x), 切两片都是 h 高
                cut_x = rng.uniform(xmin + min_unit_cm, xmax - min_unit_cm)
                p1 = Polygon(np.array([[xmin, ymin], [cut_x, ymin],
                                       [cut_x, ymax], [xmin, ymax]]))
                p2 = Polygon(np.array([[cut_x, ymin], [xmax, ymin],
                                       [xmax, ymax], [cut_x, ymax]]))
        elif max(w, h) >= 2 * min_unit_cm:
            # 短边已切不动, 沿长边切, 切下两片各有一条"中长边"
            if w >= h:
                cut_x = rng.uniform(xmin + min_unit_cm, xmax - min_unit_cm)
                p1 = Polygon(np.array([[xmin, ymin], [cut_x, ymin],
                                       [cut_x, ymax], [xmin, ymax]]))
                p2 = Polygon(np.array([[cut_x, ymin], [xmax, ymin],
                                       [xmax, ymax], [cut_x, ymax]]))
            else:
                cut_y = rng.uniform(ymin + min_unit_cm, ymax - min_unit_cm)
                p1 = Polygon(np.array([[xmin, ymin], [xmax, ymin],
                                       [xmax, cut_y], [xmin, cut_y]]))
                p2 = Polygon(np.array([[xmin, cut_y], [xmax, cut_y],
                                       [xmax, ymax], [xmin, ymax]]))
        else:
            # 已切到极限, 不可再切
            pieces.append(big); continue
        pieces.extend([p1, p2])

    return pieces


def guillotine_cuts(width_cm: float, height_cm: float,
                    n_pieces: int = 4, rng: random.Random | None = None,
                    min_unit_cm: float = 2.0,
                    ) -> list[Polygon]:
    """
    顺序直线切割: 递归地把当前最大矩形沿水平或垂直方向切一刀,
    直到达到 n_pieces 片。

    保证
    ----
    - 每片是矩形 -> 边数=4, 边长 ≥ 2cm (切割位置约束)
    - 至少 1 条边在外边 -> 所有矩形都满足 (田字格/直线切割产物天然满足)
    """
    if rng is None:
        rng = random.Random()

    pieces: list[Polygon] = [Polygon(np.array([
        [0, 0], [width_cm, 0], [width_cm, height_cm], [0, height_cm]
    ], dtype=np.float64))]

    attempts = 0
    while len(pieces) < n_pieces and attempts < 100:
        attempts += 1
        # 选当前面积最大的矩形切
        pieces.sort(key=lambda p: p.area, reverse=True)
        big = pieces.pop(0)
        xmin, ymin, xmax, ymax = big.bounding_box()
        w, h = xmax - xmin, ymax - ymin

        # 决定切割方向: 沿较长边切
        if w >= h:
            # 垂直切 (沿 x 方向)
            min_cut = xmin + C.MIN_EDGE_LEN_CM
            max_cut = xmax - C.MIN_EDGE_LEN_CM
            if max_cut <= min_cut:
                pieces.append(big); continue
            cut_x = rng.uniform(min_cut, max_cut)
            p1 = Polygon(np.array([[xmin, ymin], [cut_x, ymin],
                                   [cut_x, ymax], [xmin, ymax]]))
            p2 = Polygon(np.array([[cut_x, ymin], [xmax, ymin],
                                   [xmax, ymax], [cut_x, ymax]]))
        else:
            # 水平切 (沿 y 方向)
            min_cut = ymin + C.MIN_EDGE_LEN_CM
            max_cut = ymax - C.MIN_EDGE_LEN_CM
            if max_cut <= min_cut:
                pieces.append(big); continue
            cut_y = rng.uniform(min_cut, max_cut)
            p1 = Polygon(np.array([[xmin, ymin], [xmax, ymin],
                                   [xmax, cut_y], [xmin, cut_y]]))
            p2 = Polygon(np.array([[xmin, cut_y], [xmax, cut_y],
                                   [xmax, ymax], [xmin, ymax]]))
        pieces.extend([p1, p2])

    return pieces


# ===========================================================================
# 切割模式 3: 凸弦切割 (chord)  ★ 产生三角形/梯形/五边形/不规则四边形
# ===========================================================================
def _simplify_pts(pts: list, eps: float = 1e-6) -> np.ndarray:
    """
    清理顶点序列: 去相邻重复点 + 去共线点。
    返回 (M, 2) ndarray。用于把弦切割产生的退化顶点清理干净,
    使三角形/四边形/五边形的顶点数正确。
    """
    arr = np.asarray(pts, dtype=np.float64)
    if len(arr) == 0:
        return arr
    uniq = [arr[0]]
    for p in arr[1:]:
        if np.linalg.norm(p - uniq[-1]) > eps:
            uniq.append(p)
    if len(uniq) > 1 and np.linalg.norm(uniq[0] - uniq[-1]) <= eps:
        uniq.pop()
    uniq = np.asarray(uniq)
    n = len(uniq)
    keep = []
    for i in range(n):
        a, b, c = uniq[i - 1], uniq[i], uniq[(i + 1) % n]
        cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(cross) > eps:
            keep.append(b)
    return np.asarray(keep) if keep else uniq


def _is_convex(pts: np.ndarray, eps: float = 1e-9) -> bool:
    """判断多边形是否严格凸 (允许相邻共线, 但不允许凹)。"""
    n = len(pts)
    if n < 3:
        return False
    sign = 0
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(cross) < eps:
            continue
        s = 1 if cross > 0 else -1
        if sign == 0:
            sign = s
        elif s != sign:
            return False
    return True


def _sample_on_edge(V: list, i: int, n: int, L: float,
                    rng: random.Random, allow_vertex: bool) -> tuple[list, int | None]:
    """
    在边 (V[i] -> V[(i+1)%n]) 上采样一点。
    返回 (point_xy, vertex_idx_or_None)。
    - allow_vertex=True 且概率命中 -> 返回某个端点顶点 (用于产生三角形)
    - 否则在边内部取点, 保证到两端距离 >= L (保证切出的小边 >= 2cm)
    """
    a = V[i]
    b = V[(i + 1) % n]
    ex, ey = b[0] - a[0], b[1] - a[1]
    elen = math.hypot(ex, ey)
    # 概率贴顶点 (产生三角形); 仅在 allow_vertex=True 时调用方才会启用
    if allow_vertex and rng.random() < 0.85:
        idx = i if rng.random() < 0.5 else (i + 1) % n
        return [V[idx][0], V[idx][1]], idx
    # 边内部采样
    if elen <= 2 * L + 1e-9:
        # 边太短无法在内部留 >=L, 退化为贴顶点
        idx = i if rng.random() < 0.5 else (i + 1) % n
        return [V[idx][0], V[idx][1]], idx
    tmin = L / elen
    tmax = 1.0 - L / elen
    t = rng.uniform(tmin, tmax)
    return [a[0] + t * ex, a[1] + t * ey], None


def _split_by_chord(V: list, n: int,
                    i: int, P: list,
                    j: int, Q: list) -> tuple[list, list]:
    """
    用弦 P-Q 把环 V (CCW) 分成两块。P 在边 i, Q 在边 j (i != j)。
    返回 (块A, 块B) 的顶点列表 (未化简)。

    块A = P -> V[i+1] -> ... -> V[j] -> Q   (沿正向 i->j)
    块B = Q -> V[j+1] -> ... -> V[i] -> P   (沿正向 j->i 绕回)
    """
    fwd = []
    k = (i + 1) % n
    while True:
        fwd.append(V[k])
        if k == j:
            break
        k = (k + 1) % n
    A = [P] + fwd + [Q]

    bwd = []
    k = (j + 1) % n
    while True:
        bwd.append(V[k])
        if k == i:
            break
        k = (k + 1) % n
    B = [Q] + bwd + [P]
    return A, B


def _chord_split_convex(big: Polygon, rng: random.Random,
                        L: float) -> list[Polygon] | None:
    """
    对【凸】多边形 big 做一次弦切割: 任取两条不同边上的点 P、Q,
    用弦 PQ 把 big 分成两个凸多边形。天然密铺 (无重叠无空洞)。

    形态取决于 P、Q 落在哪些边:
    - 对角顶点 -> 两个三角形
    - 对边内点 -> 两个四边形 (梯形 / 不规则四边形)
    - 邻边 -> 三角形 + 五边形

    逐次随机尝试, 返回首个通过约束 (边数<=5, 边长>=L, 凸) 的 [块A, 块B];
    找不到返回 None。
    """
    V = big.vertices.tolist()
    n = len(V)
    if n < 3:
        return None

    for _ in range(60):
        # 形态意图 (决定弦连哪两条边、端点是否贴角):
        #   'opposite' 对边+内点  -> 两块四边形 (梯形/不规则四边形) [最常见]
        #   'neighbor'  邻边+内点  -> 三角形 + 五边形             [点缀]
        #   'corner'    对边+贴角  -> 三角形 + 四边形             [点缀]
        intent = rng.choices(
            ['opposite', 'neighbor', 'corner'], weights=[0.60, 0.25, 0.15])[0]
        if intent == 'neighbor':
            i = rng.randrange(n)
            j = (i + 1) % n                       # 邻边
            allow_v = False                        # 内点 -> 三角形+五边形
        elif intent == 'corner':
            i = rng.randrange(n)
            j = (i + n // 2) % n                   # 对边
            allow_v = True                         # 贴角 -> 三角形+四边形
        else:                                      # opposite
            i = rng.randrange(n)
            # 对边: j 取环上"正对面"的边。n=4 时两个候选都是 i+2(真对边);
            # n>4 时为 i+n//2 / i+(n+1)//2 二选一(均非邻边)。
            # 不用 ±1 抖动 —— n=4 时它会退化成邻边。
            j = (i + rng.choice([n // 2, (n + 1) // 2])) % n
            allow_v = False                        # 内点 -> 两块四边形
        if i == j:
            continue
        # P 在边 i, Q 在边 j (按意图决定是否允许贴顶点)
        P, _ = _sample_on_edge(V, i, n, L, rng, allow_vertex=allow_v)
        Q, _ = _sample_on_edge(V, j, n, L, rng, allow_vertex=allow_v)
        # 弦不能太短 (否则切出极小边)
        if math.hypot(P[0] - Q[0], P[1] - Q[1]) < L:
            continue

        A, B = _split_by_chord(V, n, i, P, j, Q)
        Av = _simplify_pts(A)
        Bv = _simplify_pts(B)
        if len(Av) < 3 or len(Bv) < 3:
            continue
        pa, pb = Polygon(Av), Polygon(Bv)
        # 面积下限: 太小的碎片在 detector 视觉识别时信噪比不足,
        # 且真实机械臂难以稳定抓取; 拒绝此类切割尝试, 换一组弦重试。
        if pa.area < CHORD_MIN_AREA_CM2 or pb.area < CHORD_MIN_AREA_CM2:
            continue
        if pa.validate_constraints() or pb.validate_constraints():
            continue
        if not _is_convex(Av) or not _is_convex(Bv):
            continue
        return [pa, pb]
    return None


def poly_cuts(width_cm: float, height_cm: float,
              n_pieces: int = 4,
              rng: random.Random | None = None) -> list[Polygon]:
    """
    凸弦切割: 从整个目标矩形开始, 递归地把当前最大块沿一条弦切成两个凸块,
    直到达到 n_pieces 片。

    产出形态(随机)
    ---------------
    - 直角梯形 / 不规则四边形 (最常见)
    - 三角形    (弦端点贴角时)
    - 五边形    (弦连两条邻边时)

    保证
    ----
    - 密铺: 弦切凸多形, 子块拼回 = 父块, 面积守恒, 无空洞无重叠
    - 凸性: 每次切割产物仍为凸, 便于后续视觉对齐算法
    - 边数 ≤ 5, 每条边 ≥ 2cm (生成时逐块校验, 不合规重切)
    - 至少 1 条外边: 递归弦切的每个产物天然继承大矩形外边
    """
    if rng is None:
        rng = random.Random()
    L = C.MIN_EDGE_LEN_CM
    base_seed = rng.randint(0, 1 << 30)

    def _one_run(seed: int) -> list[Polygon]:
        local_rng = random.Random(seed)
        pieces: list[Polygon] = [Polygon(np.array([
            [0, 0], [width_cm, 0], [width_cm, height_cm], [0, height_cm]
        ], dtype=np.float64))]
        attempts = 0
        while len(pieces) < n_pieces and attempts < 400:
            attempts += 1
            pieces.sort(key=lambda p: p.area, reverse=True)
            big = pieces.pop(0)
            two = _chord_split_convex(big, local_rng, L)
            if two is None:                     # 切不动, 放回换一块
                pieces.append(big)
                continue
            pieces.extend(two)
        return pieces

    # 外层重试: 每片必须至少有 1 条外边 (否则换种子重切)。
    # 弦切天然继承外边, 但极端情况下最后一片可能陷在中间,
    # 此时整体重切可保证最终产物合规。
    for attempt in range(50):
        pieces = _one_run(base_seed + attempt)
        if len(pieces) != n_pieces:
            continue
        if all(has_outer_edge(p, width_cm, height_cm) for p in pieces):
            return pieces
    # 兜底: 实在切不出全外边, 返回最后一次结果 (调用方 make_target_rect 会再校验抛错)
    return pieces


# ===========================================================================
# 外边约束检查
# ===========================================================================
def has_outer_edge(poly: Polygon, rect_w: float, rect_h: float,
                   tol: float = 0.01) -> bool:
    """
    检查多边形是否至少有一条边在目标矩形 (0,0)-(rect_w,rect_h) 的外边上。
    外边: x=0, x=rect_w, y=0, y=rect_h 这四条线段。
    """
    edges = poly.edges
    for (p0, p1) in edges:
        x0, y0 = p0; x1, y1 = p1
        # 是否落在某条外边线上
        on_left   = abs(x0) < tol and abs(x1) < tol
        on_right  = abs(x0 - rect_w) < tol and abs(x1 - rect_w) < tol
        on_top    = abs(y0) < tol and abs(y1) < tol
        on_bottom = abs(y0 - rect_h) < tol and abs(y1 - rect_h) < tol
        if on_left or on_right or on_top or on_bottom:
            return True
    return False


# ===========================================================================
# 主入口: 生成一个完整 TargetRect
# ===========================================================================
def make_target_rect(card_img: Image.Image,
                     rect_w: float, rect_h: float,
                     origin: tuple[float, float],
                     mode: CutMode = 'guillotine',
                     n_pieces: int = 4,
                     seed: int = 0,
                     strict_outer: bool = False) -> TargetRect:
    """
    用 card_img 作为牌面纹理, 切出一个 TargetRect。

    Parameters
    ----------
    card_img : 牌面 PIL 图 (尺寸应匹配 rect_w × rect_h @ dpi)
    rect_w, rect_h : 目标矩形尺寸 cm
    origin   : 目标矩形左下角在世界坐标 (A4) 的位置 cm
    mode     : 'grid' / 'guillotine' / 'poly' / 'guillotine_strict'
    n_pieces : 切成几片 (grid 模式忽略此参数)
    seed     : 随机种子
    strict_outer : True 时强制每片至少 1 条边 == target_w 或 target_h (便于 match.py)
    """
    rng = random.Random(seed)

    if mode == 'grid':
        polys = grid_cuts(rect_w, rect_h, rows=2, cols=2)
    elif mode == 'poly':
        polys = poly_cuts(rect_w, rect_h, n_pieces=n_pieces, rng=rng)
    elif mode == 'guillotine_strict':
        polys = guillotine_cuts_strict(rect_w, rect_h, n_pieces=n_pieces, rng=rng)
    else:
        polys = guillotine_cuts(rect_w, rect_h, n_pieces=n_pieces, rng=rng)

    # 校验所有约束, 并把每片【归一化】到自身 bbox 左下角对齐原点
    # 这样 piece.polygon 的 bbox 永远从 (0,0) 开始, 与纹理对齐,
    # 且 pose/target_pose 语义统一: 把归一化碎片摆到世界某处
    ox, oy = origin
    pieces: list[Piece] = []
    for i, p in enumerate(polys):
        errs = p.validate_constraints()
        if errs:
            raise ValueError(f"Piece {i} 约束违规: {errs}")
        if not has_outer_edge(p, rect_w, rect_h):
            raise ValueError(f"Piece {i} 无外边, 违反题目要求")

        # 归一化: 减去自身 bbox 原点
        bb = p.bounding_box()
        local_vertices = p.vertices - np.array([bb[0], bb[1]])
        local_poly = Polygon(local_vertices)

        tex = _crop_texture(card_img, p)
        # target_pose: 该碎片在目标矩形内的原始位置 + 目标矩形 origin
        piece = Piece(
            id=i,
            polygon=local_poly,
            texture=tex,
            target_pose=(ox + bb[0], oy + bb[1], 0.0),
        )
        pieces.append(piece)

    tr = TargetRect(width=rect_w, height=rect_h, origin=origin, pieces=pieces)
    errs = tr.validate_size()
    if errs:
        raise ValueError(f"TargetRect 尺寸违规: {errs}")
    return tr
