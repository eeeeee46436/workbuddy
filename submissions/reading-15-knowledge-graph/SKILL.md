---
name: literature-knowledge-graph
description: "Build an evidence-bound literature knowledge graph: extract entities, align aliases and abbreviations, type and direct relations, attach provenance to every node and edge, and answer queries over the graph."
---

# 阅读15｜文献知识图谱构建

抽取实体与关系并附证据，处理别名对齐，导出可查询的文献知识图谱。

本 Skill 面向 `product-arena-10-760d1a0b`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要从论文中构建实体-关系图谱、做实体对齐或基于图谱回答查询时使用。

## 输入

- `case.json`：平台提供，含 `case_id` 与 `output_contract`（字段名即最终输出的必填字段）。
- 案例材料：PDF、DOCX、LaTeX 源码或纯文本，路径从 `case.json` 解析；材料体积与数量以题面为准。
- 可选 `task.md`：自然语言任务说明，用于补充字段语义。

脚本按以下顺序查找输入，命中即止：`CASE_PATH` 环境变量 → `/input/case.json` → `input/case.json` → 当前目录。

## 输出

写入 `/app/output/result.json`（可用 `OUTPUT_DIR` 覆盖），并同时落一份 `results/<case_id>.json`。

`result.json` 一定包含：

- `case_id`：案例标识。
- `output_contract` 中声明的**每一个**字段：按字段名语义路由到对应结果；无法映射的字段会填明确标注的占位对象，而不是静默留空。
- `status`：`success` / `partial` / `stuck` / `failed`，按实际完成度推导。
- `evidence`：页码、区块、原文引文与置信度。
- `uncertainty`：未报告、无法判断与材料冲突项。

此外保留 `skill`、`generated_at`、`change_records` 便于复核。

## 实际输出字段

| 字段 | 含义 |
|---|---|
| `nodes[]` | 节点：`node_id`、`label`、`type`（researcher/material/method/task/metric/concept/conclusion）、`aliases`、`mentions`、`first_mention`（page/block_id/quote）、`confidence` |
| `edges[]` | 边：`source`、`relation`、`target`、`evidence`、`evidence_strength`、`conditions`、`note` |
| `candidate_relations[]` | 同句共现但无关系线索的实体对，标为 `weak` 并说明为何不成边 |
| `alias_merges` / `rejected_merges` | 已合并的别名及合并依据；刻意未合并的近名实体及原因 |
| `queries[]` | 四个真实查询的结果子图、支撑证据与无法确定项 |

关系类型：`uses`、`measures`、`improves_over`、`causes`、`part_of`、`evaluated_on`、`supports`。
产出文件：`results/knowledge_graph.json`、`knowledge_graph.dot`（可直接用 Graphviz 渲染）、
`knowledge_graph.tsv`（三列式三元组，带证据位置）。
判定规则：只在同句出现明确关系线索时建边；线索与两个实体距离超过 140 字符时降级为
`medium` 并记录原因；后缀重叠（sensor/biosensor）不做合并。

## 调用方式

```bash
# 平台把本 Skill 安装到 /skills/weekly-skill；输入在 /input，输出写到 /app/output
python3 /skills/weekly-skill/src/reproduce.py
```

运行后必须实际产出 `/app/output/result.json`。不要复制 `examples/` 下的示意输出充当结果。

可选环境变量：

| 变量 | 作用 |
|---|---|
| `CASE_PATH` | 指定 `case.json` 路径 |
| `OUTPUT_DIR` | 指定输出目录（默认 `/app/output`） |
| `BUNDLE_ROOT` | trace 中产物路径的相对基准（默认当前目录） |
| `NO_TRACE` | 设为 `1` 跳过 trace 生成 |
| `SKILL_NAME` | 覆盖日志中的 Skill 名 |

## 核心方法

1. **实体抽取**：识别人、材料、方法、任务、指标与结论等实体，保留原文表述与出现位置，区分作者自述与他人转述。
2. **实体对齐**：处理别名、缩写、大小写、全称简称与同名实体，给出合并依据，避免重复节点与错误合并。
3. **关系抽取**：只建立有证据支持的关系，标注关系类型（使用／比较／优于／支持／矛盾）、方向与适用条件。
4. **来源绑定**：为每个节点与每条边保留可回查证据（论文标识、章节或图表位置、原文片段）与证据强度。
5. **图谱查询**：提供至少三个真实查询，展示结果子图、支撑证据与无法确定的关系。
6. **增量与导出**：新增论文时保留既有节点与编号，说明新增、合并与冲突处置，并导出可读图谱文件。

## 证据规则

1. 每条关键结论附 `source`、`page`、`block_id`、`quote`；引文为原文逐字片段，不改写。
2. 引文无法在原文定位时，`confidence` 降为 `low` 并计入 `uncertainty`。
3. 原文未报告的内容写入 `uncertainty`，不以推测填充。
4. 材料之间存在冲突时并列记录两方证据，不擅自裁决。

## 失败与不确定性

| 情形 | 处置 |
|---|---|
| 找不到输入文件 | `status=stuck`，`uncertainty` 说明缺失路径，不输出空结构冒充成功 |
| 文件加密或损坏 | `status=failed`，记录异常原因与可人工接管位置 |
| 无文字层的扫描页 | 尝试 OCR；不可用则标注该页为图像页，`status=partial` |
| `output_contract` 含未知字段 | 输出带 `_placeholder` 标记的对象并说明原因，不伪造内容 |
| 部分步骤完成 | `status=partial`，在 `change_records` 记录已完成与未完成范围 |

## 限制

- 不做跨论文的语义推断合并，除非有明确证据支持。
- 同名不同实体在证据不足时保持分离并标注歧义。
- 图谱结论受限于所给材料范围。

## 目录结构

```
reading-15-knowledge-graph/
├── SKILL.md                 本文件
├── README.md                使用与方法说明
├── requirements.txt         运行依赖
├── GITHUB_URL.txt           公开作品链接
├── src/
│   ├── reproduce.py         入口
│   ├── pipeline.py          流程编排
│   ├── domain.py            本题核心逻辑
│   └── common/              共享运行时（契约、抽取、证据、trace）
├── examples/
│   ├── input.example.json   输入示例
│   └── output.example.json  输出示例（示意，非正式案例结果）
└── reference/               本题参考资源
```

## 版本

- `arm_version`: 1.1
- 运行预算：64 次模型请求 / 900 秒 / 单响应 16384 tokens
- 资源限制：最多 50 个 UTF-8 文本文件，单文件 ≤ 500KB，合计 ≤ 2MB，无符号链接
