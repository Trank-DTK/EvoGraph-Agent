# C3 交接核验与本轮复跑记录

对应 #3 和 #9。手册复跑基线为 [758a7a4](https://github.com/Trank-DTK/EvoGraph-Agent/tree/758a7a4d22ad38d3f0f1a960f168f77b71490f0c)，本工具从主线 5263099 增量开发，独立于 PR #24。只读仓库归档和人工指定的四个脱敏文件。无需 Nexent 账号、模型、Neo4j、原始日志或密钥。

## 2026-12-13 本轮结果

| 指标 | 公开摘录 | 虚构样例 |
|---|---:|---:|
| 活动资产 | 4 | 7 |
| 证据记录 | 6 | 17 |
| 案例通过 / 总数 | 4 / 4 | 6 / 6 |
| 有证据支持的预设断言 / 总数 | 5 / 5 | 11 / 11 |

本次重建的指标与 [metrics.json](run/metrics.json) 一致。统计范围为固定离线样例，详见 [案例生成逻辑](../evidence/demo.py)。Python 3.8.9 和 3.12.9 各通过同一套 134 项 C 组离线及接口测试，其中 35 项覆盖 C3 核验。两轮结果不能相加，也不能计为新平台对话。

- [集成机历史摘要](run/a3-integration.json) 于北京时间 09:57:13 记录原提案为 approved、v1、7 条，publication_verified 为 false，三种环境条件均 pending。未取得之后的现场发布实测回执。
- [独立模拟报告](run/Neo4j-trial-dc345d0.json) 只用于对照。读图模拟域为 v2、8 条，dry、wet、缺环境分别为 ok、conflict、pending。不能据此登记原提案已发布，也不能代替手册 B 的新对话。
- [原维修轨迹](review-traces.json) 和 [提案与读图轨迹](trial-traces.json) 作为编号与证据基线。尚未收到四份新摘要，现场执行人、分人发布、对话原文、服务恢复和配置清理均待现场确认。没有进行计费复跑或发布操作。

## B 组本机 Neo4j 与 MCP 补充核验

单独读取基线 758a7a4 的 B 组本机摘要，也可与 --receipts 同用。原始输入保存在队内，不随代码提交。

~~~powershell
python -X utf8 -m scripts.c3_handoff --local-b D:\handoff\A3-Neo4j-758a7a4.json --out build/c3-b-local
python -X utf8 -m unittest tests.test_c3_handoff tests.test_c3_local
~~~

| 检查项 | 2026-12-13 B 组实测摘要与 C3 对照 |
|---|---|
| 基线 | 公开与模拟快照摘要一致。B 组报告 190 项通过，单独计数 |
| 工具 | 6 个独立请求，覆盖条款、补检、工单、文档、提案、读图。逐次核对状态和证据集合 |
| 路径 | 三条边对照 b3-graph.json，5 条有效证据。R3 单独排除 |
| 空间 | 新提案 pending，v1、7 条。独立读图 simulation，v2、8 条。第三空间的自动化发布只作模拟 |
| 平台 | 0 次新对话。原提案发布状态未知，四份正式回执仍待补 |

只提供本机 JSON 时退出码仍为 2。report.json 的 local_b 单列文件摘要与统计，不复制请求编号、路径或未知输入字段。平台与本机复用请求编号时拒绝通过。工具核对脱敏记录的一致性，无法据此鉴定执行者身份或还原现场日志。该校验针对本次固定基线，不接受其他测试规模或版本作为同一批次。

## 维修 Skill 版本核对

