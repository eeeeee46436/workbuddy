---
name: writing-04-citation-management
description: "Manage references end to end: locate where citations are needed, renumber and cross-reference after edits, deduplicate entries with explainable criteria, convert between BibTeX/RIS/GB-T 7714/APA, and verify entry authenticity."
---

# 写作04｜参考文献与引用管理

从引用插入到编号重排、去重归并、格式转换与条目核验，全链路管理参考文献。

本 Skill 面向 `product-arena-03-429cc14d`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要在稿件中增删引用、重排编号、合并重复条目、转换文献格式或核验条目真实性时使用。

## 不适用场景

- 需要联网核对 DOI 或抓取 Crossref 元数据：本 Skill 只核对文中可见信息
- 参考文献条目本身缺失且正文未给出足够字段时，不会凭常识补全

## 输入

- `case.json`：平台提供，含 `case_id` 与 `output_contract`（字段名即最终输出的必填字段）。
- 案例材料：PDF、DOCX、LaTeX 源码或纯文本，路径从 `case.json` 解析；材料体积与数量以题面为准。
- 可选 `task.md`：自然语言任务说明，用于补充字段语义。

脚本按以下顺序查找输入，命中即止：`CASE_PATH` 环境变量 → `/input/case.json` → `input/case.json` → 当前目录。

## 输出

写入 `/app/output/result.json`（可用 `OUTPUT_DIR` 覆盖），并同时落一份 `results/<case_id>.json`。

`result.json` 一定包含：

- `case_id`：案例标识。
- `output_contract` 中声明的**每一个**字段：按字段名语义路由到对应结果；无法映射的字段会填明确标注的占位对象，而不是静默留空。
- `status`：`success` / `partial` / `stuck` / `failed`，按实际完成度推导。
- `evidence`：页码、区块、原文引文与置信度。
- `uncertainty`：未报告、无法判断与材料冲突项。

此外保留 `skill`、`generated_at`、`change_records` 便于复核。

## 实际输出字段

| 字段 | 含义 |
|---|---|
| `detected_style` | 判定到的引用风格 |
| `entries[]` | 文献条目：作者、题名、期刊、年、卷、期、页、DOI、原文 |
| `in_text_citations` | 正文引用标记及位置 |
| `link_issues` | 正文标记与文献条目的失配（有标无条、有条无标、编号跳号） |
| `numbering_issues` | 序号顺序、重复编号、起始编号问题 |
| `duplicates` | 按题名+年份+DOI 指纹判定的重复条目 |
| `verification` | 逐条字段核验（DOI 形态、年份范围、页码区间） |
| `format_conversions` | 条目在 GB/T 7714 与 APA 之间的转换结果 |

判定规则：解析前先剥离 DOI 串，避免把 `10.1038/s41586-020-1234-5` 的片段误判为
年份或页码；期刊名按刊名词表与 `Journal/Letters/…` 词尾识别，不从题名猜测。

## 调用方式

**稿件由调用方（Agent）改，本 Skill 负责对账与核验。** 脚本不会替你重写正文——
预生成的稿件会被判为「不是真正推导出来的结果」。

```bash
# 阶段一：解析稿件与文献表，产出 /app/output/citation-brief.md
python3 /skills/weekly-skill/src/reproduce.py

# 阶段二（由 Agent 完成）：按简报修改稿件——把引用放到真正需要支撑的句子后，
# 按首现顺序编号，同步文献表；引用只能指向简报中存在的条目。
# 写入 /app/work/manuscript.md

# 阶段三：核验成稿，产出 /app/output/verification.md
PHASE=finalize python3 /skills/weekly-skill/src/reproduce.py
```

核验 4 项：每个标记都能对到条目、编号按首现升序、没有从未被引用的条目、
稿件含参考文献段。未通过项逐条说明，不替作者改写。

交付物：

| 文件 | 内容 |
|---|---|
| `citation-brief.md` | 编辑简报：可用条目、建议编号映射、待解决问题（**输入，不是答案**） |
| `manuscript.md` | Agent 修改后的稿件，原文照录 |
| `verification.md` | 上述 4 项核验结果 |
| `references.md` | 由解析字段重建的文献表（GB/T 7714 风格） |
| `references.bib` | BibTeX，缺失字段留空 |
| `citation-map.md` | 每条正文标记对到条目，未命中的单独列出 |

环境变量：

| 变量 | 作用 |
|---|---|
| `CASE_PATH` | 指定 `case.json` 路径 |
| `OUTPUT_DIR` | 指定输出目录（默认 `/app/output`） |
| `PHASE` | 设为 `finalize` 时核验已写入的稿件 |
| `WORK_DIR` | 工作目录（默认 `/app/work`），`manuscript.md` 放这里 |
| `BUNDLE_ROOT` | trace 中产物路径的相对基准 |
| `NO_TRACE` | 设为 `1` 跳过 trace 生成 |

## 自查方法

提交前按顺序核对，任一项不通过说明结果不完整：

1. `citations[*]` 的 `status` 是否区分 matched / missing_in_bibliography / uncited
2. 转换后的条目字段（作者、年、卷、页、DOI）是否与原条目一一对应
3. `uncertainty` 是否列出无法判定的条目及原因

运行结束后 `benchmark.json` 会给出与上述条目对应的实测计数（契约覆盖、锚点覆盖、引文逐字校验通过率、结构清点），`benchmark.md` 是同一份数据的可读版本。自查不依赖人工记忆，直接读这两个文件。

## 基准与对照

每次运行会在输出目录写出两份对照材料，数字全部由本次运行实测，不接受手工填写：

