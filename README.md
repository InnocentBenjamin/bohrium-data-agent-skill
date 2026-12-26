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

核心零依赖（Python 3 标准库）；SVG 与 PNG 为同一 stats 字典生成的四面板图。每阶段写 checkpoint（源文件 SHA-256）；
manifest.json 对全部工件做 SHA-256 清单，reproduce.sh 一条命令复现+校验。阶段真失败才降级 partial 并写明 limits；
无分组列（如 Concrete）是完整的描述+相关+OLS 交付（analysis_mode=descriptive_correlation_ols，status=ok），绝不造假分组/显著性。

## 产出（每案例）

report.md（溯源+哈希、清洗规则表、描述统计、主检验/相关/OLS、效应量/CI/精确 p、
Holm 校正事后比较、异常说明、解释边界、复现与检查点）· cleaned.csv · anomaly_list.csv ·
cleaning_log.json · profile_before/after.json · stats_results.json · stats_table.md ·
stats_descriptives/primary/correlations/posthoc.csv · figure.svg · figure.png · caption.md ·
manifest.json（全工件 SHA-256）· reproduce.sh · run_pipeline.py · validate_output.py ·
result.json（case_id + output_contract 全部字段 + analysis_mode/quality_metrics/
deliverable_completeness/workflow_gain/runtime_metrics/non_fabrication_guards 等增益显性字段）

方法细节、决策表、硬规则见 [SKILL.md](SKILL.md)；参赛说明见 SUBMISSION.md。


## v2 防崩修复（attempt 181381 得 0 后）

v1 最可能失败点：main/run 无兜底——数据不在 /input 顶层、格式为 xlsx/txt、case.json 契约形状变化或任一阶段抛错都会无 result.json 直接 failed。v2：启动先写契约完整的占位 result.json；全程 try/except，任何异常仍产出 status=partial + limits + 最小真实工件，绝不无输出；递归探测 /input 全部数据文件并逐个尝试；契约字段多形状解析（fields/list/properties）；图表纯 SVG+纯标准库 PNG；SKILL.md 极简强指令第一步一条命令。

## v3 完整交付改版（v2 最佳 59.33，partial 多）

根因：v2 把 status=ok 与「有组间假设检验」绑死，Concrete 无分组列必 partial。
v3：ok = 五阶段工件齐全的完整交付，analysis_mode 区分 group_test /
descriptive_correlation_ols / descriptive_only；补统计表 CSV、manifest.json、
reproduce.sh、增益显性字段；SVG 补 OLS 线、PNG 升级同源四面板；ANOVA/Kruskal
效应量 bootstrap CI、Kruskal 事后改 Mann-Whitney+Holm；修小数值精度截断、
JSON 串列、Wine 整数 cultivar 误判、missing_cells 口径、output_files 契约类型等
隐蔽 bug；校验器同源核对升级为硬门槛（表/图/报告/manifest 哈希）。保留 v2
防崩兜底：异常仍契约完整 partial。评审由 agy 在包目录完成，按其 P0/P1 清单落地。

## v4 定点修复（v3 最佳 63 后，单一假设、只修 2 处）

假设：丢分不在缺工件，而在静默选错列 + 图文宣称不符（Antigravity 评审 +
实证复现）。(1) `pick_vars`：先选 group 并从 outcome 候选排除（杜绝
target==group 自比假效应量；整数标签列名为 `target` 按分组列处理），
outcome 按 task 意图选（结果名提示 → 动词宾语 → 最早非预测变量提及），
不再按 CSV 列序抢第一个被提及的数值列（"Predict strength from cement…"
旧版误选 cement）。(2) `figure.svg` 无分组时补齐与 PNG 同源的
|correlation| 排序面板（旧版为空框，与 SKILL/report 宣称矛盾），
caption.md 面板 c 文案随实际绘图条件化（旧版写 "by None"）。
不加新功能/文件；self_test 新增选列与图文回归断言。
