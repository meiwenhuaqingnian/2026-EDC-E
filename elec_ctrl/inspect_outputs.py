"""
inspect_outputs.py — 生成随机拼图场景 + 用 matplotlib 拼图检查渲染结果

合并自 demo_render.py + 原 inspect_outputs.py:
一次运行即可完成 切牌 → 散落 → 渲染 → 保存 PNG → 拼图检查。

运行
----
    python inspect_outputs.py              # 随机种子
    python inspect_outputs.py --seed 42    # 固定种子 (可复现)

输出
----
    output/scene_demo.png       俯拍场景 (算法唯一读取的产物)

注: 不再单独输出 piece_*_texture.png / card_face.png / inspect.png ——
它们是未旋转的单片纹理快照, 与 scene 里旋转散落的碎片朝向不同,
对照时容易误判; 且检测/规划算法都不读取它们, 属纯调试产物。
"""
import argparse
import random
from pathlib import Path

import numpy as np
from PIL import Image

from puzzle_sim import constants as C
from puzzle_sim.texture import make_card_face
from puzzle_sim.scatter import build_scene, render_scene


OUTPUT_DIR = Path(__file__).resolve().parent / "output"


# ===========================================================================
# 1. 生成场景 (原 demo_render.main)
# ===========================================================================
def generate(seed: int) -> None:
    """切牌 + 散落 + 渲染 + 保存所有 PNG 到 OUT。"""
    # 标准扑克牌牌面尺寸: 宽 6.3cm, 高 9.0cm (真牌 8.8 + 2mm 满足题目长边≥9cm)
    rect_w, rect_h = C.CARD_WIDTH_CM, C.CARD_HEIGHT_CM
    card = make_card_face(width_cm=rect_w, height_cm=rect_h,
                          rank='A', suit='spade')

    # 目标矩形放在下半区中央
    rect_origin = ((C.A4_W_CM - rect_w) / 2, C.A4_MID_Y + 2.0)
    scene, scattered = build_scene(
        card_img=card,
        rect_w=rect_w, rect_h=rect_h,
        rect_origin=rect_origin,
        cut_mode='poly', n_pieces=4,
        seed=seed,
    )

    # 打印真值信息
    print("=" * 60)
    print(f"目标矩形 (seed={seed})")
    print(f"  尺寸   : {rect_w} × {rect_h} cm  (题目范围 5~9 × 9~12)")
    print(f"  位置   : origin = {rect_origin}")
    print(f"  切片数 : {len(scene.target_rect.pieces)}")
    print()
    print("真值碎片 (target_pose):")
    for p in scene.target_rect.pieces:
        shape = {3: '三角形', 4: '四边形', 5: '五边形'}.get(
            p.polygon.n_vertices, f'{p.polygon.n_vertices}边形')
        print(f"  #{p.id}: [{shape}] 顶点数={p.polygon.n_vertices}, "
              f"面积={p.polygon.area:.2f}cm², "
              f"边长={[f'{x:.2f}' for x in p.polygon.edge_lengths]} cm")
    print()
    print("散落位姿 (pose):")
    for p in scattered:
        tx, ty, th = p.pose
        print(f"  #{p.id}: t=({tx:.2f},{ty:.2f})cm, θ={np.degrees(th):.1f}°")

    # 渲染俯拍图
    img = render_scene(scene, show_target_rect=True, show_scattered_ids=True)
    print()
    print(f"渲染图尺寸: {img.shape[1]}×{img.shape[0]} px")

    # 只保存算法实际读取的产物: 俯拍场景图
    Image.fromarray(img).save(OUTPUT_DIR / "scene_demo.png")
    print(f"已保存场景图到 {OUTPUT_DIR}")


# ===========================================================================
# 2. 拼图检查
# ===========================================================================
def main() -> None:
    parser = argparse.ArgumentParser(
        description="生成拼图俯拍场景 (输出 output/scene_demo.png)")
    parser.add_argument(
        '--seed', type=int, default=None,
        help='随机种子; 不传则每次随机 (默认: 随机)',
    )
    args = parser.parse_args()
    seed = args.seed if args.seed is not None else random.randint(0, 9999)
    print(f"使用种子: {seed}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    generate(seed)


if __name__ == "__main__":
    main()
