# 架构设计说明

## 一、问题背景

历史信息常存在**时空错位**与**事实歧义**：
- 同一地点在"自古以来"的不同时期有不同名称、不同事实。
- 多来源（官方档案、口述、民间传说、考古）对同一时空事实的记载可能不一致。
- 在未确认真实信息前，武断取舍会丢失信息。

## 二、核心设计理念

### 1. 唯一时空键（SpaceTimeKey）
用 `(时间序列, 空间地址, 语境)` 构成**唯一坐标**，将零散信息对齐到统一坐标系。

- **时间**：`TimePoint`，支持公元前（`bce_year` 字段）、公元、ISO 日期、自然语言近似，带精度（day/month/year/century）。
- **空间**：`SpaceAddress`，通过名称/别名互认、经纬度近似、行政区划编码消除"同名异地、异名同地"。
- **指纹**：`SpaceTimeKey.to_fingerprint()` 生成确定性哈希，作为唯一事实库的索引依据。

### 2. LanceDB 唯一事实库
- 嵌入式向量数据库，本地持久化。
- 每条记录含：时空键指纹、来源、信息内容、**可信度**、**证据链**、**并列候选**、**纠错历史**。
- 支持按空间、时间窗口查询。

### 3. 信息可信度纠错机制
`CorrectionEngine` 四大能力：

| 能力 | 说明 |
|------|------|
| 异文同义合并 | 自动识别措辞不同但指向同一事实的多来源表述，归并并相互印证 |
| 歧义检测 | 按时空键聚合，检测同一时空键下**真正不同**事实的冲突 |
| 自动纠错 | 用 `SourceReputation` 来源可信度加权裁决多版本 |
| 并列机制 | 无法确认真实信息时，多版本**并列保留**并标注置信度 |

**异文同义自动合并**（`correction/semantics.py`）：
- 使用 `SemanticMatcher` 对 claim 做同义聚类（贪心），结合字符相似度、2-gram Jaccard、最长公共子序列比例三指标，识别"措辞不同但事实相同"的表述。
- 可选的向量语义（sentence-transformers）接入后，可识别措辞差异更大的异文同义；未安装时自动回退到轻量指标。
- 同义的多来源表述合并后，来源权重与证据链互相汇聚，从而提升该事实的可信度，避免因措辞差异被误判为冲突。

**纠错决策逻辑**：
- 若最高得分 claim 可信度显著领先（margin > 0.3）且含权威来源 → `confirmed`，采纳。
- 若多版本可信度接近 → `contested`，按并列原则全部保留，待进一步证据。

### 4. 并列展示
未确认真实的信息，以 `claim1 ｜ claim2 ｜ claim3` 并列展示，并在 `alternatives` 中保留每版的来源与置信度，供后续纠错演进。

## 三、数据流

```
多源数据源 (ingest/sample_sources)
   │ fetch() → SourceRecord
   ▼
IngestPipeline.run()
   │ aligner 对齐为 SpaceTimeKey → FactRecord
   ▼
LanceDB FactStore.upsert()   ← 唯一事实库
   │
   ▼
CorrectionEngine.detect_conflicts() → apply_correction()
   │ 来源可信度加权 → confirmed / contested
   ▼
SpacetimeView.render()      ← 时空排列 + 可信度 + 并列候选展示
```

## 四、扩展方向

- **向量检索（部分已实现）**：已内置 `VectorSimilarity` 可选接入 sentence-transformers，对 claim 做语义相似度支持"异文同义"合并；进一步可引入向量索引实现批量语义检索。
- **自动探索**：接入外部数据源（如维基/史籍 API），对 contested 条目自动补充证据。
- **时空图谱**：将并列候选与证据链建图，可视化纠错过程。
