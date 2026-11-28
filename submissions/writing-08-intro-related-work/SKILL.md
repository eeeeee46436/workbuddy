---
name: intro-related-work
description: "Draft and audit introduction and related-work sections: establish background, organise prior work by comparison dimensions, derive the research gap from cited limits, and keep every contribution claim traceable to evidence in the body."
---

# 写作08｜引言与相关工作写作

按比较维度组织相关工作、从已引工作推导研究空白，并让每条贡献声明都能在正文找到证据。

本 Skill 面向 `product-arena-04-4b82ad21`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要撰写或审查论文引言、相关工作章节，或需要检查贡献表述与引用覆盖是否站得住时使用。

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
| `sections_found` | 引言/相关工作/贡献段落的存在性 |
| `background_chain` | 背景链：重要性陈述、已解决部分、未解决缺口、本文切入点，逐条带位置 |
| `related_work[]` | 按维度分组的相关工作句子：`problem_setting`、`method`、`data`、`metric`、`limitation`、`uncited` |
| `research_gaps` | 明确写出的缺口句，区分“作者自述缺口”与“综述性转述” |
| `contributions[]` | 贡献主张，含 `claims_metrics`、`metrics_found_in_body`、`supported`、`novelty_words` |
| `citation_coverage` | 引言与相关工作的引用密度、有引/无引句数 |

判定规则：贡献主张用“序数词 + we + 动词”与“we propose/present/…”两类句式识别，
不依赖单一动词表；主张中的指标需在正文出现才算 `supported=true`，否则留 `null`
表示无法判定。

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

1. **背景立意**：从领域脉络、具体问题与技术约束三层展开，说明为何此刻值得做，避免泛泛的重要性陈述。
2. **相关工作分组**：按问题设定、方法路线、数据与评价方式建立比较维度，在同一维度上比较取舍，取代按时间罗列。
3. **空白推导**：从已引工作的共同限制、未覆盖场景或相互冲突的结论中推导空白，并显式说明本文工作与空白的对应关系。
4. **贡献压缩**：把方法、实验与结论压缩为可核对的条目，每条贡献标注其在正文中的对应证据位置，不夸大适用范围。
5. **引用覆盖检查**：识别关键工作、代表性工作与近期进展的覆盖缺口，校验论断与引用的一一对应，标注证据不足的句子。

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

- 不虚构文献：无法确认的引用只给出检索建议，不生成条目。
- 不替作者宣称未经实验支持的贡献。
- 领域判断以题面给定材料为准，材料不足时标注为待补。

## 目录结构

```
writing-08-intro-related-work/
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
