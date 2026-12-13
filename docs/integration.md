# A 组联调记录

2026-12-13，Windows 本地集成机。基线为 origin/main 的 19a63e0。两次成功对话均由 Nexent 草稿调试接口发起，模型为 deepseek-flash。未发布智能体。这里记录本次实测标识，重跑时请求编号和运行编号会变化。

## #2 公开资料 N2

在「EvoGraph 公开资料核验」调试窗口提问。

> 请只调用一次 search_documents，传入 question 为 Columbia，asset_ids 为 ["N2"]，roles 为 ["observation"]。列出两个受损单元各自的编号、表格单元格、原报告页码及图号、完整 evidence_id 和资产版本。

- Nexent 返回 HTTP 200，运行编号 `debug-613cf2c5039449878089dd6d95f4fdf2`。工具调用一次，MCP 记录 `req-7275001bbf2a4ad5`，状态 ok。
- 对照 [units.csv](../examples/public/units.csv) 和 [公开快照](run/public.json) 逐项核对。两个完整编号均出现在最终回答中。原报告位置沿用 C 组快照，本次没有重新审阅 PDF。

| N2 版次 | 单元 | 单元格 | 原报告位置 | evidence_id |
|---|---|---|---|---|
| extract-1 | 10 | B2 | 第 17 页图 6 | `ev-2eb91e713bc77bd29a5d7bc4` |
| extract-1 | 12 | B3 | 第 17 页图 6 | `ev-dff5ecc9b24d0fd71474d34a` |

运行日志在本机 `logs/public.jsonl`，按时间、工具名、快照摘要与证据 ID 交叉核对。平台响应保存在本机 `logs/agent-<请求编号>.json`。两次集成记录通过单独测试时段内新增的工具事件关联，不代表生产环境并发请求已实现跨服务追踪。

## 本地 Markdown

另一个智能体「EvoGraph 船舶资料检索」仅用于已授权的 9 份本地文档。询问传统故障诊断法的别名，使用关键词“传统故障诊断法”，limit 为 1。回答与指南第 9 行一致，引用的编号和位置与 `logs/search.jsonl` 一致。运行编号 `debug-621e7ddd13364266bc01c9f8541f8dfc`。首次运行使用本地副本。后续按团队要求把这 9 份 Markdown 原样纳入私有仓库，全文日志仍仅保留在本机。

## 已验证的边界

- 未带令牌访问返回 HTTP 401。公开服务限制在获准快照，查询模拟资产 D4 返回 not_found。limit=0 返回带请求编号的 MCP 工具错误。
- Windows 通过 HTTP 调用 search_faultcase 找到公开案例。check_standard 在缺少适用前提时返回 pending 和 subchapter_j_applicable。两项只做了工具级复测。
- Neo4j 临时关系查询成功并回滚，复查残留节点为 0。全仓单元测试 37 项通过。

#1 已于 2026-12-13 由团队确认独立复跑完成。#2 已完成 [B1 单跳路径验证](a2-b1.md)，真实提案与受控发布待接入。#3 两条 Skill 的端到端演示和人工审核流程尚待联调。启动、测试与容器修复见 [Windows 说明](windows.md)。

## 后续联调

以上记录为首次接入时的结果。更新后的 47 项测试、两域 Skill 及图谱适配层进展见 [维修核验联调](review.md)。
