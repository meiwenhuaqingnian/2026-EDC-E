"""碎片匹配、搜索、评分与下半区放置接口。"""

from .engine import (
    assemble_pieces,
    assembly_is_acceptable,
    assembly_needs_fallback,
    place_in_lower_center,
)

__all__ = [
    "assemble_pieces",
    "assembly_is_acceptable",
    "assembly_needs_fallback",
    "place_in_lower_center",
]
