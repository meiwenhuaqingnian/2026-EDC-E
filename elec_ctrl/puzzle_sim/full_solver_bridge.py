"""新摄像头算法毫米方案到统一机械臂厘米规划的边界转换。"""
from __future__ import annotations

import itertools
import math

import cv2
import numpy as np

from .puzzle_solver import PiecePlacement, PuzzleSolution, polygon_centroid


A4_WIDTH_MM = 210.0
A4_HEIGHT_MM = 297.0
UNKNOWN_WHITE_TARGET_GAP_CM = 2.0
_EPS = 1e-9

# 第一方案（固定四片）最终发送给 STM32 的终点面积中心。
# 坐标系：A4 标定框右下角为原点，x 向上、y 向左，单位 cm。
# ID 仍由识别轮廓面积从小到大确定；起点和旋转角继续实时计算。
FIXED_TARGET_CENTERS_ROBOT_CM: dict[int, tuple[float, float]] = {
    1: (10.96, 14.39),
    2: (8.62, 12.33),
    3: (5.73, 11.22),
    4: (9.86, 7.81),
}


def _solver_mm_to_robot_cm(points) -> np.ndarray:
    """左上角毫米坐标转为右下角原点的机械臂厘米坐标。"""
    source = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if not np.all(np.isfinite(source)):
        raise ValueError("恢复方案坐标必须是有限数值")
    result = np.empty_like(source)
    result[:, 0] = (A4_HEIGHT_MM - source[:, 1]) / 10.0
    result[:, 1] = (A4_WIDTH_MM - source[:, 0]) / 10.0
    return result


def _robot_cm_to_solver_mm(point_cm) -> np.ndarray:
    """右下角原点机械坐标 cm 转回求解器左上角原点 mm。"""
    point = np.asarray(point_cm, dtype=np.float64).reshape(2)
    if not np.all(np.isfinite(point)):
        raise ValueError("固定终点坐标必须是有限数值")
    return np.asarray(
        [
            A4_WIDTH_MM - point[1] * 10.0,
            A4_HEIGHT_MM - point[0] * 10.0,
        ],
        dtype=np.float64,
    )


def _robot_cm_points_to_solver_mm(points_cm) -> np.ndarray:
    """批量把机械臂厘米坐标转为摄像头求解器毫米坐标。"""
    points = np.asarray(points_cm, dtype=np.float64).reshape(-1, 2)
    if not np.all(np.isfinite(points)):
        raise ValueError("最终显示坐标必须是有限数值")
    result = np.empty_like(points)
    result[:, 0] = A4_WIDTH_MM - points[:, 1] * 10.0
    result[:, 1] = A4_HEIGHT_MM - points[:, 0] * 10.0
    return result


