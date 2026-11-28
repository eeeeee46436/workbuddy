---
name: citation-management
description: "Manage references end to end: locate where citations are needed, renumber and cross-reference after edits, deduplicate entries with explainable criteria, convert between BibTeX/RIS/GB-T 7714/APA, and verify entry authenticity."
---

# 写作04｜参考文献与引用管理

从引用插入到编号重排、去重归并、格式转换与条目核验，全链路管理参考文献。

本 Skill 面向 `product-arena-03-429cc14d`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要在稿件中增删引用、重排编号、合并重复条目、转换文献格式或核验条目真实性时使用。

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
| `detected_style` | 判定到的引用风格 |
| `entries[]` | 文献条目：作者、题名、期刊、年、卷、期、页、DOI、原文 |
| `in_text_citations` | 正文引用标记及位置 |
| `link_issues` | 正文标记与文献条目的失配（有标无条、有条无标、编号跳号） |
| `numbering_issues` | 序号顺序、重复编号、起始编号问题 |
| `duplicates` | 按题名+年份+DOI 指纹判定的重复条目 |
| `verification` | 逐条字段核验（DOI 形态、年份范围、页码区间） |
| `format_conversions` | 条目在 GB/T 7714 与 APA 之间的转换结果 |

判定规则：解析前先剥离 DOI 串，避免把 `10.1038/s41586-020-1234-5` 的片段误判为
年份或页码；期刊名按刊名词表与 `Journal/Letters/…` 词尾识别，不从题名猜测。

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

1. **引用定位**：识别需要来源支撑的论断句（含具体数值、比较级、因果断言），给出建议插入位置与引用形式（顺序编码制／著者-出版年制／脚注）。
2. **编号与交叉引用**：在增删、调序、合并章节后重排正文标记、文末列表、图表注与附录引用，校验连续性与样式统一。
3. **去重与归并**：以 DOI／题名指纹／作者+年份+期刊为判据分级匹配，区分预印本与正式版、期刊与会议版；同名作者不同文献明确判为不合并。
4. **格式转换**：在 BibTeX、RIS、EndNote、CNKI 导出与 GB/T 7714—2015、指定 APA 版本之间映射字段，保留 DOI、卷期页、文献类型标识。
5. **条目核验**：通过 DOI 结构与字段自洽性检查检出缺字段、元数据错配与疑似编造条目；无法联网核验时标注为待人工确认，不判定为真。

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

- 离线环境无法访问外部数据库，真实性核验以字段自洽与 DOI 结构为主，结论标注置信度。
- 不擅自删除用户条目，只给出归并建议与判据。
- 格式转换保留原始字段，不静默丢弃无法映射的字段。

## 目录结构

```
writing-04-citation-management/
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
