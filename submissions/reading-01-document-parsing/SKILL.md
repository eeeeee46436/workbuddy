---
name: scientific-document-parsing
description: Parse scientific PDFs into structured results with correct multi-column reading order, section hierarchy, complex table reconstruction, formula and symbol fidelity, and page-level anchors for every block.
---

# 阅读01｜文献文档解析

把科研 PDF 解析成可继续处理的结构化结果：阅读顺序、章节层级、表格行列、公式符号，逐块可回查页码。

本 Skill 面向 `product-arena-08-3027d350`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要从科研 PDF（含双栏/多栏、复杂表格、公式、扫描页）提取结构化内容并保留页码定位时使用。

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

`result` 内固定包含以下键，均为从材料本身抽取或计算所得：

| 字段 | 含义 |
|---|---|
| `title` / `authors` / `abstract` | 题名、作者行、摘要；作者从题名下方作者行提取，遇到单位行停止 |
| `sections` | 章节大纲，含 `level`、`page`、`block_id`、父节点 |
| `tables` | 表格，含列数、行数、Markdown 渲染与所在页码 |
| `formulas` | 公式，按去空白后的 LaTeX 去重，避免行间与行内重复计数 |
| `figures` | 图题与图注，按 `Figure/图` 编号归并 |
| `references` | 参考文献条目，含编号、原文、解析出的作者与年份 |
| `headers_footers` | 被剔除的页眉页脚块，保留以证明剔除依据 |
| `body_text` | 带 `<!-- page N -->` 标记的正文，供人工复核阅读顺序 |
| `coverage` | 标题/摘要/章节/表/公式/图/文献的计数快照 |

判定规则：多栏页面按列优先重排；页眉页脚不计入正文；表格优先转为 Markdown；
无文字层时 `status=stuck` 并说明是图像页，不做 OCR 猜测。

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

1. **版面与阅读顺序**：按文本块坐标聚类分栏，栏内自上而下、栏间自左至右排序；识别页眉页脚并从正文剔除，处理跨栏与跨页续接。
2. **章节层级**：依据字号、编号模式与关键词识别题名、摘要、章节、子章节与参考文献，保留多级编号。
3. **表格重建**：从块坐标与分隔线推断行列、合并单元格与多层表头，输出 Markdown 与结构化两种形式，跨页续表按表号合并。
4. **公式与特殊字符**：保留上下标、希腊字母与数学符号，按公式编号给出原文对照，不做语义改写。
5. **扫描页处置**：无文字层时尝试 OCR；OCR 不可用则标注该页为图像页并给出页码，不凭空补全。
6. **逐块锚定**：每个输出块附 `page`、`block_id`、`bbox` 与原文引文，读不出的部分显式标注。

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

- 不解释图表与公式的科学含义，只做结构识别。
- 复杂合并表在缺少分隔线时可能退化为逐行文本，并会标注置信度。
- 加密或损坏 PDF 无法解析，直接报告错误原因而非输出空结构。

## 目录结构

```
reading-01-document-parsing/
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
