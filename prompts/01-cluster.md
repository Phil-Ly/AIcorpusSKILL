# 01 聚类：把帖子变成可写进报告的知识单元

## 任务

读取 `collect.py` 输出到 stdout 的 JSON（包含 `period` 和 `items`），在**本次采集窗口内**完成分类、抽取、聚类。不要生成报告，不要引用上一次任务。

## 第一步：分类

每条内容只归入一类：

- `event`：发布、融资、产品、事故、政策等有明确动作和结果的内容。
- `research`：论文、技术报告、基准结果。
- `opinion`：长文、thread、评论、预测、争论，核心是一个主张。
- `resource`：开源项目、工具、数据集。

## 第二步：抽取原子单元

为每条内容抽取：

- `subject`：主体（公司 / 实验室 / 作者 / 项目）
- `predicate`：动作或主张
- `object`：对象或结果
- `time`：发生时间；没有写 `unknown`
- `stance`：`support` / `oppose` / `conditional` / `neutral` / `n/a`
- `key_numbers`：原文中的数字，照抄，不换算
- `entities`：关键实体
- `evidence_quote`：支撑抽取的原文短句，必须逐字引用
- `blocking_key`：用于分桶的语义键

`blocking_key` 规则：

- 事件：`subject|action_type|object|time_bucket`
- 研究：`paper_id` 或 `method|task|dataset`
- 观点：`issue_key`，把主张归一成一个议题，例如“推理时算力是否比预训练 scaling 更重要”
- 资源：`repo_or_project`

## 第三步：分桶与判定

按 `blocking_key` 分组，桶内两两比较，只允许三种关系：

- `same`：同一事件 / 同一研究发现 / 同一议题 / 同一资源
- `related`：相关但不是同一件事
- `separate`：无关

判定标准：

| 类型 | 判为 same 的条件 |
|---|---|
| event | 同主体 + 同动作 + 同对象 + 时间差 ≤3 天 + 同结果 |
| research | 同一论文或同一结果；同方法不同结果只算 related |
| opinion | 同一议题；**立场不同不拆**，同一个 cluster 内保留不同 stance |
| resource | 同一仓库或同一项目 |

## 合并规则

- 只有 `same` 才合并。
- 不确定一律不合并，标 `related`。
- 合并必须给出 `evidence_quote` 或 `relation_evidence`。
- 同一主体做的两件不同的事，不算同一事件。
- 两家公司做同类产品，不算同一事件，最多算同一趋势。

## 输出

在模型内部维护一个 cluster 列表，每个 cluster 包含：

- `cluster_id`
- `type`
- `domain`：`ai` / `embodied` / `both`
- `title`：事件=主体+动作+对象；研究=核心结果；观点=议题问句；资源=项目+能力
- `members`：`item_id`、`source`、`stance`、`contribution`
- `canonical_item_id`：优先官方 / 一手 / 最早
- `relation_evidence`
- `confidence`：`high` / `medium` / `low`

不要输出知识卡，不要写报告。聚类结果只用于下一步分析和写作。
