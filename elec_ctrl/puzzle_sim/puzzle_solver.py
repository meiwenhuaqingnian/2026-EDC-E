"""Camera-independent rigid puzzle reconstruction.

All public coordinates are Cartesian centimetres: x points right and y points up.
"""

from __future__ import annotations

from dataclasses import dataclass
import itertools
import math
from typing import Iterable

import cv2
import numpy as np


class PuzzleSolveError(RuntimeError):
    """Raised when detected pieces cannot produce a trustworthy rectangle."""


def _readonly_points(points: np.ndarray | Iterable[Iterable[float]]) -> np.ndarray:
    result = np.asarray(points, dtype=np.float64).reshape(-1, 2).copy()
    result.setflags(write=False)
    return result


def signed_polygon_area(points: np.ndarray) -> float:
    polygon = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    shifted = np.roll(polygon, -1, axis=0)
    return 0.5 * float(
        np.sum(polygon[:, 0] * shifted[:, 1] - shifted[:, 0] * polygon[:, 1])
    )


def polygon_area(points: np.ndarray) -> float:
    return abs(signed_polygon_area(points))


def polygon_centroid(points: np.ndarray) -> np.ndarray:
    polygon = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    cross = (
        polygon[:, 0] * np.roll(polygon[:, 1], -1)
        - np.roll(polygon[:, 0], -1) * polygon[:, 1]
    )
    denominator = 3.0 * float(np.sum(cross))
    if abs(denominator) < 1e-10:
        return polygon.mean(axis=0)
    return np.array(
        [
            np.sum((polygon[:, 0] + np.roll(polygon[:, 0], -1)) * cross),
            np.sum((polygon[:, 1] + np.roll(polygon[:, 1], -1)) * cross),
        ],
        dtype=np.float64,
    ) / denominator


def ensure_counter_clockwise(points: np.ndarray) -> np.ndarray:
    polygon = np.asarray(points, dtype=np.float64).reshape(-1, 2).copy()
    if signed_polygon_area(polygon) < 0.0:
        polygon = polygon[::-1].copy()
    return polygon


def normalize_angle_degrees(angle_deg: float) -> float:
    return float((angle_deg + 180.0) % 360.0 - 180.0)


def rotation_matrix(angle_rad: float) -> np.ndarray:
    cosine = math.cos(angle_rad)
    sine = math.sin(angle_rad)
    return np.array([[cosine, -sine], [sine, cosine]], dtype=np.float64)


def _is_convex(points: np.ndarray) -> bool:
    polygon = ensure_counter_clockwise(points)
    vectors = np.roll(polygon, -1, axis=0) - polygon
    following = np.roll(vectors, -1, axis=0)
    crosses = vectors[:, 0] * following[:, 1] - vectors[:, 1] * following[:, 0]
    return bool(np.all(crosses >= -1e-7))


@dataclass(frozen=True)
class PuzzlePieceGeometry:
    piece_id: int
    vertices_cm: np.ndarray
    center_cm: np.ndarray
    area_cm2: float

    def __post_init__(self) -> None:
        vertices = np.asarray(self.vertices_cm, dtype=np.float64).reshape(-1, 2)
        center = np.asarray(self.center_cm, dtype=np.float64).reshape(2)
        if len(vertices) < 3:
            raise PuzzleSolveError("碎片多边形至少需要3个顶点")
        if len(vertices) > 5:
            raise PuzzleSolveError("碎片多边形最多允许5个顶点")
        if not np.all(np.isfinite(vertices)) or not np.all(np.isfinite(center)):
            raise PuzzleSolveError("碎片坐标必须是有限数值")
        if polygon_area(vertices) <= 1e-8 or float(self.area_cm2) <= 1e-8:
            raise PuzzleSolveError("碎片面积必须大于0")
        if not _is_convex(vertices):
            raise PuzzleSolveError("碎片必须是凸多边形")
        object.__setattr__(self, "vertices_cm", _readonly_points(ensure_counter_clockwise(vertices)))
        center_copy = center.copy()
        center_copy.setflags(write=False)
        object.__setattr__(self, "center_cm", center_copy)
        object.__setattr__(self, "area_cm2", float(self.area_cm2))


