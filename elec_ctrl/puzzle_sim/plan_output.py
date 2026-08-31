"""Stable human-readable placement output."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .puzzle_solver import PuzzleSolution
from .serial_transport import load_motion_commands


def _rectangle_metrics(vertices) -> tuple[np.ndarray, tuple[float, float]]:
    points = np.asarray(vertices, dtype=np.float64).reshape(4, 2)
    center = points.mean(axis=0)
    lengths = [
        float(np.linalg.norm(points[(index + 1) % 4] - points[index]))
        for index in range(4)
    ]
    unique_sides = sorted((lengths[0], lengths[1]))
    return center, (unique_sides[0], unique_sides[1])


def format_solution_table(solution: PuzzleSolution, decimals: int = 2) -> str:
    """Format start, rotation and target pose without mutating the solution."""
    if decimals < 0:
        raise ValueError("decimals must be non-negative")

    header = (
        f"{'碎片ID':<10} | {'起点中心 (cm)':<24} | "
        f"{'旋转角':<14} | {'终点中心 (cm)':<24}"
    )
    separator = "-" * len(header)
    rows = [header, separator]
    for placement in sorted(solution.placements, key=lambda item: item.piece_id):
        start = (
            f"({placement.start_center_cm[0]:.{decimals}f}, "
            f"{placement.start_center_cm[1]:.{decimals}f})"
        )
        target = (
            f"({placement.robot_target_cm[0]:.{decimals}f}, "
            f"{placement.robot_target_cm[1]:.{decimals}f})"
        )
        rotation = f"{placement.rotation_deg:+.{decimals}f}°"
        rows.append(
            f"{f'碎片 {placement.piece_id}':<10} | {start:<24} | "
            f"{rotation:<14} | {target:<24}"
        )
    rows.append(separator)
    center, (short_side, long_side) = _rectangle_metrics(
        solution.rectangle_vertices_cm
    )
    rows.append(f"求解模式: {solution.mode} | 评分: {solution.score:.3f}")
    rows.append(
        "目标大矩形: "
        f"中心=({center[0]:.{decimals}f}, {center[1]:.{decimals}f}) cm | "
        f"短边={short_side:.{decimals}f} cm | "
        f"长边={long_side:.{decimals}f} cm | "
        f"目标相邻边间隙={solution.target_gap_cm:.{decimals}f} cm"
    )
    if solution.adjacent_gaps_cm:
        gaps_text = ", ".join(
            f"ID{first_id}-ID{second_id}={actual_gap:.{decimals}f} cm"
            for first_id, second_id, actual_gap in solution.adjacent_gaps_cm
        )
        minimum_gap = min(item[2] for item in solution.adjacent_gaps_cm)
        rows.append(
            "相邻碎片实测间隙: "
            f"{gaps_text} | 最小={minimum_gap:.{decimals}f} cm"
        )
    rows.append("目标大矩形顶点与各碎片目标顶点：")
    rectangle_text = ", ".join(
        f"({point[0]:.{decimals}f}, {point[1]:.{decimals}f})"
        for point in solution.rectangle_vertices_cm
    )
    rows.append(f"  大矩形: {rectangle_text}")
    for placement in sorted(solution.placements, key=lambda item: item.piece_id):
        vertices_text = ", ".join(
            f"({point[0]:.{decimals}f}, {point[1]:.{decimals}f})"
            for point in placement.target_vertices_cm
        )
        rows.append(f"  碎片 {placement.piece_id}: {vertices_text}")
    return "\n".join(rows)


def _rounded_point(point) -> list[float]:
    return [round(float(point[0]), 6), round(float(point[1]), 6)]


def solution_plan_data(solution: PuzzleSolution) -> dict:
    """生成与 STM32 串口桥兼容的规划 JSON 数据。"""
    pieces = []
    for placement in solution.placements:
        pieces.append(
            {
                "id": placement.piece_id,
                "start": {
                    "center_cm": _rounded_point(placement.start_center_cm),
                },
                "rotation": {
                    "delta_deg": round(float(placement.rotation_deg), 6),
                    "direction": (
                        "counter-clockwise"
                        if placement.rotation_deg >= 0
                        else "clockwise"
                    ),
                },
                "end": {
                    "center_cm": _rounded_point(placement.robot_target_cm),
                    "vertices_cm": [
                        _rounded_point(vertex)
                        for vertex in placement.target_vertices_cm
                    ],
                },
            }
        )
    rectangle_center, (short_side, long_side) = _rectangle_metrics(
        solution.rectangle_vertices_cm
    )
    data = {
        "coordinate_system": {
            "origin": "A4 bottom-right",
            "x_axis": "up",
            "y_axis": "left",
            "length_unit": "cm",
            "angle_unit": "deg",
            "angle_positive": "counter-clockwise",
        },
        "solver": {
            "mode": solution.mode,
            "score": round(float(solution.score), 6),
        },
        "placement_clearance": {
            "adjacent_edge_gap_cm": round(float(solution.target_gap_cm), 6),
            "minimum_actual_gap_cm": (
                round(
                    min(item[2] for item in solution.adjacent_gaps_cm),
                    6,
                )
                if solution.adjacent_gaps_cm
                else None
            ),
            "adjacent_pairs": [
                {
                    "piece_ids": [int(first_id), int(second_id)],
                    "actual_gap_cm": round(float(actual_gap), 6),
                }
                for first_id, second_id, actual_gap
                in solution.adjacent_gaps_cm
            ],
        },
        "target_rect": {
            "center_cm": _rounded_point(rectangle_center),
            "short_side_cm": round(short_side, 6),
            "long_side_cm": round(long_side, 6),
            "vertices_cm": [
                _rounded_point(vertex)
                for vertex in solution.rectangle_vertices_cm
            ],
        },
        "piece_count": len(pieces),
        "pieces": pieces,
    }
    load_motion_commands(data)
    return data


def write_solution_plan(solution: PuzzleSolution, path: Path) -> Path:
    """完整验证后原子替换规划文件，失败时保留旧规划。"""
    destination = Path(path)
    data = solution_plan_data(solution)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return destination