按 [758a7a4 的两域轨迹](https://github.com/Trank-DTK/EvoGraph-Agent/blob/758a7a4d22ad38d3f0f1a960f168f77b71490f0c/docs/review-traces.json) 逐字核对完整名称。公开域仅接受 `maintenance-review-public-0d3c43f2`，模拟域仅接受 `maintenance-review-fixture-2ddb8771`。同域不同后缀也会失败。此约束同时覆盖归档、B-replay 的 review 和 B 本机摘要的 local_skill_packages。版本不符时退出码为 1，不生成输出目录。若团队更新了模板或配置，应核准新基线并重新采集，不能改写回执中的名称。

## Windows 操作

在仓库或离线包根目录执行，使用新的输出目录，保留受校验 JSON 文件的原始字节和换行。

~~~powershell
python -X utf8 -m unittest tests.test_c3_handoff -v
python -X utf8 -m scripts.c3_handoff --out build/c3-archive
~~~

没有现场摘要时，第二条命令仍生成底稿，退出码为 2。收到文件后可以一次导入一个或多个目录。每个文件只能出现一次。

~~~powershell
python -X utf8 -m scripts.c3_handoff --receipts D:\handoff\A --receipts D:\handoff\B --out build/c3-check-01
~~~

| 文件 | 检查规则 |
|---|---|
| A-before.json | 只接受四个原调试编号对应的 approved 或 applied。到场时已发布则单独注明复查 |
| A-after.json | 要求相同原编号、applied、publication_verified 为布尔真、v2 和 8 条关系，三种环境结果一致 |
| A-handoff.json | 原回执与默认归档核对，核对 proposer 已生效及独立对照的状态 |
| B-replay.json | 新的四个调试编号、全部请求编号均不得与原记录重合。两个维修域、Skill、快照、步骤和证据匹配。新提案停在 pending，另一读图空间为 simulation |

退出码 0 仅表示四份摘要相互一致，仍需人工核对。1 表示输入或归档检查失败，不可登记通过。2 表示已生成待补底稿。无论输入是否齐全，均不得用对照图替代原提案，或将三次图谱回查算成三条平台对话。

### 防止历史记录混入本轮结果

- A-before、A-after 使用 [原始命令](../scripts/check_trial_replay.py) 的直接输出。归档另有 checked_at 字段，直接改名会被拒绝。缺件时保留待补状态。文件内容不能证明采集时间，仍需执行人确认。
- 关系数和证据数必须是 JSON 整数，校验标记必须是布尔值。B 的 evidence_ids 必须是字符串数组，未命中时填空数组。空字符串和以证据编号为键的对象均不通过。
- 对照表的两行 B 结果取自本轮 B-replay.json 校验后的 proposer 与 separate_simulation。未收到时两行都显示待补。报告中 replay_graphs 与历史对照 historical_control 分开保存。
- 可用 `python -X utf8 -m unittest tests.test_c3_handoff.C3Tests.test_cli_missing_complete_invalid -v` 检查缺件、合成齐件和归档误用三种情况。测试在临时目录运行，不会写入现场交接目录。

## C3 原文与证据定位

| 来源 | 核对要点 |
|---|---|
| [S1](../examples/public/clauses.json) | 111.30-15(a)、(b)。原轨迹缺 subchapter_j_applicable，补检一次未命中。人工确认原回答有转介说明 |
| [D1](../examples/fixture/D1.md) | H-01、P-01、温升告警同属一条历史工单，只作线索 |
| [D2 原图](../examples/fixture/plate-07.png) 及 [OCR](../examples/fixture/plate-07.ocr.json) | 原图设备号 P-07，初读 P-e7，另有型号 M、修订版 R2。按字段匹配三个证据框 |
| [D3](../examples/fixture/D3.csv) | 第 2 行 M、R2、A 有效，第 3 行 R3 排除 |
| [D4](../examples/fixture/D4.csv) | 第 2 行 A → B，限定 M、R2、dry。环境必须由独立输入给出 |

路径 P-07 → M → A → B 含五条有效引用。R3 不计入。三条边首次发布版本依次为 v1、v1、v2。只有 dry 对应读图对话。

## 交接

- receipt.md 是手册 C 节核对底稿，附四个 B 编号栏、现场签核和未完成项。现场人员按实际操作补充，不可照抄预期。
- comparison.html 是离线对照页，分开展示历史与本轮状态。
- report.json 保存限定字段、输入文件 SHA-256、基线标识和证据 ID。文件摘要用于定位同一份资料，无法鉴别执行人或验证签名。

真实回执及其编号只经队内受控渠道交给 A 组、C3。不要将现场文件及生成报告提交到公共仓库，不要外发完整目录。对话含义、原始日志、P-07 → M 保留情况及人员授权仍由集成机执行者按 [A3 流程](trial.md) 确认。
