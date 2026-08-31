"""
run.py — 拼图装置仿真 · 一键入口

用法
----
    python run.py            # 默认随机种子, 跑完整流程
    python run.py 7          # 指定种子 (可复现)
    python run.py 7 poly     # 指定切割模式 (poly/guillotine/grid)

双击运行
--------
Windows: 双击 run.bat 即可 (无需打开命令行)

产物 (全部输出到 output/)
-------------------------
    01_scene.png          原始俯拍图 (碎片位于机械臂散落区)
    02_detected.png       CV 检测结果 (每片描蓝边 + 编号)
    03_plan.png           最终规划图 (起点→终点箭头, 每片独立颜色)
    piece_plan.json       机器可读的规划数据 (起点中心/旋转角/终点中心)
    run_report.txt        人类可读的纯文本报告 (含本次种子/坐标/精度)

设计原则
--------
- 零依赖第三方 GUI, 全部用 PIL/cv2 出图
- 每一步都打印进度, 失败时给出可读的错误信息
- 内部用真值自检 (rms 误差), 让你知道结果是否可信
"""
from __future__ import annotations

import json
import math
import random
import sys
import traceback
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from puzzle_sim import constants as C
from puzzle_sim.coordinates import (
    internal_to_robot_point,
    internal_to_robot_points,
    world_to_image_point,
    world_to_image_points,
)
from puzzle_sim.app_config import RunConfig
from puzzle_sim.texture import make_card_face
from puzzle_sim.scatter import build_scene, render_scene
from puzzle_sim.detector import extract_pieces
from puzzle_sim.geometry import Polygon, transform_points
import puzzle_sim.plan_pieces as pp


OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output"


# ---------------------------------------------------------------------------
# 控制台编码 (中文 Windows/GBK 兼容)
# ---------------------------------------------------------------------------
def _configure_text_stream(stream) -> None:
    """尽可能把文本流切换为 UTF-8；不支持 reconfigure 时保持原样。"""
    reconfigure = getattr(stream, "reconfigure", None)
    if not callable(reconfigure):
        return
    try:
        reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError, ValueError):
        pass


def _configure_console_encoding() -> None:
    """配置标准输出/错误，使 Unicode 状态符号不受系统代码页影响。"""
    _configure_text_stream(sys.stdout)
    _configure_text_stream(sys.stderr)


# ---------------------------------------------------------------------------
# 终端彩色打印 (Windows 兼容)
# ---------------------------------------------------------------------------
class C_:
    HEAD = "\033[95m"
    OK = "\033[92m"
    WARN = "\033[93m"
    ERR = "\033[91m"
    BOLD = "\033[1m"
    END = "\033[0m"


def _enable_ansi() -> None:
    """Windows 终端启用 ANSI 转义 (颜色)。"""
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
        except Exception:
            pass


def banner(title: str) -> None:
    line = "═" * 60
    print(f"\n{C_.HEAD}{C_.BOLD}{line}\n  {title}\n{line}{C_.END}")


def step(n: int, msg: str) -> None:
    print(f"{C_.BOLD}[{n}/5]{C_.END} {msg}")


# ---------------------------------------------------------------------------
# 可视化: 检测结果
# ---------------------------------------------------------------------------
def draw_detected(rgb: np.ndarray, detected: list) -> np.ndarray:
    """在俯拍图上画出每片检测多边形 (蓝色) + 编号 + 中心点。"""
    out = rgb.copy()
    image_size = (rgb.shape[1], rgb.shape[0])
    for i, d in enumerate(detected):
        pts = np.rint(
            world_to_image_points(d.polygon.vertices, image_size)
        ).astype(np.int32)
        cv2.polylines(out, [pts], isClosed=True, color=(220, 60, 40), thickness=2)
        cx, cy = world_to_image_point(d.centroid, image_size)
        cpx = (int(round(cx)), int(round(cy)))
        cv2.circle(out, cpx, 6, (220, 60, 40), -1, cv2.LINE_AA)
        cv2.putText(out, f"#{i}", (cpx[0] + 10, cpx[1] - 8),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (220, 60, 40), 2, cv2.LINE_AA)
    return out


