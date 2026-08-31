"""顶点、中心、坐标及虚拟拼接结果的标注接口。"""

from .engine import (
    annotate_piece_pose,
    create_annotated_comparison,
    draw_camera_preview,
    draw_label,
    fit_for_display,
)

__all__ = [
    "annotate_piece_pose",
    "create_annotated_comparison",
    "draw_camera_preview",
    "draw_label",
    "fit_for_display",
]
