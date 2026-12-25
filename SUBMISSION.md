# 参赛说明：多步骤数据分析 Agent Skill

- 赛事：玻尔挑战赛北化分站第二期（截止 2026-12-27）
- 题目：多步骤数据分析 Agent（agent-6aefb2fd）
- GitHub 公开链接：见 GITHUB_URL.txt（第一行仓库 URL，第二行 SKILL.md）
- 一句话方法：一条确定性流水线（导入→清洗→统计→可视化→报告）+ 五阶段
  检查点 + 同源生成 + 机器校验，把「多步骤」做成可断点续跑、可回算、
  失败显式降级的工程链，而不是五段互不相认的散文。

## 好任务：它解决什么问题

多步骤分析最常见的翻车不在单步，而在步与步之间：清洗删了什么说不清、
统计用的表和图表画的表不是同一张、报告数字手抄错位、中途失败整单重来
或静默交半成品、没有分组列时硬凑显著性。本 Skill 把每一步的输入/输出/
哈希/计数都落盘成检查点，报告-表-图-result.json 同源生成并由独立校验器
交叉核对，任何一步失败都降级为带 limits 的 partial。

## 好作品：评分维度对照（实际40/增益25/创新15/可靠10/生态10 + GitHub 5）

| 维度 | 本包实现 |
|---|---|
| 实际效果 40 | 全链一次命令跑完：CSV/TSV/TXT/JSON/JSONL/XLSX/SQLite 导入剖析、R1–R6 可审计清洗、决策表选检验（Welch/MW/ANOVA/Kruskal）+效应量+95%CI+精确p、Holm 事后、相关+OLS、四面板 SVG+PNG、完整报告。合成三形状（Concrete 1030/Iris 150 bezdek 标签/Wine 178 SQLite）+ 13 个负例（空目录/坏数据/缺字段/xlsx/嵌套/小数逗号等）self-test 全过 |
| 使用增益 25 | 预算友好：64 请求/900 秒/16384 token 内只需跑 2 条命令；零依赖核心（纯标准库 SVG+PNG，无 matplotlib）；result.json 自动带齐 case_id+output_contract 全部字段；校验器一键判定 |
| 创新增益 15 | 检查点+源哈希续跑、失败分级降级（PNG→纯 Python 渲染、检验→描述统计、partial 必带 limits）、同源回算校验（p/效应量/行数交叉核对）、异常保留原始值清单 |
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
