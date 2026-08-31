"""
detect_demo.py — 跑检测模块, 把检测结果与真值可视化对照
"""
import cv2
import numpy as np
from PIL import Image
from pathlib import Path

from . import constants as C
from .coordinates import world_to_image_point, world_to_image_points
from .texture import make_card_face
from .scatter import build_scene, render_scene
from .detector import extract_pieces, segment_foreground

OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output"


def draw_annotations(rgb: np.ndarray, pieces, color=(0, 200, 0), label_prefix="#") -> np.ndarray:
    """画检测框 + 中心 + 角度。"""
    out = rgb.copy()
    image_size = (rgb.shape[1], rgb.shape[0])
    for i, p in enumerate(pieces):
        # 中心
        center_px = world_to_image_point(p.centroid, image_size)
        cx, cy = (int(round(value)) for value in center_px)
        cv2.circle(out, (cx, cy), 8, color, 2)
        # 多边形顶点
        pts = np.rint(
            world_to_image_points(p.polygon.vertices, image_size)
        ).astype(np.int32)
        cv2.polylines(out, [pts], isClosed=True, color=color, thickness=2)
        # 编号
        cv2.putText(out, f"{label_prefix}{i}", (cx + 10, cy - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)
    return out


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    import math
    rect_w, rect_h = C.CARD_WIDTH_CM, C.CARD_HEIGHT_CM
    card = make_card_face(width_cm=rect_w, height_cm=rect_h,
                          rank='A', suit='spade')
    rect_origin = ((C.A4_W_CM - rect_w) / 2, 2.0)
    scene, scattered = build_scene(card_img=card,
                                   rect_w=rect_w, rect_h=rect_h,
                                   rect_origin=rect_origin,
                                   cut_mode='guillotine', n_pieces=4,
                                   seed=42)
    img = render_scene(scene, show_target_rect=False, show_scattered_ids=False)

    # ---- 检测 ----
    pieces = extract_pieces(img)
    print(f"检测到 {len(pieces)} 片碎片:")
    for i, p in enumerate(pieces):
        print(f"  #{i}: {p}")

    # ---- 真值 ----
    print()
    print("真值 (生成时散落位姿):")
    for sp in scattered:
        tx, ty, theta = sp.pose
        print(f"  id={sp.id}: t=({tx:.2f},{ty:.2f}), θ={math.degrees(theta):.1f}°")

    # ---- 可视化对照 ----
    annotated = draw_annotations(img, pieces, color=(0, 180, 0), label_prefix="D")
    image_size = (img.shape[1], img.shape[0])
    # 画真值轮廓 (红色)
    for sp in scattered:
        poly = sp.world_polygon()
        pts = np.rint(
            world_to_image_points(poly.vertices, image_size)
        ).astype(np.int32)
        cv2.polylines(annotated, [pts], isClosed=True, color=(220, 40, 40), thickness=2)
        cx_f, cy_f = world_to_image_point(poly.centroid, image_size)
        cx, cy = int(round(cx_f)), int(round(cy_f))
        cv2.circle(annotated, (cx, cy), 4, (220, 40, 40), -1)

    detect_path = OUTPUT_DIR / "detect_demo.png"
    Image.fromarray(annotated).save(detect_path)
    print(f"\n已保存: {detect_path}")

    # 单独保存 mask 调试
    mask, bg = segment_foreground(img)
    mask_path = OUTPUT_DIR / "detect_mask.png"
    Image.fromarray(mask).save(mask_path)
    print(f"前台 mask 已保存: {mask_path}")


if __name__ == "__main__":
    main()
