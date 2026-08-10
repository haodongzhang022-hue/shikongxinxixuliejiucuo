"""示例数据源：模拟多来源采集"自古以来"的历史信息。

用于演示时空对齐、LanceDB 入库、纠错与并列机制。
"""

from __future__ import annotations

from typing import Iterable, List

from spacetime_correction.ingest.pipeline import SourceRecord, DataSource


class LocalGazetteerSource(DataSource):
    """地方志数据源（模拟）。"""

    def __init__(self):
        self._records = [
            SourceRecord(
                source="official_archive:郡县志甲",
                time_desc="约公元前221年",
                space_name="咸阳",
                space_aliases=["咸陽", "古咸阳"],
                claim="秦统一六国后定都咸阳",
                context="都城",
            ),
            SourceRecord(
                source="academic:历史考据",
                time_desc="公元前221年",
                space_name="咸阳",
                claim="秦始皇统一后，都城设于咸阳",
                context="都城",
            ),
        ]

    def fetch(self) -> Iterable[SourceRecord]:
        return self._records


class OralHistorySource(DataSource):
    """口述/民间记载数据源（可信度较低，制造歧义示例）。"""

    def __init__(self):
        self._records = [
            SourceRecord(
                source="oral_history:民间传说",
                time_desc="约公元前221年",
                space_name="咸阳",
                claim="秦都建于咸阳之南的渭河边",
                context="都城",
            ),
        ]

    def fetch(self) -> Iterable[SourceRecord]:
        return self._records


class ModernRecordSource(DataSource):
    """近现代记录数据源。"""

    def __init__(self):
        self._records = [
            SourceRecord(
                source="modern_record:考古报告",
                time_desc="2024年",
                space_name="西安",
                space_aliases=["长安", "镐京"],
                claim="考古发现秦咸阳宫遗址位于今陕西咸阳市东",
                context="考古发现",
            ),
        ]

    def fetch(self) -> Iterable[SourceRecord]:
        return self._records


def all_sample_sources() -> List[DataSource]:
    return [
        LocalGazetteerSource(),
        OralHistorySource(),
        ModernRecordSource(),
    ]
