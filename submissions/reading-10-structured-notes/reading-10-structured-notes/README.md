# 阅读10｜文献总结与结构化笔记

> Challenge: `product-arena-06-6d8cf72b`
> Skill name: `structured-literature-notes`

按原文章节产出总结、统一字段论文卡片与可检索知识点，每条笔记都能回到原文位置。

## 这个 Skill 解决什么

需要把一篇论文转成结构化笔记、论文卡片或可检索知识条目时使用。

## 快速开始

```bash
# 1. 准备输入（平台环境已自动提供）
#    /input/case.json   —— 案例标识与 output_contract
#    /input/task.md     —— 任务说明

# 2. 运行
python3 src/reproduce.py

# 3. 取结果
cat /app/output/result.json
```

本地试跑可用自带示例：

```bash
mkdir -p input
cp examples/input.example.json input/case.json
CASE_PATH=input/case.json OUTPUT_DIR=output python3 src/reproduce.py
```

## 依赖

仅使用 Python 标准库。若评测镜像提供 `PyMuPDF`、`pdfplumber`、`pypdf`、`python-docx`，
脚本会自动探测并选用保真度最高的后端；缺失时逐级降级并在 `run.log` 记录实际后端。

| 能力 | 首选 | 降级顺序 |
|---|---|---|
| PDF 文本与版面 | PyMuPDF | pdfplumber → pypdf → pdftotext CLI |
| DOCX | python-docx | OOXML 直接解析 |
| LaTeX | 内置源码分析器 | — |
| 纯文本 | 内置解析器 | — |

## 方法

1. **章节对齐总结**：按论文原有章节提炼目的、方法、结果与结论，保留章节间承接关系，不做脱离结构的通篇摘要。
2. **论文卡片**：用统一字段记录研究问题、数据、方法、主要发现与局限，使同领域多篇论文可并排比较。
3. **知识点拆条**：把概念、变量、方法与结论拆成独立条目，处理术语、缩写与同义表述，避免重复或互相矛盾。
4. **来源锚定**：每条笔记附页码、区块与原文引文，锚点粒度与可核验性匹配，支持后续更新。
5. **机器可判与人工确认分离**：标明哪些字段可由文本直接判定、哪些需要领域判断。

## 输出约定

`result.json` 的字段由 `case.json` 的 `output_contract` 决定，本 Skill 保证：

1. `case_id` 必存在；
2. 契约中每个字段都有值（无法映射时给出带 `_placeholder` 的显式占位）；
3. `evidence` 与 `uncertainty` 始终存在，便于复核；
4. `status` 反映真实完成度，不默认成功。

主要内部字段：

| 字段 | 含义 |
|---|---|
| `evidence` | 页码／区块／引文锚点列表 |
| `uncertainty` | 未报告、无法判断、材料冲突 |
| `change_records` | 本次运行做过的判断与变更 |
| `output_contract` | 原样回填的契约描述 |

## 适用边界

- 不做超出原文的推断；结论强度以原文表述为准。
- 多篇论文合并时保留各自来源，不合并为无出处的一般性陈述。
- 图表内容按题注与正文描述记录，不臆测图中未标注数值。

## 自查

运行后检查 `run.log`：

- `backends:` 一行是否包含预期后端；
- `contract fields:` 是否覆盖题面要求；
- `status=` 是否为 `success`；若 `partial`，确认 `uncertainty` 中列明原因。

## 示例

`examples/output.example.json` 为**示意输出**，用来说明字段形态，不是任何正式案例的答案。

## 许可与复用

本 Skill 及其资源可被其他 Agent 直接复用；复用时请保留 `reference/` 中的判据说明，
并按目标题面调整 `domain.py` 的规则表。
