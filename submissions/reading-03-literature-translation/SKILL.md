---
name: reading-03-literature-translation
description: Translate scientific papers into a target language with a locked term base, paragraph-aligned bilingual output, and verification of numbers, units, formulas, figure references and citation markers.
---

# 阅读03｜文献翻译

把科研论文译成目标语言，术语全篇锁定、段落级双语对齐、关键要素逐项核验。

本 Skill 面向 `product-arena-01-5a9928c1`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要把英文（或中文）科研论文整篇或指定章节译成另一语言，且译文要能回查原文位置时使用。

## 不适用场景

- 没有目标语言译文、只需要术语表时，直接看 `glossary` 即可，不必跑完整流程
- 需要专业译者定稿的场合：本 Skill 保证的是「不丢信息」，不是「译文优美」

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
| `source_language` / `target_language` | 判定或指定的语言方向 |
| `segment_count` / `translated_count` | 切分后的段落数与已获得译文的段数 |
| `verification` | 逐项核对结果：数字、单位、引用标记、文献编号、否定词、模糊语、公式、长度比 |
| `glossary` | 术语表，由术语频次与首现位置生成，供统一译名 |
| `alignment` | 原文段与译文段的对应关系（段号、原文首句、译文首句） |

判定规则：数字、单位、引用、否定与模态词必须双向守恒；任一不守恒记为一条
`verification` 失败项并进入 `uncertainty`。未提供译文时输出待译清单（worklist），
`status=partial`，不生成机器臆测的译文。

## 调用方式

翻译是两阶段的：本 Skill 负责分段、锁定术语、校验不变量；译文由调用方（Agent
或译者）产出后回填，再由本 Skill 校验并发布。一次调用只跑完一段流程不会得到译文。

```bash
# 阶段一：分段 + 术语表 + 校验规则，产出 /app/output/segments.json
python3 /skills/weekly-skill/src/reproduce.py

# 阶段二（由 Agent 完成）：逐段翻译 segments.json 的 source_text，
# 按 glossary 固定译名，写成 {"segment-001": "译文", ...} 保存到
# /app/work/translations.json

# 阶段三：回填、逐项校验、发布
PHASE=finalize python3 /skills/weekly-skill/src/reproduce.py
```

阶段三会输出 `translations`、`alignment`、`verification`，并把数字、引用、否定、
模糊限制语四类元素的比对结果写进 `result.json`。若 `PHASE=finalize` 时找不到
`translations.json`，状态会置为 `stuck` 并说明缺什么，不会把空译文当成品发布。

环境变量：

| 变量 | 作用 |
|---|---|
| `CASE_PATH` | 指定 `case.json` 路径 |
| `OUTPUT_DIR` | 指定输出目录（默认 `/app/output`） |
| `PHASE` | 设为 `finalize` 时要求必须已有译文 |
| `WORK_DIR` | 工作目录（默认 `/app/work`），回填译文等中间产物放这里 |
| `BUNDLE_ROOT` | trace 中产物路径的相对基准（默认当前目录） |
| `NO_TRACE` | 设为 `1` 跳过 trace 生成 |
| `SKILL_NAME` | 覆盖日志中的 Skill 名 |

## 自查方法

提交前按顺序核对，任一项不通过说明结果不完整：

1. `alignment[*]` 每条的 `source_text` 与 `target_text` 是否段落级对应
2. `translations[*]` 是否都带 `page` 与 `block_id`（可回查）
3. `verification` 中数字、引用、否定、模糊限制语的数量差异是否为 0
4. `glossary[*].first_page` 是否指向术语首次出现页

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

1. **术语抽取与锁定**：从题名、摘要、方法、图表题注中抽取候选术语，建立 `term -> 译名` 表，全篇强制同一译名；缩写首次出现保留原文并在括号内给出译名。
2. **语义分段**：按段落与句群边界切分，不跨段落合并；每段携带所在章节、页码与前后段编号，供上下文消歧。
3. **段落级双语对齐**：输出 `source_text` 与 `target_text` 成对记录，附 `page`、`block_id`、`segment_id`，支持逐段回看与修订。
4. **译后核验**：逐段比对数字、单位、公式符号、图表编号、文献引用标记、否定词与限定词（only/except/not）是否一一对应，不一致处列入待人工确认清单。
5. **未译与不可判**：原文残缺、乱码、扫描不清或术语无公认译名时，保留原文并标注原因，不做猜测性翻译。

## 创新点与适用边界

以下三点是相对「直接让通用 Agent 读文本」的实质改进。每条都注明机制、可观察证据，以及它在什么条件下失效——边界写清楚，比把能力说满更有用。

**结构不变量校验**

- 机制：对源文与译文分别抽取数字、引用标记、否定词与模糊限制语，做多重集差分，而不是只比较长度
- 可观察证据：`verification.totals` 给出四类元素在两边的计数；差异项逐条进入 `uncertainty`
- 适用边界：只校验可枚举的结构元素；语义漂移（同义改写导致的主张强弱变化）需人工判断，已在 `uncertainty` 声明

**段级对齐与锚点**

- 机制：按章节与页边界切分句子成段，每段携带 `page`/`block_id`，译文回填到同一 `segment_id`
- 可观察证据：`alignment` 与 `translations` 的 `segment_id` 一一对应，且都带页码
- 适用边界：源文缺段落结构（整篇一段）时只能按长度切分，切分点可能与语义边界不一致

**术语表持续一致**

- 机制：从源文抽取高频术语并记录首现页，译文使用同一译名；同一术语出现多种译法时登记冲突
- 可观察证据：`glossary[*].term` 与 `target` 成对，`count` 可核对
- 适用边界：同形异义词（如 `cell` 指电池与细胞）不做词义消歧，按上下文分条登记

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

- 不替代人工审校：涉及领域惯例译名（如特定材料名、仪器型号）时按题面给定词表或标注待确认。
- 不改变原文的论断强度、否定范围与限定条件，不做意译式重写。
- 扫描件若无文字层且 OCR 不可用，译文质量以可识别文本为上限并如实标注缺口。

## 依赖与版本

Python 3.9+，仅标准库；材料解析复用 `src/common/extract.py` 的后端探测。

平台镜像已声明提供 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`latex-compiler`、`office-renderer`、`scientific-python` 等工具；本 Skill 不假设其中任何一个存在，缺失时走降级路径并在输出中记录实际使用的后端。

## 维护与变更记录

- 版本：见文末「版本」一节；行为变更需在此登记一行
- 新增受保护元素类型时改 `_elements()` 与 `_verify()` 两处，保持键名一致
- 术语词表在 `src/domain.py` 顶部常量区，扩充后需重跑 `examples/example.md` 验证
- 兼容性：仅使用 Python 标准库，不引入需要编译的依赖

## 目录结构

```
reading-03-literature-translation/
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
