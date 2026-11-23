# 写作04｜参考文献与引用管理

> Challenge: `product-arena-03-429cc14d`
> Skill name: `citation-management`

从引用插入到编号重排、去重归并、格式转换与条目核验，全链路管理参考文献。

## 这个 Skill 解决什么

需要在稿件中增删引用、重排编号、合并重复条目、转换文献格式或核验条目真实性时使用。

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

1. **引用定位**：识别需要来源支撑的论断句（含具体数值、比较级、因果断言），给出建议插入位置与引用形式（顺序编码制／著者-出版年制／脚注）。
2. **编号与交叉引用**：在增删、调序、合并章节后重排正文标记、文末列表、图表注与附录引用，校验连续性与样式统一。
3. **去重与归并**：以 DOI／题名指纹／作者+年份+期刊为判据分级匹配，区分预印本与正式版、期刊与会议版；同名作者不同文献明确判为不合并。
4. **格式转换**：在 BibTeX、RIS、EndNote、CNKI 导出与 GB/T 7714—2015、指定 APA 版本之间映射字段，保留 DOI、卷期页、文献类型标识。
5. **条目核验**：通过 DOI 结构与字段自洽性检查检出缺字段、元数据错配与疑似编造条目；无法联网核验时标注为待人工确认，不判定为真。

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

- 离线环境无法访问外部数据库，真实性核验以字段自洽与 DOI 结构为主，结论标注置信度。
- 不擅自删除用户条目，只给出归并建议与判据。
- 格式转换保留原始字段，不静默丢弃无法映射的字段。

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
