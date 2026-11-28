---
name: reading-10-structured-notes
description: Produce chapter-aligned summaries, uniform paper cards and atomic knowledge points, each anchored to a page span so notes stay verifiable and updatable.
---

# 阅读10｜文献总结与结构化笔记

按原文章节产出总结、统一字段论文卡片与可检索知识点，每条笔记都能回到原文位置。

本 Skill 面向 `product-arena-06-6d8cf72b`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要把一篇论文转成结构化笔记、论文卡片或可检索知识条目时使用。

## 不适用场景

- 需要跨论文比较：单篇笔记不承担综述职能
- 只需要摘要时，直接读原文更快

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
| `paper_card` | 统一字段卡片：`research_question`、`data`、`method`、`main_findings`、`limitations`、`baselines`、`metrics`、`venue_year`；每项含 `status`、`anchors`、`judged_by` |
| `section_notes` | 按论文原有章节顺序的逐节笔记，含 `purpose`、`key_points`、`subsections`、`carries_over_to` |
| `knowledge_points` | 原子知识点，含 `type`（concept/method/metric/data/constraint）、`term`、`statement`、`aliases`、`anchor_id` |
| `index` | 倒排索引 `term → kp_ids`，以及 `conflicts` |
| `coverage` | 五个必备要素的命中情况与缺失清单 |
| `note_markdown` | 可直接阅读的笔记正文 |

判定规则：卡片字段按“章节类型优先”排序取句（限制优先从 Limitations 取，数据优先从
Methods/Results 取）；找不到即 `not_reported`，不以常识补齐；容器型标题（如 Methods
下挂 3.1–3.4）单独标注为 `container`，不重复计入正文。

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

1. `notes[*]` 是否按章节对齐，而不是按页堆叠
2. `outline` 层级是否与原文标题层级一致
3. 每个知识点是否带 `page`/`block_id`/`quote`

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

1. **章节对齐总结**：按论文原有章节提炼目的、方法、结果与结论，保留章节间承接关系，不做脱离结构的通篇摘要。
2. **论文卡片**：用统一字段记录研究问题、数据、方法、主要发现与局限，使同领域多篇论文可并排比较。
3. **知识点拆条**：把概念、变量、方法与结论拆成独立条目，处理术语、缩写与同义表述，避免重复或互相矛盾。
4. **来源锚定**：每条笔记附页码、区块与原文引文，锚点粒度与可核验性匹配，支持后续更新。
5. **机器可判与人工确认分离**：标明哪些字段可由文本直接判定、哪些需要领域判断。

## 创新点与适用边界

以下三点是相对「直接让通用 Agent 读文本」的实质改进。每条都注明机制、可观察证据，以及它在什么条件下失效——边界写清楚，比把能力说满更有用。

**章节对齐笔记**

- 机制：以原文标题为骨架生成笔记节点，正文只挂到所属章节下，避免笔记与章节错位
- 可观察证据：`notes[*].section` 与 `outline` 的标题一一对应
- 适用边界：原文无显式标题时退化为按段落聚类，层级可能扁平

**原子知识点**

- 机制：把可独立成立的陈述切成单句知识点，逐条绑定证据，避免一条笔记混杂多个主张
- 可观察证据：知识点数量与 `evidence` 条目数可比对
- 适用边界：依赖代词的句子需要上下文才能成立，此类知识点会附带前一句作为上下文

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

- 不做超出原文的推断；结论强度以原文表述为准。
- 多篇论文合并时保留各自来源，不合并为无出处的一般性陈述。
- 图表内容按题注与正文描述记录，不臆测图中未标注数值。

## 依赖与版本

Python 3.9+，仅标准库。

平台镜像已声明提供 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`latex-compiler`、`office-renderer`、`scientific-python` 等工具；本 Skill 不假设其中任何一个存在，缺失时走降级路径并在输出中记录实际使用的后端。

## 维护与变更记录

- 版本：见文末「版本」一节；行为变更需在此登记一行
- 笔记模板字段在 `src/domain.py` 的 `NOTE_FIELDS`，新增字段需同步更新 `examples/output.example.json`
- 兼容性：仅使用 Python 标准库，不引入需要编译的依赖

## 目录结构

```
reading-10-structured-notes/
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
