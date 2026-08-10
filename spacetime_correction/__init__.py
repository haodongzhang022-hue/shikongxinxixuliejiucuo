"""
spacetime_correction - 时空序列纠错项目

通过唯一时间序列与空间地址标识，对齐多源历史信息，
构建带可信度纠错机制的 LanceDB 唯一事实库。
"""

__version__ = "0.1.0"

from spacetime_correction.core.spacetime_key import (
    TimePoint,
    SpaceAddress,
    SpaceTimeKey,
    normalize_datetime,
)
from spacetime_correction.core.alignment import SpaceTimeAligner

__all__ = [
    "TimePoint",
    "SpaceAddress",
    "SpaceTimeKey",
    "normalize_datetime",
    "SpaceTimeAligner",
]
