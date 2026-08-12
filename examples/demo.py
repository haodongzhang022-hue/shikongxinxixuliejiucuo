#!/usr/bin/env python3
"""时空序列纠错项目 完整演示。

流程：采集 → LanceDB 入库 → 时空对齐排列 → 歧义检测 → 自动纠错 → 并列展示
"""

import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spacetime_correction.core.alignment import SpaceTimeAligner
from spacetime_correction.storage.fact_store import FactStore
from spacetime_correction.ingest.pipeline import IngestPipeline
from spacetime_correction.ingest.sample_sources import all_sample_sources
from spacetime_correction.correction.engine import CorrectionEngine, SourceReputation
from spacetime_correction.ui.view import SpacetimeView


def main():
    print("=" * 60)
    print("  时空序列纠错项目 · 唯一事实库演示")
    print("=" * 60)

    # 0. 清理旧的示例数据库
    db_dir = "./demo_factstore"
    if os.path.exists(db_dir):
        shutil.rmtree(db_dir)

    # 1. 初始化组件
    store = FactStore(db_path=db_dir)
    aligner = SpaceTimeAligner()
    pipeline = IngestPipeline(store=store, aligner=aligner)
    for src in all_sample_sources():
        pipeline.register_source(src)

    # 2. 自动化采集并入库
    print("\n[1] 自动化采集多源信息并入库 LanceDB ...")
    count = pipeline.run()
    print(f"    已入库 {count} 条原始信息（唯一事实库条目数：{store.count()}）")

    # 3. 展示入库后的时空排列
    view = SpacetimeView(store)
    print("\n[2] 入库后的时空信息排列：")
    print(view.render())

    # 4. 歧义检测
    engine = CorrectionEngine(store=store)
    conflicts = engine.detect_conflicts()
    print(f"\n[3] 歧义检测：发现 {len(conflicts)} 处潜在冲突")

    # 5. 自动纠错（针对有歧义的时空键）
    print("\n[4] 自动纠错与可信度判定（含异文同义自动合并）：")
    for conflict in conflicts:
        records = conflict["records"]
        result = engine.apply_correction(records)
        print(f"  · 空间 {conflict['space']} → 状态：{result.status}，可信度：{result.confidence:.0%}")
        if result.synonym_merged:
            print("      ✓ 已自动合并异文同义（措辞不同但指向同一事实的多来源表述）")
        for line in result.rationale:
            print(f"      {line}")
        if result.alternatives:
            print("      并列候选（未确认真实前并列保留）：")
            for a in result.alternatives:
                syn = a.get("synonyms") or []
                syn_txt = f"（已合并同义：{'、'.join(syn)}）" if syn else ""
                print(f"          - {a['claim']} ({a['confidence']:.0%}){syn_txt}")

    # 6. 纠错后重新排列展示
    print("\n[5] 纠错后的唯一事实库（时空排列视图）：")
    print(view.render())

    print("\n" + "=" * 60)
    print("  演示完成：已建立带可信度纠错机制的唯一事实库")
    print(f"  数据库位置：{db_dir}/（LanceDB 嵌入式库）")
    print("=" * 60)


if __name__ == "__main__":
    main()
