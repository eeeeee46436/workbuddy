---
name: academic-language-polish
description: "Polish academic prose with minimal edits: grammar and syntax fixes, term consistency, register control, and explicit semantic-preservation checks that protect hedges, negation and causal claims."
---

# 写作02｜学术语言润色

对学术文本做最小编辑式润色，只改硬错误与一致性问题，守住限定强度与论断边界。

本 Skill 面向 `product-arena-02-7051d92d`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要对论文、摘要、基金申请书或审稿回复做语言润色，且不允许改变原意与论断强度时使用。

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

1. **硬错误检测**：主谓一致、时态与语态、冠词与介词、单复数、悬垂修饰、标点与超长句，逐句列出问题类型与修改建议。
2. **术语一致性**：抽取概念与缩写，检查同一概念的中英文写法、大小写、连字符与首次出现形式，输出不一致清单与统一方案。
3. **语域判定**：按文本类型（期刊论文／学位论文／申请书／审稿回复／摘要）选择语域基准，标记口语化、宣传化、绝对化表述。
4. **最小编辑**：以句为单位给出 `before / after / reason / risk`，未命中的句子保持原样，避免大面积同义替换。
5. **语义保全校验**：对限定词（may/suggest/indicate）、否定范围、因果与相关、条件句、量词逐项比对，任何强度变化单独列为高风险修改。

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
