# 写作08｜引言与相关工作写作

> Challenge: `product-arena-04-4b82ad21`
> Skill name: `intro-related-work`

按比较维度组织相关工作、从已引工作推导研究空白，并让每条贡献声明都能在正文找到证据。

## 这个 Skill 解决什么

需要撰写或审查论文引言、相关工作章节，或需要检查贡献表述与引用覆盖是否站得住时使用。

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

1. **背景立意**：从领域脉络、具体问题与技术约束三层展开，说明为何此刻值得做，避免泛泛的重要性陈述。
2. **相关工作分组**：按问题设定、方法路线、数据与评价方式建立比较维度，在同一维度上比较取舍，取代按时间罗列。
3. **空白推导**：从已引工作的共同限制、未覆盖场景或相互冲突的结论中推导空白，并显式说明本文工作与空白的对应关系。
4. **贡献压缩**：把方法、实验与结论压缩为可核对的条目，每条贡献标注其在正文中的对应证据位置，不夸大适用范围。
5. **引用覆盖检查**：识别关键工作、代表性工作与近期进展的覆盖缺口，校验论断与引用的一一对应，标注证据不足的句子。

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

- 不虚构文献：无法确认的引用只给出检索建议，不生成条目。
- 不替作者宣称未经实验支持的贡献。
- 领域判断以题面给定材料为准，材料不足时标注为待补。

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
