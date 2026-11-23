# 写作02｜学术语言润色

> Challenge: `product-arena-02-7051d92d`
> Skill name: `academic-language-polish`

对学术文本做最小编辑式润色，只改硬错误与一致性问题，守住限定强度与论断边界。

## 这个 Skill 解决什么

需要对论文、摘要、基金申请书或审稿回复做语言润色，且不允许改变原意与论断强度时使用。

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

1. **硬错误检测**：主谓一致、时态与语态、冠词与介词、单复数、悬垂修饰、标点与超长句，逐句列出问题类型与修改建议。
2. **术语一致性**：抽取概念与缩写，检查同一概念的中英文写法、大小写、连字符与首次出现形式，输出不一致清单与统一方案。
3. **语域判定**：按文本类型（期刊论文／学位论文／申请书／审稿回复／摘要）选择语域基准，标记口语化、宣传化、绝对化表述。
4. **最小编辑**：以句为单位给出 `before / after / reason / risk`，未命中的句子保持原样，避免大面积同义替换。
5. **语义保全校验**：对限定词（may/suggest/indicate）、否定范围、因果与相关、条件句、量词逐项比对，任何强度变化单独列为高风险修改。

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

- 不做内容增删：不补数据、不补引用、不改变结论。
- 不擅自把模糊表述改成确定表述，反之亦然。
- 非英语文本按其自身语法体系处理，不套用英文句法规则。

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
