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

---

## 五、框架完善（v0.2.0）

针对主干框架初版（v0.1.0）暴露的扩展性与可维护性问题，本次架构完善补齐以下四层：

### 5.1 统一配置中心 `config/`
- 收敛散落在各模块的硬编码阈值、路径、权重为**单一配置中心**。
- `Config` 聚合 `CorrectionConfig`（异文同义阈值/裁决阈值/来源权重）、
  `StorageConfig`（LanceDB 路径/表名）、`IngestConfig`（初始置信度/来源开关）。
- 支持 `Config.from_dict()` 用嵌套字典覆盖默认值，避免魔法数字散落。
- **依赖方向**：`correction/engine` 从配置读取阈值，不再硬编码。

### 5.2 来源注册中心 `sources/`
- 将零散 `DataSource` 收敛为**带元数据的统一注册中心** `SourceRegistry`。
- `SourceSpec` 记录每类来源的类别 id、可读名称、可信度级别（与纠错层 `SourceReputation` 权重键对齐）、启用开关。
- 支持按类别注册工厂、按启用状态批量实例化，为接入真实数据源（维基/史籍 API）预留扩展点。
- 提供进程级默认注册中心 `get_registry()` 与便捷注册函数 `register_source()`。

### 5.3 时间序列建模增强 `TimeRange`
- 补齐项目核心思想"**唯一时间序列**"的建模缺口：初版仅支持单一时间点 `TimePoint`，无法表达时期/朝代/年代跨度。
- 新增 `TimeRange`（起止端点 + 标签 + 确定性指纹 + 区间包含判定）。
- `parse_time_range()` 解析"X—Y/至/到"形式的年代跨度。
- `SpaceTimeAligner.align_range()` 支持时间序列（区间）对齐，`SpaceTimeKey.time` 兼容 `TimePoint | TimeRange`。

### 5.4 可观测与可追溯
- 纠错决策的阈值、来源权重全部可配置化，决策过程可复现、可调整。
- 每轮纠错写入 `correction_history`，异文同义合并、并列候选、裁决依据均可回溯。

### 5.5 目录结构（完善后）

```
spacetime_correction/
├── config/        # [新增] 统一配置中心
├── sources/       # [新增] 来源注册中心
├── core/          # 时空键核心（TimePoint + TimeRange + SpaceAddress + SpaceTimeKey）
├── storage/       # LanceDB 唯一事实库存储层
├── ingest/        # 多源信息采集与自动化入库
├── correction/    # 异文同义合并、歧义检测、自动纠错、并列机制
└── ui/            # 信息排列与展示层
```

### 5.6 扩展方向（后续）
- **纠错策略插件化**：将裁决规则从 `CorrectionEngine` 中抽象为可插拔策略，支持按领域定制。
- **真实数据源接入**：通过 `SourceRegistry` 注册维基/史籍 API 工厂，对 contested 条目自动补证。
- **时间序列检索**：基于 `TimeRange` 的区间查询与朝代→公元映射表。
