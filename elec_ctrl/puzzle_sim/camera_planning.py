"""把真实摄像头观测转换为可放置到 A4 下半区的拼图方案。"""
from __future__ import annotations

from collections.abc import Callable, Iterable

import numpy as np

from . import constants as C
from .app_config import PuzzleMode
from .observations import PieceObservation
from .puzzle_solver import (
    PiecePlacement,
    PuzzlePieceGeometry,
    PuzzleSolution,
    PuzzleSolveError,
    polygon_centroid,
    solve_generic_rectangle,
    solve_known_template_pieces,
)


KnownSolver = Callable[
    [list[PuzzlePieceGeometry]],
    PuzzleSolution | None,
]
GenericSolver = Callable[
    [list[PuzzlePieceGeometry]],
    PuzzleSolution,
]


def observations_to_geometries(
    observations: Iterable[PieceObservation],
) -> list[PuzzlePieceGeometry]:
    """复制一帧观测，避免求解期间摄像头数据继续变化。"""
    geometries = []
    for observation in observations:
        geometries.append(
            PuzzlePieceGeometry(
                piece_id=observation.piece_id,
                vertices_cm=np.asarray(
                    observation.vertices_cm,
                    dtype=np.float64,
                ).copy(),
                center_cm=np.asarray(
                    observation.center_cm,
                    dtype=np.float64,
                ).copy(),
                area_cm2=observation.area_cm2,
            )
        )
    return geometries


def _centre_solution(
    solution: PuzzleSolution,
    target_center_cm: tuple[float, float],
) -> PuzzleSolution:
    desired = np.asarray(target_center_cm, dtype=np.float64).reshape(2)
    if not np.all(np.isfinite(desired)):
        raise PuzzleSolveError("目标矩形中心必须是有限数值")
    translation = desired - polygon_centroid(solution.rectangle_vertices_cm)
    rectangle = solution.rectangle_vertices_cm + translation

    if (
        float(np.min(rectangle[:, 0])) < 0.0
        or float(np.max(rectangle[:, 0])) > C.A4_W_CM
        or float(np.min(rectangle[:, 1])) < 0.0
        or float(np.max(rectangle[:, 1])) >= C.A4_MID_Y
    ):
        raise PuzzleSolveError(
            "目标矩形按当前放置中心平移后超出 A4 下半区"
        )

    placements = tuple(
        PiecePlacement(
            piece_id=placement.piece_id,
            start_center_cm=placement.start_center_cm,
            rotation_deg=placement.rotation_deg,
            target_center_cm=placement.target_center_cm + translation,
            target_vertices_cm=placement.target_vertices_cm + translation,
            robot_target_cm=placement.robot_target_cm + translation,
        )
        for placement in solution.placements
    )
    return PuzzleSolution(
        placements=placements,
        rectangle_vertices_cm=rectangle,
        score=solution.score,
        mode=solution.mode,
    )


def solve_camera_observations(
    observations: Iterable[PieceObservation],
    mode: PuzzleMode,
    target_center_cm: tuple[float, float] = (10.5, 7.425),
    *,
    known_solver: KnownSolver = solve_known_template_pieces,
    generic_solver: GenericSolver = solve_generic_rectangle,
) -> PuzzleSolution:
    """按模式求解真实观测，并把目标矩形移到配置的放置中心。"""
    geometries = observations_to_geometries(observations)
    if not geometries:
        raise PuzzleSolveError("没有可用于拼图求解的摄像头观测")

    if mode is PuzzleMode.SELF_PREPARED:
        solution = known_solver(geometries)
        if solution is None:
            solution = generic_solver(geometries)
    elif mode in {PuzzleMode.ONSITE_WHITE, PuzzleMode.POKER}:
        solution = generic_solver(geometries)
    else:
        raise PuzzleSolveError(f"不支持的拼图模式: {mode!r}")

    return _centre_solution(solution, target_center_cm)