@dataclass(frozen=True)
class PiecePlacement:
    piece_id: int
    start_center_cm: np.ndarray
    rotation_deg: float
    target_center_cm: np.ndarray
    target_vertices_cm: np.ndarray
    robot_target_cm: np.ndarray | None = None

    def __post_init__(self) -> None:
        start = np.asarray(self.start_center_cm, dtype=np.float64).reshape(2).copy()
        target = np.asarray(self.target_center_cm, dtype=np.float64).reshape(2).copy()
        vertices = _readonly_points(self.target_vertices_cm)
        robot_target = np.asarray(
            target if self.robot_target_cm is None else self.robot_target_cm,
            dtype=np.float64,
        ).reshape(2).copy()
        if not np.all(np.isfinite(start)) or not np.all(np.isfinite(target)):
            raise PuzzleSolveError("放置中心必须是有限数值")
        if not np.all(np.isfinite(robot_target)):
            raise PuzzleSolveError("机械臂放置点必须是有限数值")
        if len(vertices) < 3 or polygon_area(vertices) <= 1e-8:
            raise PuzzleSolveError("目标轮廓必须是有效多边形")
        if not _is_convex(vertices):
            raise PuzzleSolveError("目标轮廓必须是凸多边形")
        polygon_center = polygon_centroid(vertices)
        if float(np.linalg.norm(target - polygon_center)) > 1e-6:
            raise PuzzleSolveError("目标中心必须与目标多边形质心一致")
        start.setflags(write=False)
        target.setflags(write=False)
        robot_target.setflags(write=False)
        object.__setattr__(self, "start_center_cm", start)
        object.__setattr__(self, "target_center_cm", target)
        object.__setattr__(self, "target_vertices_cm", vertices)
        object.__setattr__(self, "robot_target_cm", robot_target)
        object.__setattr__(
            self, "rotation_deg", normalize_angle_degrees(float(self.rotation_deg))
        )


@dataclass(frozen=True)
class PuzzleSolution:
    placements: tuple[PiecePlacement, ...]
    rectangle_vertices_cm: np.ndarray
    score: float
    mode: str
    target_gap_cm: float = 0.0
    adjacent_gaps_cm: tuple[tuple[int, int, float], ...] = ()

    def __post_init__(self) -> None:
        placements = tuple(sorted(self.placements, key=lambda item: item.piece_id))
        ids = [item.piece_id for item in placements]
        if len(ids) != len(set(ids)):
            raise PuzzleSolveError("拼图方案中的碎片ID必须唯一")
        object.__setattr__(self, "placements", placements)
        object.__setattr__(
            self, "rectangle_vertices_cm", _readonly_points(self.rectangle_vertices_cm)
        )
        object.__setattr__(self, "score", float(self.score))
        target_gap = float(self.target_gap_cm)
        if not math.isfinite(target_gap) or target_gap < 0.0:
            raise PuzzleSolveError("相邻碎片目标间隙必须是非负有限数")
        object.__setattr__(self, "target_gap_cm", target_gap)

        normalized_gaps: list[tuple[int, int, float]] = []
        seen_pairs: set[tuple[int, int]] = set()
        valid_ids = set(ids)
        for raw in self.adjacent_gaps_cm:
            if len(raw) != 3:
                raise PuzzleSolveError("相邻碎片间隙记录必须包含两个ID和距离")
            first_id = int(raw[0])
            second_id = int(raw[1])
            actual_gap = float(raw[2])
            if first_id == second_id or first_id not in valid_ids or second_id not in valid_ids:
                raise PuzzleSolveError("相邻碎片间隙记录包含无效ID")
            if not math.isfinite(actual_gap) or actual_gap < 0.0:
                raise PuzzleSolveError("相邻碎片实测间隙必须是非负有限数")
            pair = tuple(sorted((first_id, second_id)))
            if pair in seen_pairs:
                raise PuzzleSolveError("相邻碎片间隙记录不能重复")
            seen_pairs.add(pair)
            normalized_gaps.append((pair[0], pair[1], actual_gap))
        object.__setattr__(
            self,
            "adjacent_gaps_cm",
            tuple(sorted(normalized_gaps)),
        )


_KNOWN_TEMPLATES = {
    1: np.array([[0.0, 6.0], [2.0, 6.0], [3.6, 4.8], [0.0, 4.0]]),
    2: np.array([[0.0, 4.0], [3.6, 4.8], [7.6, 1.8], [0.0, 3.0]]),
    3: np.array([[0.0, 3.0], [7.6, 1.8], [10.0, 0.0], [0.0, 0.0]]),
    4: np.array([[2.0, 6.0], [10.0, 6.0], [10.0, 0.0]]),
}
_KNOWN_AREAS = np.array([4.8, 10.8, 20.4, 24.0], dtype=np.float64)


