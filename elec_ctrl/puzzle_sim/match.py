"""
match.py — 拼图几何匹配求解器 (锚边枚举版)  ⚠️ 已被 plan_pieces.py 取代

⚠️ 状态说明
-----------
本模块的"锚边枚举 + 评分"求解路径 (solve_puzzle) 在矩形碎片场景下会退化:
每片 4 条边都可能 ≈ target 边长, 导致组合爆炸 + 评分不可靠。

**新代码请使用 `plan_pieces._match_detected_to_targets`**, 它采用
SVD 刚体拟合 + 全局最小代价匹配 (4! 枚举), 鲁棒性远优于本模块。

本文件保留作为:
- 锚边几何工具 (_solve_pose_from_anchor, _build_candidates_for_piece) 仍可复用
- 纹理评分钩子 texture_score (2-b 阶段待实现)
- 单元测试与历史参考

运行期调用 solve_puzzle 会发出 DeprecationWarning。

题目核心
--------
给定 N=4 片检测碎片 (多边形 + 中心 + 角度) 和目标矩形 (w, h) cm,
要求解出每片的目标位姿 (tx, ty, theta), 使 4 片拼合恰好等于目标矩形。

核心算法 (历史实现)
-------------------
1. 锚边 (anchor edge) 枚举:
   - 每片至少 1 条边 ≈ target_w 或 ≈ target_h
   - 枚举 "该边贴 target 哪条外边" (TOP/RIGHT/BOTTOM/LEFT)
   - 且该边在 target 外边上有两种朝向 (起点朝左/右)

2. 由锚边求位姿:
   - 已知 inner edge 的两个端点 P0, P1 (多边形局部坐标)
   - 知道它们应该落在 target 上的哪两个世界点
   - 由 2D 刚体变换, 求 (tx, ty, theta)

3. 评分:
   - 边长匹配 (各边长 vs target 总长)
   - 顶点匹配 (各片拼合后顶点 vs target 4 角距离)
   - 重叠惩罚 (两片 SAT 相交)
   - 覆盖惩罚 (4 片并集 vs target IOU)
   - 纹理评分 (2-b 钩子, 2-a 时返回 0.5)

运行复杂度
----------
N=4, 4 外边 × 2 朝向 ≤ 8 候选/片, 4 片 ≤ 8^4 = 4096 组合;
加上边长预过滤, 实际 < 256 组合, 毫秒级。
"""
from __future__ import annotations

import itertools
import math
import warnings
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from . import constants as C
from .geometry import Polygon, Piece, Scene, transform_points
from .detector import DetectedPiece
from .overlap import polygons_overlap


# ===========================================================================
# 配置常量
# ===========================================================================
EDGE_TOL_CM: float = 0.50          # 边长匹配容差 (cm): 允许 0.5cm 误差
MIN_OUTER_EDGE_MATCHES: int = 1    # 每片至少 1 条外边匹配
MAX_CANDIDATES_PER_PIECE: int = 8   # 每片最多枚举多少锚边组合
COST_NO_SOLUTION: float = 1e6


# 允许的边长匹配范围:
# 题目: target 9x5 ~ 12x9 cm, 短边 s ∈ [5,9], 长边 l ∈ [9,12]
# 题目实际是矩形=任意 (w, h) 但 5 ≤ min(w,h) ≤ 9, 9 ≤ max(w,h) ≤ 12
# 允许外边边长 ∈ [0.5*min(w,h), 1.05*max(w,h)]
def _allowed_edge_lengths(target_w: float, target_h: float) -> tuple[float, float]:
    short = min(target_w, target_h)
    long = max(target_w, target_h)
    return (0.4 * short, 1.10 * long)


# 外边枚举
OUTER_TOP = 'TOP'
OUTER_RIGHT = 'RIGHT'
OUTER_BOTTOM = 'BOTTOM'
OUTER_LEFT = 'LEFT'
OUTER_EDGES = [OUTER_TOP, OUTER_RIGHT, OUTER_BOTTOM, OUTER_LEFT]


