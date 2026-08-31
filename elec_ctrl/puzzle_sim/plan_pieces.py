"""
plan_pieces.py — 生成场景、检测碎片并输出每片的抓取/放置位姿

运行
----
    python -m puzzle_sim.plan_pieces

输出
----
    output/piece_plan.json  每片的起点中心、旋转角和终点中心
    output/piece_plan.png   起点到终点的可视化
"""
from __future__ import annotations

import itertools
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import constants as C
from .coordinates import (
    internal_to_robot_point,
    internal_to_robot_points,
    world_to_image_point,
    world_to_image_points,
)
from .detector import DetectedPiece, extract_pieces
from .geometry import Piece, Polygon
from .scatter import build_scene, render_scene
from .texture import make_card_face


OUTPUT_DIR = Path(__file__).resolve().parents[1] / "output"


def _normalize_angle(theta: float) -> float:
    """把角度归一化到 (-π, π]。"""
    value = (theta + math.pi) % (2.0 * math.pi) - math.pi
    return math.pi if value <= -math.pi else value


def _area_centroid(poly: Polygon) -> np.ndarray:
    """计算简单多边形的面积重心；退化时回退到顶点平均值。"""
    vertices = poly.vertices
    x = vertices[:, 0]
    y = vertices[:, 1]
    cross = x * np.roll(y, -1) - np.roll(x, -1) * y
    signed_area_twice = float(cross.sum())
    if abs(signed_area_twice) < 1e-12:
        return vertices.mean(axis=0)
    cx = float(((x + np.roll(x, -1)) * cross).sum() / (3.0 * signed_area_twice))
    cy = float(((y + np.roll(y, -1)) * cross).sum() / (3.0 * signed_area_twice))
    return np.array([cx, cy], dtype=np.float64)


def _fit_rigid_pose(local: np.ndarray, world: np.ndarray) -> tuple[float, np.ndarray, float]:
    """拟合 local -> world 的二维刚体变换，返回 (theta, translation, rms)。"""
    local_center = local.mean(axis=0)
    world_center = world.mean(axis=0)
    x = local - local_center
    y = world - world_center

    u, _, vt = np.linalg.svd(x.T @ y)
    row_rotation = u @ vt
    if np.linalg.det(row_rotation) < 0:
        u[:, -1] *= -1
        row_rotation = u @ vt

    fitted = x @ row_rotation + world_center
    rms = float(np.sqrt(np.mean(np.sum((fitted - world) ** 2, axis=1))))
    translation = world_center - local_center @ row_rotation
    theta = math.atan2(float(row_rotation[0, 1]), float(row_rotation[0, 0]))
    return _normalize_angle(theta), translation, rms


def _match_cost(detected: DetectedPiece, target: Piece) -> tuple[float, float, float]:
    """比较检测轮廓与目标模板，并估计检测碎片相对目标模板的旋转角。"""
    local = target.polygon.vertices
    observed = detected.polygon.vertices
    area_error = abs(math.log(max(detected.area_cm2, 1e-9) / max(target.polygon.area, 1e-9)))

    if len(local) != len(observed):
        vertex_penalty = 2.0 * abs(len(local) - len(observed)) + 2.0
        return area_error + vertex_penalty, detected.theta, float("inf")

    best_rms = float("inf")
    best_theta = detected.theta
    for candidate in (observed, observed[::-1]):
        for shift in range(len(candidate)):
            ordered = np.roll(candidate, -shift, axis=0)
            theta, _, rms = _fit_rigid_pose(local, ordered)
            if rms < best_rms:
                best_rms = rms
                best_theta = theta

    scale = max(math.sqrt(target.polygon.area), 1e-9)
    return area_error + best_rms / scale, best_theta, best_rms


