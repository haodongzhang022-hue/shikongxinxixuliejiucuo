"""来源注册中心与来源类别元数据。

解决"来源信息散落、不可追踪"的问题：
- 统一登记每类数据源的类别标签与默认可信度级别；
- 采集层可按类别批量加载，纠错层可通过类别获取基准权重；
- 支持启用/停用开关，便于接入真实数据源时按需开放。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from spacetime_correction.ingest.pipeline import DataSource


@dataclass
class SourceSpec:
    """一类数据源的元数据。"""
    id: str                      # 来源类别标识，如 "official_archive"
    label: str                   # 可读名称
    level: str = "unverified"    # 可信度级别（对应 SourceReputation 的权重键）
    enabled: bool = True         # 是否默认启用
    description: str = ""        # 说明


# 内置来源类别规范（与纠错层 SourceReputation.DEFAULT_WEIGHTS 保持一致）
_DEFAULT_SOURCE_SPECS = [
    SourceSpec(id="official_archive", label="官方档案/史料", level="official_archive",
               enabled=True, description="官方档案、正史等最高可信度来源"),
    SourceSpec(id="academic", label="学术考据", level="academic",
               enabled=True, description="学术研究、考据类来源"),
    SourceSpec(id="epigraphy", label="考古铭文", level="epigraphy",
               enabled=True, description="考古发掘、铭文实物证据"),
    SourceSpec(id="local_gazetteer", label="地方志", level="local_gazetteer",
               enabled=True, description="地方志、乡土记载"),
    SourceSpec(id="modern_record", label="近现代记录", level="modern_record",
               enabled=True, description="近现代档案、报告"),
    SourceSpec(id="oral_history", label="口述历史", level="oral_history",
               enabled=True, description="口述、民间传说，可信度较低"),
    SourceSpec(id="unverified", label="未经验证", level="unverified",
               enabled=False, description="未经验证的来源"),
]


class SourceRegistry:
    """数据源注册中心。"""

    def __init__(self):
        self._specs: Dict[str, SourceSpec] = {}
        self._factories: Dict[str, callable] = {}
        for spec in _DEFAULT_SOURCE_SPECS:
            self.register_spec(spec)

    def register_spec(self, spec: SourceSpec) -> "SourceRegistry":
        """注册一个来源类别规范。"""
        self._specs[spec.id] = spec
        return self

    def register_factory(self, source_id: str, factory: callable,
                         label: str = "", level: str = "unverified",
                         description: str = "") -> "SourceRegistry":
        """注册一个数据源工厂函数（返回 DataSource 实例）。"""
        self._factories[source_id] = factory
        if source_id not in self._specs:
            # 默认启用状态与来源可信度级别挂钩：未经验证默认停用
            default_enabled = (level != "unverified")
            self.register_spec(SourceSpec(
                id=source_id, label=label or source_id, level=level,
                enabled=default_enabled, description=description,
            ))
        return self

    def spec(self, source_id: str) -> Optional[SourceSpec]:
        return self._specs.get(source_id)

    def enabled_ids(self) -> List[str]:
        """返回当前启用的来源类别 id 列表。"""
        return [sid for sid, spec in self._specs.items() if spec.enabled]

    def instantiate_all(self) -> List[DataSource]:
        """实例化所有已启用且有工厂的来源，返回 DataSource 列表。"""
        result = []
        for sid in self.enabled_ids():
            factory = self._factories.get(sid)
            if factory is None:
                continue
            result.append(factory())
        return result

    def level_of(self, source_id: str) -> str:
        """返回某来源类别对应的可信度级别。"""
        spec = self._specs.get(source_id)
        return spec.level if spec else "unverified"

    def all_specs(self) -> List[SourceSpec]:
        return list(self._specs.values())


# 进程级默认注册中心
_default_registry: Optional[SourceRegistry] = None


def get_registry() -> SourceRegistry:
    global _default_registry
    if _default_registry is None:
        _default_registry = SourceRegistry()
    return _default_registry


def register_source(source_id: str, factory: callable, **kwargs) -> SourceRegistry:
    """便捷函数：向默认注册中心注册来源工厂。"""
    reg = get_registry()
    reg.register_factory(source_id, factory, **kwargs)
    return reg