# ===========================================================================
# 结果类型
# ===========================================================================
@dataclass
class SolveResult:
    """求解结果。"""
    poses: dict[int, tuple[float, float, float]] = field(default_factory=dict)
    cost: float = COST_NO_SOLUTION
    confidence: float = 0.0
    constraint_violations: list[str] = field(default_factory=list)
    texture_scores: dict[int, float] = field(default_factory=dict)
    diagnostics: dict = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return (
            self.cost < COST_NO_SOLUTION / 2
            and len(self.poses) > 0
            and not self.constraint_violations
        )

    def __repr__(self) -> str:
        if not self.is_valid:
            return f"SolveResult(INVALID cost={self.cost:.2f}, violations={self.constraint_violations})"
        return (f"SolveResult(cost={self.cost:.3f}, confidence={self.confidence:.2f}, "
                f"poses={len(self.poses)})")


# ===========================================================================
# 锚边候选
# ===========================================================================
@dataclass
class AnchorCandidate:
    """某片某条边贴在 target 某外边上的候选。"""
    piece_idx: int
    edge_idx: int           # 多边形的边序号
    outer_edge: str         # OUTER_TOP/RIGHT/BOTTOM/LEFT
    reversed: bool          # 该边起点是否翻转 (P0<->P1)
    pose: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def __repr__(self) -> str:
        return (f"Anchor(piece={self.piece_idx}, edge={self.edge_idx}, "
                f"outer={self.outer_edge}, rev={self.reversed})")


def _edge_length_matches(length: float, target: float,
                         tol: float = EDGE_TOL_CM) -> bool:
    return abs(length - target) <= tol


def _build_candidates_for_piece(piece: DetectedPiece,
                                target_w: float, target_h: float,
                                ) -> list[AnchorCandidate]:
    """
    对单片生成所有可能的锚边候选。
    要求: 该边长度与 target_w 或 target_h 匹配 (在 EDGE_TOL_CM 内)。

    题目约束: 矩形两条边长为 (短边, 长边) = (s, l), s ∈ [5,9], l ∈ [9,12]
    现场给定 (target_w, target_h), 可能 s=w 或 s=h。
    """
    out: list[AnchorCandidate] = []
    edges = piece.polygon.edges
    # target 的两条边长集合
    target_lengths = []
    for L, outer in [(target_w, [OUTER_TOP, OUTER_BOTTOM]),
                     (target_h, [OUTER_LEFT, OUTER_RIGHT])]:
        if 0 < L:  # 防御
            for o in outer:
                target_lengths.append((L, o))
    for ei, (p0, p1) in enumerate(edges):
        length = float(np.linalg.norm(p1 - p0))
        matched = False
        for target_len, outer in target_lengths:
            if _edge_length_matches(length, target_len):
                for rev in (False, True):
                    out.append(AnchorCandidate(
                        piece_idx=-1,
                        edge_idx=ei,
                        outer_edge=outer,
                        reversed=rev,
                    ))
                matched = True
        # 即使没匹配也允许继续 (后续评分会淘汰)
    return out


def _solve_pose_from_anchor(piece: DetectedPiece,
                            edge_idx: int,
                            outer_edge: str,
                            reversed_edge: bool,
                            target_w: float, target_h: float,
                            origin: tuple[float, float]
                            ) -> Optional[tuple[float, float, float]]:
    """
    由 "该片的 edge_idx 边贴在 target 的 outer_edge 外边上, 翻转=rev"
    反求目标位姿 (tx, ty, theta)。

    思路: 该边在世界坐标下, 起点应落在 origin 上的某点。
    """
    # 多边形边 (端点 P0, P1)
    edges = piece.polygon.edges
    P0, P1 = edges[edge_idx]                  # 多边形局部坐标 (cm)
    if reversed_edge:
        P0, P1 = P1, P0

    # 沿外边的方向 (世界 cm)
    if outer_edge == OUTER_TOP:
        # 沿 x 轴正方向, y = origin.y
        world_dir = np.array([1.0, 0.0])
        world_origin = np.array([origin[0], origin[1]])
    elif outer_edge == OUTER_BOTTOM:
        world_dir = np.array([1.0, 0.0])
        world_origin = np.array([origin[0], origin[1] + target_h])
    elif outer_edge == OUTER_LEFT:
        world_dir = np.array([0.0, 1.0])
        world_origin = np.array([origin[0], origin[1]])
    elif outer_edge == OUTER_RIGHT:
        world_dir = np.array([0.0, 1.0])
        world_origin = np.array([origin[0] + target_w, origin[1]])
    else:
        return None

    # 边长 (我们已知 P0-P1 在世界中也应 = target_w/h)
    edge_len = float(np.linalg.norm(P1 - P0))
    # 在世界方向上铺 edge_len
    P0_world = world_origin
    P1_world = P0_world + world_dir * edge_len

    # 求 2D 刚体变换: 把 P0_local -> P0_world, P1_local -> P1_world
    # theta = atan2(世界方向与局部方向的夹角)
    local_vec = P1 - P0
    local_angle = math.atan2(float(local_vec[1]), float(local_vec[0]))
    target_angle = math.atan2(float(world_dir[1]), float(world_dir[0]))
    theta = target_angle - local_angle
    # 把 P0 转到 P0_world
    c, s = math.cos(theta), math.sin(theta)
    R = np.array([[c, -s], [s, c]])
    P0_rot = R @ P0
    tx = float(P0_world[0] - P0_rot[0])
    ty = float(P0_world[1] - P0_rot[1])
    return (tx, ty, theta)


