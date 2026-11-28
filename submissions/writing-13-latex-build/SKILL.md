---
name: writing-13-latex-build
description: "Author and repair LaTeX projects: source structure and package order, math and theorem environments, wide tables and floats, citation and cross-reference resolution, template adaptation, and compile-error triage."
---

# 写作13｜LaTeX 写作与编译

诊断并修复 LaTeX 工程：结构、宏包顺序、公式、宽表、引用与交叉引用、模板适配与编译错误。

本 Skill 面向 `product-arena-07-865de7e4`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要编写或修复 LaTeX 稿件、迁入期刊模板、排查编译错误与警告时使用。

## 不适用场景

- 需要真正编译出 PDF：沙箱内的 TeX 发行版与本地不一定一致，本 Skill 只做静态审计并给出编译配方
- 材料里没有 `.tex`：会返回 `status=stuck` 并说明缺少源文件，不会凭 `.log` 猜测源码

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
| `master` / `documentclass` / `packages` | 主文件、文档类与选项、宏包及加载顺序 |
| `package_issues` | 加载顺序、互斥宏包、已废弃宏包 |
| `undefined_refs` / `duplicate_labels` / `unused_labels` | 交叉引用三类问题 |
| `citations` / `bib_entries` / `missing_bib_entries` | 引用键与 .bib 条目的对应关系 |
| `environments` / `unbalanced_environments` | 环境配对情况 |
| `floats` / `graphics` / `includes` | 浮动体、图片、子文件的存在性与风险 |
| `issues[]` | 全部问题，含 `severity`、`file`、`line`、`why`、`fix` |
| `patches[]` | 可机械施加的改稿，含 `safe_to_automate` |
| `build_recipe` | 编译命令、需要的轮次及理由、发行版假设 |
| `log` | 有 `.log` 时的诊断：`root_cause`（附 `l.N` 源行）、`cascade`、`emergency_stop` |

产出文件：`results/main.tex`（主文件逐字副本，可继续编辑）。
判定规则：静态审计与日志诊断分开报告；后续报错默认归入 `cascade`，提示先修根因；
不自动改写宏包顺序以外的内容。

## 调用方式

```bash
# 平台把本 Skill 安装到 /skills/weekly-skill；输入在 /input，输出写到 /app/output
python3 /skills/weekly-skill/src/reproduce.py
```

运行后必须实际产出 `/app/output/result.json`。不要复制 `examples/` 下的示意输出充当结果。

可选环境变量：

| 变量 | 作用 |
|---|---|
| `CASE_PATH` | 指定 `case.json` 路径 |
| `OUTPUT_DIR` | 指定输出目录（默认 `/app/output`） |
| `WORK_DIR` | 工作目录（默认 `/app/work`），回填译文等中间产物放这里 |
| `BUNDLE_ROOT` | trace 中产物路径的相对基准（默认当前目录） |
| `NO_TRACE` | 设为 `1` 跳过 trace 生成 |
| `SKILL_NAME` | 覆盖日志中的 Skill 名 |

## 自查方法

提交前按顺序核对，任一项不通过说明结果不完整：

1. `issues[*]` 是否区分 error / warning，且每条带 `file` 与 `line`
2. `patches[*]` 的 `before`/`after` 是否为可直接替换的片段
3. `build_recipe` 是否给出确切命令与编译遍数
4. `formulas`/`tables` 的 `line` 是否指向源文件真实行号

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

1. **源码结构审计**：检查主文件与子文件划分、导言区组织、宏包加载顺序，定位宏包冲突与重复定义。
2. **数学与定理**：检查多行公式对齐、编号与引用、上下标、单位正斜体、定理与证明环境的一致性。
3. **表格与浮动体**：处理宽表跨页、列宽与对齐、合并单元格、三线表样式，避免溢出裁切与靠缩放掩盖。
4. **引用解析**：解析 `\cite`/`\ref` 与 `.bib` 条目的对应关系，检查未定义引用、重复标签与多遍编译收敛。
5. **模板适配**：按期刊/会议/学位论文模板约束迁移稿件，列出必填项与版式合规缺口。
6. **编译诊断**：归类错误与警告，按严重度排序给出修复建议，记录 TeX 发行版、宏包与字体依赖。

## 创新点与适用边界

以下三点是相对「直接让通用 Agent 读文本」的实质改进。每条都注明机制、可观察证据，以及它在什么条件下失效——边界写清楚，比把能力说满更有用。

**日志归因分层**

- 机制：把首个阻断性错误与由它触发的级联错误分开，只把根因列为待修项，其余标记为 cascade
- 可观察证据：`log.root_cause` 与 `log.cascade` 分离，`blocking_issues` 只计根因
- 适用边界：日志被截断或使用了 `-halt-on-error` 时看不到级联，此时只报首个错误并声明范围

**定位到行的可回退补丁**

- 机制：每条发现都落到 `file:line` 并给出替换前后片段，机械性修改才标记 `safe_to_automate`
- 可观察证据：`patches` 可逐条应用；未应用时原文件逐字保留并在 `deliverable_note` 说明
- 适用边界：涉及宏包替换或模板改版的修改不自动应用，只作为建议

**结构化清点公式与表格**

- 机制：枚举数学环境与 tabular 家族，记录编号、标签、列数与是否可能溢出版心
- 可观察证据：`formulas[*].numbered`/`label` 与 `tables[*].wide_risk` 可直接核对
- 适用边界：自定义环境与宏展开后的表格无法静态判定，需编译后复核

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

- 编译是否成功取决于运行环境是否具备完整 TeX 发行版；缺失时给出静态诊断并标注未验证项。
- 不擅自改动作者的数学含义，只修正语法与版式问题。
- 不下载或安装宏包；只报告缺失依赖。

## 依赖与版本

Python 3.9+，仅标准库；不调用 LaTeX 编译器。`build_recipe` 中的命令供有 TeX 环境的机器执行。

平台镜像已声明提供 `pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`latex-compiler`、`office-renderer`、`scientific-python` 等工具；本 Skill 不假设其中任何一个存在，缺失时走降级路径并在输出中记录实际使用的后端。

## 维护与变更记录

- 版本：见文末「版本」一节；行为变更需在此登记一行
- 新增检查项时在 `run()` 里追加 issue 并保持 `kind/severity/file/line/message/fix` 六字段
- 数学环境名单在 `_MATH_ENVS`，新增环境需同时确认 `_formulas()` 的正则前缀
- 兼容性：仅使用 Python 标准库，不引入需要编译的依赖

## 目录结构

```
writing-13-latex-build/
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