def _best_rotation(source: np.ndarray, target: np.ndarray) -> tuple[float, float]:
    source = ensure_counter_clockwise(source)
    target = ensure_counter_clockwise(target)
    if len(source) != len(target):
        return 0.0, float("inf")
    source_local = source - polygon_centroid(source)
    target_local = target - polygon_centroid(target)
    best_angle = 0.0
    best_error = float("inf")
    for shift in range(len(target)):
        shifted = np.roll(target_local, -shift, axis=0)
        covariance = source_local.T @ shifted
        u, _, vt = np.linalg.svd(covariance)
        matrix = vt.T @ u.T
        if np.linalg.det(matrix) < 0:
            vt[-1] *= -1
            matrix = vt.T @ u.T
        predicted = source_local @ matrix.T
        error = float(np.sqrt(np.mean(np.sum((predicted - shifted) ** 2, axis=1))))
        if error < best_error:
            best_error = error
            best_angle = math.atan2(matrix[1, 0], matrix[0, 0])
    return best_angle, best_error


def solve_known_template_pieces(
    pieces: list[PuzzlePieceGeometry],
) -> PuzzleSolution | None:
    if len(pieces) != 4:
        return None
    ordered = sorted(pieces, key=lambda piece: piece.area_cm2)
    measured_areas = np.array([piece.area_cm2 for piece in ordered])
    measured_ratios = measured_areas / measured_areas.sum()
    known_ratios = _KNOWN_AREAS / _KNOWN_AREAS.sum()
    if float(np.max(np.abs(measured_ratios - known_ratios))) > 0.055:
        return None
    scale = math.sqrt(float(measured_areas.sum()) / float(_KNOWN_AREAS.sum()))
    placements: list[PiecePlacement] = []
    errors: list[float] = []
    for piece, template_id in zip(ordered, sorted(_KNOWN_TEMPLATES)):
        template = ensure_counter_clockwise(_KNOWN_TEMPLATES[template_id] * scale)
        if len(piece.vertices_cm) != len(template):
            return None
        source_angle, error = _best_rotation(template, piece.vertices_cm)
        relative_error = error / max(math.sqrt(polygon_area(template)), 1e-8)
        if relative_error > 0.18:
            return None
        target_center = polygon_centroid(template)
        rigid_target = (
            (piece.vertices_cm - piece.center_cm) @ rotation_matrix(-source_angle).T
            + target_center
        )
        placements.append(
            PiecePlacement(
                piece_id=piece.piece_id,
                start_center_cm=piece.center_cm,
                rotation_deg=-math.degrees(source_angle),
                target_center_cm=polygon_centroid(rigid_target),
                target_vertices_cm=rigid_target,
            )
        )
        errors.append(relative_error)
    try:
        rectangle, fill_ratio = validate_rectangular_layout(
            {
                placement.piece_id: placement.target_vertices_cm
                for placement in placements
            }
        )
    except PuzzleSolveError:
        return None
    return PuzzleSolution(
        placements=tuple(placements),
        rectangle_vertices_cm=rectangle,
        score=fill_ratio - float(np.mean(errors)),
        mode="known-template",
    )


def _edges(points: np.ndarray):
    for index in range(len(points)):
        yield index, points[index], points[(index + 1) % len(points)]


def _align_edge(
    local_vertices: np.ndarray,
    candidate_index: int,
    exposed_start: np.ndarray,
    exposed_end: np.ndarray,
) -> tuple[np.ndarray, float]:
    start = local_vertices[candidate_index]
    end = local_vertices[(candidate_index + 1) % len(local_vertices)]
    source_angle = math.atan2(*(end - start)[::-1])
    desired = exposed_start - exposed_end
    target_angle = math.atan2(desired[1], desired[0])
    angle = target_angle - source_angle
    rotated = local_vertices @ rotation_matrix(angle).T
    candidate_midpoint = 0.5 * (
        rotated[candidate_index] + rotated[(candidate_index + 1) % len(rotated)]
    )
    return rotated + 0.5 * (exposed_start + exposed_end) - candidate_midpoint, angle


