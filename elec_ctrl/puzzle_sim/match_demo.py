"""
match_demo.py — 端到端验证: 生成场景 -> 检测 -> 匹配 -> 评分 -> 可视化
"""
import math
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

from . import constants as C
from .coordinates import world_to_image_points
from .texture import make_card_face
from .scatter import build_scene, render_scene
from .detector import extract_pieces
from .match import solve_puzzle, evaluate_solution
from .geometry import Polygon, transform_points

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output"


def render_solution(rgb: np.ndarray, detected, target_rect_w, target_rect_h,
                    origin, scattered) -> np.ndarray:
    """把检测碎片按 scat 位置可视化."""
    out = rgb.copy()
    image_size = (rgb.shape[1], rgb.shape[0])
    ox, oy = origin
    for sp in scattered:
        world = sp.target_world_polygon()
        pts = np.rint(
            world_to_image_points(world.vertices, image_size)
        ).astype(np.int32)
        cv2.polylines(out, [pts], isClosed=True, color=(220, 40, 40), thickness=2)
    return out


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    rect_w, rect_h = C.CARD_WIDTH_CM, C.CARD_HEIGHT_CM
    rect_origin = ((C.A4_W_CM - rect_w) / 2, 2.0)
    # 使用 guillotine 切割: 4 片矩形边长不完全相同 (便于 match 区分)
    card = make_card_face(rect_w, rect_h, 'A', 'spade')
    scene, scattered = build_scene(
        card_img=card,
        rect_w=rect_w, rect_h=rect_h,
        rect_origin=rect_origin,
        cut_mode='guillotine', n_pieces=4, seed=42)
    img = render_scene(scene, show_target_rect=False, show_scattered_ids=False)
    print(f"场景已生成, 图像 {img.shape[1]}x{img.shape[0]} px")

    # ---- 检测 ----
    detected = extract_pieces(img)
    print(f"检测到 {len(detected)} 片碎片:")
    for i, d in enumerate(detected):
        print(f"  #{i}: edges={[round(float(x),3) for x in d.polygon.edge_lengths]} cm")

    # ---- 求解 ----
    print("\n求解中...")
    result = solve_puzzle(detected, target_w=rect_w, target_h=rect_h,
                          origin=rect_origin)
    print(result)
    if not result.is_valid:
        print("\n*** 求解失败 ***")
        print("违规:", result.constraint_violations)
        print("Diagnostics:", result.diagnostics)
        return

    print("\n解出的位姿 (piece_idx -> pose):")
    for pi, pose in result.poses.items():
        tx, ty, th = pose
        print(f"  #{pi}: t=({tx:.2f},{ty:.2f})cm, θ={math.degrees(th):.1f}°")

    print("\n真值 (target_pose):")
    gt_poses = {}
    for sp in scattered:
        gt_poses[sp.id] = sp.target_pose
        print(f"  id={sp.id}: t=({sp.target_pose[0]:.2f},{sp.target_pose[1]:.2f})cm, "
              f"θ={math.degrees(sp.target_pose[2]):.1f}°")

    # ---- 可视化 ----
    vis = img.copy()
    corners_px = world_to_image_points(
        [
            rect_origin,
            (rect_origin[0] + rect_w, rect_origin[1] + rect_h),
        ],
        (img.shape[1], img.shape[0]),
    )
    x0, x1 = sorted(int(round(v)) for v in corners_px[:, 0])
    y0, y1 = sorted(int(round(v)) for v in corners_px[:, 1])
    for xi in range(x0, x1, 12):
        cv2.line(vis, (xi, y0), (min(xi + 6, x1), y0), (0, 180, 60), 2)
        cv2.line(vis, (xi, y1), (min(xi + 6, x1), y1), (0, 180, 60), 2)
    for yi in range(y0, y1, 12):
        cv2.line(vis, (x0, yi), (x0, min(yi + 6, y1)), (0, 180, 60), 2)
        cv2.line(vis, (x1, yi), (x1, min(yi + 6, y1)), (0, 180, 60), 2)

    # 画真值 (红细线)
    for sp in scattered:
        world = sp.target_world_polygon()
        pts = np.rint(world_to_image_points(
            world.vertices,
            (img.shape[1], img.shape[0]),
        )).astype(np.int32)
        cv2.polylines(vis, [pts], isClosed=True, color=(220, 40, 40), thickness=1)

    # 画求解 (蓝粗线)
    for pi, pose in result.poses.items():
        d = detected[pi]
        world = Polygon(transform_points(d.polygon.vertices, pose))
        pts = np.rint(world_to_image_points(
            world.vertices,
            (img.shape[1], img.shape[0]),
        )).astype(np.int32)
        cv2.polylines(vis, [pts], isClosed=True, color=(40, 80, 220), thickness=2)

    output_path = OUTPUT_DIR / "match_demo.png"
    Image.fromarray(vis).save(output_path)
    print(f"\n可视化已保存: {output_path}")

    # ---- 顶点距离评估 ----
    print("\n顶点距离评估 (求解 vs 真值):")
    gt_polys = {sp.id: sp.target_world_polygon() for sp in scattered}
    for pi, pose in result.poses.items():
        sol = Polygon(transform_points(detected[pi].polygon.vertices, pose))
        best_id, best_d = None, float('inf')
        for gid, gp in gt_polys.items():
            d = 0.0
            for v in sol.vertices:
                d += float(np.min(np.linalg.norm(gp.vertices - v, axis=1)))
            d /= len(sol.vertices)
            if d < best_d:
                best_d, best_id = d, gid
        print(f"  #{pi} (求解) <-> id={best_id} (真值): 顶点平均距离 = {best_d:.3f} cm"
              f" {'✓' if best_d <= 2.0 else '✗ > 2cm'}")


if __name__ == "__main__":
    main()
