"""时空信息排列与展示层。

把唯一事实库中的信息按时间轴、空间、语境排列，
并突出显示歧义标记与可信度。
"""

from __future__ import annotations

from typing import Dict, List

from spacetime_correction.storage.fact_store import FactStore


class SpacetimeView:
    """时空信息排列视图。"""

    def __init__(self, store: FactStore):
        self.store = store

    def arrange(self) -> List[Dict]:
        """将所有信息按 空间 → 时间 → 语境 排列。"""
        records = self.store.all()
        # 按空间名分组
        by_space: Dict[str, List[Dict]] = {}
        for r in records:
            by_space.setdefault(r["space_name"], []).append(r)
        # 排序：空间名 → 时间标签
        arranged = []
        for space in sorted(by_space):
            group = sorted(by_space[space], key=lambda r: r.get("time_label", ""))
            arranged.append({
                "space": space,
                "timeline": group,
            })
        return arranged

    def render(self) -> str:
        """生成人类可读的信息排列文本。"""
        lines = []
        for block in self.arrange():
            lines.append(f"=== 空间：{block['space']} ===")
            for r in block["timeline"]:
                if r.get("status") == "merged":
                    # merged 记录已在主记录的证据/并列候选中体现，跳过冗余展示
                    continue
                status = r.get("status", "pending")
                conf = r.get("confidence", 0.0)
                marker = {"confirmed": "✅", "contested": "⚠️", "pending": "⏳"}.get(status, "?")
                lines.append(
                    f"  [{marker} {status}] {r['time_label']} | {r.get('context','')}\n"
                    f"      内容：{r.get('claim','')}\n"
                    f"      可信度：{conf:.0%}  来源：{r.get('source','')}"
                )
                alts = r.get("alternatives") or []
                if alts:
                    lines.append("      └ 并列候选（未确认真实）：")
                    for a in alts:
                        syn = a.get("synonyms") or []
                        syn_txt = f" （已合并同义：{'、'.join(syn)}）" if syn else ""
                        lines.append(f"          · {a.get('claim')} ({a.get('confidence',0):.0%}){syn_txt}")
            lines.append("")
        return "\n".join(lines)
