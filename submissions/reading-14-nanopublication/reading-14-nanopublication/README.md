# 阅读14｜Nanopublication

> Challenge: `product-arena-09-0e8befd4`
> Skill name: `nanopublication-builder`

把段落拆成单一可验证断言，逐条绑定最小充分证据与来源元数据，并做质量自检。

## 这个 Skill 解决什么

需要把论文段落转成 nanopublication 式断言-证据结构，或需要检查断言是否过宽、证据是否充分时使用。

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

1. **断言拆解**：把复合句拆成单一可验证断言，保留条件与限定范围，处理并列、因果与转折结构。
2. **证据绑定**：为每条断言关联最小充分证据片段与原文位置，区分直接证据与间接推论。
3. **来源元数据**：记录论文、作者、年份、版本、数据来源与标识符，支持回溯与去重。
4. **质量检查**：检测断言过宽、证据不足、关系类型错误、主体混淆与来源缺失，给出可复现的判定依据。
5. **字段定义**：明确每个字段的语义与使用边界，标注哪些需人工确认。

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

- 不把间接推论写成直接证据。
- 原文未报告的数据不补造，只标注缺口。
- 断言粒度以可独立核验为准，不追求数量。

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
