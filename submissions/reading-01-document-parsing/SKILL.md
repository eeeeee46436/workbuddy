---
name: reading-01-document-parsing
description: Parse scientific PDFs into structured results with correct multi-column reading order, section hierarchy, complex table reconstruction, formula and symbol fidelity, and page-level anchors for every block.
---

# 阅读01｜文献文档解析

把科研 PDF 解析成可继续处理的结构化结果：阅读顺序、章节层级、表格行列、公式符号，逐块可回查页码。

本 Skill 面向 `product-arena-08-3027d350`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要从科研 PDF（含双栏/多栏、复杂表格、公式、扫描页）提取结构化内容并保留页码定位时使用。

## 不适用场景

- 只需要 PDF 里的纯文本、不在乎章节/表格/公式归属时，用平台自带的 pdf-text-tool 更快
- 文档是纯图片且没有 OCR 服务可用：本 Skill 会标注 `status=partial` 并列出图像页，不会伪造文字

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
| `WORK_DIR` | 工作目录（默认 `/app/work`），回填译文等中间产物放这里 |
| `BUNDLE_ROOT` | trace 中产物路径的相对基准（默认当前目录） |
| `NO_TRACE` | 设为 `1` 跳过 trace 生成 |
| `SKILL_NAME` | 覆盖日志中的 Skill 名 |

## 自查方法

提交前按顺序核对，任一项不通过说明结果不完整：

1. `outline` 的 `page` 是否随条目单调不减（阅读顺序是否被破坏）
2. 每个 `tables[*]` 的 `row_count × col_count` 是否与 `rows` 实际长度一致
3. `formulas[*].number` 为空时，是否在 `uncertainty` 中说明了原因
4. `evidence[*].quote` 是否为原文逐字片段（`benchmark.json` 的 `quote_verified` 给出通过率）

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

1. **版面与阅读顺序**：按文本块坐标聚类分栏，栏内自上而下、栏间自左至右排序；识别页眉页脚并从正文剔除，处理跨栏与跨页续接。
2. **章节层级**：依据字号、编号模式与关键词识别题名、摘要、章节、子章节与参考文献，保留多级编号。
3. **表格重建**：从块坐标与分隔线推断行列、合并单元格与多层表头，输出 Markdown 与结构化两种形式，跨页续表按表号合并。
4. **公式与特殊字符**：保留上下标、希腊字母与数学符号，按公式编号给出原文对照，不做语义改写。
5. **扫描页处置**：无文字层时尝试 OCR；OCR 不可用则标注该页为图像页并给出页码，不凭空补全。
6. **逐块锚定**：每个输出块附 `page`、`block_id`、`bbox` 与原文引文，读不出的部分显式标注。

## 创新点与适用边界

以下三点是相对「直接让通用 Agent 读文本」的实质改进。每条都注明机制、可观察证据，以及它在什么条件下失效——边界写清楚，比把能力说满更有用。

**双栏阅读顺序还原**

- 机制：按块左边界聚类出栏位，再按（栏位, 纵向位置）排序，避免逐行读取把两栏交错拼接
- 可观察证据：`outline` 中同一栏的条目连续出现，`page` 单调不减；交错错误会在 `uncertainty` 中登记
- 适用边界：三栏以上、或存在跨栏通栏标题时，聚类可能把通栏误判为某一栏，此时降级为整页顺序并在 `uncertainty` 说明

**表头/页脚抑制与单元格归属**

- 机制：按页高比例识别重复出现的页眉页脚块并剔除；表格按行列坐标还原单元格，而不是把整块文本塞进一个字段
- 可观察证据：`tables[*].header` 与 `rows` 行列数一致；被剔除的页眉不出现在 `text` 中
- 适用边界：合并单元格只能按几何位置推断，跨页续表会拆成两个 table 并在 `uncertainty` 标注未合并

**公式编号与符号保真**

- 机制：识别行间公式环境与右侧编号，保留 LaTeX 原文，按去空白后的字符串去重，避免同一公式重复登记
- 可观察证据：`formulas[*].latex` 与 `number` 成对出现，重复公式不会重复计数
- 适用边界：扫描件公式与手写符号不在能力范围内，只能标注为图像区域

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

## 依赖与版本

Python 3.9+，仅标准库。可选加速后端按 PyMuPDF → pdfplumber → pypdf → `pdftotext` 顺序探测，缺失时自动降级并在 `materials[*].backend` 记录实际使用者。

平台镜像已声明提供 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`latex-compiler`、`office-renderer`、`scientific-python` 等工具；本 Skill 不假设其中任何一个存在，缺失时走降级路径并在输出中记录实际使用的后端。

## 维护与变更记录

- 版本：见文末「版本」一节；行为变更需在此登记一行
- 新增后端时只需在 `src/common/extract.py` 追加一个 `_extract_pdf_*` 函数并加入探测顺序
- 版式回归用 `examples/example.md` 与自带 PDF 样本；改动后先跑 `_build/e2e_check.py` 再提交
- `benchmark.json` 的 `deterministic_digest` 可用于确认改动是否意外改变了输出
- 兼容性：仅使用 Python 标准库，不引入需要编译的依赖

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
