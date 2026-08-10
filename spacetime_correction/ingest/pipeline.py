"""多源信息采集器。

定义统一的信息条目模型，并提供把原始数据源（本地结构化数据、API、
文本）解析为时空信息条目的入口。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Protocol

from spacetime_correction.core.spacetime_key import SpaceTimeKey


@dataclass
class SourceRecord:
    """一条原始来源信息（尚未对齐时空键）。"""
    source: str                  # 来源标识
    time_desc: str               # 时间描述（原文）
    space_name: str              # 空间名称
    space_aliases: List[str] = field(default_factory=list)
    claim: str = ""              # 信息内容
    context: str = ""            # 语境
    raw: Dict[str, Any] = field(default_factory=dict)  # 原始数据


@dataclass
class FactRecord:
    """对齐后的完整事实记录（可入库）。"""
    key_fingerprint: str          # 时空键指纹（聚合分组用）
    record_id: str                # 记录唯一标识（时空键+来源，允许多来源并列入库）
    space_name: str
    time_label: str
    context: str
    claim: str
    source: str
    confidence: float
    evidence: List[str] = field(default_factory=list)
    alternatives: List[Dict[str, Any]] = field(default_factory=list)
    status: str = "pending"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    correction_history: List[Dict[str, Any]] = field(default_factory=list)

    def to_store_dict(self) -> Dict[str, Any]:
        return {
            "fingerprint": self.record_id,
            "key_fingerprint": self.key_fingerprint,
            "space_name": self.space_name,
            "time_label": self.time_label,
            "context": self.context,
            "claim": self.claim,
            "source": self.source,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "alternatives": self.alternatives,
            "status": self.status,
            "created_at": self.created_at,
            "correction_history": self.correction_history,
        }


class DataSource(Protocol):
    """数据源协议：返回 SourceRecord 的迭代。"""
    def fetch(self) -> Iterable[SourceRecord]:
        ...


class IngestPipeline:
    """采集流水线：数据源 → 对齐 → 入库。"""

    def __init__(self, store, aligner):
        self.store = store
        self.aligner = aligner
        self._registry: List[DataSource] = []

    def register_source(self, source: DataSource) -> "IngestPipeline":
        self._registry.append(source)
        return self

    def run(self) -> int:
        """执行全部已注册数据源的采集与入库，返回处理条目数。"""
        total = 0
        for source in self._registry:
            for rec in source.fetch():
                fact = self._build_fact(rec)
                self.store.upsert(fact.to_store_dict())
                total += 1
        return total

    def _build_fact(self, rec: SourceRecord) -> FactRecord:
        from spacetime_correction.core.spacetime_key import SpaceAddress
        from spacetime_correction.core.alignment import SpaceTimeAligner

        space = SpaceAddress(
            name=rec.space_name,
            aliases=rec.space_aliases,
        )
        key: SpaceTimeKey = self.aligner.align(
            time_desc=rec.time_desc,
            space=space,
            content=rec.claim,
            context=rec.context,
        )
        key_fp = key.to_fingerprint()
        import hashlib
        record_id = hashlib.sha256(f"{key_fp}|{rec.source}".encode("utf-8")).hexdigest()[:32]
        return FactRecord(
            key_fingerprint=key_fp,
            record_id=record_id,
            space_name=rec.space_name,
            time_label=key.time.label,
            context=rec.context,
            claim=rec.claim,
            source=rec.source,
            confidence=0.5,  # 初始中性置信度，交由纠错层调整
            evidence=[rec.source],
        )