# ===========================================================================
# 主求解器
# ===========================================================================
def solve_puzzle(detected: list[DetectedPiece],
                 target_w: float, target_h: float,
                 origin: tuple[float, float] = (0.0, 0.0),
                 min_outer_match: int = MIN_OUTER_EDGE_MATCHES,
                 ) -> SolveResult:
    """
    主求解器。

    Parameters
    ----------
    detected : list[DetectedPiece]
        检测器输出 (N ≤ 4)
    target_w, target_h : float
        目标矩形尺寸 cm
    origin : (x, y) cm
        目标矩形左下角在世界坐标系位置 (A4 内)
    min_outer_match : int
        每片至少需要 1 条外边匹配 (题目约束)

    Returns
    -------
    SolveResult
    """
    # ⚠️ 弃用提示: 请改用 plan_pieces._match_detected_to_targets
    warnings.warn(
        "match.solve_puzzle 的锚边枚举法在矩形碎片场景下退化, "
        "新代码请使用 plan_pieces._match_detected_to_targets (SVD 刚体拟合 + "
        "全局最小代价匹配)。本函数保留作历史参考。",
        DeprecationWarning,
        stacklevel=2,
    )

    # ---- 校验输入 ----
    if not detected:
        return SolveResult(constraint_violations=["no detected pieces"])
    n = len(detected)
    if n < 3:
        return SolveResult(constraint_violations=[f"too few pieces: {n} (need >= 3)"])

    # ---- 步 1: 每片构建锚边候选 ----
    candidates_per_piece: list[list[AnchorCandidate]] = []
    for pi, p in enumerate(detected):
        cands = _build_candidates_for_piece(p, target_w, target_h)
        for c in cands:
            c.piece_idx = pi
        if len(cands) == 0:
            return SolveResult(constraint_violations=[
                f"piece {pi}: no edge matches target dimensions"])
        candidates_per_piece.append(cands)

    # ---- 步 2: 预过滤 — 至少 min_outer_match 种外边类型被覆盖 ----
    # 每个片至少 1 条外边匹配 (题目硬约束)
    # 注意: 我们枚举了片到 (outer_edge, edge_idx, rev), 实际候选数可能 > 8
    # 限制组合数: 每片最多取 MAX_CANDIDATES_PER_PIECE 个
    for i in range(n):
        if len(candidates_per_piece[i]) > MAX_CANDIDATES_PER_PIECE:
            candidates_per_piece[i] = candidates_per_piece[i][:MAX_CANDIDATES_PER_PIECE]

    # ---- 步 3: 全枚举组合 ----
    best: SolveResult = SolveResult()
    combos = itertools.product(*candidates_per_piece)

    n_combinations = 1
    for c in candidates_per_piece:
        n_combinations *= len(c)

    for combo in combos:
        poses = solve_pose_for_combo(detected, combo, target_w, target_h, origin)
        if poses is None:
            continue
        result = evaluate_solution(poses, detected, target_w, target_h, origin)
        if result.cost < best.cost:
            best = result
            if result.cost < 0.05:
                # 几乎完美, 提早返回
                break

    # ---- 步 4: 加诊断信息 ----
    if best.is_valid:
        best.diagnostics = {
            'n_combinations': n_combinations,
            'n_candidates_per_piece': [len(c) for c in candidates_per_piece],
        }
    return best