def _match_detected_to_targets(
    detected: list[DetectedPiece], targets: list[Piece]
) -> list[tuple[DetectedPiece, Piece, float, float]]:
    """全局最小代价匹配；返回按 piece.id 排序的检测结果和姿态。"""
    if len(detected) != len(targets):
        raise RuntimeError(
            f"检测到 {len(detected)} 片，但目标共有 {len(targets)} 片，无法生成完整规划"
        )

    costs: list[list[tuple[float, float, float]]] = [
        [_match_cost(det, target) for target in targets]
        for det in detected
    ]

    best_assignment: tuple[int, ...] | None = None
    best_total = float("inf")
    for assignment in itertools.permutations(range(len(targets))):
        total = sum(costs[det_index][target_index][0]
                    for det_index, target_index in enumerate(assignment))
        if total < best_total:
            best_total = total
            best_assignment = assignment

    assert best_assignment is not None
    matched = []
    for det_index, target_index in enumerate(best_assignment):
        _, theta, rms = costs[det_index][target_index]
        matched.append((detected[det_index], targets[target_index], theta, rms))
    matched.sort(key=lambda item: item[1].id)
    return matched


def _point_list(points: np.ndarray) -> list[list[float]]:
    return [[round(float(x), 4), round(float(y), 4)] for x, y in points]


def _build_piece_plan(
    detected: DetectedPiece,
    target: Piece,
    start_theta: float,
    fit_rms_cm: float,
) -> dict:
    start_center = _area_centroid(detected.polygon)
    end_polygon = target.target_world_polygon()
    end_center = _area_centroid(end_polygon)
    end_theta = target.target_pose[2]
    delta = _normalize_angle(end_theta - start_theta)
    shift = end_center - start_center

    if abs(delta) < 1e-9:
        direction = "none"
    elif delta > 0:
        direction = "positive"
    else:
        direction = "negative"

    return {
        "id": target.id,
        "start": {
            "center_cm": _point_list(start_center.reshape(1, 2))[0],
            "theta_rad": round(start_theta, 6),
            "theta_deg": round(math.degrees(start_theta), 3),
        },
        "rotation": {
            "delta_rad": round(delta, 6),
            "delta_deg": round(math.degrees(delta), 3),
            "direction": direction,
        },
        "end": {
            "center_cm": _point_list(end_center.reshape(1, 2))[0],
            "theta_rad": round(end_theta, 6),
            "theta_deg": round(math.degrees(end_theta), 3),
        },
        "centroid_shift_cm": [round(float(shift[0]), 4), round(float(shift[1]), 4)],
        "polygon_start_cm": _point_list(detected.polygon.vertices),
        "polygon_end_cm": _point_list(end_polygon.vertices),
        "area_cm2": round(detected.area_cm2, 4),
        "pose_fit_rms_cm": None if not math.isfinite(fit_rms_cm) else round(fit_rms_cm, 4),
        "detector_min_rect_theta_deg": round(math.degrees(detected.theta), 3),
    }


def plan_to_robot_output(plan: dict) -> dict:
    """复制内部规划并转换为右下角/x上/y左机械臂坐标。

    在当前布局中，起点来自内部上半区，对应机械臂散落区
    ``14.85 < x <= 29.7 cm``；终点来自内部下半区，对应机械臂目标区
    ``0 <= x < 14.85 cm``。分界线 ``x = 14.85 cm`` 不能作为任一中心。
    """
    result = json.loads(json.dumps(plan))
    start = internal_to_robot_point(tuple(plan["start"]["center_cm"]))
    end = internal_to_robot_point(tuple(plan["end"]["center_cm"]))
    result["start"]["center_cm"] = _point_list(np.asarray([start]))[0]
    result["end"]["center_cm"] = _point_list(np.asarray([end]))[0]
    result["polygon_start_cm"] = _point_list(
        internal_to_robot_points(plan["polygon_start_cm"])
    )
    result["polygon_end_cm"] = _point_list(
        internal_to_robot_points(plan["polygon_end_cm"])
    )
    result["centroid_shift_cm"] = [
        round(end[0] - start[0], 4),
        round(end[1] - start[1], 4),
    ]
    for section in ("start", "end"):
        theta = _normalize_angle(float(plan[section]["theta_rad"]) - math.pi / 2)
        result[section]["theta_rad"] = round(theta, 6)
        result[section]["theta_deg"] = round(math.degrees(theta), 3)
    result["detector_min_rect_theta_deg"] = round(
        float(plan["detector_min_rect_theta_deg"]) - 90.0,
        3,
    )
    return result


