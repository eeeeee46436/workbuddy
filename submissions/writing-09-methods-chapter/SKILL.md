---
name: methods-experiments-writing
description: "Turn lab records into reproducible methods and experiments sections: ordered executable steps, parameter tables with provenance, dataset splits, baseline comparability, and a reproducibility checklist."
---

# 写作09｜方法与实验章节写作

把零散实验记录整理成可执行步骤、带来源的参数表与可复现清单，让方法章节真正可重跑。

本 Skill 面向 `product-arena-05-64faa4a2`，在平台提供的固定案例上运行，输出结构化、可回查的结果。

## 何时使用

需要把实验记录、配置文件或日志整理成方法/实验章节，或需要审查章节的可复现性时使用。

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
| `steps[]` | 可执行步骤：`action`、`text`、`condition`、`has_input`、`has_output`、`is_passive` |
| `parameters[]` | 参数：`name`、`value`、`unit`、`kind`（value/range/ratio）、`name_basis`、`context` |
| `reproducibility_checklist` | 12 项复现要素，每项含 `applicable`、`present`、`evidence`、`status` |
| `completeness` | 仅在**适用**项上计算的分值 |
| `conflicts` | 同名同单位但数值不同的参数对，附各自位置 |
| `missing_items` / `not_applicable_items` | 缺失项与不适用项分开列出 |

判定规则：动词按词干还原后匹配，被动语态（`was measured`）计入步骤；
参数名取数字前后的名词短语（优先后置名词，如 “4.5 W power”），不从固定窗口截取；
湿实验论文不会因为没有随机种子而被判为不完整——`random_seed`、`dataset_split`
等只在出现计算类信号时才计入分母。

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

1. **步骤序列化**：把记录拆成有序步骤，每步写清输入、操作、输出与判断条件，禁止把多步压成一句。
2. **实验设置分离**：训练／验证／测试流程分开描述，记录硬件、软件版本、运行环境、随机种子与重复次数，避免条件串台。
3. **参数溯源**：生成含名称、取值、单位、作用对象与来源（配置文件／日志／作者确认）的参数表，并与正文数值对齐。
4. **数据与划分**：说明数据集名称、版本、规模、预处理、划分比例与随机方式，以及各子集用途，避免版本含混。
5. **对照与基线**：写清基线对象及版本、是否同预算、评价指标与统计方式，使比较成为可比结论。
6. **复现清单**：输出代码版本、环境、命令、数据获取方式与失效场景，限制条件落到具体适用范围。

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

- 不编造缺失参数：记录中没有的取值标注为待补，不填默认值冒充实测。
- 不替作者判断方法优劣，只保证描述可执行、可核对。
- 跨语言章节保持术语与符号一致。

## 目录结构

```
writing-09-methods-chapter/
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
