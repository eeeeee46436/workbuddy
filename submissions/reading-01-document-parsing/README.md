# 阅读01｜文献文档解析

> Challenge: `product-arena-08-3027d350`
> Skill name: `scientific-document-parsing`

把科研 PDF 解析成可继续处理的结构化结果：阅读顺序、章节层级、表格行列、公式符号，逐块可回查页码。

## 这个 Skill 解决什么

需要从科研 PDF（含双栏/多栏、复杂表格、公式、扫描页）提取结构化内容并保留页码定位时使用。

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

1. **版面与阅读顺序**：按文本块坐标聚类分栏，栏内自上而下、栏间自左至右排序；识别页眉页脚并从正文剔除，处理跨栏与跨页续接。
2. **章节层级**：依据字号、编号模式与关键词识别题名、摘要、章节、子章节与参考文献，保留多级编号。
3. **表格重建**：从块坐标与分隔线推断行列、合并单元格与多层表头，输出 Markdown 与结构化两种形式，跨页续表按表号合并。
4. **公式与特殊字符**：保留上下标、希腊字母与数学符号，按公式编号给出原文对照，不做语义改写。
5. **扫描页处置**：无文字层时尝试 OCR；OCR 不可用则标注该页为图像页并给出页码，不凭空补全。
6. **逐块锚定**：每个输出块附 `page`、`block_id`、`bbox` 与原文引文，读不出的部分显式标注。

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

- 不解释图表与公式的科学含义，只做结构识别。
- 复杂合并表在缺少分隔线时可能退化为逐行文本，并会标注置信度。
- 加密或损坏 PDF 无法解析，直接报告错误原因而非输出空结构。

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