def attach_final_solution_overlay(
    reconstruction,
    solution: PuzzleSolution,
    *,
    coordinate_scale=None,
) -> dict:
    """把最终输出方案挂回恢复结果，供摄像头显示和 D 键统一使用。

    ``solution`` 已经完成比例标定和相邻边间隙处理，是真正写入 JSON、
    发送给 STM32 的方案。显示层需要先除去坐标比例，再转回求解器毫米
    坐标，才能准确画回当前摄像头画面。
    """
    if coordinate_scale is None:
        x_scale = 1.0
        y_scale = 1.0
    else:
        x_scale = float(getattr(coordinate_scale, "x_scale"))
        y_scale = float(getattr(coordinate_scale, "y_scale"))
    if (
        not math.isfinite(x_scale)
        or not math.isfinite(y_scale)
        or x_scale <= 0.0
        or y_scale <= 0.0
    ):
        raise ValueError("显示坐标比例必须是正有限数")

    scale_vector = np.asarray([x_scale, y_scale], dtype=np.float64)

    def raw_robot_points(points) -> np.ndarray:
        values = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        if not np.all(np.isfinite(values)):
            raise ValueError("最终方案坐标必须是有限数值")
        return values / scale_vector

    overlay_pieces = []
    for placement in solution.placements:
        raw_vertices_cm = raw_robot_points(placement.target_vertices_cm)
        raw_place_cm = raw_robot_points([placement.robot_target_cm])[0]
        overlay_pieces.append(
            {
                "piece_id": int(placement.piece_id),
                "rotation_deg": float(placement.rotation_deg),
                "target_polygon_mm": _robot_cm_points_to_solver_mm(
                    raw_vertices_cm
                ).tolist(),
                "place_mm": _robot_cm_points_to_solver_mm(
                    [raw_place_cm]
                )[0].tolist(),
                "start_center_robot_cm": np.asarray(
                    placement.start_center_cm, dtype=np.float64
                ).tolist(),
                "target_center_robot_cm": np.asarray(
                    placement.robot_target_cm, dtype=np.float64
                ).tolist(),
                "target_vertices_robot_cm": np.asarray(
                    placement.target_vertices_cm, dtype=np.float64
                ).tolist(),
            }
        )

    raw_rectangle_cm = raw_robot_points(solution.rectangle_vertices_cm)
    overlay = {
        "target_gap_cm": float(solution.target_gap_cm),
        "coordinate_scale": {
            "x_scale": x_scale,
            "y_scale": y_scale,
        },
        "pieces": overlay_pieces,
        "rectangle_mm": _robot_cm_points_to_solver_mm(
            raw_rectangle_cm
        ).tolist(),
        "rectangle_vertices_robot_cm": np.asarray(
            solution.rectangle_vertices_cm, dtype=np.float64
        ).tolist(),
        "adjacent_gaps_cm": [
            {
                "piece_ids": [int(first_id), int(second_id)],
                "actual_gap_cm": float(actual_gap),
            }
            for first_id, second_id, actual_gap in solution.adjacent_gaps_cm
        ],
    }

    solver_info = getattr(reconstruction, "solver_info", None)
    if not isinstance(solver_info, dict):
        solver_info = {}
        setattr(reconstruction, "solver_info", solver_info)
    solver_info["final_output_overlay"] = overlay
    return overlay


def _pin_fixed_target_centers(
    validated_items: list[tuple[int, dict]],
    target_polygons_mm: list[np.ndarray],
) -> list[np.ndarray]:
    """把固定四片的最终目标面积中心锁定为预设机械坐标。"""
    shifted_polygons: list[np.ndarray] = []
    for (piece_id, _item), polygon in zip(
        validated_items, target_polygons_mm
    ):
        try:
            target_center_cm = FIXED_TARGET_CENTERS_ROBOT_CM[piece_id]
        except KeyError as exc:
            raise ValueError(
                f"固定四片缺少碎片 {piece_id} 的写死终点坐标"
            ) from exc
        desired_center_mm = _robot_cm_to_solver_mm(target_center_cm)
        current_center_mm = polygon_centroid(polygon)
        shifted_polygons.append(
            polygon + desired_center_mm - current_center_mm
        )
    return shifted_polygons


def _new_piece_id(value) -> int:
    text = str(value)
    if not text.startswith("piece_"):
        raise ValueError(f"碎片 ID 格式无效: {value!r}")
    try:
        piece_id = int(text.removeprefix("piece_"))
    except ValueError as exc:
        raise ValueError(f"碎片 ID 格式无效: {value!r}") from exc
    if piece_id < 0:
        raise ValueError(f"碎片 ID 必须为非负整数: {value!r}")
    return piece_id


def _reconstruction_score(reconstruction) -> float:
    solver_info = getattr(reconstruction, "solver_info", {}) or {}
    raw_score = solver_info.get(
        "solution_score",
        solver_info.get("fill_ratio", 1.0),
    )
    score = float(raw_score)
    if not math.isfinite(score):
        raise ValueError("恢复方案评分必须是有限数值")
    return score


