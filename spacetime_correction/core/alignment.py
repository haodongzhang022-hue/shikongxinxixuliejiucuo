"""时空对齐器：将多源信息对齐到统一的时空键坐标系。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, List, Optional

from spacetime_correction.core.spacetime_key import SpaceTimeKey, TimePoint, SpaceAddress


class SpaceTimeAligner:
    """负责把原始信息条目对齐到时空坐标系。

    输入一条信息（含时间描述、空间描述、内容），输出候选时空键，
    并处理时间/空间的模糊匹配与归一。
    """

    # 时间描述 → 精度启发
    _TIME_PRECISION_HINTS = [
        ("公元前", "year"),
        ("世纪", "century"),
        ("元年", "year"),
        ("年", "year"),
    ]

    def __init__(self):
        self._keys: dict[str, SpaceTimeKey] = {}

    def build_time_point(self, time_desc: str, label: str = "") -> TimePoint:
        """根据时间描述构建 TimePoint，并推断精度。"""
        precision = self._infer_precision(time_desc)
        from spacetime_correction.core.spacetime_key import normalize_datetime
        try:
            dt = normalize_datetime(time_desc)
        except ValueError:
            dt = normalize_datetime("元年")  # 回退
        return TimePoint(value=dt, precision=precision, label=label or time_desc)


    def build_time_range(self, time_desc: str) -> "TimeRange | None":
        """根据时间描述构建时间区间（若可解析为时期/跨度）。"""
        from spacetime_correction.core.spacetime_key import parse_time_range
        return parse_time_range(time_desc)

    def align_range(self, time_desc: str, space: "SpaceAddress",
                    content: str = "", context: str = "") -> "SpaceTimeKey":
        """将一条带时间区间的信息对齐为时空键（时间序列对齐）。

        与 align() 相比，时间维度使用 TimeRange（时期/朝代/跨度），
        更贴合"唯一时间序列"对齐"自古以来"信息的语义。
        """
        from spacetime_correction.core.spacetime_key import SpaceTimeKey
        tr = self.build_time_range(time_desc)
        if tr is None:
            # 无法解析为区间，回退为单时间点对齐
            return self.align(time_desc, space, content, context)
        key = SpaceTimeKey(time=tr, space=space, context=context)
        self._keys[key.to_fingerprint()] = key
        return key

    def _infer_precision(self, time_desc: str) -> str:
        if not time_desc:
            return "century"
        for keyword, prec in self._TIME_PRECISION_HINTS:
            if keyword in time_desc:
                return prec
        return "year"

    def align(self, time_desc: str, space: SpaceAddress, content: str = "", context: str = "") -> SpaceTimeKey:
        """将一条信息对齐为时空键。

        Args:
            time_desc: 时间描述，如"约公元前221年"
            space: 空间地址
            content: 信息内容（用于日志）
            context: 语境

        Returns:
            SpaceTimeKey: 对齐后的时空键
        """
        tp = self.build_time_point(time_desc)
        key = SpaceTimeKey(time=tp, space=space, context=context)
        self._keys[key.to_fingerprint()] = key
        return key

    def resolve_space_alias(self, target: SpaceAddress, candidates: Iterable[SpaceAddress]) -> Optional[SpaceAddress]:
        """在候选空间中解析出与目标指代同一实体的那个。"""
        for c in candidates:
            if target.matches(c):
                return c
        return None
