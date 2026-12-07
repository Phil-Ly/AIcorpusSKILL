---
name: ai-embodied-daily-digest
description: 由 agent 定时任务唤起，采集执行时刻前 24 小时的 AI 与具身智能信息，直接生成一份报告。不做过程数据持久化。
---

# AI 与具身智能报告 Skill

## 运行方式

一次执行就是一个完整流程：

1. 运行采集脚本，采集执行时刻前 `window_hours` 小时的内容。
2. 模型基于采集结果完成聚类、分析、写作。
3. 输出并校验一份报告。

何时执行由 agent 的定时任务决定，skill 不判断时间，也不做定时调度。

## 采集窗口

- 窗口 = 执行时刻往前 `collection.window_hours` 小时，默认 24。
- 持久修改：改 `sources.yaml` 的 `collection.window_hours`。
- 单次修改：运行 `python3 scripts/collect.py --hours 48`，只影响这一次，不改配置。
- 不传 `--hours` 时，脚本读配置里的值。
- 采集脚本只输出 JSON 到 stdout，不写 raw 文件、不写中间 JSON、不做游标或状态。

## 输入

- `sources.yaml`

## 输出

报告写到调用方工作目录，默认就是 agent 项目空间的根目录，不建 `data/` 之类的子目录。

- `report-YYYY-MM-DD-HHMM.md`
- `report-YYYY-MM-DD-HHMM.json`

实际路径由 `collect.py` 在 JSON 的 `output` 字段里给出；目录可在 `sources.yaml` 的 `report.output_dir` 修改，默认 `.`。

## 执行流程

### 1. 采集

```bash
python3 scripts/collect.py
```

脚本读取 `sources.yaml`，采集执行时刻前 24 小时的内容，把 JSON 输出到 stdout：

```json
{
  "period": { "start": "...", "end": "..." },
  "window_hours": 24,
  "items": [ ... ]
}
```

不写任何过程文件。

### 2. 聚类

读 `prompts/01-cluster.md`，基于 stdout 的 JSON 完成分类、抽取、聚类。

### 3. 分析、抓正文、写作

读 `prompts/02-analyze-write.md`：

- 完成入选和排序；
- 对入选条目，用 WebFetch 抓取主来源链接正文；
- 按 `collect.py` 输出里的 `output.markdown` 和 `output.json` 写报告，不要写进 skill 安装目录。

### 4. 自检与校验

读 `prompts/03-selfcheck.md`，然后：

```bash
python3 scripts/validate.py --report <output.json> --markdown <output.markdown>
```

## 依赖

- Python 3.10+（twscrape 建议 3.11 / 3.12；3.14 需自行验证依赖兼容性）
- `PyYAML`、`requests`、`beautifulsoup4`、`feedparser`
- X 采集：`twscrape`，账号库路径由环境变量 `X_ACCOUNTS_DB` 指定，默认 `~/.config/ai-digest/x_accounts.db`；首次使用需先准备并登录小号

安装：

```bash
python3 -m pip install -r requirements.txt
```

## 禁止

- 不要在 skill 内做定时调度。
- 不要把报告写进 skill 安装目录。
- 不要写采集 raw 文件、中间 JSON、游标或状态文件。
- 不要把报告写入飞书或发布 RSS。
- 不要让脚本做语义判断。
