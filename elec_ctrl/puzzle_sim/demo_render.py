"""
demo_render.py — 第一阶段交付: 跑出第一张可视化图

验证目标
--------
1. 程序合成扑克牌牌面 (PIL 绘制)
2. 切割成 4 片满足题目约束的多边形
3. 随机散落到 A4 上半区
4. 渲染成俯拍图 + 保存 PNG

运行
----
    python -m puzzle_sim.demo_render              # 随机种子
    python -m puzzle_sim.demo_render --seed 42    # 固定种子 (可复现)
"""
from __future__ import annotations

import argparse
import random
from pathlib import Path

import numpy as np
from PIL import Image

from . import constants as C
from .texture import make_card_face
from .scatter import build_scene, render_scene
from .cutter import make_target_rect


OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output"


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    parser = argparse.ArgumentParser(description="渲染拼图俯拍场景")
    parser.add_argument(
        '--seed', type=int, default=None,
        help='随机种子; 不传则每次随机 (默认: 随机)',
    )
    args = parser.parse_args()
    seed = args.seed if args.seed is not None else random.randint(0, 9999)
    print(f"使用种子: {seed}")
    # ---- 1. 生成扑克牌牌面 ----
    # 标准扑克牌牌面尺寸: 宽 6.3cm, 高 9.0cm (真牌 8.8 + 2mm 满足题目长边≥9cm)
    rect_w, rect_h = C.CARD_WIDTH_CM, C.CARD_HEIGHT_CM
    card = make_card_face(width_cm=rect_w, height_cm=rect_h,
                          rank='A', suit='spade')

    # ---- 2. 切牌 + 散落 ----
    # 目标矩形放在下半区中央
    rect_origin = ((C.A4_W_CM - rect_w) / 2, 2.0)
    scene, scattered = build_scene(
        card_img=card,
        rect_w=rect_w, rect_h=rect_h,
        rect_origin=rect_origin,
        cut_mode='poly', n_pieces=4,
        seed=seed,
    )

    # ---- 3. 打印真值信息 ----
    print("=" * 60)
    print("目标矩形")
    print(f"  尺寸   : {rect_w} × {rect_h} cm  (题目范围 5~9 × 9~12)")
    print(f"  位置   : origin = {rect_origin}")
    print(f"  切片数 : {len(scene.target_rect.pieces)}")
    print()
    print("真值碎片 (target_pose):")
    for p in scene.target_rect.pieces:
        errs = p.polygon.validate_constraints()
        shape = {3: '三角形', 4: '四边形', 5: '五边形'}.get(
            p.polygon.n_vertices, f'{p.polygon.n_vertices}边形')
        print(f"  #{p.id}: [{shape}] 顶点数={p.polygon.n_vertices}, "
              f"面积={p.polygon.area:.2f}cm², "
              f"边长={[f'{x:.2f}' for x in p.polygon.edge_lengths]} cm, "
              f"约束={('OK' if not errs else errs)}")
    print()
    print("散落位姿 (pose):")
    for p in scattered:
        tx, ty, th = p.pose
        print(f"  #{p.id}: t=({tx:.2f},{ty:.2f})cm, θ={np.degrees(th):.1f}°")

    # ---- 4. 渲染 ----
    img = render_scene(scene, show_target_rect=True, show_scattered_ids=True)
    print()
    print(f"渲染图尺寸: {img.shape[1]}×{img.shape[0]} px")

    # ---- 5. 保存 ----
    out_path = OUTPUT_DIR / "scene_demo.png"
    Image.fromarray(img).save(out_path)
    print(f"已保存: {out_path}")

    # ---- 6. 单独保存牌面 (调试纹理) ----
    card_path = OUTPUT_DIR / "card_face.png"
    card.save(card_path)
    print(f"牌面已保存: {card_path}")

    # ---- 7. 保存每片碎片纹理 (调试切割) ----
    for p in scene.target_rect.pieces:
        tp = OUTPUT_DIR / f"piece_{p.id}_texture.png"
        Image.fromarray(p.texture).save(tp)
    print(f"已保存 {len(scene.target_rect.pieces)} 片碎片纹理")


if __name__ == "__main__":
    main()
