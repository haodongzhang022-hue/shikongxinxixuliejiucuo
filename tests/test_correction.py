"""纠错引擎与存储层的集成测试（含异文同义自动合并）。"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spacetime_correction.core.alignment import SpaceTimeAligner
from spacetime_correction.storage.fact_store import FactStore
from spacetime_correction.ingest.pipeline import IngestPipeline
from spacetime_correction.ingest.sample_sources import all_sample_sources
from spacetime_correction.correction.engine import CorrectionEngine, SourceReputation


def _make_store(tmpdir):
    return FactStore(db_path=os.path.join(tmpdir, "facts"), table_name="facts")


def test_full_pipeline_and_synonym_merge(tmpdir):
    """完整流程：采集 → 入库 → 异文同义自动合并 → 纠错确认。

    验证核心增强：咸阳"秦都"的官方档案与学术来源虽然措辞不同（异文同义），
    但被自动合并、相互印证，从而以高置信度被判定为 confirmed（可确认），
    而非因措辞差异被误判为并列冲突。
    """
    store = _make_store(tmpdir)
    aligner = SpaceTimeAligner()
    pipeline = IngestPipeline(store=store, aligner=aligner)
    for src in all_sample_sources():
        pipeline.register_source(src)
    count = pipeline.run()
    assert count == 4
    assert store.count() == 4

    engine = CorrectionEngine(store=store)
    conflicts = engine.detect_conflicts()

    # 咸阳：两个权威来源异文同义，被合并为一个事实，与口述来源构成不同事实
    # → 仍会检测到冲突（同义合并后仍有 2 个不同事实）
    assert len(conflicts) >= 1

    for conflict in conflicts:
        result = engine.apply_correction(conflict["records"])
        assert result.status in ("confirmed", "contested")
        assert 0 <= result.confidence <= 1

    # 关键断言：异文同义合并后，咸阳"秦都"被权威来源印证 → confirmed
    records = store.all()
    xianyang = [r for r in records if r["space_name"] == "咸阳" and r["status"] == "confirmed"]
    assert len(xianyang) >= 1
    # 且该 confirmed 记录应携带异文同义合并标记（纠错历史中 synonym_merged=True）
    merged_flags = [
        ch.get("synonym_merged")
        for r in xianyang
        for ch in (r.get("correction_history") or [])
    ]
    assert any(merged_flags), "权威来源的异文同义表述应被自动合并并互相印证"


def test_contested_parallel_retention(tmpdir):
    """并列机制仍有效：当不同事实的可信度接近、无法确认真实信息时并列保留。

    构造：同一时空键下存在两个截然不同的事实（非异文同义），
    且来源可信度接近 → 应判定为 contested 并并列保留多个候选。
    """
    store = _make_store(tmpdir)
    aligner = SpaceTimeAligner()

    # 两条属于同一时空键（同一地点同一时间）但表述明确不同、来源可信度接近
    def add_record(claim, source):
        from spacetime_correction.core.spacetime_key import SpaceAddress
        space = SpaceAddress(name="梓潼", aliases=["子桐"])
        key = aligner.align(time_desc="公元1600年", space=space, content=claim)
        import hashlib
        key_fp = key.to_fingerprint()
        record_id = hashlib.sha256(f"{key_fp}|{source}".encode("utf-8")).hexdigest()[:32]
        store.upsert({
            "fingerprint": record_id,
            "key_fingerprint": key_fp,
            "space_name": "梓潼",
            "time_label": key.time.label,
            "context": "事件",
            "claim": claim,
            "source": source,
            "confidence": 0.5,
            "evidence": [source],
            "status": "pending",
        })

    # 两个不同事实（措辞差异大、语义不同），来源为可信度接近的不同出处
    add_record("梓潼遭遇大水灾，民房被冲毁", "oral_history:地方传说")
    add_record("梓潼发生大旱灾，粮食绝收", "modern_record:民间记录")

    engine = CorrectionEngine(store=store)
    conflicts = engine.detect_conflicts()
    assert len(conflicts) == 1

    result = engine.apply_correction(conflicts[0]["records"])
    # 两个不同事实可信度接近 → 无法确认真实 → contested 并列保留
    assert result.status == "contested"
    assert result.chosen_claim is None
    # 并列候选应保留两个不同事实
    assert len(result.alternatives) >= 2


def test_source_reputation_weights():
    rep = SourceReputation()
    assert rep.weight("official_archive:xxx") > rep.weight("oral_history:xxx")
    assert 0 < rep.weight("unverified:xxx") < 0.5
