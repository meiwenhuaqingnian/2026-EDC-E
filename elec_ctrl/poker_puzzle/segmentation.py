"""碎片掩膜、轮廓与边数识别接口。"""

from .engine import (
    build_piece,
    estimate_background,
    extract_polygon,
    foreground_mask,
    object_bounds,
    segment_pieces,
)
from .piece_detection import (
    approximate_straight_polygon,
    calculate_area_center,
    create_piece_mask,
    detect_piece_candidates,
    piece_area_limits_for_width,
)

__all__ = [
    "approximate_straight_polygon",
    "build_piece",
    "calculate_area_center",
    "create_piece_mask",
    "detect_piece_candidates",
    "estimate_background",
    "extract_polygon",
    "foreground_mask",
    "object_bounds",
    "piece_area_limits_for_width",
    "segment_pieces",
]
