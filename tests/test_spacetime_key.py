"""时空键核心模型的单元测试。"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timezone

from spacetime_correction.core.spacetime_key import (
    TimePoint,
    SpaceAddress,
    SpaceTimeKey,
    normalize_datetime,
    is_bce,
    bce_year_of,
)


def test_normalize_iso():
    dt = normalize_datetime("2024-05-01")
    assert dt.year == 2024
    assert dt.month == 5
    assert dt.tzinfo is not None


def test_normalize_bce():
    val = normalize_datetime("公元前221年")
    assert is_bce(val)
    assert bce_year_of(val) == 221


def test_normalize_approx_bce():
    val = normalize_datetime("约公元前221年")
    assert bce_year_of(val) == 221


def test_timepoint_bce():
    tp = TimePoint(value="约公元前221年", label="约公元前221年")
    assert tp.bce_year == 221
    assert tp.precision == "year"
    assert "公元前221" in tp.label


def test_timepoint_ad():
    tp = TimePoint(value="2024-05-01")
    assert tp.bce_year is None
    assert tp.precision == "day"


def test_space_matching_by_name():
    a = SpaceAddress(name="咸阳", aliases=["咸陽", "古咸阳"])
    b = SpaceAddress(name="咸阳")
    assert a.matches(b)


def test_space_matching_by_alias():
    a = SpaceAddress(name="长安", aliases=["镐京"])
    b = SpaceAddress(name="镐京")
    assert a.matches(b)


def test_space_matching_by_code():
    a = SpaceAddress(name="西安", canonical_code="610100")
    b = SpaceAddress(name="西安", canonical_code="610100")
    assert a.matches(b)


def test_spacetime_key_fingerprint_deterministic():
    tp1 = TimePoint(value="公元前221年")
    tp2 = TimePoint(value="公元前221年")
    s1 = SpaceAddress(name="咸阳")
    s2 = SpaceAddress(name="咸阳")
    k1 = SpaceTimeKey(time=tp1, space=s1)
    k2 = SpaceTimeKey(time=tp2, space=s2)
    assert k1.to_fingerprint() == k2.to_fingerprint()


def test_spacetime_key_fingerprint_diff_time():
    tp1 = TimePoint(value="公元前221年")
    tp2 = TimePoint(value="公元前220年")
    s = SpaceAddress(name="咸阳")
    k1 = SpaceTimeKey(time=tp1, space=s)
    k2 = SpaceTimeKey(time=tp2, space=s)
    assert k1.to_fingerprint() != k2.to_fingerprint()
