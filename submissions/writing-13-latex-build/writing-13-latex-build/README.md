# 写作13｜LaTeX 写作与编译

> Challenge: `product-arena-07-865de7e4`
> Skill name: `latex-authoring-build`

诊断并修复 LaTeX 工程：结构、宏包顺序、公式、宽表、引用与交叉引用、模板适配与编译错误。

## 这个 Skill 解决什么

需要编写或修复 LaTeX 稿件、迁入期刊模板、排查编译错误与警告时使用。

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

1. **源码结构审计**：检查主文件与子文件划分、导言区组织、宏包加载顺序，定位宏包冲突与重复定义。
2. **数学与定理**：检查多行公式对齐、编号与引用、上下标、单位正斜体、定理与证明环境的一致性。
3. **表格与浮动体**：处理宽表跨页、列宽与对齐、合并单元格、三线表样式，避免溢出裁切与靠缩放掩盖。
4. **引用解析**：解析 `\cite`/`\ref` 与 `.bib` 条目的对应关系，检查未定义引用、重复标签与多遍编译收敛。
5. **模板适配**：按期刊/会议/学位论文模板约束迁移稿件，列出必填项与版式合规缺口。
6. **编译诊断**：归类错误与警告，按严重度排序给出修复建议，记录 TeX 发行版、宏包与字体依赖。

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

- 编译是否成功取决于运行环境是否具备完整 TeX 发行版；缺失时给出静态诊断并标注未验证项。
- 不擅自改动作者的数学含义，只修正语法与版式问题。
- 不下载或安装宏包；只报告缺失依赖。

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
