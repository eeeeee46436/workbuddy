---
name: reading-14-nanopublication
description: Decompose scientific text into atomic verifiable assertions, bind each to minimal sufficient evidence with source metadata, and run quality checks for over-broad claims, missing evidence and entity confusion.
---

# 阅读14｜Nanopublication

把段落拆成单一可验证断言，逐条绑定最小充分证据与来源元数据，并做质量自检。

本 Skill 面向 `product-arena-09-0e8befd4`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要把论文段落转成 nanopublication 式断言-证据结构，或需要检查断言是否过宽、证据是否充分时使用。

## 不适用场景

- 需要判定结论真假：本 Skill 只做主张的原子化与证据绑定
- 原文是纯数据表、没有自然语言主张时，`claims` 会接近空并在 `uncertainty` 说明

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
| `paper` | 题名、作者、年份、期刊、DOI、来源文件、版本 |
| `nanopublications[]` | 每条含 `assertion_text`、`triple`（subject/relation/object/complete）、`qualifiers`（conditions/numbers/hedge/adjunct）、`evidence`（quote/page/block_id/section/evidence_type）、`provenance`、`publication`、`quality` |
| `skipped_clauses` | 被判为非断言的片段及原因（问句、结构说明、未来工作、定义、残句） |
| `quality_flags` | 逐条标记 `overbroad_claim`、`no_evidence`、`incomplete_triple`、`pronoun_subject`、`indirect_evidence` |
| `summary` | 断言数、直接/间接证据数、三元组完整数、证据比例、关系类型清单 |
| `exports` | 实际写出的文件 |
| `nquads_preview` | N-Quads 前若干行预览 |

产出文件：`results/nanopublications.json`（完整集合）与 `results/nanopublications.nq`
（逐行 N-Quads，URN 主语/谓语/宾语，数值带 xsd:decimal），下游程序可直接解析。
判定规则：只有数字在引文中逐字出现且引文范围不宽于该从句时才记为 `direct`，
否则记 `indirect` 并写明推理缺口。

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

1. 每条 `claims[*]` 是否只含一个可判断的主张（`triple.complete` 为 true）
2. `hedged` 与 `qualifiers` 是否与原文语气一致
3. `evidence.page`/`block_id`/`quote` 是否齐备
4. 导出的 N-Quads 行数是否与 claim 数一致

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

1. **断言拆解**：把复合句拆成单一可验证断言，保留条件与限定范围，处理并列、因果与转折结构。
2. **证据绑定**：为每条断言关联最小充分证据片段与原文位置，区分直接证据与间接推论。
3. **来源元数据**：记录论文、作者、年份、版本、数据来源与标识符，支持回溯与去重。
4. **质量检查**：检测断言过宽、证据不足、关系类型错误、主体混淆与来源缺失，给出可复现的判定依据。
5. **字段定义**：明确每个字段的语义与使用边界，标注哪些需人工确认。

## 创新点与适用边界

以下三点是相对「直接让通用 Agent 读文本」的实质改进。每条都注明机制、可观察证据，以及它在什么条件下失效——边界写清楚，比把能力说满更有用。

**主张原子化与三元组化**

- 机制：按主谓宾切分复合句，拆成单主张；缺槽位时标 `complete=false` 并列出 `missing_slots`，不补造
- 可观察证据：`claims[*].triple` 槽位完整性与 `missing_slots` 可直接统计
- 适用边界：并列宾语与省略主语的句子需要上下文补全，补全依据会写入 `qualifiers`

**语气与限定条件保留**

- 机制：识别模糊限制语（may/suggest）、条件从句与数值限定，作为 qualifier 随主张一起发布
- 可观察证据：`hedged` 布尔值与 `qualifiers.conditions` 可逐条核对
- 适用边界：反事实与假设句（if…were）识别依赖句法线索，复杂嵌套可能漏判

**机器可读发布**

- 机制：每条主张附 `publication` 块声明由流水线生成、是否需要人工确认，并导出 N-Quads
- 可观察证据：`publication.is_machine_generated` 与导出文件行数
- 适用边界：不生成 DOI 或外部标识，发布标识由使用方自行分配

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

- 不把间接推论写成直接证据。
- 原文未报告的数据不补造，只标注缺口。
- 断言粒度以可独立核验为准，不追求数量。

## 依赖与版本

Python 3.9+，仅标准库。

平台镜像已声明提供 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`latex-compiler`、`office-renderer`、`scientific-python` 等工具；本 Skill 不假设其中任何一个存在，缺失时走降级路径并在输出中记录实际使用的后端。

## 维护与变更记录

- 版本：见文末「版本」一节；行为变更需在此登记一行
- 三元组模板在 `src/domain.py` 的 `PREDICATES`，新增关系类型需同步 `reference/relation_types.json`
- 兼容性：仅使用 Python 标准库，不引入需要编译的依赖

## 目录结构

```
reading-14-nanopublication/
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
