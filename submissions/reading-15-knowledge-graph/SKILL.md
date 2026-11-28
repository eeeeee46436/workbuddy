---
name: reading-15-knowledge-graph
description: "Build an evidence-bound literature knowledge graph: extract entities, align aliases and abbreviations, type and direct relations, attach provenance to every node and edge, and answer queries over the graph."
---

# 阅读15｜文献知识图谱构建

抽取实体与关系并附证据，处理别名对齐，导出可查询的文献知识图谱。

本 Skill 面向 `product-arena-10-760d1a0b`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要从论文中构建实体-关系图谱、做实体对齐或基于图谱回答查询时使用。

## 不适用场景

- 需要跨论文合并同一实体：本 Skill 只在单篇内对齐，跨文档合并需外部实体库
- 只需要关键词列表时，用检索工具更直接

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
| `WORK_DIR` | 工作目录（默认 `/app/work`），回填译文等中间产物放这里 |
| `BUNDLE_ROOT` | trace 中产物路径的相对基准（默认当前目录） |
| `NO_TRACE` | 设为 `1` 跳过 trace 生成 |
| `SKILL_NAME` | 覆盖日志中的 Skill 名 |

## 自查方法

提交前按顺序核对，任一项不通过说明结果不完整：

1. `entities[*]` 是否带 `first_mention.page`/`block_id`
2. `relations[*]` 是否都有证据句，且 `confidence` 与距离规则一致
3. `queries[*]` 是否给出可回答/不可回答的判定
4. `alias_merges` 与 `rejected_merges` 是否成对出现（合并与拒绝都要留痕）

运行结束后 `benchmark.json` 会给出与上述条目对应的实测计数（契约覆盖、锚点覆盖、引文逐字校验通过率、结构清点），`benchmark.md` 是同一份数据的可读版本。自查不依赖人工记忆，直接读这两个文件。

## 基准与对照

每次运行会在输出目录写出两份对照材料，数字全部由本次运行实测，不接受手工填写：

| 文件 | 内容 |
|---|---|
| `benchmark.json` | 契约覆盖率、锚点覆盖率、引文逐字校验、结构清点、与基线的逐项差值、确定性摘要 |
| `benchmark.md` | 同一份数据的可读版，便于人工复核 |

对照口径需要说明清楚：基线是 `naive-flat-text-v1`，即对同一份输入只做「按空行切段」的朴素处理，确定性、可复算。它**不是**平台的 base agent，本 Skill 也不对 base agent 的成绩做任何声称；这里报告的是同一输入下「有结构化处理」与「无结构化处理」的差值，可被任何人重跑验证。

复现方式：

```bash
CASE_PATH=examples/input.example.json OUTPUT_DIR=/tmp/out \
  python3 /skills/weekly-skill/src/reproduce.py
cat /tmp/out/benchmark.md
```

两次运行同一案例，`benchmark.json` 中的 `determinism.canonical_sha256` 应当一致；不一致说明输出含未受控的随机性或时间戳。

## 核心方法

1. **实体抽取**：识别人、材料、方法、任务、指标与结论等实体，保留原文表述与出现位置，区分作者自述与他人转述。
2. **实体对齐**：处理别名、缩写、大小写、全称简称与同名实体，给出合并依据，避免重复节点与错误合并。
3. **关系抽取**：只建立有证据支持的关系，标注关系类型（使用／比较／优于／支持／矛盾）、方向与适用条件。
4. **来源绑定**：为每个节点与每条边保留可回查证据（论文标识、章节或图表位置、原文片段）与证据强度。
5. **图谱查询**：提供至少三个真实查询，展示结果子图、支撑证据与无法确定的关系。
6. **增量与导出**：新增论文时保留既有节点与编号，说明新增、合并与冲突处置，并导出可读图谱文件。

## 创新点与适用边界

以下三点是相对「直接让通用 Agent 读文本」的实质改进。每条都注明机制、可观察证据，以及它在什么条件下失效——边界写清楚，比把能力说满更有用。

**别名合并留痕**

- 机制：缩写、全称、大小写变体走合并规则，同时记录被拒绝的合并及原因，避免过度合并不可追溯
- 可观察证据：`alias_merges` 与 `rejected_merges` 两条列表
- 适用边界：同名不同指（如两种材料同缩写）无法仅凭单篇消歧，一律拒绝合并并登记

**距离约束的关系定级**

- 机制：关系线索与两个实体同句出现才建边；线索距离超过阈值时降级为 `medium` 并写明原因
- 可观察证据：`relations[*].confidence` 与 `reason` 可直接核对
- 适用边界：跨句指代（“该方法”）不建边，登记为候选关系 `candidate_relations`

**可回答性判定**

- 机制：对每个查询先在图上求解，再判断结果是否被证据支撑；不可回答时说明缺哪条边
- 可观察证据：`queries[*].answerable` 与缺失边说明
- 适用边界：需要外部知识的查询一律判为不可回答，不做推测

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

## 依赖与版本

Python 3.9+，仅标准库；Graphviz 渲染为可选（`.dot` 同时提供，无 Graphviz 也能读）。

平台镜像已声明提供 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`latex-compiler`、`office-renderer`、`scientific-python` 等工具；本 Skill 不假设其中任何一个存在，缺失时走降级路径并在输出中记录实际使用的后端。

## 维护与变更记录

- 版本：见文末「版本」一节；行为变更需在此登记一行
- 关系类型表在 `reference/relation_types.json`，与 `src/domain.py` 的谓词常量需保持一致
- 合并阈值在 `_merge_threshold()`，调整后需回归含缩写与同形异义的样本
- 兼容性：仅使用 Python 标准库，不引入需要编译的依赖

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
