"""拼图算法使用的数据模型。"""

from dataclasses import dataclass
from typing import Dict, FrozenSet, Tuple

import numpy as np


@dataclass
class Edge:
    index: int
    p0: np.ndarray
    p1: np.ndarray
    length: float


@dataclass
class Piece:
    index: int
    image: np.ndarray
    mask: np.ndarray
    polygon: np.ndarray
    edges: list[Edge]
    area: float
    # 拼图几何使用拟合多边形中心；机械臂抓取使用原始分割轮廓中心。
    centroid: np.ndarray
    pickup_centroid: np.ndarray
    lab: np.ndarray
    ink_mask: np.ndarray
    edge_map: np.ndarray
    source_origin: np.ndarray
    convex: bool


@dataclass
class SearchState:
    transforms: Dict[int, np.ndarray]
    used_edges: FrozenSet[Tuple[int, int, int, int]]
    edge_cost: float
    seam_cost: float
    overlap_cost: float


@dataclass
class Assembly:
    score: float
    metrics: Dict[str, float]
    transforms: Dict[int, np.ndarray]
    normalized_transforms: Dict[int, np.ndarray]
    image: np.ndarray
    mask: np.ndarray
    rectangle_size: Tuple[int, int]


__all__ = ["Assembly", "Edge", "Piece", "SearchState"]