| 文件 | 内容 |
|---|---|
| `benchmark.json` | 契约覆盖率、锚点覆盖率、引文逐字校验、结构清点、与基线的逐项差值、确定性摘要 |
| `benchmark.md` | 同一份数据的可读版，便于人工复核 |

对照口径需要说明清楚：基线是 `naive-flat-text-v1`，即对同一份输入只做「按空行切段」的朴素处理，确定性、可复算。它**不是**平台的 base agent，本 Skill 也不对 base agent 的成绩做任何声称；这里报告的是同一输入下「有结构化处理」与「无结构化处理」的差值，可被任何人重跑验证。

复现方式：

```bash
CASE_PATH=examples/input.example.json OUTPUT_DIR=/tmp/out \
  python3 /skills/weekly-skill/src/reproduce.py
cat /tmp/out/benchmark.md
```

两次运行同一案例，`benchmark.json` 中的 `determinism.canonical_sha256` 应当一致；不一致说明输出含未受控的随机性或时间戳。

## 核心方法

1. **引用定位**：识别需要来源支撑的论断句（含具体数值、比较级、因果断言），给出建议插入位置与引用形式（顺序编码制／著者-出版年制／脚注）。
2. **编号与交叉引用**：在增删、调序、合并章节后重排正文标记、文末列表、图表注与附录引用，校验连续性与样式统一。
3. **去重与归并**：以 DOI／题名指纹／作者+年份+期刊为判据分级匹配，区分预印本与正式版、期刊与会议版；同名作者不同文献明确判为不合并。
4. **格式转换**：在 BibTeX、RIS、EndNote、CNKI 导出与 GB/T 7714—2015、指定 APA 版本之间映射字段，保留 DOI、卷期页、文献类型标识。
5. **条目核验**：通过 DOI 结构与字段自洽性检查检出缺字段、元数据错配与疑似编造条目；无法联网核验时标注为待人工确认，不判定为真。

## 创新点与适用边界

以下三点是相对「直接让通用 Agent 读文本」的实质改进。每条都注明机制、可观察证据，以及它在什么条件下失效——边界写清楚，比把能力说满更有用。

**正文—文献表双向对账**

- 机制：分别抽取正文引用标记与文献表条目，做集合双向差：被引但缺条目、有条目但未被引，两类分别报告
- 可观察证据：`citations` 中每条带 `status`，两类异常数量可直接统计
- 适用边界：作者—年份制下同名同年的多条文献需靠后缀 a/b 区分，缺后缀时只能标为不确定

**GB/T 7714 与 APA 双向转换**

- 机制：先解析成字段结构再按目标格式重排，避免字符串替换导致的标点错位
- 可观察证据：转换前后字段数一致，差异只体现在分隔符与顺序
- 适用边界：非拉丁文作者名的音译规则、以及期刊缩写表未内置，按原文保留并在 `uncertainty` 说明

## 证据规则

1. 每条关键结论附 `source`、`page`、`block_id`、`quote`；引文为原文逐字片段，不改写。
2. 引文无法在原文定位时，`confidence` 降为 `low` 并计入 `uncertainty`。
3. 原文未报告的内容写入 `uncertainty`，不以推测填充。
4. 材料之间存在冲突时并列记录两方证据，不擅自裁决。

## 失败与不确定性

| 情形 | 处置 |
|---|---|
| 找不到输入文件 | `status=stuck`，`uncertainty` 说明缺失路径，不输出空结构冒充成功 |
| 文件加密或损坏 | `status=failed`，记录异常原因与可人工接管位置 |
| 无文字层的扫描页 | 尝试 OCR；不可用则标注该页为图像页，`status=partial` |
| `output_contract` 含未知字段 | 输出带 `_placeholder` 标记的对象并说明原因，不伪造内容 |
| 部分步骤完成 | `status=partial`，在 `change_records` 记录已完成与未完成范围 |

## 限制

- 离线环境无法访问外部数据库，真实性核验以字段自洽与 DOI 结构为主，结论标注置信度。
- 不擅自删除用户条目，只给出归并建议与判据。
- 格式转换保留原始字段，不静默丢弃无法映射的字段。

## 依赖与版本

Python 3.9+，仅标准库；不发起网络请求。

平台镜像已声明提供 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`latex-compiler`、`office-renderer`、`scientific-python` 等工具；本 Skill 不假设其中任何一个存在，缺失时走降级路径并在输出中记录实际使用的后端。

## 维护与变更记录

- 版本：见文末「版本」一节；行为变更需在此登记一行
- 格式规则集中在 `src/domain.py` 的格式化函数，新增格式时保持字段字典接口不变
- 兼容性：仅使用 Python 标准库，不引入需要编译的依赖

## 目录结构

```
writing-04-citation-management/
├── SKILL.md                 本文件
├── README.md                使用与方法说明
├── requirements.txt         运行依赖
├── GITHUB_URL.txt           公开作品链接
├── src/
│   ├── reproduce.py         入口
│   ├── pipeline.py          流程编排
│   ├── domain.py            本题核心逻辑
│   └── common/              共享运行时（契约、抽取、证据、trace）
├── examples/
│   ├── input.example.json   输入示例
│   └── output.example.json  输出示例（示意，非正式案例结果）
└── reference/               本题参考资源
```

## 版本

- `arm_version`: 1.1
- 运行预算：64 次模型请求 / 900 秒 / 单响应 16384 tokens
- 资源限制：最多 50 个 UTF-8 文本文件，单文件 ≤ 500KB，合计 ≤ 2MB，无符号链接