def _intersection_area(first: np.ndarray, second: np.ndarray) -> float:
    try:
        area, _ = cv2.intersectConvexConvex(
            np.asarray(first, dtype=np.float32),
            np.asarray(second, dtype=np.float32),
        )
    except cv2.error:
        return float("inf")
    return max(float(area), 0.0)


def validate_rectangular_layout(
    polygons: dict[int, np.ndarray],
) -> tuple[np.ndarray, float]:
    """Validate non-overlap, gap area and rectangular exterior as a unit."""
    if not polygons:
        raise PuzzleSolveError("矩形方案不能为空")
    normalized = {
        piece_id: ensure_counter_clockwise(polygon)
        for piece_id, polygon in polygons.items()
    }
    piece_area = sum(polygon_area(polygon) for polygon in normalized.values())
    overlap_area = 0.0
    for first_id, second_id in itertools.combinations(sorted(normalized), 2):
        overlap_area += _intersection_area(
            normalized[first_id], normalized[second_id]
        )
    if overlap_area > max(1e-4, 0.002 * piece_area):
        raise PuzzleSolveError(
            f"候选方案存在碎片重叠：{overlap_area:.4f} cm²"
        )

    all_points = np.vstack(list(normalized.values())).astype(np.float32)
    rectangle = cv2.minAreaRect(all_points)
    rectangle_area = max(float(rectangle[1][0] * rectangle[1][1]), 1e-8)
    union_area = piece_area - overlap_area
    fill_ratio = union_area / rectangle_area
    if fill_ratio < 0.99:
        raise PuzzleSolveError(
            f"候选方案存在矩形缺口：填充率={fill_ratio:.3f}"
        )
    if fill_ratio > 1.005:
        raise PuzzleSolveError(
            f"候选方案面积超过目标矩形：填充率={fill_ratio:.3f}"
        )

    hull_area = max(float(cv2.contourArea(cv2.convexHull(all_points))), 1e-8)
    hull_fill = hull_area / rectangle_area
    if hull_fill < 0.995:
        raise PuzzleSolveError(
            f"候选方案外边界不是完整矩形：边界率={hull_fill:.3f}"
        )
    box = cv2.boxPoints(rectangle).astype(np.float64)
    return ensure_counter_clockwise(box), float(fill_ratio)


@dataclass
class _State:
    polygons: dict[int, np.ndarray]
    rotations: dict[int, float]
    used_edges: set[tuple[int, int]]
    edge_error: float


def _layout_score(polygons: dict[int, np.ndarray], edge_error: float) -> float:
    points = np.vstack(list(polygons.values())).astype(np.float32)
    rectangle = cv2.minAreaRect(points)
    rectangle_area = max(float(rectangle[1][0] * rectangle[1][1]), 1e-8)
    pieces_area = sum(polygon_area(polygon) for polygon in polygons.values())
    hull_area = max(float(cv2.contourArea(cv2.convexHull(points))), 1e-8)
    fill = min(pieces_area / rectangle_area, 1.0)
    convex_fill = min(pieces_area / hull_area, 1.0)
    return 6.0 * fill + 2.0 * convex_fill - 2.0 * edge_error


def _search_generic(pieces: list[PuzzlePieceGeometry]) -> list[_State]:
    local = {
        piece.piece_id: ensure_counter_clockwise(piece.vertices_cm - piece.center_cm)
        for piece in pieces
    }
    seed = max(pieces, key=lambda item: item.area_cm2)
    states = [_State({seed.piece_id: local[seed.piece_id]}, {seed.piece_id: 0.0}, set(), 0.0)]
    for _ in range(1, len(pieces)):
        candidates: list[tuple[float, _State]] = []
        for state in states:
            remaining = sorted(set(local) - set(state.polygons))
            for placed_id, polygon in sorted(state.polygons.items()):
                for placed_edge, exposed_start, exposed_end in _edges(polygon):
                    if (placed_id, placed_edge) in state.used_edges:
                        continue
                    exposed_length = float(np.linalg.norm(exposed_end - exposed_start))
                    for candidate_id in remaining:
                        for candidate_edge, start, end in _edges(local[candidate_id]):
                            candidate_length = float(np.linalg.norm(end - start))
                            relative_error = abs(exposed_length - candidate_length) / max(
                                exposed_length, candidate_length, 1e-8
                            )
                            if relative_error > 0.12 and abs(exposed_length - candidate_length) > 0.22:
                                continue
                            aligned, angle = _align_edge(
                                local[candidate_id],
                                candidate_edge,
                                exposed_start,
                                exposed_end,
                            )
                            overlap = sum(
                                _intersection_area(aligned, other)
                                for other in state.polygons.values()
                            )
                            if overlap > max(0.02, 0.006 * polygon_area(aligned)):
                                continue
                            next_state = _State(
                                polygons={**state.polygons, candidate_id: aligned},
                                rotations={**state.rotations, candidate_id: angle},
                                used_edges=state.used_edges
                                | {(placed_id, placed_edge), (candidate_id, candidate_edge)},
                                edge_error=state.edge_error + relative_error,
                            )
                            candidates.append(
                                (_layout_score(next_state.polygons, next_state.edge_error), next_state)
                            )
        if not candidates:
            return []
        candidates.sort(key=lambda item: item[0], reverse=True)
        unique: dict[tuple[int, ...], _State] = {}
        for _, state in candidates:
            centers = [
                polygon_centroid(state.polygons[piece_id])
                for piece_id in sorted(state.polygons)
            ]
            key = tuple(int(round(value * 5)) for center in centers for value in center)
            unique.setdefault(key, state)
            if len(unique) >= 800:
                break
        states = list(unique.values())
    return sorted(
        states,
        key=lambda state: _layout_score(state.polygons, state.edge_error),
        reverse=True,
    )


