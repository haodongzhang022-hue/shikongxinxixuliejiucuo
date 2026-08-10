"""纠错引擎与存储层的集成测试。"""

import sys
import os
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spacetime_correction.core.alignment import SpaceTimeAligner
from spacetime_correction.storage.fact_store import FactStore
from spacetime_correction.ingest.pipeline import IngestPipeline
from spacetime_correction.ingest.sample_sources import all_sample_sources
from spacetime_correction.correction.engine import CorrectionEngine, SourceReputation


def _make_store(tmpdir):
    return FactStore(db_path=os.path.join(tmpdir, "facts"), table_name="facts")


def test_full_pipeline_and_correction(tmpdir):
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
    assert len(conflicts) >= 1

    # 执行纠错
    for conflict in conflicts:
        result = engine.apply_correction(conflict["records"])
        assert result.status in ("confirmed", "contested")
        assert 0 <= result.confidence <= 1

    # 验证咸阳争议被并列保留
    records = store.all()
    contested = [r for r in records if r["status"] == "contested"]
    assert len(contested) >= 1
    # 并列候选应存在
    assert contested[0].get("alternatives") is not None


def test_source_reputation_weights():
    rep = SourceReputation()
    assert rep.weight("official_archive:xxx") > rep.weight("oral_history:xxx")
    assert 0 < rep.weight("unverified:xxx") < 0.5
