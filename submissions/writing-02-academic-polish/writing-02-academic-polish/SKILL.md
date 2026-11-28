---
name: writing-02-academic-polish
description: "Polish academic prose with minimal edits: grammar and syntax fixes, term consistency, register control, and explicit semantic-preservation checks that protect hedges, negation and causal claims."
---

# 写作02｜学术语言润色

对学术文本做最小编辑式润色，只改硬错误与一致性问题，守住限定强度与论断边界。

本 Skill 面向 `product-arena-02-7051d92d`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要对论文、摘要、基金申请书或审稿回复做语言润色，且不允许改变原意与论断强度时使用。

## 不适用场景

- 需要改变论证结构或补实验：润色不承担内容增删
- 目标期刊有硬性模板（字数、引用格式）时，应先满足模板再润色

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
| `revised_text` | 仅施加机械修正后的定稿文本 |
| `mechanical_changes` | 零宽字符、空格、标点、重复词等可逆的机械修改，逐条含 `before`/`after`/`offset` |
| `suggestions` | 需要作者判断的改写建议，含 `category`（overclaim/register/concision/long_sentence/run_on/passive_chain）、`why` |
| `terminology` | 术语一致性检查：同一概念的多种写法及出现位置 |
| `semantic_check` | 改写前后的语义快照对比：否定、断言强度、模糊语、数字、引用是否守恒 |
| `units` | 句子级切分，便于逐句对照 |

判定规则：机械修正可直接应用；语义层只给建议不改写，因为润色不得改变断言强度。
任一语义维度不守恒即写入 `uncertainty`。

## 调用方式

润色分两阶段：本 Skill 负责切分、术语统一、机械修正与语义守卫；句子级改写由
调用方（Agent 或作者）产出后回填，再由本 Skill 校验是否改坏事实与限定强度。

```bash
# 阶段一：切分 + 术语统一 + 排印修正，产出 /app/output/units.json 与 revised.md
python3 /skills/weekly-skill/src/reproduce.py

# 阶段二（由 Agent 完成）：对 units.json 中带 issues 的单元改写，写成
# {"u003": {"text": "改写后的句子", "reason": "修改理由"}, ...}
# 保存到 /app/work/edits.json

# 阶段三：合并、语义守卫、出修改清单
PHASE=finalize python3 /skills/weekly-skill/src/reproduce.py
```

交付物：`revised.md`（润色后完整文本）、`changes.md`（逐句原文—改文—类型—理由）、
`terminology.md`（术语表）。语义守卫会拒绝改动数字、引用编号或把限定语气加强的
改写，被拒绝项列在 `changes.md` 的「Suggestions (not applied)」中，不会静默采用。

环境变量：

| 变量 | 作用 |
|---|---|
| `CASE_PATH` | 指定 `case.json` 路径 |
| `OUTPUT_DIR` | 指定输出目录（默认 `/app/output`） |
| `PHASE` | 设为 `finalize` 时要求已回填改写 |
| `WORK_DIR` | 工作目录（默认 `/app/work`），`edits.json` 放这里 |
| `BUNDLE_ROOT` | trace 中产物路径的相对基准（默认当前目录） |
| `NO_TRACE` | 设为 `1` 跳过 trace 生成 |

## 自查方法

提交前按顺序核对，任一项不通过说明结果不完整：

1. 每条 `polish[*]` 是否带 `before`/`after` 与修改理由
2. `glossary` 中的术语在 `after` 里是否保持同一译名/拼写
3. 主张强度词（may/suggest/indicate）数量在修改前后是否守恒
4. `evidence[*]` 的 `quote` 是否能在原文定位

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

1. **硬错误检测**：主谓一致、时态与语态、冠词与介词、单复数、悬垂修饰、标点与超长句，逐句列出问题类型与修改建议。
2. **术语一致性**：抽取概念与缩写，检查同一概念的中英文写法、大小写、连字符与首次出现形式，输出不一致清单与统一方案。
3. **语域判定**：按文本类型（期刊论文／学位论文／申请书／审稿回复／摘要）选择语域基准，标记口语化、宣传化、绝对化表述。
4. **最小编辑**：以句为单位给出 `before / after / reason / risk`，未命中的句子保持原样，避免大面积同义替换。
5. **语义保全校验**：对限定词（may/suggest/indicate）、否定范围、因果与相关、条件句、量词逐项比对，任何强度变化单独列为高风险修改。

## 创新点与适用边界

以下三点是相对「直接让通用 Agent 读文本」的实质改进。每条都注明机制、可观察证据，以及它在什么条件下失效——边界写清楚，比把能力说满更有用。

**语义快照守恒**

- 机制：修改前后各取一次语义快照（主张强度词、否定、数量、引用），逐类比对，强度改变会被标出而不是静默通过
- 可观察证据：`verification` 列出四类元素的增减；`polish[*].risk` 标注可能改变主张的编辑
- 适用边界：快照基于词表与句法线索，无法识别领域内的等价表述（如 `enhance` 与 `improve` 的细微差别）

**可回退的最小编辑**

- 机制：以句为单位给出 `before`/`after`，不重写整段，便于逐条接受或拒绝
- 可观察证据：`polish` 条目数与改动句数一致，可逐条 diff
- 适用边界：跨句重组（合并短句、调整段落顺序）不在自动编辑范围内，只作为建议列出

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

- 不做内容增删：不补数据、不补引用、不改变结论。
- 不擅自把模糊表述改成确定表述，反之亦然。
- 非英语文本按其自身语法体系处理，不套用英文句法规则。

## 依赖与版本

Python 3.9+，仅标准库。

平台镜像已声明提供 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`latex-compiler`、`office-renderer`、`scientific-python` 等工具；本 Skill 不假设其中任何一个存在，缺失时走降级路径并在输出中记录实际使用的后端。

## 维护与变更记录

- 版本：见文末「版本」一节；行为变更需在此登记一行
- 强度词表在 `src/domain.py` 顶部，扩充后需回归 `examples/example.md`
- 若新增语言支持，需同时扩展 `_elements()` 的否定与数量识别规则
- 兼容性：仅使用 Python 标准库，不引入需要编译的依赖

## 目录结构

```
writing-02-academic-polish/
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
