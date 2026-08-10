"""唯一事实库存储层。

基于 LanceDB 嵌入式向量数据库，持久化时空信息条目，
每个条目以时空键指纹为唯一标识，携带原始信息、可信度、证据链与纠错历史。
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

import lancedb
import pyarrow as pa

from spacetime_correction.core.spacetime_key import SpaceTimeKey

# LanceDB 表的 schema 字段
_SCHEMA = pa.schema([
    pa.field("fingerprint", pa.string()),      # 记录唯一标识（时空键+来源）
    pa.field("key_fingerprint", pa.string()),  # 时空键指纹（聚合分组）
    pa.field("space_name", pa.string()),       # 空间名
    pa.field("time_label", pa.string()),       # 时间标签
    pa.field("context", pa.string()),          # 语境
    pa.field("claim", pa.string()),            # 信息内容
    pa.field("source", pa.string()),           # 来源
    pa.field("confidence", pa.float64()),      # 可信度评分 0-1
    pa.field("evidence", pa.string()),         # 证据链 JSON
    pa.field("alternatives", pa.string()),     # 并列候选 JSON
    pa.field("status", pa.string()),           # confirmed | contested | pending
    pa.field("created_at", pa.string()),       # 入库时间
    pa.field("correction_history", pa.string()),  # 纠错历史 JSON
])


class FactStore:
    """唯一事实库：封装 LanceDB 的读写与查询。"""

    def __init__(self, db_path: str = "./factstore", table_name: str = "facts"):
        self.db_path = db_path
        self.table_name = table_name
        os.makedirs(db_path, exist_ok=True)
        self._db = lancedb.connect(db_path)
        self._table = None
        try:
            tables = self._db.list_tables()
        except Exception:
            tables = []
        if table_name in tables:
            self._table = self._db.open_table(table_name)

    def _ensure_table(self):
        if self._table is None:
            self._table = self._db.create_table(self.table_name, schema=_SCHEMA)
        return self._table

    def _row(self, record: Dict[str, Any]) -> Dict[str, Any]:
        """将记录规范化为 LanceDB 行。"""
        return {
            "fingerprint": record.get("fingerprint", ""),
            "key_fingerprint": record.get("key_fingerprint", ""),
            "space_name": record.get("space_name", ""),
            "time_label": record.get("time_label", ""),
            "context": record.get("context", ""),
            "claim": record.get("claim", ""),
            "source": record.get("source", ""),
            "confidence": float(record.get("confidence", 0.0)),
            "evidence": json.dumps(record.get("evidence", []), ensure_ascii=False),
            "alternatives": json.dumps(record.get("alternatives", []), ensure_ascii=False),
            "status": record.get("status", "pending"),
            "created_at": record.get("created_at", datetime.now(timezone.utc).isoformat()),
            "correction_history": json.dumps(record.get("correction_history", []), ensure_ascii=False),
        }

    def upsert(self, record: Dict[str, Any]) -> None:
        """插入或更新一条事实（以 fingerprint 唯一）。"""
        table = self._ensure_table()
        row = self._row(record)
        fp = row["fingerprint"]
        # 若已存在，先删除再插入（保证唯一）
        if self.exists(fp):
            table.delete(f"fingerprint = '{fp}'")
        table.add([row])

    def upsert_many(self, records: Iterable[Dict[str, Any]]) -> int:
        """批量插入。返回新增条目数。"""
        for r in records:
            self.upsert(r)
        return len(list(records)) if not hasattr(records, "__len__") else len(records)

    def exists(self, fingerprint: str) -> bool:
        if self._table is None:
            return False
        try:
            rows = self._table.search().where(f"fingerprint = '{fingerprint}'").limit(1).to_list()
            return len(rows) > 0
        except Exception:
            return False

    def get(self, fingerprint: str) -> Optional[Dict[str, Any]]:
        if self._table is None:
            return None
        rows = self._table.search().where(f"fingerprint = '{fingerprint}'").limit(1).to_list()
        if not rows:
            return None
        return self._decode(rows[0])

    def all(self) -> List[Dict[str, Any]]:
        if self._table is None:
            return []
        rows = self._table.to_pandas().to_dict("records")
        return [self._decode(r) for r in rows]

    def _decode(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """将 LanceDB 原始行解码为可读 dict。"""
        def _load(field):
            raw = row.get(field)
            if isinstance(raw, str):
                try:
                    return json.loads(raw)
                except Exception:
                    return raw
            return raw
        return {
            "fingerprint": row.get("fingerprint"),
            "key_fingerprint": row.get("key_fingerprint"),
            "space_name": row.get("space_name"),
            "time_label": row.get("time_label"),
            "context": row.get("context"),
            "claim": row.get("claim"),
            "source": row.get("source"),
            "confidence": float(row.get("confidence", 0.0)),
            "evidence": _load("evidence"),
            "alternatives": _load("alternatives"),
            "status": row.get("status"),
            "created_at": row.get("created_at"),
            "correction_history": _load("correction_history"),
        }

    def count(self) -> int:
        if self._table is None:
            return 0
        return self._table.count_rows()

    def query_by_space(self, space_name: str) -> List[Dict[str, Any]]:
        """按空间名查询该地点自古以来的全部信息。"""
        if self._table is None:
            return []
        rows = self._table.search().where(f"space_name = '{space_name}'").limit(10000).to_list()
        return [self._decode(r) for r in rows]

    def query_by_time_window(self, start_iso: str, end_iso: str) -> List[Dict[str, Any]]:
        """按时间窗口查询。"""
        if self._table is None:
            return []
        # 简化：基于 time_label 排序后过滤，示例性实现
        rows = self._table.to_pandas().to_dict("records")
        result = []
        for r in rows:
            label = r.get("time_label", "")
            if start_iso <= label <= end_iso:
                result.append(self._decode(r))
        return result

    def close(self):
        self._table = None
