"""信息可信度纠错机制核心。

包含四大能力：
  1. 异文同义合并 —— 自动识别措辞不同但指向同一事实的多来源表述并归并、相互印证
  2. 歧义检测     —— 发现同一时空键下真正不同事实的冲突/多版本信息
  3. 自动纠错     —— 基于来源可信度、证据链、时空邻域一致性的对比纠正
  4. 并列机制     —— 无法确认真实信息之前，将多版本并列保留并标注可信度
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from spacetime_correction.storage.fact_store import FactStore
from spacetime_correction.correction.semantics import SemanticMatcher
from spacetime_correction.config import CorrectionConfig


@dataclass
class VerificationResult:
    """一次纠错验证的结果。"""
    fingerprint: str
    status: str            # confirmed | contested | pending
    confidence: float      # 0-1
    chosen_claim: Optional[str] = None
    alternatives: List[Dict[str, Any]] = field(default_factory=list)
    rationale: List[str] = field(default_factory=list)
    correction_history: List[Dict[str, Any]] = field(default_factory=list)
    synonym_merged: bool = False  # 本次验证是否发生异文同义自动合并


class SourceReputation:
    """来源可信度评级。

    用于在多个来源冲突时加权裁决。
    """
    # 默认来源级别 → 基准权重
    DEFAULT_WEIGHTS = {
        "official_archive": 0.95,   # 官方档案/史料
        "academic": 0.90,           # 学术考据
        "epigraphy": 0.85,          # 考古铭文
        "local_gazetteer": 0.80,    # 地方志
        "oral_history": 0.55,       # 口述历史
        "modern_record": 0.70,      # 近现代记录
        "unverified": 0.30,         # 未经验证
    }

    def __init__(self, custom: Optional[Dict[str, float]] = None):
        self._weights = dict(self.DEFAULT_WEIGHTS)
        if custom:
            self._weights.update(custom)

    def weight(self, source: str) -> float:
        # 若来源字符串包含级别关键词则映射，否则给中性值
        s = source.lower()
        for key, w in self._weights.items():
            if key in s:
                return w
        return 0.5


class CorrectionEngine:
    """自动纠错引擎。

    在传统"来源可信度加权"裁决基础上，引入"异文同义自动合并"：
    先把语义相同（措辞不同但指向同一事实）的多来源表述自动归并、相互印证，
    再把真正表述不同的事实进入冲突裁决与并列机制。
    """

    def __init__(self, store: FactStore,
                 reputation: Optional[SourceReputation] = None,
                 matcher: Optional[SemanticMatcher] = None,
                 config: Optional[CorrectionConfig] = None):
        self.store = store
        self.config = config or CorrectionConfig()
        self.reputation = reputation or SourceReputation(custom=self.config.source_weights or None)
        self.matcher = matcher or SemanticMatcher(
            light_threshold=self.config.light_similarity_threshold,
            vector_threshold=self.config.vector_similarity_threshold,
        )

    def detect_conflicts(self) -> List[Dict[str, Any]]:
        """扫描唯一事实库，检测存在歧义/冲突的时空键。

        按时空键指纹（key_fingerprint）聚合多来源记录，
        若同一时空键下存在多条不同 claim，即视为潜在歧义。
        """
        records = self.store.all()
        conflicts = []
        by_key: Dict[str, List[Dict[str, Any]]] = {}
        for r in records:
            key = r.get("key_fingerprint") or r.get("fingerprint")
            by_key.setdefault(key, []).append(r)

        for key, group in by_key.items():
            # ① 先做"异文同义"归并：把语义相同的表述自动合并，不作为冲突
            same_fact_groups = self.matcher.group_by_fact([g["claim"] for g in group])
            distinct_facts = len(same_fact_groups)
            # ② 存在 >=2 个不同语义事实才视为潜在歧义
            if distinct_facts > 1:
                conflicts.append({
                    "key_fingerprint": key,
                    "space": group[0]["space_name"],
                    "time_label": group[0]["time_label"],
                    "records": group,
                    "same_fact_groups": same_fact_groups,
                })
        return conflicts

    def verify(self, records: List[Dict[str, Any]]) -> VerificationResult:
        """对同一时空键的多版本信息进行纠错验证。

        核心逻辑：
          - 统计各 claim 的来源可信度加权得分
          - 若最高得分显著领先（阈值），判定为 confirmed 并采纳
          - 若最高与次高接近（无法确认真实），判定为 contested，并列保留
        """
        if not records:
            raise ValueError("无记录可供验证")

        # ① 先做异文同义归并：把措辞不同但指向同一事实的 claim 聚类
        #    每个簇用其来源可信度最高的 claim 作为代表，汇聚簇内全部来源权重
        clusters = self.matcher.group_by_fact([r["claim"] for r in records])
        # 是否发生了异文同义自动合并（任一簇内包含多个不同措辞）
        synonym_merged = any(len(cl) > 1 for cl in clusters)
        # 簇代表：选择该簇内来源可信度权重之和最大的 claim
        cluster_reps: List[str] = []
        for cl in clusters:
            best = max(cl, key=lambda c: sum(
                self.reputation.weight(r["source"])
                for r in records if r["claim"] == c
            ))
            cluster_reps.append(best)

        # ② 按事实簇聚合，累加簇内全部来源权重（同义表述相互印证）
        claim_scores: Dict[str, float] = {}
        claim_sources: Dict[str, List[str]] = {}
        for cl, rep in zip(clusters, cluster_reps):
            rep_sources = []
            rep_score = 0.0
            for r in records:
                if r["claim"] in cl:
                    w = self.reputation.weight(r["source"])
                    rep_score += w
                    rep_sources.append(r["source"])
            claim_scores[rep] = claim_scores.get(rep, 0.0) + rep_score
            claim_sources[rep] = claim_sources.get(rep, []) + rep_sources

        ranked = sorted(claim_scores.items(), key=lambda kv: kv[1], reverse=True)
        top_claim, top_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0

        # 归一化可信度
        total = sum(claim_scores.values()) or 1.0
        confidence = top_score / total

        alternatives = []
        for claim, score in ranked:
            # 找到该 claim 所在的同义簇，记录其他同义表述
            syn = []
            for cl in clusters:
                if claim in cl:
                    syn = [c for c in cl if c != claim]
                    break
            alternatives.append({
                "claim": claim,
                "sources": claim_sources[claim],
                "score": score,
                "confidence": score / total,
                "synonyms": syn,
            })

        # 决策
        margin = (top_score - second_score) / (top_score or 1.0)
        # 权威来源比例
        authoritative = sum(
            1 for s in claim_sources[top_claim]
            if self.reputation.weight(s) >= 0.8
        )
        if margin > self.config.confirm_margin and authoritative >= self.config.authoritative_min:
            status = "confirmed"
            rationale = [
                f"来源可信度加权后，'{top_claim}' 以 {confidence:.0%} 置信度领先，"
                f"且含权威来源 {authoritative} 条，判定为可信事实。"
            ]
            alternatives = [a for a in alternatives if a["claim"] != top_claim]
        else:
            status = "contested"
            rationale = [
                "多版本可信度接近，无法确认真实信息；依据并列原则，"
                "将所有候选并列保留，待进一步证据验证。"
            ]

        return VerificationResult(
            fingerprint=records[0]["fingerprint"],
            status=status,
            confidence=confidence,
            chosen_claim=top_claim if status == "confirmed" else None,
            alternatives=alternatives,
            rationale=rationale,
            synonym_merged=synonym_merged,
        )

    def apply_correction(self, records: List[Dict[str, Any]], force: bool = False) -> VerificationResult:
        """执行纠错并写回事实库。

        对同一时空键的多版本，通过 verify 判定；
        若 contested 且未确认真实，则并列保留所有候选。
        """
        result = self.verify(records)
        # 找到本时空键的代表记录（第一条）
        anchor = records[0]
        correction_history = list(anchor.get("correction_history", []))
        correction_history.append({
            "time": anchor.get("created_at"),
            "status": result.status,
            "confidence": result.confidence,
            "chosen_claim": result.chosen_claim,
            "synonym_merged": result.synonym_merged,
            "rationale": result.rationale,
        })

        # 主事实的最终 claim：
        #   - confirmed：采纳裁决结果
        #   - contested ：并列展示各不同事实，但同义表述已归并到各自簇内
        updated_claim = result.chosen_claim
        if result.status == "contested":
            # 用归并后的不同事实代表拼接，同义表述并入其簇（synonyms）
            updated_claim = self._merge_cluster_claims(result.alternatives)

        updated = {
            "fingerprint": anchor["fingerprint"],
            "key_fingerprint": anchor.get("key_fingerprint") or anchor["fingerprint"],
            "space_name": anchor["space_name"],
            "time_label": anchor["time_label"],
            "context": anchor.get("context", ""),
            "claim": updated_claim,
            "source": ",".join(r["source"] for r in records),
            "confidence": result.confidence,
            "evidence": [r.get("source") for r in records],
            "alternatives": result.alternatives,
            "status": result.status,
            "created_at": anchor.get("created_at"),
            "correction_history": correction_history,
        }

        self.store.upsert(updated)
        # 将其他版本标记为 merged（并列候选保留在 alternatives 字段中）
        for r in records[1:]:
            if r["fingerprint"] != anchor["fingerprint"]:
                try:
                    self.store.upsert({
                        **r,
                        "status": "merged",
                        "claim": updated_claim,
                        "alternatives": result.alternatives,
                    })
                except Exception:
                    pass
        return result

    @staticmethod
    def _merge_cluster_claims(alternatives) -> str:
        """将归并后的各不同事实并列展示，同义表述合并到其簇代表后。"""
        parts = []
        for a in alternatives:
            rep = a["claim"]
            syn = a.get("synonyms") or []
            if syn:
                parts.append(f"{rep}（同义：{'、'.join(syn)}）")
            else:
                parts.append(rep)
        return " ｜ ".join(parts)
