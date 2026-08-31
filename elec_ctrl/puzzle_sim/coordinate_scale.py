"""模式二、三共享的机械坐标比例标定。"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from numbers import Real
from pathlib import Path

import numpy as np

from .puzzle_solver import PiecePlacement, PuzzleSolution


DEFAULT_COORDINATE_SCALE_FILE = (
    Path(__file__).resolve().parents[1] / "coordinate_scale.json"
)


def _valid_positive(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} 必须是正有限数")
    result = float(value)
    if not math.isfinite(result) or result <= 0.0:
        raise ValueError(f"{name} 必须是正有限数")
    return result


@dataclass(frozen=True)
class CoordinateScale:
    x_scale: float = 1.0
    y_scale: float = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(self, "x_scale", _valid_positive(self.x_scale, "x比例"))
        object.__setattr__(self, "y_scale", _valid_positive(self.y_scale, "y比例"))


def load_coordinate_scale(
    path: Path = DEFAULT_COORDINATE_SCALE_FILE,
) -> CoordinateScale:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return CoordinateScale(data["x_scale"], data["y_scale"])
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        return CoordinateScale()


def save_coordinate_scale(
    scale: CoordinateScale,
    path: Path = DEFAULT_COORDINATE_SCALE_FILE,
) -> Path:
    target = Path(path)
    target.write_text(
        json.dumps(
            {"x_scale": scale.x_scale, "y_scale": scale.y_scale},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return target


def calculate_coordinate_scale(raw_point_cm, measured_point_cm) -> CoordinateScale:
    raw = np.asarray(raw_point_cm, dtype=np.float64).reshape(2)
    measured = np.asarray(measured_point_cm, dtype=np.float64).reshape(2)
    if not np.all(np.isfinite(raw)) or not np.all(np.isfinite(measured)):
        raise ValueError("标定坐标必须是有限数值")
    if np.any(np.abs(raw) <= 1e-9):
        raise ValueError("视觉坐标过于接近零，无法计算比例")
    return CoordinateScale(measured[0] / raw[0], measured[1] / raw[1])


def scale_points_cm(points, scale: CoordinateScale) -> np.ndarray:
    result = np.asarray(points, dtype=np.float64).reshape(-1, 2).copy()
    result *= np.asarray([scale.x_scale, scale.y_scale], dtype=np.float64)
    return result


def scale_solution_coordinates(
    solution: PuzzleSolution,
    scale: CoordinateScale,
) -> PuzzleSolution:
    placements = tuple(
        PiecePlacement(
            piece_id=item.piece_id,
            start_center_cm=scale_points_cm([item.start_center_cm], scale)[0],
            rotation_deg=item.rotation_deg,
            target_center_cm=scale_points_cm([item.target_center_cm], scale)[0],
            target_vertices_cm=scale_points_cm(item.target_vertices_cm, scale),
            robot_target_cm=scale_points_cm([item.robot_target_cm], scale)[0],
        )
        for item in solution.placements
    )
    return PuzzleSolution(
        placements=placements,
        rectangle_vertices_cm=scale_points_cm(solution.rectangle_vertices_cm, scale),
        score=solution.score,
        mode=solution.mode,
    )
