"""
verify_no_overlap.py — 多 seed 审计碎片生成与随机摆放, 验证"无重叠 + 不越界"

用法
----
    python puzzle_sim/verify_no_overlap.py --seeds 100
    python puzzle_sim/verify_no_overlap.py --seeds 30 --cuts guillotine,grid --no-viz

行为
----
- 对每个 seed 调用 build_scene 生成完整场景
- 用 SAT 精确检测两两碎片是否重叠 (边界接触不算)
- 检查每片碎片是否完全落在 A4 上半区内 (margin=1cm)
- 失败场景保存到 output/audit_fail_seed{seed}.png, 高亮重叠区与越界
- 成功时保存 output/audit_summary.png (几个典型场景的拼图)
- 打印汇总并以非零退出码返回失败
"""
from __future__ import annotations

import argparse
import os
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np

# 允许从仓库根 / puzzle_sim 目录运行
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from puzzle_sim import constants as C  # noqa: E402
from puzzle_sim.cutter import has_outer_edge  # noqa: E402
from puzzle_sim.geometry import Polygon, transform_points  # noqa: E402
from puzzle_sim.overlap import (  # noqa: E402
    is_convex,
    polygon_within_bbox,
    polygons_overlap,
    polygons_overlap_region_mask,
)
from puzzle_sim.scatter import build_scene, render_scene  # noqa: E402
from puzzle_sim.texture import make_card_face  # noqa: E402


OUTPUT_DIR = HERE / "output"

# 0.3 cm 安全间隙: 与 scatter._PIECE_GAP_CM 保持一致
_PIECE_GAP: float = 0.3


# ===========================================================================
# 审计结果
# ===========================================================================
@dataclass
class AuditResult:
    seed: int
    cut_mode: str
    n_pieces: int
    passed: bool
    overlap_pairs: list[tuple[int, int]] = field(default_factory=list)
    out_of_bounds: list[int] = field(default_factory=list)
    target_out_of_bounds: list[str] = field(default_factory=list)
    non_convex: list[int] = field(default_factory=list)
    target_overlap_pairs: list[tuple[int, int]] = field(default_factory=list)
    generation_errors: list[str] = field(default_factory=list)
    error: str | None = None


def _polygon_in_pose(poly: Polygon, pose) -> Polygon:
    return Polygon(transform_points(poly.vertices, pose))


def audit_one_scene(seed: int, cut_mode: str, n_pieces: int,
                    rect_w: float, rect_h: float,
                    x_lo: float, x_hi: float, y_lo: float, y_hi: float,
                    rect_origin: tuple[float, float] | None = None,
                    ) -> AuditResult:
    """对单个 seed 做一次审计。"""
    if rect_origin is None:
        rect_origin = ((C.A4_W_CM - rect_w) / 2, 2.0)
    card = make_card_face(width_cm=rect_w, height_cm=rect_h,
                          rank='A', suit='spade')
    scene, scattered = build_scene(
        card_img=card, rect_w=rect_w, rect_h=rect_h,
        rect_origin=rect_origin,
        cut_mode=cut_mode, n_pieces=n_pieces, seed=seed,
        scatter_retries=20,    # grid 模式需要更多重试
    )

    world_polys = [_polygon_in_pose(p.polygon, p.pose) for p in scattered]
    target_polys = [_polygon_in_pose(p.polygon, p.target_pose)
                    for p in scene.target_rect.pieces]
    result = AuditResult(seed=seed, cut_mode=cut_mode,
                         n_pieces=len(scattered), passed=True)

    # 1) 碎片两两不重叠 (散落位姿下)
    for i in range(len(world_polys)):
        for j in range(i + 1, len(world_polys)):
            if polygons_overlap(world_polys[i], world_polys[j]):
                result.overlap_pairs.append((scattered[i].id, scattered[j].id))
                result.passed = False

    # 2) 碎片不越界 (x_lo/y_lo 已包含离纸边 1cm 的有效范围)
    for p, world in zip(scattered, world_polys):
        if not polygon_within_bbox(world, x_lo, y_lo, x_hi, y_hi, margin=0.0):
            result.out_of_bounds.append(p.id)
            result.passed = False

    # 3) 目标矩形必须完全位于 A4 内部，且严格低于分界线
    target_polygon = scene.target_rect.as_polygon()
    _, _, _, target_y_max = target_polygon.bounding_box()
    target_within_a4 = polygon_within_bbox(
        target_polygon,
        0.0,
        0.0,
        C.A4_W_CM,
        C.A4_H_CM,
        margin=0.0,
    )
    if not target_within_a4 or target_y_max >= C.A4_MID_Y:
        result.target_out_of_bounds.append("target_rect")
        result.passed = False

    # 4) 凸性 (cutter 应保证; SAT 假定)
    for p in scattered:
        if not is_convex(p.polygon):
            result.non_convex.append(p.id)
            result.passed = False

    # 5) 真值碎片两两不重叠 (cutter 自检)
    for i in range(len(target_polys)):
        for j in range(i + 1, len(target_polys)):
            if polygons_overlap(target_polys[i], target_polys[j]):
                result.target_overlap_pairs.append(
                    (scene.target_rect.pieces[i].id,
                     scene.target_rect.pieces[j].id))
                result.passed = False

    # 6) 真值碎片边数 / 最短边长 (题目硬约束)
    for p in scene.target_rect.pieces:
        for msg in p.polygon.validate_constraints():
            result.generation_errors.append(f"#{p.id}: {msg}")
    if result.generation_errors:
        result.passed = False

    return result, scene