def solve_pose_for_combo(detected: list[DetectedPiece],
                         combo: tuple[AnchorCandidate, ...],
                         target_w: float, target_h: float,
                         origin: tuple[float, float],
                         ) -> Optional[dict[int, tuple[float, float, float]]]:
    """
    由一组锚边候选 (4 片各 1 个), 反求每片的目标位姿。
    返回 None 表示组合非法 (如某片 pose 不可解)。
    """
    poses: dict[int, tuple[float, float, float]] = {}
    for cand in combo:
        pose = _solve_pose_from_anchor(
            detected[cand.piece_idx], cand.edge_idx, cand.outer_edge,
            cand.reversed, target_w, target_h, origin)
        if pose is None:
            return None
        # 一片只取一个 pose, 后续按 id 覆盖
        poses[cand.piece_idx] = pose
    if len(poses) != len(detected):
        return None
    return poses


# ===========================================================================
# 评分
# ===========================================================================
def evaluate_solution(poses: dict[int, tuple[float, float, float]],
                      detected: list[DetectedPiece],
                      target_w: float, target_h: float,
                      origin: tuple[float, float]) -> SolveResult:
    """
    评分一组候选位姿。
    cost = 边长匹配误差 + 顶点匹配误差 + 重叠惩罚 + 覆盖惩罚 - 纹理加分
    """
    # 1. 计算每片的目标位姿下的多边形
    polys_world: list[Polygon] = []
    for i, d in enumerate(detected):
        if i not in poses:
            return SolveResult(poses=poses, cost=COST_NO_SOLUTION,
                               constraint_violations=[f"no pose for piece {i}"])
        p = Polygon(transform_points(d.polygon.vertices, poses[i]))
        polys_world.append(p)

    # 2. 边长匹配
    target_perimeter = 2 * (target_w + target_h)
    sum_piece_perim = sum(p.edge_lengths.sum() for p in polys_world)
    edge_cost = abs(sum_piece_perim - target_perimeter) / target_perimeter

    # 3. 重叠惩罚 (任意两片 SAT 相交)
    overlap_penalty = 0.0
    for i in range(len(polys_world)):
        for j in range(i + 1, len(polys_world)):
            if polygons_overlap(polys_world[i], polys_world[j], margin=-0.2):
                overlap_penalty += 1.0

    # 4. 覆盖检查 — 4 片并集应≈ target 矩形
    # 用 SAT: 如果 4 片并集 ∪ 相交 == target 矩形面积, 即 "刚好覆盖"
    # 简化: 各片在 target 矩形内 + 总面积 ≈ target area
    target_area = target_w * target_h
    pieces_area = sum(p.area for p in polys_world)
    coverage_cost = abs(pieces_area - target_area) / target_area

    # 5. 顶点匹配 — 各片所有顶点距 [origin, origin+w, origin+h] 矩形的最近边 ≤ 阈值
    # (由于不可能所有顶点都贴 target 边, 用更弱的: 各片顶点都被 target 矩形覆盖)
    target_poly = Polygon(np.array([
        [origin[0], origin[1]],
        [origin[0] + target_w, origin[1]],
        [origin[0] + target_w, origin[1] + target_h],
        [origin[0], origin[1] + target_h],
    ]))
    containment_cost = 0.0
    for p in polys_world:
        outside = sum(1 for v in p.vertices if not target_poly.contains(v))
        containment_cost += outside * 0.5

    # 6. 纹理钩子 (2-b 用, 2-a 阶段返回 0.5)
    texture_avg = 0.5

    # 总成本
    cost = (
        0.5 * edge_cost
        + 1.0 * containment_cost
        + 2.0 * overlap_penalty
        + 1.0 * coverage_cost
        - 0.3 * texture_avg
    )

    violations: list[str] = []
    if overlap_penalty > 0:
        violations.append(f"{int(overlap_penalty)} overlapping pair(s)")
    if containment_cost > 0.5:
        violations.append(f"vertices outside target bbox (cost={containment_cost:.2f})")

    confidence = max(0.0, 1.0 - cost)

    return SolveResult(
        poses=poses,
        cost=max(0.0, cost),
        confidence=confidence,
        constraint_violations=violations,
        texture_scores={i: 0.5 for i in range(len(detected))},
    )


# ===========================================================================
# 2-b 钩子: 纹理评分
# ===========================================================================
def texture_score(tex_a: np.ndarray, tex_b: np.ndarray,
                  edge_px: int = 20) -> float:
    """
    两片纹理在某邻接边处的不相似度 (0~1, 越小越一致)。

    2-a 阶段占位: 任何两片都返回 0.5 (中性)。
    2-b 阶段应替换为: 沿邻接边两侧 edge_px 像素带的颜色/梯度匹配,
    数字一致 → 接近 0, 不一致 → 接近 1。
    """
    # 占位
    return 0.5
