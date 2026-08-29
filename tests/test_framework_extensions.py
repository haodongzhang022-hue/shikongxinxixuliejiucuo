"""框架完善新增模块的测试：配置中心、来源注册中心、时间序列(TimeRange)。"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spacetime_correction.config import Config, CorrectionConfig, StorageConfig
from spacetime_correction.sources import SourceRegistry, SourceSpec, get_registry, register_source
from spacetime_correction.core.spacetime_key import TimePoint, TimeRange, SpaceAddress, parse_time_range
from spacetime_correction.core.alignment import SpaceTimeAligner


def test_config_defaults_and_override():
    """配置中心：默认值 + 字典覆盖。"""
    cfg = Config()
    assert cfg.correction.confirm_margin == 0.3
    assert cfg.storage.db_path == "./factstore"

    cfg2 = Config.from_dict({
        "correction": {"confirm_margin": 0.5},
        "storage": {"db_path": "/tmp/x"},
    })
    assert cfg2.correction.confirm_margin == 0.5
    assert cfg2.storage.db_path == "/tmp/x"
    # 未覆盖的字段保持默认
    assert cfg2.correction.light_similarity_threshold == 0.68


def test_source_registry_defaults():
    """来源注册中心：内置类别 + 元数据。"""
    reg = SourceRegistry()
    spec = reg.spec("official_archive")
    assert spec is not None
    assert spec.level == "official_archive"
    assert spec.enabled is True
    # 未经验证类别默认停用
    assert reg.spec("unverified").enabled is False
    assert "official_archive" in reg.enabled_ids()


def test_source_registry_factory():
    """来源注册中心：注册工厂并按启用状态实例化。"""
    reg = SourceRegistry()
    reg.register_factory(
        "fake_src",
        factory=lambda: "FAKE_SOURCE",
        label="假来源",
        level="unverified",
    )
    # unverified 默认停用 → 不会实例化
    instances = reg.instantiate_all()
    assert "FAKE_SOURCE" not in instances
    # 手动启用后应实例化
    reg.spec("fake_src").enabled = True
    assert "FAKE_SOURCE" in reg.instantiate_all()


def test_parse_time_range():
    """时间区间解析：朝代/年代跨度。"""
    tr = parse_time_range("公元前221年—前206年")
    assert tr is not None
    assert isinstance(tr, TimeRange)
    assert tr.start is not None and tr.end is not None
    # 起止端点正确
    assert tr.start.bce_year == 221
    assert tr.label == "公元前221年—前206年"


def test_time_range_contains():
    """时间区间包含判定。"""
    tr = parse_time_range("公元前221年—前206年")
    # 公元前207年 在区间内
    assert tr.contains(TimePoint(value="公元前207年"))
    # 公元前250年 在区间外
    assert not tr.contains(TimePoint(value="公元前250年"))
    # 公元前206年 端点在内
    assert tr.contains(TimePoint(value="公元前206年"))


def test_aligner_align_range():
    """时空对齐器：时间序列(区间)对齐。"""
    a = SpaceTimeAligner()
    key = a.align_range("公元前221年—前206年", SpaceAddress(name="秦"),
                        content="秦朝", context="朝代")
    assert isinstance(key.time, TimeRange)
    assert key.to_fingerprint()  # 确定性指纹可生成


def test_registry_singleton():
    """默认注册中心为进程级单例。"""
    r1 = get_registry()
    r2 = get_registry()
    assert r1 is r2
