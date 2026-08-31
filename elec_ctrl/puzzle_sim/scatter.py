"""
scatter.py — 把已切好的碎片随机散落到机械臂散落区，并渲染成俯拍图

任务流程
--------
1. 接收 TargetRect (含真值碎片)
2. 为每片生成一个随机位姿 (平移 + 旋转), 满足:
   - 碎片位于内部上半区；输出后位于机械臂散落区
     14.85 < x <= 29.7 cm（x = 14.85 cm 不可作为中心）
   - 碎片之间不重叠 (AABB 快拒 + 精确 SAT 多边形相交)
3. 渲染: 把每片按其散落位姿贴到 A4 背景上 (含旋转), 输出俯拍 RGB 图

输出
----
Scene 对象 (含散落碎片 + ground_truth) + 渲染好的 numpy 图像
"""
from __future__ import annotations

import math
import random
from dataclasses import replace

import numpy as np
from PIL import Image, ImageDraw

from . import constants as C
from .coordinates import world_to_image_point, world_to_image_points
from .geometry import Piece, Polygon, Scene, TargetRect, transform_points
from .overlap import polygons_overlap


# ===========================================================================
# 随机散落位姿生成 (拒绝采样, 防重叠)
# ===========================================================================
def _polygon_in_pose(poly: Polygon, pose) -> Polygon:
    return Polygon(transform_points(poly.vertices, pose))


# 0.3 cm 间隙: 与 ALGO_TARGET_TOLERANCE_CM 对齐, 视觉/物理安全距离
_PIECE_GAP_CM: float = 0.3


def _is_rectangle(poly: Polygon, atol: float = 1e-7) -> bool:
    """当前切割结果是否为矩形；矩形优先使用随机正交角，避免无谓的旋转后膨胀。"""
    if poly.n_vertices != 4:
        return False
    e = poly.edges[:, 1] - poly.edges[:, 0]
    lengths = np.linalg.norm(e, axis=1)
    if np.any(lengths < atol):
        return False
    # 相邻边垂直，且对边平行
    dots = np.sum(e * np.roll(e, -1, axis=0), axis=1)
    cross = e[:, 0] * np.roll(e, -1, axis=0)[:, 1] - e[:, 1] * np.roll(e, -1, axis=0)[:, 0]
    return (np.all(np.abs(dots) <= atol * lengths * np.roll(lengths, -1)) and
            np.all(np.abs(cross) > atol))


def _pieces_overlap(world: Polygon, others: list[Polygon]) -> bool:
    """
    检测 world 与已摆放碎片列表中任一是否重叠。

    两层判定:
      1) AABB 快拒 (O(N)): 若 AABB 间隔 > gap ⇒ 一定不交, 直接 false
      2) 精确 SAT: 仅对通过 AABB 过滤的极少数候选调用 polygons_overlap

    注: AABB "间隔 > gap" 等价于 AABB 不交 (考虑 gap 间隙),
        这里用 gap >= _PIECE_GAP_CM 与下方 SAT 的 "gap >= margin" 语义一致。
    """
    wbb = world.bounding_box()
    for p in others:
        pbb = p.bounding_box()
        # 任一轴上 AABB 间隔 ≥ gap ⇒ AABB 不相交 (考虑 gap 间隙)
        gap_x = max(pbb[0] - wbb[2], wbb[0] - pbb[2])
        gap_y = max(pbb[1] - wbb[3], wbb[1] - pbb[3])
        if gap_x >= _PIECE_GAP_CM or gap_y >= _PIECE_GAP_CM:
            # 任一轴已分离, 多边形一定不交
            continue
        # AABB 间隔不足: 调用精确 SAT 确认
        if polygons_overlap(world, p, margin=_PIECE_GAP_CM):
            return True
    return False


