# 阅读15｜文献知识图谱构建

> Challenge: `product-arena-10-760d1a0b`
> Skill name: `literature-knowledge-graph`

抽取实体与关系并附证据，处理别名对齐，导出可查询的文献知识图谱。

## 这个 Skill 解决什么

需要从论文中构建实体-关系图谱、做实体对齐或基于图谱回答查询时使用。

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

1. **实体抽取**：识别人、材料、方法、任务、指标与结论等实体，保留原文表述与出现位置，区分作者自述与他人转述。
2. **实体对齐**：处理别名、缩写、大小写、全称简称与同名实体，给出合并依据，避免重复节点与错误合并。
3. **关系抽取**：只建立有证据支持的关系，标注关系类型（使用／比较／优于／支持／矛盾）、方向与适用条件。
4. **来源绑定**：为每个节点与每条边保留可回查证据（论文标识、章节或图表位置、原文片段）与证据强度。
5. **图谱查询**：提供至少三个真实查询，展示结果子图、支撑证据与无法确定的关系。
6. **增量与导出**：新增论文时保留既有节点与编号，说明新增、合并与冲突处置，并导出可读图谱文件。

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

- 不做跨论文的语义推断合并，除非有明确证据支持。
- 同名不同实体在证据不足时保持分离并标注歧义。
- 图谱结论受限于所给材料范围。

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
