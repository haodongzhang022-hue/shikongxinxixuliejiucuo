"""时空键核心模型。

定义"唯一时间序列 + 空间地址唯一标识"构成的时空键（SpaceTimeKey），
这是整个系统对齐"自古以来信息"的基础坐标。
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

try:
    from dateutil import parser as date_parser
    _HAS_DATEUTIL = True
except Exception:  # pragma: no cover
    _HAS_DATEUTIL = False


# 公元前日期的特殊标记：Python datetime 最小年份为 1，无法表示公元前。
# 用一个特殊字符串保存公元前年份。
BCE_MARKER = "__BCE__"


def normalize_datetime(value):
    """将各种常见时间表示规范化为 UTC datetime 或公元前标记。

    支持：
      - datetime 对象
      - ISO 8601 字符串（"2024-05-01"、"2024-05-01T10:30:00Z"）
      - 自然语言近似（"约公元前221年" → 以年份近似）
      - 数字时间戳（秒）

    对公元前日期返回哨兵字符串（如 "__BCE__221"），由 TimePoint 的
    bce_year 字段保存。返回规范化的 datetime（统一 UTC）。
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, str):
        s = value.strip()
        bce_year = None
        lower = s
        for pre in ("大约", "约", "前后"):
            if lower.startswith(pre):
                s = s[len(pre):].strip()
                break
        if "公元前" in s:
            s = s.replace("公元前", "").strip()
            year = _extract_year(s)
            if year is not None:
                bce_year = year
        elif "公元" in s:
            s = s.replace("公元", "").strip()

        if bce_year is not None:
            return f"{BCE_MARKER}{bce_year}"
        if _HAS_DATEUTIL:
            try:
                dt = date_parser.parse(s)
            except Exception:
                pass
            else:
                return normalize_datetime(dt)
        # 退化的年份解析
        year = _extract_year(s)
        if year is not None:
            return datetime(year=year, month=1, day=1, tzinfo=timezone.utc)
    raise ValueError(f"无法解析的时间值: {value!r}")


def is_bce(value) -> bool:
    """判断规范化后的时间值是否为公元前标记。"""
    return isinstance(value, str) and value.startswith(BCE_MARKER)


def bce_year_of(value) -> int:
    """提取公元前年份。"""
    return int(value[len(BCE_MARKER):])


def _extract_year(s: str) -> Optional[int]:
    """从字符串中提取年份整数。"""
    import re
    m = re.search(r"(\d{1,4})", s)
    if m:
        return int(m.group(1))
    return None


@dataclass(frozen=True)
class TimePoint:
    """唯一时间序列中的一个时间点。

    精度级别 precision 用于支持"自古以来的近似对齐"：
      - "day"    : 精确到日
      - "month"  : 精确到月
      - "year"   : 精确到年
      - "century": 精确到世纪
    """
    value: datetime
    precision: str = "day"  # day | month | year | century
    label: str = ""  # 原始文本标签，如"约公元前221年"
    bce_year: Optional[int] = None  # 公元前年份（当 value 无法表示时）

    def __post_init__(self):
        norm = normalize_datetime(self.value)
        if is_bce(norm):
            object.__setattr__(self, "bce_year", bce_year_of(norm))
            # 用一个"里程碑"基准 datetime 表示，便于排序
            object.__setattr__(self, "value", datetime(year=1, month=1, day=1, tzinfo=timezone.utc))
            object.__setattr__(self, "precision", "year")
        else:
            object.__setattr__(self, "value", norm)
        if self.precision not in ("day", "month", "year", "century"):
            raise ValueError(f"非法精度: {self.precision}")
        if not self.label:
            object.__setattr__(
                self,
                "label",
                f"公元前{self.bce_year}年" if self.bce_year else self.value.isoformat(),
            )

    def serialize(self) -> dict:
        return {
            "iso": self.value.isoformat(),
            "timestamp": self.value.timestamp(),
            "precision": self.precision,
            "label": self.label,
            "bce_year": self.bce_year,
        }

    def __str__(self):
        return f"TimePoint({self.label}, {self.precision})"


@dataclass(frozen=True)
class SpaceAddress:
    """空间地址唯一标识。

    通过行政区划/经纬度/地名的唯一组合，消除同名异地、异名同地问题。
    """
    name: str                 # 空间名称（当前最常用名称）
    level: str = "place"      # planet | region | country | province | city | district | place | point
    aliases: tuple = field(default_factory=tuple)   # 历史/别名（用于自古以来的对齐）
    lat: Optional[float] = None
    lon: Optional[float] = None
    canonical_code: str = ""  # 官方行政区划编码，如 GADM/民政编码

    def __post_init__(self):
        # 保证 aliases 是不可变元组
        object.__setattr__(self, "aliases", tuple(self.aliases))

    def matches(self, other: "SpaceAddress") -> bool:
        """判断两个空间地址是否指代同一空间实体。

        通过：名称/别名互认、或经纬度近似重合、或行政区划编码一致。
        """
        if self.canonical_code and other.canonical_code:
            return self.canonical_code == other.canonical_code
        self_names = {self.name} | set(self.aliases)
        other_names = {other.name} | set(other.aliases)
        if self_names & other_names:
            return True
        if self.lat is not None and self.lon is not None and other.lat is not None and other.lon is not None:
            # 粗略距离判断：0.01 度约 1km
            return abs(self.lat - other.lat) < 0.01 and abs(self.lon - other.lon) < 0.01
        return False

    def serialize(self) -> dict:
        return {
            "name": self.name,
            "level": self.level,
            "aliases": list(self.aliases),
            "lat": self.lat,
            "lon": self.lon,
            "canonical_code": self.canonical_code,
        }

    def __str__(self):
        return f"SpaceAddress({self.name})"


@dataclass(frozen=True)
class SpaceTimeKey:
    """时空键：唯一时间序列 + 空间地址唯一标识。

    这是对齐"自古以来信息"的统一坐标。
    """
    time: TimePoint
    space: SpaceAddress
    context: str = ""  # 可选的附加语境（如"人口"、"疆域"、"名称沿革"）

    def to_fingerprint(self) -> str:
        """生成时空键的确定性指纹，用于唯一事实库的去重与索引。"""
        time_key = f"BCE:{self.time.bce_year}" if self.time.bce_year else self.time.value.isoformat()
        raw = f"{time_key}|{self.time.precision}|{self.space.name}|{self.context}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]

    def serialize(self) -> dict:
        return {
            "fingerprint": self.to_fingerprint(),
            "time": self.time.serialize(),
            "space": self.space.serialize(),
            "context": self.context,
        }

    def __str__(self):
        return f"SpaceTimeKey({self.time.label} @ {self.space.name})"
