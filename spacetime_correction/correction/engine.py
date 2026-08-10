"""信息可信度纠错机制核心。

包含三大能力：
  1. 歧义检测     —— 发现同一时空键下的冲突/多版本信息
  2. 自动纠错     —— 基于来源可信度、证据链、时空邻域一致性的对比纠正
  3. 并列机制     —— 无法确认真实信息之前，将多版本并列保留并标注可信度
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from spacetime_correction.storage.fact_store import FactStore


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
    """自动纠错引擎。"""

    def __init__(self, store: FactStore, reputation: Optional[SourceReputation] = None):
        self.store = store
        self.reputation = reputation or SourceReputation()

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
            # 存在多条不同 claim 即视为潜在歧义
            claims = {g["claim"] for g in group}
            if len(claims) > 1:
                conflicts.append({
                    "key_fingerprint": key,
                    "space": group[0]["space_name"],
                    "time_label": group[0]["time_label"],
                    "records": group,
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

        # 按 claim 聚合，累加来源权重
        claim_scores: Dict[str, float] = {}
        claim_sources: Dict[str, List[str]] = {}
        for r in records:
            c = r["claim"]
            w = self.reputation.weight(r["source"])
            claim_scores[c] = claim_scores.get(c, 0.0) + w
            claim_sources.setdefault(c, []).append(r["source"])

        ranked = sorted(claim_scores.items(), key=lambda kv: kv[1], reverse=True)
        top_claim, top_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0.0

        # 归一化可信度
        total = sum(claim_scores.values()) or 1.0
        confidence = top_score / total

        alternatives = [
            {
                "claim": claim,
                "sources": claim_sources[claim],
                "score": score,
                "confidence": score / total,
            }
            for claim, score in ranked
        ]

        # 决策
        margin = (top_score - second_score) / (top_score or 1.0)
        # 权威来源比例
        authoritative = sum(
            1 for s in claim_sources[top_claim]
            if self.reputation.weight(s) >= 0.8
        )
        if margin > 0.3 and authoritative >= 1:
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
            "rationale": result.rationale,
        })

        updated = {
            "fingerprint": anchor["fingerprint"],
            "key_fingerprint": anchor.get("key_fingerprint") or anchor["fingerprint"],
            "space_name": anchor["space_name"],
            "time_label": anchor["time_label"],
            "context": anchor.get("context", ""),
            "claim": result.chosen_claim or self._merge_claims(records),
            "source": ",".join(r["source"] for r in records),
            "confidence": result.confidence,
            "evidence": [r.get("source") for r in records],
            "alternatives": result.alternatives,
            "status": result.status,
            "created_at": anchor.get("created_at"),
            "correction_history": correction_history,
        }
        # 并列保留：将各候选 claim 存入 alternatives 的并列展示
        if result.status == "contested":
            updated["claim"] = self._merge_claims(records)
            # alternatives 保留全部并列候选
            updated["alternatives"] = result.alternatives

        self.store.upsert(updated)
        # 将其他版本标记为 merged（并列候选保留在 alternatives 字段中）
        for r in records[1:]:
            if r["fingerprint"] != anchor["fingerprint"]:
                try:
                    self.store.upsert({
                        **r,
                        "status": "merged",
                        "claim": updated["claim"],
                        "alternatives": result.alternatives,
                    })
                except Exception:
                    pass
        return result

    @staticmethod
    def _merge_claims(records: List[Dict[str, Any]]) -> str:
        """并列原则：把多版本内容用分隔符并列展示。"""
        claims = []
        for r in records:
            c = r.get("claim", "").strip()
            if c and c not in claims:
                claims.append(c)
        return " ｜ ".join(claims)