def _closest_point_on_segment(
    point: np.ndarray,
    start: np.ndarray,
    end: np.ndarray,
) -> tuple[np.ndarray, float]:
    segment = end - start
    length_sq = float(segment @ segment)
    if length_sq <= _EPS:
        closest = start.copy()
    else:
        ratio = float((point - start) @ segment) / length_sq
        closest = start + np.clip(ratio, 0.0, 1.0) * segment
    return closest, float(np.linalg.norm(point - closest))


def _closest_polygon_points(
    first: np.ndarray,
    second: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, float]:
    """返回两个多边形边界上的最近点及其距离。"""
    best_first = first[0].copy()
    best_second = second[0].copy()
    best_distance = float("inf")
    for point in first:
        for index in range(len(second)):
            closest, distance = _closest_point_on_segment(
                point,
                second[index],
                second[(index + 1) % len(second)],
            )
            if distance < best_distance:
                best_first = point.copy()
                best_second = closest
                best_distance = distance
    for point in second:
        for index in range(len(first)):
            closest, distance = _closest_point_on_segment(
                point,
                first[index],
                first[(index + 1) % len(first)],
            )
            if distance < best_distance:
                best_first = closest
                best_second = point.copy()
                best_distance = distance
    return best_first, best_second, best_distance


def _shared_edge_overlap(
    first: np.ndarray,
    second: np.ndarray,
    *,
    line_tolerance_cm: float = 0.20,
    angle_tolerance_deg: float = 8.0,
    minimum_overlap_cm: float = 0.20,
) -> float:
    """估计两块原拼图中近似共线的公共边长度。"""
    best = 0.0
    sin_tolerance = math.sin(math.radians(angle_tolerance_deg))
    for first_index in range(len(first)):
        a0 = first[first_index]
        a1 = first[(first_index + 1) % len(first)]
        a_edge = a1 - a0
        a_length = float(np.linalg.norm(a_edge))
        if a_length <= _EPS:
            continue
        axis = a_edge / a_length
        normal = np.asarray([-axis[1], axis[0]], dtype=np.float64)
        a_interval = sorted((float(a0 @ axis), float(a1 @ axis)))
        for second_index in range(len(second)):
            b0 = second[second_index]
            b1 = second[(second_index + 1) % len(second)]
            b_edge = b1 - b0
            b_length = float(np.linalg.norm(b_edge))
            if b_length <= _EPS:
                continue
            b_axis = b_edge / b_length
            if abs(float(axis[0] * b_axis[1] - axis[1] * b_axis[0])) > sin_tolerance:
                continue
            if max(
                abs(float((b0 - a0) @ normal)),
                abs(float((b1 - a0) @ normal)),
            ) > line_tolerance_cm:
                continue
            b_interval = sorted((float(b0 @ axis), float(b1 @ axis)))
            overlap = min(a_interval[1], b_interval[1]) - max(
                a_interval[0], b_interval[0]
            )
            if overlap >= minimum_overlap_cm:
                best = max(best, overlap)
    return best