def _draw_plan(rgb: np.ndarray, plans: list[dict]) -> np.ndarray:
    """画出每片的起点、终点和移动箭头。"""
    out = rgb.copy()
    image_size = (rgb.shape[1], rgb.shape[0])
    colors = [(220, 50, 50), (30, 150, 240), (150, 70, 210), (20, 170, 90)]
    for plan in plans:
        piece_id = plan["id"]
        color = colors[piece_id % len(colors)]
        start = tuple(
            int(round(v))
            for v in world_to_image_point(
                plan["start"]["center_cm"],
                image_size,
            )
        )
        end = tuple(
            int(round(v))
            for v in world_to_image_point(
                plan["end"]["center_cm"],
                image_size,
            )
        )
        start_poly = np.rint(world_to_image_points(
            plan["polygon_start_cm"],
            image_size,
        )).astype(np.int32)
        end_poly = np.rint(world_to_image_points(
            plan["polygon_end_cm"],
            image_size,
        )).astype(np.int32)

        cv2.polylines(out, [start_poly], True, color, 3, cv2.LINE_AA)
        cv2.polylines(out, [end_poly], True, color, 3, cv2.LINE_AA)
        cv2.circle(out, start, 8, color, -1, cv2.LINE_AA)
        cv2.circle(out, end, 8, color, 2, cv2.LINE_AA)
        cv2.arrowedLine(out, start, end, color, 3, cv2.LINE_AA, tipLength=0.025)
        cv2.putText(out, f"#{piece_id} S", (start[0] + 10, start[1] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA)
        cv2.putText(out, f"#{piece_id} E", (end[0] + 10, end[1] - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA)
    return out


def main() -> None:
    seed = 7
    rect_w, rect_h = C.CARD_WIDTH_CM, C.CARD_HEIGHT_CM
    rect_origin = (
        (C.A4_W_CM - rect_w) / 2.0,
        2.0,
    )
    card = make_card_face(width_cm=rect_w, height_cm=rect_h,
                          rank="A", suit="spade")
    scene, _ = build_scene(
        card_img=card,
        rect_w=rect_w,
        rect_h=rect_h,
        rect_origin=rect_origin,
        cut_mode="poly",
        n_pieces=4,
        seed=seed,
    )
    rgb = render_scene(scene, show_target_rect=True, show_scattered_ids=False)
    detected = extract_pieces(rgb)
    matched = _match_detected_to_targets(detected, scene.target_rect.pieces)
    internal_plans = [_build_piece_plan(det, target, theta, rms)
                      for det, target, theta, rms in matched]
    plans = [plan_to_robot_output(plan) for plan in internal_plans]
    target_corners_robot = internal_to_robot_points(
        scene.target_rect.world_corners()
    )
    target_origin_robot = target_corners_robot.min(axis=0)

    result = {
        "coordinate_system": {
            "origin": "A4 bottom-right",
            "x_axis": "up",
            "y_axis": "left",
            "length_unit": "cm",
            "angle_unit": "rad and deg",
            "angle_positive": "counter-clockwise",
            "rotation_delta": "end theta - start theta, normalized to (-pi, pi]",
        },
        "seed": seed,
        "a4": {
            "x_length_cm": C.A4_H_CM,
            "y_length_cm": C.A4_W_CM,
            "mid_x_cm": C.A4_MID_Y,
        },
        "target_rect": {
            "width_cm": rect_w,
            "height_cm": rect_h,
            "origin_cm": [
                round(float(target_origin_robot[0]), 4),
                round(float(target_origin_robot[1]), 4),
            ],
        },
        "piece_count": len(plans),
        "pieces": plans,
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUTPUT_DIR / "piece_plan.json"
    image_path = OUTPUT_DIR / "piece_plan.png"
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    Image.fromarray(_draw_plan(rgb, internal_plans)).save(image_path)

    print(f"检测并规划 {len(plans)} 片碎片：")
    print(f"{'ID':>3}  {'起点中心(cm)':>19}  {'旋转角(deg)':>12}  {'终点中心(cm)':>19}")
    for plan in plans:
        sx, sy = plan["start"]["center_cm"]
        ex, ey = plan["end"]["center_cm"]
        angle = plan["rotation"]["delta_deg"]
        print(f"{plan['id']:>3}  ({sx:>7.3f}, {sy:>7.3f})  {angle:>12.3f}  "
              f"({ex:>7.3f}, {ey:>7.3f})")
    print(f"\nJSON: {json_path}")
    print(f"可视化: {image_path}")


if __name__ == "__main__":
    main()
