# Multi-Step Data Analysis Agent Skill

玻尔挑战赛北化分站第二期「多步骤数据分析 Agent」(agent-6aefb2fd) 参赛 Skill 包。
一条确定性流水线串通 **导入 → 清洗 → 统计 → 可视化 → 报告**，全程同源可回算：
报告、表格、图表、result.json 的每个数字都由同一次运行从清洗表算出，不手抄。

## 快速开始

```bash
# 正式运行（Harbor 契约：/input/case.json + task.md + 数据文件 → /app/output/result.json）
python3 scripts/run_pipeline.py --input /input --output /app/output
python3 /app/output/validate_output.py --input /input --output /app/output

# 包自检：合成三形状全流程（Concrete 1030 / Iris 150 / Wine 178+SQLite）
python3 scripts/self_test.py
```

核心零依赖（Python 3 标准库）；SVG 与 PNG 均为纯标准库生成，无任何第三方依赖。每阶段写 checkpoint（源文件 SHA-256），
可断点续跑；阶段失败显式降级为 partial 并写明 limits，绝不静默装 ok。

## 产出（每案例）

report.md（溯源+哈希、清洗规则表、描述统计、主检验效应量/CI/精确 p、
Holm 校正事后比较、相关、回归、异常说明、解释边界、复现与检查点）·
cleaned.csv · anomaly_list.csv · cleaning_log.json · profile_before/after.json ·
stats_results.json · stats_table.md · figure.svg · figure.png · caption.md ·
run_pipeline.py · validate_output.py · result.json（case_id + output_contract 全部字段）

方法细节、决策表、硬规则见 [SKILL.md](SKILL.md)；参赛说明见 SUBMISSION.md。


## v2 防崩修复（attempt 181381 得 0 后）

v1 最可能失败点：main/run 无兜底——数据不在 /input 顶层、格式为 xlsx/txt、case.json 契约形状变化或任一阶段抛错都会无 result.json 直接 failed。v2：启动先写契约完整的占位 result.json；全程 try/except，任何异常仍产出 status=partial + limits + 最小真实工件，绝不无输出；递归探测 /input 全部数据文件并逐个尝试；契约字段多形状解析（fields/list/properties）；图表纯 SVG+纯标准库 PNG；SKILL.md 极简强指令第一步一条命令。
