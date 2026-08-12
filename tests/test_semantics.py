"""异文同义自动合并模块的单元测试。"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spacetime_correction.correction.semantics import (
    SemanticMatcher,
    char_similarity,
    bigram_jaccard,
    lcs_ratio,
    lightweight_similarity,
)


def test_semantic_matcher_detects_synonym():
    """异文同义：措辞不同但指向同一事实，应被识别为同一事实。"""
    m = SemanticMatcher()
    a = "秦统一六国后定都咸阳"
    b = "秦始皇统一后，都城设于咸阳"
    assert m.is_same_fact(a, b)
    # 语义相似度应较高
    assert m.similarity(a, b) > 0.5


def test_semantic_matcher_distinguishes_different_facts():
    """真正不同的事实不应被误合并。"""
    m = SemanticMatcher()
    a = "秦统一六国后定都咸阳"
    b = "秦都建于咸阳之南的渭河边"
    assert not m.is_same_fact(a, b)


def test_group_by_fact_clusters_synonyms():
    """异文同义应被聚为一簇，不同事实各自成簇。"""
    m = SemanticMatcher()
    claims = [
        "秦统一六国后定都咸阳",
        "秦始皇统一后都城设于咸阳",
        "秦都建于咸阳之南的渭河边",
    ]
    groups = m.group_by_fact(claims)
    # 前两条异文同义合并为一簇，第三条单独一簇
    assert len(groups) == 2
    sizes = sorted(len(g) for g in groups)
    assert sizes == [1, 2]


def test_similarity_metrics_consistent():
    """各轻量相似度指标返回值在 [0, 1] 且对相同文本为 1。"""
    a = "秦都咸阳"
    assert char_similarity(a, a) == 1.0
    assert bigram_jaccard(a, a) == 1.0
    assert lcs_ratio(a, a) == 1.0
    assert lightweight_similarity(a, a) == 1.0

    # 完全不同文本相似度显著低
    assert lightweight_similarity("苹果是水果", "月亮围绕地球转") < 0.3


def test_vector_similarity_fallback():
    """未安装向量库时，应回退到轻量相似度而不报错。"""
    m = SemanticMatcher()
    # 不论是否启用向量，接口都应可用
    assert 0.0 <= m.similarity("甲", "乙") <= 1.0
