"""数据源注册中心。

将零散的 DataSource 收敛为带元数据（类别、可信度级别、是否启用）的
统一注册中心，供采集流水线按类别加载、按开关启用。
"""

from __future__ import annotations

from .registry import SourceRegistry, SourceSpec, register_source, get_registry

__all__ = ["SourceRegistry", "SourceSpec", "register_source", "get_registry"]
