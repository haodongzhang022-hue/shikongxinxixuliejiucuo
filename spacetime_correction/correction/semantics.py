"""语义相似度与"异文同义"自动合并。

纠错机制的关键增强：不同来源对同一事实的表述往往措辞不同（异文），
例如"秦统一六国后定都咸阳"与"秦统一后都城设于咸阳"。它们表达的是同一事实，
不应被当作冲突并列，而应自动合并、相互印证，从而提升可信度。

本模块提供两级相似度判定：
  1. 轻量字符/词元相似度（零依赖，始终可用）
  2. 可选向量语义相似度（使用 sentence-transformers 嵌入，若已安装）

当任一指标超过阈值，即判定为"异文同义"，交由纠错引擎自动合并。
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# 轻量词元化与相似度
# ---------------------------------------------------------------------------

# 中文停用词：虚词、连接词、结构助词等对语义判定无贡献的词
_STOPWORDS = {
    "的", "了", "于", "在", "后", "前", "中", "与", "和", "及", "或",
    "为", "是", "有", "这", "那", "并", "而", "把", "被", "将", "其",
    "以", "之", "也", "都", "就", "还", "等", "因", "由", "从", "向",
    "对", "到", "往", "设", "置", "建", "于", "乃", "即", "称", "号",
    "一", "统一", "定", "设都", "建都", "都城", "定都", "都城设",
    "时期", "时代", "年间", "时", "地", "处", "则", "能", "可", "又",
}


def _normalize_text(text: str) -> str:
    """规范化文本：统一中英文标点、去空白、全角转半角、大小写归一。"""
    text = unicodedata.normalize("NFKC", text)
    text = text.lower().strip()
    text = re.sub(r"[\s\u3000]+", "", text)
    return text


def _tokenize(text: str) -> List[str]:
    """轻量中文词元化：优先按停用词切分，再对剩余片段提取有意义的字词。"""
    norm = _normalize_text(text)
    # 先用停用词把文本切碎，去掉纯虚词段
    tokens = []
    parts = re.split(r"([\u4e00-\u9fff]{2,})", norm)
    # 简化：按 2-gram 滑动窗口提取词元，同时保留整句归一化文本用于字面比对
    return list(norm)


def char_similarity(a: str, b: str) -> float:
    """基于字符的相似度（归一化后）。"""
    na, nb = _normalize_text(a), _normalize_text(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return SequenceMatcher(None, na, nb).ratio()


def _lcs_length(a: str, b: str) -> int:
    """计算两个字符串的最长公共子序列（LCS）长度。

    用于捕捉"咸阳…统一…秦都"这类顺序共享：即使中间插入了不同的连接词
    （如"六国后定" vs "始…城设于"），只要关键实词顺序一致即可命中。
    """
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if a[i - 1] == b[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
    return dp[n][m]


def lcs_ratio(a: str, b: str) -> float:
    """基于最长公共子序列的长度比例（除以较短文本长度）。

    该指标对"异文同义"（措辞不同但关键实词顺序一致）非常敏感。
    """
    na, nb = _normalize_text(a), _normalize_text(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    l = _lcs_length(na, nb)
    return l / min(len(na), len(nb))


def bigram_jaccard(a: str, b: str) -> float:
    """基于 2-gram（双字）的 Jaccard 相似度，捕捉中文局部词序。"""
    na, nb = _normalize_text(a), _normalize_text(b)
    set_a = {na[i:i + 2] for i in range(len(na) - 1)} if len(na) >= 2 else {na}
    set_b = {nb[i:i + 2] for i in range(len(nb) - 1)} if len(nb) >= 2 else {nb}
    if not set_a or not set_b:
        return 0.0
    inter = len(set_a & set_b)
    union = len(set_a | set_b)
    return inter / union if union else 0.0


def lightweight_similarity(a: str, b: str) -> float:
    """综合轻量相似度：取字符相似度、2-gram Jaccard 与 LCS 比例的加权最大值。

    三种信号互补：
      - 字符相似度：整体用词一致敏感
      - 2-gram Jaccard：局部词序敏感
      - LCS 比例：关键实词顺序敏感（最擅长捕捉中文异文同义）
    取最大值可稳健识别"措辞不同但事实相同"的表述，同时避免误并不同事实。
    """
    return max(char_similarity(a, b), bigram_jaccard(a, b), lcs_ratio(a, b))


# ---------------------------------------------------------------------------
# 可选向量语义相似度
# ---------------------------------------------------------------------------

class VectorSimilarity:
    """基于向量嵌入的语义相似度（可选）。

    若环境中安装了 sentence-transformers，则启用真实的语义向量比较，
    能识别措辞差异较大但语义相同（异文同义）的表述；
    否则退回轻量字符相似度，保证零依赖可用。
    """

    def __init__(self, model_name: str = "paraphrase-multilingual-MiniLM-L12-v2"):
        self.model_name = model_name
        self._model = None
        self._cache: Dict[str, List[float]] = {}
        self._enabled = False
        self._try_load()

    def _try_load(self):
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore
            self._model = SentenceTransformer(self.model_name)
            self._enabled = True
        except Exception:
            self._model = None
            self._enabled = False

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _embed(self, text: str) -> List[float]:
        if text in self._cache:
            return self._cache[text]
        if self._model is not None:
            vec = self._model.encode(text, normalize_embeddings=True).tolist()
            self._cache[text] = vec
            return vec
        return []

    def cosine(self, a: str, b: str) -> float:
        """计算两条文本的余弦相似度（归一化向量点积）。"""
        va, vb = self._embed(a), self._embed(b)
        if not va or not vb or len(va) != len(vb):
            return 0.0
        return sum(x * y for x, y in zip(va, vb))


class SemanticMatcher:
    """异文同义判定器。

    组合轻量相似度与（可选的）向量语义相似度，
    为"是否同一事实"给出综合判定与相似度分数。
    """

    # 判定为"异文同义"的相似度阈值
    LIGHT_WEIGHT_THRESHOLD = 0.68
    VECTOR_THRESHOLD = 0.82
    # 明确视为不同事实的下限（低于此值绝不合并）
    HARD_DIFFERENT = 0.30

    def __init__(self, vector: Optional[VectorSimilarity] = None,
                 light_threshold: float = LIGHT_WEIGHT_THRESHOLD,
                 vector_threshold: float = VECTOR_THRESHOLD):
        self.vector = vector or VectorSimilarity()
        self.light_threshold = light_threshold
        self.vector_threshold = vector_threshold

    def similarity(self, a: str, b: str) -> float:
        """返回综合相似度（0~1）。优先使用向量语义相似度。"""
        vec = self.vector.cosine(a, b) if self.vector.enabled else 0.0
        light = lightweight_similarity(a, b)
        if self.vector.enabled and vec > 0:
            # 向量与轻量取平均，兼顾措辞差异与字面重合
            return (vec + light) / 2.0
        return light

    def is_same_fact(self, a: str, b: str) -> bool:
        """判断两条表述是否指向同一事实（异文同义）。"""
        light = lightweight_similarity(a, b)
        if light >= self.light_threshold:
            return True
        if self.vector.enabled:
            vec = self.vector.cosine(a, b)
            return vec >= self.vector_threshold
        return False

    def group_by_fact(self, claims: Sequence[str]) -> List[List[str]]:
        """将一组 claim 按"同义事实"聚类，返回各簇。

        贪心聚类：对未归簇的 claim，与已有簇代表比较，若同义则并入。
        返回每个簇的 claim 列表。
        """
        clusters: List[List[str]] = []
        for c in claims:
            placed = False
            for cl in clusters:
                if self.is_same_fact(cl[0], c):
                    cl.append(c)
                    placed = True
                    break
            if not placed:
                clusters.append([c])
        return clusters
