# 阅读03｜文献翻译

> Challenge: `product-arena-01-5a9928c1`
> Skill name: `literature-translation`

把科研论文译成目标语言，术语全篇锁定、段落级双语对齐、关键要素逐项核验。

## 这个 Skill 解决什么

需要把英文（或中文）科研论文整篇或指定章节译成另一语言，且译文要能回查原文位置时使用。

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

1. **术语抽取与锁定**：从题名、摘要、方法、图表题注中抽取候选术语，建立 `term -> 译名` 表，全篇强制同一译名；缩写首次出现保留原文并在括号内给出译名。
2. **语义分段**：按段落与句群边界切分，不跨段落合并；每段携带所在章节、页码与前后段编号，供上下文消歧。
3. **段落级双语对齐**：输出 `source_text` 与 `target_text` 成对记录，附 `page`、`block_id`、`segment_id`，支持逐段回看与修订。
4. **译后核验**：逐段比对数字、单位、公式符号、图表编号、文献引用标记、否定词与限定词（only/except/not）是否一一对应，不一致处列入待人工确认清单。
5. **未译与不可判**：原文残缺、乱码、扫描不清或术语无公认译名时，保留原文并标注原因，不做猜测性翻译。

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

- 不替代人工审校：涉及领域惯例译名（如特定材料名、仪器型号）时按题面给定词表或标注待确认。
- 不改变原文的论断强度、否定范围与限定条件，不做意译式重写。
- 扫描件若无文字层且 OCR 不可用，译文质量以可识别文本为上限并如实标注缺口。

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