def scatter_pieces(target_rect: TargetRect,
                   seed: int = 0,
                   max_rot_attempts: int = 4000) -> list[Piece]:
    """
    为 TargetRect 中的每片生成散落位姿, 返回带 pose 的 Piece 列表。

    约束
    ----
    - 所有碎片落在内部上半区；输出后对应机械臂散落区
      14.85 < x <= 29.7 cm（x = 14.85 cm 不可作为中心）
    - 碎片之间不重叠 (AABB 快拒 + SAT 精确判定, 含 0.3 cm 安全间隙)
    - 输出列表按 piece.id 升序, 便于真值对照
    """
    rng = random.Random(seed)
    margin = 1.0   # 离纸边 1cm
    x_lo, x_hi = margin, C.A4_W_CM - margin
    y_lo, y_hi = C.A4_MID_Y + margin, C.A4_H_CM - margin

    # 先放面积最大的碎片，减少大块在末尾无可用空间导致的拒绝采样失败；
    # 返回时再按 id 排序，外部真值对照顺序不变。
    pieces_sorted = sorted(target_rect.pieces,
                           key=lambda p: p.polygon.area,
                           reverse=True)
    placed: list[Piece] = []
    placed_polys: list[Polygon] = []

    for piece in pieces_sorted:
        # piece.polygon 已归一化: bbox 从 (0,0) 开始
        local_poly = piece.polygon
        local_w = local_poly.vertices[:, 0].max()
        local_h = local_poly.vertices[:, 1].max()

        success = False
        # 矩形碎片在 AABB 离散角度下采样 (0°, 90°, 180°, 270°), 大幅提升成功率;
        # 其它碎片维持全 0~2π 随机采样。
        is_rect = _is_rectangle(local_poly)
        for attempt_idx in range(max_rot_attempts):
            if is_rect and attempt_idx < 16:
                # 离散正交角 + 小幅扰动
                base = (attempt_idx // 4) * (math.pi / 2)
                jitter = rng.uniform(-0.05, 0.05)
                theta = base + jitter
            else:
                theta = rng.uniform(0, 2 * math.pi)
            rotated = _polygon_in_pose(local_poly, (0.0, 0.0, theta))
            rb = rotated.bounding_box()                 # 旋转后 AABB
            rw, rh = rb[2] - rb[0], rb[3] - rb[1]
            # 旋转后 AABB 必须能放得下
            if rw > (x_hi - x_lo) or rh > (y_hi - y_lo):
                continue
            # 在旋转后 AABB 左下角空间内随机抽 tx, ty
            tx = rng.uniform(x_lo - rb[0], x_hi - rb[2])
            ty = rng.uniform(y_lo - rb[1], y_hi - rb[3])
            pose = (tx, ty, theta)

            world = _polygon_in_pose(local_poly, pose)
            wbb = world.bounding_box()
            if (wbb[0] < x_lo or wbb[2] > x_hi or
                wbb[1] < y_lo or wbb[3] > y_hi):
                continue
            # 与已摆放碎片不重叠 (AABB 快拒 + SAT 精确)
            if _pieces_overlap(world, placed_polys):
                continue
            # 通过
            new_piece = replace(piece, pose=pose)
            placed.append(new_piece)
            placed_polys.append(world)
            success = True
            break

        if not success:
            # 不允许带重叠的退化输出，否则生成的测试数据违反题目“随机不重叠摆放”。
            raise RuntimeError(
                f"Piece {piece.id} 在 {max_rot_attempts} 次尝试后仍无法无重叠摆放；"
                "请减小碎片尺寸、降低片数或增大散落区有效范围"
            )

    # 仍按 id 升序返回
    placed.sort(key=lambda p: p.id)
    placed_polys = [_polygon_in_pose(p.polygon, p.pose) for p in placed]
    return placed


def build_scene(card_img: Image.Image,
                rect_w: float, rect_h: float,
                rect_origin: tuple[float, float],
                cut_mode='guillotine', n_pieces: int = 4,
                seed: int = 0,
                scatter_retries: int = 50) -> tuple[Scene, list[Piece]]:
    """
    一站式: 切牌 + 散落, 返回 (Scene, 散落碎片列表)。

    切割用 seed 固定 (保证真值可复现); 散落姿态若摆不下则递增散落种子
    重试 (切割真值不变, 只换摆法), 最多 scatter_retries 次。
    """
    from .cutter import make_target_rect
    tr = make_target_rect(card_img, rect_w, rect_h, rect_origin,
                          mode=cut_mode, n_pieces=n_pieces, seed=seed)
    scattered: list[Piece] | None = None
    last_err: Exception | None = None
    for k in range(scatter_retries):
        try:
            scattered = scatter_pieces(tr, seed=seed + 1000 * k)
            break
        except RuntimeError as e:
            last_err = e
    if scattered is None:
        raise RuntimeError(
            f"散落失败: 切割真值已固定但 {scatter_retries} 个散落种子均摆不下。"
            f"请减小目标矩形尺寸或降低片数。最近错误: {last_err}")
    gt = {p.id: p.target_pose for p in tr.pieces}
    scene = Scene(target_rect=tr, scattered_pieces=scattered,
                  ground_truth=gt, seed=seed)
    return scene, scattered


# ===========================================================================
# 俯拍渲染
# ===========================================================================
def _rotate_texture(texture: np.ndarray, theta: float) -> tuple[np.ndarray, np.ndarray]:
    """
    把碎片纹理旋转 theta 弧度, 返回 (rotated_rgb, alpha_mask)。
    旋转后空白区域 alpha=0。
    """
    H, W = texture.shape[:2]
    # 用 PIL 旋转, 白色背景 -> 后续需要 alpha
    img = Image.fromarray(texture, 'RGB')
    # 生成 alpha: 任何非纯白? 不行, 纹理里可能有白。
    # 改用: 把纹理贴在带 alpha 的 RGBA 上, 旋转后保持 alpha
    rgba = img.convert('RGBA')
    # 把"图像像素"全设 alpha=255 (整张矩形块都是不透明的, 因为 Piece 本身就是矩形纸片)
    alpha = np.full((H, W), 255, dtype=np.uint8)
    rgba.putalpha(alpha)
    deg = math.degrees(theta)
    rot = rgba.rotate(deg, expand=True, resample=Image.BILINEAR)
    rot_arr = np.array(rot)
    return rot_arr[:, :, :3], rot_arr[:, :, 3]


def render_scene(scene: Scene, dpi: int = C.PX_PER_CM,
                 show_target_rect: bool = True,
                 show_scattered_ids: bool = True) -> np.ndarray:
    """
    把 Scene 渲染成俯拍 RGB 图 (H, W, 3) uint8。

    show_target_rect : 是否画出内部下半区目标矩形轮廓（真值辅助线）
    show_scattered_ids: 是否在内部上半区每片碎片上标注 id

    实现采用纯 ndarray + OpenCV 流水线 (避免 PIL 不可变问题)。
    """
    import cv2

    W_px = int(C.A4_W_CM * dpi)
    H_px = int(C.A4_H_CM * dpi)

    # 1. 背景 (RGB)
    canvas = np.full((H_px, W_px, 3), C.COLOR_BACKGROUND, dtype=np.uint8)

    # 2. 分界线 (A4 中线)
    mid_y_px = int(round(world_to_image_point(
        (0.0, C.A4_MID_Y),
        (W_px, H_px),
    )[1]))
    line_w = max(1, int(C.DIVIDER_LINE_WIDTH_CM * dpi))
    cv2.line(canvas, (0, mid_y_px), (W_px, mid_y_px),
             C.COLOR_DIVIDER, thickness=line_w)

    # 3. 内部下半区: 画目标矩形轮廓 (真值, 绿色虚线)
    if show_target_rect:
        ox, oy = scene.target_rect.origin
        w, h = scene.target_rect.width, scene.target_rect.height
        corners_px = world_to_image_points(
            [(ox, oy), (ox + w, oy + h)],
            (W_px, H_px),
        )
        x0, x1 = sorted(int(round(value)) for value in corners_px[:, 0])
        y0, y1 = sorted(int(round(value)) for value in corners_px[:, 1])
        _draw_dashed_rect(canvas, (x0, y0, x1, y1),
                          C.COLOR_TARGET_RECT, dash=10, thickness=2)

    # 4. 内部上半区: 贴散落碎片 (用仿射变换精确对齐)
    for piece in scene.scattered_pieces:
        if piece.pose is None:
            continue
        _paste_piece_affine(canvas, piece, dpi)

    # 5. 内部上半区: 标注 id
    if show_scattered_ids:
        for piece in scene.scattered_pieces:
            if piece.pose is None:
                continue
            c = _polygon_in_pose(piece.polygon, piece.pose).centroid
            cx_f, cy_f = world_to_image_point(c, (W_px, H_px))
            cx, cy = int(round(cx_f)), int(round(cy_f))
            cv2.putText(canvas, f"#{piece.id}", (cx - 10, cy),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                        (0, 0, 200), 2, cv2.LINE_AA)

    return canvas


def _draw_dashed_rect(img: np.ndarray, box: tuple[int, int, int, int],
                      color, dash: int = 10, thickness: int = 2) -> None:
    """画虚线矩形 (cv2 无原生虚线, 用短线段拼)。"""
    x0, y0, x1, y1 = box
    import cv2
    # 上/下边
    x = x0
    while x < x1:
        cv2.line(img, (x, y0), (min(x + dash, x1), y0), color, thickness)
        cv2.line(img, (x, y1), (min(x + dash, x1), y1), color, thickness)
        x += dash * 2
    # 左/右边
    y = y0
    while y < y1:
        cv2.line(img, (x0, y), (x0, min(y + dash, y1)), color, thickness)
        cv2.line(img, (x1, y), (x1, min(y + dash, y1)), color, thickness)
        y += dash * 2


def _paste_piece_affine(canvas: np.ndarray, piece: Piece, dpi: int) -> None:
    """
    用仿射变换把 piece 纹理精确贴到 canvas 上对应位姿 (就地修改 canvas)。

    几何对齐
    --------
    局部多边形顶点 (cm, 相对自身 bbox 左上) -> 局部像素
    局部顶点经 pose 变换 -> 世界 cm -> 世界像素
    用前 3 对点求仿射矩阵 M, cv2.warpAffine 把整张纹理贴过去。
    多边形外的像素 (BORDER_CONSTANT 白) 通过 mask 抹掉。
    """
    import cv2

    local_poly = piece.polygon
    bb = local_poly.bounding_box()
    tex = piece.texture

    # 局部多边形顶点 -> 局部像素 (减 bbox 原点)
    local_pts_cm = local_poly.vertices
    local_px = (local_pts_cm - np.array([bb[0], bb[1]])) * dpi

    # 经 pose 变换后的世界像素
    world_cm = transform_points(local_pts_cm, piece.pose)
    H, W = canvas.shape[:2]
    world_px = world_to_image_points(world_cm, (W, H))

    # 仿射矩阵 (前 3 个顶点)
    src = local_px[:3].astype(np.float32)
    dst = world_px[:3].astype(np.float32)
    M = cv2.getAffineTransform(src, dst)

    warped = cv2.warpAffine(tex, M, (W, H),
                            flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT,
                            borderValue=(255, 255, 255))

    # mask: 多边形内为 255
    mask = np.zeros((H, W), dtype=np.uint8)
    poly_px = world_px.astype(np.int32).reshape(-1, 1, 2)
    cv2.fillPoly(mask, [poly_px], 255)

    # 合成: 多边形内取 warped, 外保留 canvas
    np.copyto(canvas, warped, where=mask[:, :, None] > 0)