def _normalize_generic_solution(
    state: _State, pieces: list[PuzzlePieceGeometry]
) -> PuzzleSolution:
    all_points = np.vstack(list(state.polygons.values())).astype(np.float32)
    rectangle = cv2.minAreaRect(all_points)
    box = cv2.boxPoints(rectangle).astype(np.float64)
    edges = np.roll(box, -1, axis=0) - box
    axis = edges[int(np.argmax(np.linalg.norm(edges, axis=1)))]
    axis_angle = math.atan2(axis[1], axis[0])
    global_rotation = rotation_matrix(-axis_angle)
    rotated = {
        piece_id: polygon @ global_rotation.T
        for piece_id, polygon in state.polygons.items()
    }
    minimum = np.vstack(list(rotated.values())).min(axis=0)
    normalized = {piece_id: polygon - minimum for piece_id, polygon in rotated.items()}
    points = np.vstack(list(normalized.values()))
    maximum = points.max(axis=0)
    rectangle_vertices = np.array(
        [[0.0, 0.0], [maximum[0], 0.0], [maximum[0], maximum[1]], [0.0, maximum[1]]]
    )
    piece_by_id = {piece.piece_id: piece for piece in pieces}
    placements = tuple(
        PiecePlacement(
            piece_id=piece_id,
            start_center_cm=piece_by_id[piece_id].center_cm,
            rotation_deg=math.degrees(state.rotations[piece_id] - axis_angle),
            target_center_cm=polygon_centroid(polygon),
            target_vertices_cm=polygon,
        )
        for piece_id, polygon in normalized.items()
    )
    validated_rectangle, fill = validate_rectangular_layout(normalized)
    return PuzzleSolution(placements, validated_rectangle, fill, "generic")


def solve_generic_rectangle(pieces: list[PuzzlePieceGeometry]) -> PuzzleSolution:
    states = _search_generic(pieces)
    if not states:
        raise PuzzleSolveError(
            "没有找到能由共享切边连接全部碎片的矩形方案；请检查漏检、误检或顶点拟合"
        )
    rejection: PuzzleSolveError | None = None
    for state in states:
        try:
            return _normalize_generic_solution(state, pieces)
        except PuzzleSolveError as error:
            rejection = error
    detail = f"；最佳候选被拒绝：{rejection}" if rejection is not None else ""
    raise PuzzleSolveError(
        "没有找到通过重叠、缺口和矩形外边界验收的方案" + detail
    )


def solve_puzzle_to_rectangle(
    pieces: Iterable[PuzzlePieceGeometry],
) -> PuzzleSolution:
    snapshot = list(pieces)
    if not 3 <= len(snapshot) <= 5:
        raise PuzzleSolveError(
            f"拼图求解要求3～5块碎片，当前识别到{len(snapshot)}块"
        )
    ids = [piece.piece_id for piece in snapshot]
    if len(ids) != len(set(ids)):
        raise PuzzleSolveError("碎片ID必须唯一")
    known = solve_known_template_pieces(snapshot)
    if known is not None:
        return known
    return solve_generic_rectangle(snapshot)