def _adjacent_pairs(polygons: list[np.ndarray]) -> list[tuple[int, int]]:
    """从未拉开前的矩形拼图中找出有公共边的碎片对。"""
    pairs = [
        (first, second)
        for first, second in itertools.combinations(range(len(polygons)), 2)
        if _shared_edge_overlap(polygons[first], polygons[second]) > 0.0
    ]
    if pairs or len(polygons) <= 1:
        return pairs

    # 极端噪声下公共边可能无法按共线条件检出。此时用距离最小生成树
    # 恢复拼图邻接关系，避免把所有非相邻碎片也强行拉开。
    weighted_edges = []
    for first, second in itertools.combinations(range(len(polygons)), 2):
        _, _, distance = _closest_polygon_points(
            polygons[first], polygons[second]
        )
        weighted_edges.append((distance, first, second))
    weighted_edges.sort(key=lambda item: item[0])
    parent = list(range(len(polygons)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    result: list[tuple[int, int]] = []
    for _distance, first, second in weighted_edges:
        root_first = find(first)
        root_second = find(second)
        if root_first == root_second:
            continue
        parent[root_second] = root_first
        result.append((first, second))
        if len(result) == len(polygons) - 1:
            break
    return result


def _polygon_clearance_correction(
    first: np.ndarray,
    second: np.ndarray,
    target_gap_cm: float,
) -> np.ndarray:
    """返回把第二块推离第一块所需的最小近似平移向量。"""
    center_delta = polygon_centroid(second) - polygon_centroid(first)
    best_separation = -float("inf")
    best_axis: np.ndarray | None = None
    separated = False
    for polygon in (first, second):
        for index in range(len(polygon)):
            edge = polygon[(index + 1) % len(polygon)] - polygon[index]
            axis = np.asarray([-edge[1], edge[0]], dtype=np.float64)
            norm = float(np.linalg.norm(axis))
            if norm <= _EPS:
                continue
            axis /= norm
            if float(axis @ center_delta) < 0.0:
                axis = -axis
            separation = float(
                np.min(second @ axis) - np.max(first @ axis)
            )
            if separation > best_separation:
                best_separation = separation
                best_axis = axis
            if separation > _EPS:
                separated = True

    if best_axis is None:
        return np.zeros(2, dtype=np.float64)
    if not separated:
        return best_axis * max(0.0, target_gap_cm - best_separation)

    first_point, second_point, distance = _closest_polygon_points(
        first, second
    )
    if distance >= target_gap_cm - _EPS:
        return np.zeros(2, dtype=np.float64)
    direction = second_point - first_point
    if distance <= _EPS:
        direction = best_axis
    else:
        direction /= distance
    if float(direction @ center_delta) < 0.0:
        direction = -direction
    return direction * (target_gap_cm - distance)


def add_adjacent_piece_gap(
    solution: PuzzleSolution,
    *,
    target_gap_cm: float = UNKNOWN_WHITE_TARGET_GAP_CM,
) -> PuzzleSolution:
    """拼接成功后只平移相邻碎片，使对应边界保留指定间隙。"""
    gap = float(target_gap_cm)
    if not math.isfinite(gap) or gap < 0.0:
        raise ValueError("目标间隙必须是非负有限数")
    if len(solution.placements) <= 1 or gap == 0.0:
        return PuzzleSolution(
            placements=solution.placements,
            rectangle_vertices_cm=solution.rectangle_vertices_cm,
            score=solution.score,
            mode=solution.mode,
            target_gap_cm=gap,
        )

    original = [
        np.asarray(item.target_vertices_cm, dtype=np.float64).copy()
        for item in solution.placements
    ]
    pairs = _adjacent_pairs(original)
    shifted = [polygon.copy() for polygon in original]
    original_center = np.asarray(
        cv2.minAreaRect(np.vstack(original).astype(np.float32))[0],
        dtype=np.float64,
    )

    for _ in range(128):
        largest_correction = 0.0
        for first_index, second_index in pairs:
            correction = _polygon_clearance_correction(
                shifted[first_index],
                shifted[second_index],
                gap,
            )
            magnitude = float(np.linalg.norm(correction))
            largest_correction = max(largest_correction, magnitude)
            shifted[first_index] -= correction * 0.5
            shifted[second_index] += correction * 0.5
        if largest_correction <= 1e-7:
            break

    shifted_center = np.asarray(
        cv2.minAreaRect(np.vstack(shifted).astype(np.float32))[0],
        dtype=np.float64,
    )
    center_correction = original_center - shifted_center
    shifted = [polygon + center_correction for polygon in shifted]

    placements = []
    for item, old_polygon, new_polygon in zip(
        solution.placements, original, shifted
    ):
        translation = polygon_centroid(new_polygon) - polygon_centroid(old_polygon)
        placements.append(
            PiecePlacement(
                piece_id=item.piece_id,
                start_center_cm=item.start_center_cm,
                rotation_deg=item.rotation_deg,
                target_center_cm=polygon_centroid(new_polygon),
                target_vertices_cm=new_polygon,
                robot_target_cm=item.robot_target_cm + translation,
            )
        )

    adjacent_gaps = []
    for first_index, second_index in pairs:
        _first_point, _second_point, actual_gap = _closest_polygon_points(
            shifted[first_index], shifted[second_index]
        )
        if actual_gap < gap - 1e-5:
            raise ValueError(
                "相邻碎片间隙迭代未收敛："
                f"目标={gap:.6f} cm，实际={actual_gap:.6f} cm"
            )
        adjacent_gaps.append(
            (
                int(solution.placements[first_index].piece_id),
                int(solution.placements[second_index].piece_id),
                float(actual_gap),
            )
        )

    rectangle = cv2.boxPoints(
        cv2.minAreaRect(np.vstack(shifted).astype(np.float32))
    )
    return PuzzleSolution(
        placements=tuple(placements),
        rectangle_vertices_cm=rectangle,
        score=solution.score,
        mode=solution.mode,
        target_gap_cm=gap,
        adjacent_gaps_cm=tuple(adjacent_gaps),
    )


def reconstruction_to_plan(reconstruction) -> PuzzleSolution:
    """把新算法的毫米恢复结果转换为统一机械臂厘米规划。"""
    reconstruction_mode = str(getattr(reconstruction, "mode", "unknown"))
    plan = list(getattr(reconstruction, "plan", ()) or ())
    if not plan:
        raise ValueError("恢复方案不能为空")

    piece_ids = set()
    validated_items = []
    target_polygons_mm = []
    for item in plan:
        piece_id = _new_piece_id(item.get("piece_id"))
        if piece_id in piece_ids:
            raise ValueError(f"恢复方案中的碎片 ID 重复: {piece_id}")
        piece_ids.add(piece_id)

        # 直接使用求解器在图像中生成并显示的目标碎片轮廓。
        # 模式 2 不再用 measured_target_polygon_mm 替换目标轮廓，
        # 保证下发给电机的目标 x、y 与图像中拼成矩形的位置一致。
        target_polygon_data = item["target_polygon_mm"]
        target_polygon_mm = np.asarray(
            target_polygon_data,
            dtype=np.float64,
        ).reshape(-1, 2)
        if len(target_polygon_mm) < 3:
            raise ValueError(f"碎片 {piece_id} 的目标多边形至少需要三个顶点")
        if not np.all(np.isfinite(target_polygon_mm)):
            raise ValueError("恢复方案坐标必须是有限数值")
        target_polygons_mm.append(target_polygon_mm)
        validated_items.append((piece_id, item))

    if reconstruction_mode == "fixed":
        target_polygons_mm = _pin_fixed_target_centers(
            validated_items, target_polygons_mm
        )

    placements = []
    for (piece_id, item), target_polygon_mm in zip(
        validated_items,
        target_polygons_mm,
    ):
        target_vertices_cm = _solver_mm_to_robot_cm(target_polygon_mm)
        target_center_cm = polygon_centroid(target_vertices_cm)
        placements.append(
            PiecePlacement(
                piece_id=piece_id,
                start_center_cm=_solver_mm_to_robot_cm([item["pick_mm"]])[0],
                rotation_deg=-float(item.get("rotate_deg", 0.0)),
                target_center_cm=target_center_cm,
                target_vertices_cm=target_vertices_cm,
                # 电机放置点直接使用图像中目标碎片轮廓的面积中心。
                robot_target_cm=target_center_cm,
            )
        )

    merged_targets = np.vstack(target_polygons_mm).astype(np.float32)
    rectangle_mm = cv2.boxPoints(cv2.minAreaRect(merged_targets))
    return PuzzleSolution(
        placements=tuple(placements),
        rectangle_vertices_cm=_solver_mm_to_robot_cm(rectangle_mm),
        score=_reconstruction_score(reconstruction),
        mode=reconstruction_mode,
    )