---
name: nanopublication-builder
description: Decompose scientific text into atomic verifiable assertions, bind each to minimal sufficient evidence with source metadata, and run quality checks for over-broad claims, missing evidence and entity confusion.
---

# 阅读14｜Nanopublication

把段落拆成单一可验证断言，逐条绑定最小充分证据与来源元数据，并做质量自检。

本 Skill 面向 `product-arena-09-0e8befd4`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要把论文段落转成 nanopublication 式断言-证据结构，或需要检查断言是否过宽、证据是否充分时使用。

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
| `BUNDLE_ROOT` | trace 中产物路径的相对基准（默认当前目录） |
| `NO_TRACE` | 设为 `1` 跳过 trace 生成 |
| `SKILL_NAME` | 覆盖日志中的 Skill 名 |

## 核心方法

1. **断言拆解**：把复合句拆成单一可验证断言，保留条件与限定范围，处理并列、因果与转折结构。
2. **证据绑定**：为每条断言关联最小充分证据片段与原文位置，区分直接证据与间接推论。
3. **来源元数据**：记录论文、作者、年份、版本、数据来源与标识符，支持回溯与去重。
4. **质量检查**：检测断言过宽、证据不足、关系类型错误、主体混淆与来源缺失，给出可复现的判定依据。
5. **字段定义**：明确每个字段的语义与使用边界，标注哪些需人工确认。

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