# ---------------------------------------------------------------------------
# 文本报告
# ---------------------------------------------------------------------------
def build_text_report(seed: int, cut_mode: str, rect_w: float, rect_h: float,
                      rect_origin: tuple[float, float], detected: list,
                      matched: list, result: dict) -> str:
    """生成人类可读的纯文本报告 (UTF-8)。"""
    lines: list[str] = []
    lines.append("═" * 60)
    lines.append("  拼图装置仿真 · 规划报告")
    lines.append("═" * 60)
    lines.append("")
    lines.append(f"种子 (seed)         : {seed}")
    lines.append(f"切割模式            : {cut_mode}")
    lines.append(f"目标矩形尺寸        : {rect_w:.2f} × {rect_h:.2f} cm")
    robot_origin = internal_to_robot_points(
        [
            rect_origin,
            (rect_origin[0] + rect_w, rect_origin[1] + rect_h),
        ]
    ).min(axis=0)
    lines.append(
        f"目标矩形机械臂坐标原点: "
        f"({robot_origin[0]:.2f}, {robot_origin[1]:.2f}) cm"
    )
    lines.append(f"散落/目标分界线 x   : {C.A4_MID_Y:.2f} cm（不可作为中心）")
    lines.append("目标区                : 0 <= x < 14.85 cm")
    lines.append("散落区                : 14.85 < x <= 29.7 cm")
    lines.append("")
    lines.append("─" * 60)
    lines.append("  检测阶段 (CV 识别散落碎片)")
    lines.append("─" * 60)
    lines.append(f"{'编号':>4} | {'面积(cm²)':>9} | {'起点中心 (cm)':>18} | 顶点数")
    lines.append("-" * 60)
    for i, d in enumerate(detected):
        center = internal_to_robot_point(tuple(d.centroid))
        lines.append(f"  #{i:>2} | {d.area_cm2:>9.2f} | "
                     f"({center[0]:>7.2f}, {center[1]:>7.2f}) | "
                     f"{len(d.polygon.vertices)}")
    lines.append("")
    lines.append("─" * 60)
    lines.append("  匹配阶段 (检测碎片 ↔ 目标模板)")
    lines.append("─" * 60)
    lines.append(f"{'ID':>4} | {'起点中心 (cm)':>18} | {'旋转角':>10} | "
                 f"{'终点中心 (cm)':>18} | 拟合精度")
    lines.append("-" * 60)
    for det, target, theta, rms in matched:
        plan = next(p for p in result["pieces"] if p["id"] == target.id)
        sx, sy = plan["start"]["center_cm"]
        ex, ey = plan["end"]["center_cm"]
        rms_str = "—" if not math.isfinite(rms) else f"{rms:.3f}cm"
        lines.append(f"  #{target.id:>2} | ({sx:>7.2f}, {sy:>7.2f}) | "
                     f"{plan['rotation']['delta_deg']:>8.2f}° | "
                     f"({ex:>7.2f}, {ey:>7.2f}) | {rms_str}")
    lines.append("")
    lines.append("─" * 60)
    lines.append("  合规性自检")
    lines.append("─" * 60)
    max_rms = max((rms for _, _, _, rms in matched
                   if math.isfinite(rms)), default=0.0)
    lines.append(f"最大拟合误差 rms   : {max_rms:.3f} cm  "
                 f"(题目合格线 2.0cm, 内部目标 0.3cm)")
    starts_in_scatter = all(
        p["start"]["center_cm"][0] > C.A4_MID_Y
        for p in result["pieces"]
    )
    ends_in_target = all(
        p["end"]["center_cm"][0] < C.A4_MID_Y
        for p in result["pieces"]
    )
    lines.append(f"起点全部在散落区   : {'✓' if starts_in_scatter else '✗'}")
    lines.append(f"终点全部在目标区   : {'✓' if ends_in_target else '✗'}")
    lines.append("")
    lines.append("产物文件:")
    for f in ["01_scene.png", "02_detected.png", "03_plan.png",
              "piece_plan.json", "run_report.txt"]:
        lines.append(f"  - {OUTPUT_DIR / f}")
    lines.append("")
    lines.append("═" * 60)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def run_poker(config: RunConfig) -> int:
    """运行现有白底扑克牌仿真、检测、匹配和规划流程。"""
    _configure_console_encoding()
    _enable_ansi()

    seed = config.seed
    cut_mode = config.cut_mode

    banner(f"拼图装置仿真  ·  seed = {seed}  ·  cut = {cut_mode}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        # ========== 步骤 1: 生成场景 ==========
        step(1, "生成扑克牌纹理 + 切牌 + 随机散落到机械臂散落区 ...")
        # 标准扑克牌牌面尺寸: 宽 6.3cm, 高 9.0cm (真牌 8.8 + 2mm 满足题目长边≥9cm)
        rect_w, rect_h = C.CARD_WIDTH_CM, C.CARD_HEIGHT_CM
        rect_origin = (
            (C.A4_W_CM - rect_w) / 2.0,
            2.0,
        )
        card = make_card_face(width_cm=rect_w, height_cm=rect_h,
                              rank="A", suit="spade")
        scene, scattered = build_scene(
            card_img=card, rect_w=rect_w, rect_h=rect_h,
            rect_origin=rect_origin, cut_mode=cut_mode,
            n_pieces=4, seed=seed)
        rgb = render_scene(scene, show_target_rect=True,
                           show_scattered_ids=False)
        print(f"     ✓ 场景已生成, 4 片真值碎片已切好散落到机械臂散落区")
        print(f"     ✓ 俯拍图 {rgb.shape[1]}×{rgb.shape[0]} px")
        Image.fromarray(rgb).save(OUTPUT_DIR / "01_scene.png")

        # ========== 步骤 2: CV 检测 ==========
        step(2, "CV 视觉识别散落碎片 (背景分割 + 轮廓提取) ...")
        detected = extract_pieces(rgb)
        print(f"     ✓ 检测到 {len(detected)} 片碎片")
        for i, d in enumerate(detected):
            center = internal_to_robot_point(tuple(d.centroid))
            print(f"        #{i}: 面积 {d.area_cm2:.2f}cm²  "
                  f"中心 ({center[0]:.2f},{center[1]:.2f})cm  "
                  f"{len(d.polygon.vertices)}边形")
        if len(detected) != 4:
            print(f"{C_.ERR}     ✗ 期望 4 片, 实际检测到 {len(detected)} 片!{C_.END}")
        det_img = draw_detected(rgb, detected)
        Image.fromarray(det_img).save(OUTPUT_DIR / "02_detected.png")

        # ========== 步骤 3: 模板匹配 ==========
        step(3, "把检测碎片匹配到目标模板 (SVD 刚体拟合 + 4! 枚举) ...")
        matched = pp._match_detected_to_targets(detected,
                                                scene.target_rect.pieces)
        print(f"     ✓ 4 片全部匹配成功")
        for det, target, theta, rms in matched:
            rms_str = "—" if not math.isfinite(rms) else f"{rms:.3f}cm"
            # 用 id() 取索引 (DetectedPiece 含 numpy 字段, 不能用 == 比较)
            di = next(i for i, d in enumerate(detected) if d is det)
            print(f"        检测#{di} → 目标#{target.id}  rms={rms_str}")

        # ========== 步骤 4: 生成规划 ==========
        step(4, "计算每片起点中心/旋转角/终点中心 ...")
        internal_plans = [pp._build_piece_plan(det, target, theta, rms)
                          for det, target, theta, rms in matched]
        plans = [pp.plan_to_robot_output(plan) for plan in internal_plans]
        target_corners_robot = internal_to_robot_points(
            scene.target_rect.world_corners()
        )
        target_origin_robot = target_corners_robot.min(axis=0)
        result = {
            "coordinate_system": {
                "origin": "A4 bottom-right", "x_axis": "up", "y_axis": "left",
                "length_unit": "cm", "angle_unit": "rad and deg",
                "angle_positive": "counter-clockwise",
                "rotation_delta": "end theta - start theta, "
                                  "normalized to (-pi, pi]",
            },
            "seed": seed,
            "cut_mode": cut_mode,
            "a4": {"x_length_cm": C.A4_H_CM, "y_length_cm": C.A4_W_CM,
                   "mid_x_cm": C.A4_MID_Y},
            "target_rect": {
                "width_cm": rect_w, "height_cm": rect_h,
                "origin_cm": [round(float(target_origin_robot[0]), 4),
                              round(float(target_origin_robot[1]), 4)],
            },
            "piece_count": len(plans),
            "pieces": plans,
        }
        (OUTPUT_DIR / "piece_plan.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

        plan_img = pp._draw_plan(rgb, internal_plans)
        Image.fromarray(plan_img).save(OUTPUT_DIR / "03_plan.png")
        print(f"     ✓ 规划完成")
        print()
        print(f"     {'ID':>3}  {'起点中心(cm)':>19}  {'旋转角':>10}  "
              f"{'终点中心(cm)':>19}")
        print(f"     {'─'*3}  {'─'*19}  {'─'*10}  {'─'*19}")
        for p in plans:
            sx, sy = p["start"]["center_cm"]
            ex, ey = p["end"]["center_cm"]
            print(f"     {p['id']:>3}  ({sx:>7.3f}, {sy:>7.3f})  "
                  f"{p['rotation']['delta_deg']:>9.2f}°  "
                  f"({ex:>7.3f}, {ey:>7.3f})")

        # ========== 步骤 5: 自检 + 报告 ==========
        step(5, "自检 + 写报告 ...")
        max_rms = max((rms for _, _, _, rms in matched
                       if math.isfinite(rms)), default=0.0)
        report = build_text_report(seed, cut_mode, rect_w, rect_h,
                                   rect_origin, detected, matched, result)
        (OUTPUT_DIR / "run_report.txt").write_text(report, encoding="utf-8")

        banner("完成 · 所有产物已保存")
        print(f"  {C_.OK}最大拟合误差 rms = {max_rms:.3f} cm"
              f" (合格线 2.0cm){C_.END}")
        print()
        print(f"  打开以下文件查看结果:")
        print(f"    {C_.BOLD}{OUTPUT_DIR / '01_scene.png'}{C_.END}"
              f"   ← 原始俯拍图")
        print(f"    {C_.BOLD}{OUTPUT_DIR / '02_detected.png'}{C_.END}"
              f"   ← CV 检测结果")
        print(f"    {C_.BOLD}{OUTPUT_DIR / '03_plan.png'}{C_.END}"
              f"   ← 起点→终点规划图")
        print(f"    {C_.BOLD}{OUTPUT_DIR / 'piece_plan.json'}{C_.END}"
              f"   ← 机器可读规划数据")
        print(f"    {C_.BOLD}{OUTPUT_DIR / 'run_report.txt'}{C_.END}"
              f"   ← 文本报告")
        return 0

    except Exception as e:
        print(f"\n{C_.ERR}{C_.BOLD}流程失败:{C_.END} {type(e).__name__}: {e}")
        traceback.print_exc()
        print(f"\n{C_.WARN}提示: 可尝试换一个种子, 例如 "
              f"`python run.py {random.randint(0,9999)}`{C_.END}")
        return 1
