---
name: latex-authoring-build
description: "Author and repair LaTeX projects: source structure and package order, math and theorem environments, wide tables and floats, citation and cross-reference resolution, template adaptation, and compile-error triage."
---

# 写作13｜LaTeX 写作与编译

诊断并修复 LaTeX 工程：结构、宏包顺序、公式、宽表、引用与交叉引用、模板适配与编译错误。

本 Skill 面向 `product-arena-07-865de7e4`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要编写或修复 LaTeX 稿件、迁入期刊模板、排查编译错误与警告时使用。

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
| `BUNDLE_ROOT` | trace 中产物路径的相对基准（默认当前目录） |
| `NO_TRACE` | 设为 `1` 跳过 trace 生成 |
| `SKILL_NAME` | 覆盖日志中的 Skill 名 |

## 核心方法

1. **源码结构审计**：检查主文件与子文件划分、导言区组织、宏包加载顺序，定位宏包冲突与重复定义。
2. **数学与定理**：检查多行公式对齐、编号与引用、上下标、单位正斜体、定理与证明环境的一致性。
3. **表格与浮动体**：处理宽表跨页、列宽与对齐、合并单元格、三线表样式，避免溢出裁切与靠缩放掩盖。
4. **引用解析**：解析 `\cite`/`\ref` 与 `.bib` 条目的对应关系，检查未定义引用、重复标签与多遍编译收敛。
5. **模板适配**：按期刊/会议/学位论文模板约束迁移稿件，列出必填项与版式合规缺口。
6. **编译诊断**：归类错误与警告，按严重度排序给出修复建议，记录 TeX 发行版、宏包与字体依赖。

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
