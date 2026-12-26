# 参赛说明：多步骤数据分析 Agent Skill

- 赛事：玻尔挑战赛北化分站第二期（截止 2026-12-27）
- 题目：多步骤数据分析 Agent（agent-6aefb2fd）
- GitHub 公开链接：见 GITHUB_URL.txt（第一行仓库 URL，第二行 SKILL.md）
- 一句话方法：一条确定性流水线（导入→清洗→统计→可视化→报告）+ 五阶段
  检查点 + 同源生成 + 哈希 manifest + 机器校验，把「多步骤」做成可复现、可回算、
  完整交付（status=ok）且失败显式降级的工程链，而不是五段互不相认的散文。

## 好任务：它解决什么问题

多步骤分析最常见的翻车不在单步，而在步与步之间：清洗删了什么说不清、
统计用的表和图表画的表不是同一张、报告数字手抄错位、中途失败整单重来
或静默交半成品、没有分组列时硬凑显著性。本 Skill 把每一步的输入/输出/
哈希/计数都落盘成检查点，报告-表-图-result.json 同源生成并由独立校验器
交叉核对，任何一步失败都降级为带 limits 的 partial。

## 好作品：评分维度对照（实际40/增益25/创新15/可靠10/生态10 + GitHub 5）

| 维度 | 本包实现 |
|---|---|
| 实际效果 40 | 全链一次命令跑完且三形状均 status=ok：CSV/TSV/TXT/JSON/JSONL/XLSX/SQLite 导入剖析、R1–R6 可审计清洗、决策表选检验（Welch/MW/ANOVA/Kruskal）+效应量+95%CI（eta²/epsilon² bootstrap）+精确p、分支匹配 Holm 事后、相关+OLS、四面板同源 SVG+PNG、统计表 CSV、完整报告。Concrete 无分组=描述+相关+OLS 完整交付（不造假分组）；Wine 整数 cultivar 正确识别。合成三形状 + 16 个负例 self-test 全过 |
| 使用增益 25 | 预算友好：只需跑 2 条命令；零依赖核心（纯标准库 SVG+PNG）；result.json 带齐契约字段 + 增益显性字段（analysis_mode/quality_metrics/deliverable_completeness/workflow_gain/runtime_metrics/non_fabrication_guards，全部实测同源、无虚构省时话术）；manifest+reproduce.sh 一键复现；校验器一键判定 |
| 创新增益 15 | 检查点+源哈希、全工件 SHA-256 manifest、失败分级降级（partial 必带 limits）、同源回算硬校验（表 CSV/图/报告/result/manifest 哈希交叉核对）、异常保留原始值清单、analysis_mode 诚实区分完整交付类型 |
| 可靠体验 10 | 不编造数字/单位/n/显著性；不插补、不删异常值；方法先于 p 声明并记录被拒备选；多重比较必校正；status 三态明确 |
| 生态贡献 10 | MIT 开源、README/SKILL/示例/自检齐全，脚本可独立复用为清洗/统计/绘图工具链 |
| GitHub 5 | GITHUB_URL.txt 指向公开仓库（建仓推送后成立） |

## 复用与验证

清洗规则、统计决策表、绘图面板设计复用并改编自本队已验证的清洗/统计/
可视化三题打法，合并为单文件流水线以适配多步骤题的预算与契约。
验证：`python3 scripts/self_test.py`（三形状全流程+校验器断言）、
`python3 scripts/validate_output.py --input <in> --output <out>`。


## v2 防崩修复（attempt 181381 得 0 后）

v1 最可能失败点：main/run 无兜底——数据不在 /input 顶层、格式为 xlsx/txt、case.json 契约形状变化或任一阶段抛错都会无 result.json 直接 failed。v2：启动先写契约完整的占位 result.json；全程 try/except，任何异常仍产出 status=partial + limits + 最小真实工件，绝不无输出；递归探测 /input 全部数据文件并逐个尝试；契约字段多形状解析（fields/list/properties）；图表纯 SVG+纯标准库 PNG；SKILL.md 极简强指令第一步一条命令。

## v3 改版要点

agy 包目录评审后按 P0/P1 落地：status 与组间检验解耦（Concrete 合法 ok）、
五阶段工件补齐（统计 CSV/manifest/reproduce.sh）、增益显性字段、图文同源
（SVG OLS 线 + PNG 四面板）、统计补强（bootstrap CI、MW 事后、精确卡方 p）、
隐蔽 bug 修复（精度/串列/整数分组/missing 口径/契约类型）、校验器硬门槛。
保留 v2 防崩兜底。文件数与 GITHUB_URL 不变。

v5 定点修（最佳67后）：成功交付删除启动 emergency 占位 checkpoint（不再残留
partial 字样文件）；files/manifest 路径统一 POSIX 分隔符（Windows 自检断言修复）。
其余不动，文件数与 GITHUB_URL 不变。