def render_failure(scene, result: AuditResult,
                   x_lo: float, x_hi: float, y_lo: float, y_hi: float) -> np.ndarray:
    """
    渲染失败场景: 在原 render_scene 上叠加
      - 绿色虚线: 目标矩形
      - 红色半透明: 重叠区域
      - 黄色边框: 越界碎片
      - 顶部文字: 碎片与目标矩形的失败原因
    """
    import cv2

    base = render_scene(scene, show_target_rect=True, show_scattered_ids=True)

    # 重叠高亮
    world_polys = {p.id: _polygon_in_pose(p.polygon, p.pose)
                   for p in scene.scattered_pieces}
    for a_id, b_id in result.overlap_pairs:
        inter = polygons_overlap_region_mask(
            world_polys[a_id], world_polys[b_id],
            dpi=C.PX_PER_CM,
            canvas_shape=(base.shape[0], base.shape[1]),
            origin_cm=(0.0, 0.0),
        )
        if inter is None:
            continue
        overlay = base.copy()
        overlay[inter > 0] = (0, 0, 255)
        cv2.addWeighted(overlay, 0.4, base, 0.6, 0, dst=base)

    # 越界碎片描黄边
    if result.out_of_bounds:
        overlay = np.zeros_like(base)
        for pid in result.out_of_bounds:
            world = world_polys[pid]
            pts = (world.vertices * C.PX_PER_CM).astype(np.int32).reshape(-1, 1, 2)
            cv2.polylines(overlay, [pts], True, (0, 220, 255), 3)
        mask = overlay.sum(axis=2) > 0
        base[mask] = (0, 220, 255)

    # 标注失败原因
    failure_text = (
        f"FAIL seed={result.seed} overlap={result.overlap_pairs} "
        f"oob={result.out_of_bounds} target_oob={result.target_out_of_bounds}"
    )
    cv2.putText(base,
                failure_text,
                (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(base,
                failure_text,
                (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 1, cv2.LINE_AA)
    return base


def render_summary_figure(scenes_and_results: list[tuple],
                           save_path: Path) -> None:
    """把多个成功场景拼成 2x3 缩略图 (matplotlib)。"""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    if not scenes_and_results:
        return
    # 取前 6 个
    samples = scenes_and_results[:6]
    rows, cols = 2, 3
    fig, axes = plt.subplots(rows, cols, figsize=(12, 8))
    axes = np.atleast_1d(axes).reshape(rows, cols)
    for k in range(rows * cols):
        ax = axes.flat[k]
        if k < len(samples):
            scene, _ = samples[k]
            img = render_scene(scene, show_target_rect=True, show_scattered_ids=True)
            ax.imshow(img)
            ax.set_title(f"seed={scene.seed}")
        ax.axis('off')
    plt.tight_layout()
    plt.savefig(save_path, dpi=80, bbox_inches='tight')
    plt.close(fig)


# ===========================================================================
# 主流程
# ===========================================================================
def run_audit(seeds: Iterable[int],
              cut_modes: Iterable[str] = ('guillotine',),
              rect_w: float = 9.0,
              rect_h: float = 11.0,
              save_viz: bool = True) -> dict:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    margin = 1.0
    x_lo, x_hi = margin, C.A4_W_CM - margin
    y_lo, y_hi = C.A4_MID_Y + margin, C.A4_H_CM - margin

    all_results: list[AuditResult] = []
    fail_artifacts: list[tuple] = []
    summary_samples: list[tuple] = []

    seed_list = list(seeds)
    cuts = list(cut_modes)
    total = len(seed_list) * len(cuts)
    print(f"开始审计: {len(seed_list)} seed × {len(cuts)} 切割模式 = {total} 个场景")
    print(
        f"  目标矩形: {rect_w} × {rect_h} cm, "
        f"下半区范围 x∈[0.0,{C.A4_W_CM}], y∈[0.0,{C.A4_MID_Y})"
    )
    print(
        f"  散落碎片: 上半区允许范围 "
        f"x∈[{x_lo},{x_hi}], y∈[{y_lo},{y_hi}]"
    )
    print()

    for cut in cuts:
        for seed in seed_list:
            try:
                result, scene = audit_one_scene(
                    seed, cut, n_pieces=4,
                    rect_w=rect_w, rect_h=rect_h,
                    x_lo=x_lo, x_hi=x_hi, y_lo=y_lo, y_hi=y_hi,
                )
            except Exception as e:
                result = AuditResult(seed=seed, cut_mode=cut, n_pieces=0,
                                     passed=False, error=f"{type(e).__name__}: {e}")
                scene = None
            all_results.append(result)

            if result.passed:
                if len(summary_samples) < 6:
                    summary_samples.append((scene, result))
            else:
                if save_viz and scene is not None:
                    img = render_failure(scene, result, x_lo, x_hi, y_lo, y_hi)
                    out_path = OUTPUT_DIR / f"audit_fail_{cut}_seed{seed}.png"
                    from PIL import Image
                    Image.fromarray(img).save(out_path)
                    fail_artifacts.append(out_path)

            # 进度提示
            n_done = len(all_results)
            if n_done % 10 == 0 or n_done == total:
                n_pass = sum(1 for r in all_results if r.passed)
                print(f"  [{n_done}/{total}] 通过 {n_pass}, 失败 {n_done - n_pass}")

    # 汇总
    n_pass = sum(1 for r in all_results if r.passed)
    n_fail = len(all_results) - n_pass
    by_cut: dict[str, dict] = {}
    for r in all_results:
        b = by_cut.setdefault(r.cut_mode, {"pass": 0, "fail": 0, "errors": 0})
        if r.error:
            b["errors"] += 1
        elif r.passed:
            b["pass"] += 1
        else:
            b["fail"] += 1

    print()
    print("=" * 60)
    print("审计汇总")
    print("=" * 60)
    for cut, b in by_cut.items():
        print(f"  cut_mode={cut:<10} pass={b['pass']:<3} "
              f"fail={b['fail']:<3} error={b['errors']:<3}")
    print(f"  TOTAL: pass={n_pass}/{len(all_results)}, fail={n_fail}")
    if fail_artifacts:
        print(f"  失败可视化: {len(fail_artifacts)} 张, 前 3 张:")
        for p in fail_artifacts[:3]:
            print(f"    - {p}")

    # 摘要图
    summary_path = OUTPUT_DIR / "audit_summary.png"
    if save_viz and summary_samples:
        render_summary_figure(summary_samples, summary_path)
        print(f"  成功样例拼图: {summary_path}")

    return {
        "total": len(all_results),
        "passed": n_pass,
        "failed": n_fail,
        "by_cut": by_cut,
        "fail_artifacts": [str(p) for p in fail_artifacts],
        "results": all_results,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seeds", type=int, default=100,
                    help="审计 seed 数量 (从 0..N-1)")
    ap.add_argument("--seed-start", type=int, default=0)
    ap.add_argument("--cuts", type=str, default="guillotine",
                    help="逗号分隔的切割模式, 如 'guillotine,grid'")
    ap.add_argument("--width", type=float, default=9.0)
    ap.add_argument("--height", type=float, default=11.0)
    ap.add_argument("--no-viz", action="store_true", help="不保存任何图像")
    args = ap.parse_args()

    seeds = range(args.seed_start, args.seed_start + args.seeds)
    cuts = tuple(c.strip() for c in args.cuts.split(",") if c.strip())

    summary = run_audit(
        seeds=seeds,
        cut_modes=cuts,
        rect_w=args.width,
        rect_h=args.height,
        save_viz=not args.no_viz,
    )
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
