"""统一配置管理模块。

将散落在各模块的阈值、路径、来源权重等硬编码值收敛到单一配置中心，
支持通过 dataclass 默认值 + 字典覆盖的方式灵活配置，供采集、存储、
纠错、展示各层统一引用，避免魔法数字散落。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass
class CorrectionConfig:
    """纠错层配置：异文同义合并与裁决阈值。"""

    # 异文同义合并
    light_similarity_threshold: float = 0.68   # 轻量相似度判定阈值
    vector_similarity_threshold: float = 0.82  # 向量语义相似度阈值
    hard_different: float = 0.30               # 明确视为不同事实的下限
    vector_model_name: str = "paraphrase-multilingual-MiniLM-L12-v2"

    # 纠错裁决
    confirm_margin: float = 0.3      # 最高得分领先阈值
    authoritative_min: int = 1       # 权威来源最低条数
    neutral_confidence: float = 0.5  # 入库初始中性置信度

    # 来源可信度权重（可被用户覆盖）
    source_weights: Dict[str, float] = field(default_factory=dict)


@dataclass
class StorageConfig:
    """存储层配置。"""
    db_path: str = "./factstore"     # LanceDB 数据库目录
    table_name: str = "facts"        # 事实表名


@dataclass
class IngestConfig:
    """采集层配置。"""
    default_confidence: float = 0.5  # 对齐后初始置信度
    # 各数据源是否启用（注册中心统一管理，此处预留开关）
    enabled_sources: Dict[str, bool] = field(default_factory=dict)


@dataclass
class Config:
    """全局配置聚合入口。"""
    correction: CorrectionConfig = field(default_factory=CorrectionConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    ingest: IngestConfig = field(default_factory=IngestConfig)

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]] = None) -> "Config":
        """从嵌套字典覆盖默认配置。仅覆盖已声明的字段。"""
        cfg = cls()
        data = data or {}
        # correction
        for k, v in (data.get("correction") or {}).items():
            if hasattr(cfg.correction, k):
                setattr(cfg.correction, k, v)
        # storage
        for k, v in (data.get("storage") or {}).items():
            if hasattr(cfg.storage, k):
                setattr(cfg.storage, k, v)
        # ingest
        for k, v in (data.get("ingest") or {}).items():
            if hasattr(cfg.ingest, k):
                setattr(cfg.ingest, k, v)
        return cfg

    def to_dict(self) -> Dict[str, Any]:
        return {
            "correction": self.correction.__dict__.copy(),
            "storage": self.storage.__dict__.copy(),
            "ingest": self.ingest.__dict__.copy(),
        }
