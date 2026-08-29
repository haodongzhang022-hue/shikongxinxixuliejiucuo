"""
spacetime_correction - 时空序列纠错项目

通过唯一时间序列与空间地址标识，对齐多源历史信息，
构建带可信度纠错机制的 LanceDB 唯一事实库。
"""

__version__ = "0.2.0"

from spacetime_correction.core.spacetime_key import (
    TimePoint,
    TimeRange,
    SpaceAddress,
    SpaceTimeKey,
    normalize_datetime,
    parse_time_range,
)
from spacetime_correction.core.alignment import SpaceTimeAligner
from spacetime_correction.config import Config, CorrectionConfig, StorageConfig, IngestConfig
from spacetime_correction.sources import SourceRegistry, SourceSpec, get_registry, register_source

__all__ = [
    "TimePoint",
    "TimeRange",
    "SpaceAddress",
    "SpaceTimeKey",
    "normalize_datetime",
    "parse_time_range",
    "SpaceTimeAligner",
    "Config",
    "CorrectionConfig",
    "StorageConfig",
    "IngestConfig",
    "SourceRegistry",
    "SourceSpec",
    "get_registry",
    "register_source",
]
