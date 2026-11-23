# 写作09｜方法与实验章节写作

> Challenge: `product-arena-05-64faa4a2`
> Skill name: `methods-experiments-writing`

把零散实验记录整理成可执行步骤、带来源的参数表与可复现清单，让方法章节真正可重跑。

## 这个 Skill 解决什么

需要把实验记录、配置文件或日志整理成方法/实验章节，或需要审查章节的可复现性时使用。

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

1. **步骤序列化**：把记录拆成有序步骤，每步写清输入、操作、输出与判断条件，禁止把多步压成一句。
2. **实验设置分离**：训练／验证／测试流程分开描述，记录硬件、软件版本、运行环境、随机种子与重复次数，避免条件串台。
3. **参数溯源**：生成含名称、取值、单位、作用对象与来源（配置文件／日志／作者确认）的参数表，并与正文数值对齐。
4. **数据与划分**：说明数据集名称、版本、规模、预处理、划分比例与随机方式，以及各子集用途，避免版本含混。
5. **对照与基线**：写清基线对象及版本、是否同预算、评价指标与统计方式，使比较成为可比结论。
6. **复现清单**：输出代码版本、环境、命令、数据获取方式与失效场景，限制条件落到具体适用范围。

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

- 不编造缺失参数：记录中没有的取值标注为待补，不填默认值冒充实测。
- 不替作者判断方法优劣，只保证描述可执行、可核对。
- 跨语言章节保持术语与符号一致。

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
