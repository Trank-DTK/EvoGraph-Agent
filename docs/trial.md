# A2 / A3 · 知识演化与多跳推理联调

2026-12-13，Windows 本机 Nexent 草稿、DeepSeek Flash、独立 Neo4j 测试实例。所有设备、审核演练和规则均为 fixture 模拟数据。两个草稿分别绑定不同的 Neo4j 命名空间、令牌和工具。原始问题与回答留在本机，见[可共享调用摘要](trial-traces.json)。

| 草稿 | 图谱状态 | 实际平台调用及结果 |
|---|---|---|
| EvoGraph 知识演化提案（模拟） | 快照 2，本体 v1，7 条已发布关系 | 加载 knowledge-evolution，读取配置，调用 propose_ontology_update 一次。首次对话创建 D4 提案时为 pending，后续状态见下方核对结果。 |
| EvoGraph 三跳路径核验（模拟） | 快照 2，本体 v2，8 条已发布关系 | 在另一个命名空间中，已用离线模拟审批准备数据。调用 query_graph 一次，回查 P-07 → M → A → B。 |

**不能把这两次对话拼成一次人工批准并发布的记录。** 集成机提案的审核和发布记录按原提案编号回查。离线测试另在全新数据域完成同一提案的待审、审核、受控发布、幂等重放、回查。真实业务授权仍须接入可信的组织身份与权限体系。

## 2026-12-13 两台机器的核对结果

**集成机 D4 已批准，尚未发布。** 09:57 北京时间的[只读核验摘要](run/a3-integration.json)列出四次原始 Nexent 调试编号。已核对公开核验、模拟工单、演化提案和独立读图的原始回执与 MCP 日志。本次没有重新调用模型，没有操作发布。原始回执复核和另一名成员重新运行整套平台流程需分开记录。

| 来源 | 本体及关系 | 核对结论 |
|---|---|---|
| [B 组独立复跑](run/Neo4j-trial-dc345d0.json)，新建提案 | pending，v1，7 条 | 新建于另一台电脑的空库，未读取集成机日志 |
| B 组另一隔离空间，同一模拟提案全流程 | pending → approved → applied，v1 到 v2，7 到 8 条 | 自动化测试身份，记录了未批准、同人发布和驳回后的拦截，以及发布重放 |
| 集成机 proposer | approved，v1，7 条 | 审核决定已记录，发布回执为空。dry、wet 和缺少环境均为 pending |
| 两台机器各自的 reader 对照 | simulation，v2，8 条 | dry 命中三跳，wet 冲突，缺少环境待补证。两边结果相同 |

B 组报告针对 [dc345d0](https://github.com/Trank-DTK/EvoGraph-Agent/tree/dc345d01d6ec1863537fa0697c0d15c3df876836)，报告自述 113 项测试全部通过。附件的 time 对应 JSON 记录时间，报告另列了首次连接时间。两份材料都明确为自动模拟。JSON 中 review_replay 记录了工具状态，没有 B 组原始证据列表或审计日志，相关字段只能按摘要比对。B 组机器缺少集成机私有回执，因此原报告的 handoff 保持 not_verified。集成机补查结果单独留存。

### 复核入口

在 Windows 仓库根目录按环境选择。第一条仅需 Python 3.11 和仓库文件，无需 Neo4j、账号或原始日志。它检查报告基线、快照摘要、来源方向、逐边证据、排除项、阶段状态和声明的测试统计，不执行数据库演练。

~~~powershell
python -m scripts.check_trial_replay
~~~

第二条在保留原始回执及 17687 测试库的集成机运行，调用现有的只读查询和回执检查。两条命令均不计费。

~~~powershell
.\.venv\Scripts\python.exe -m scripts.check_trial_replay --integration
~~~

默认结果中的 integration 为 null，表示没有查集成机。加参数后，只有 integration.publication_verified 为 true 才说明同一提案的发布回执、图谱版本和 D4 新关系均已核验。simulation_matches 为 true 仅表示 B 组汇总字段与预期一致。

### C3 可用证据

[铭牌图](../examples/fixture/plate-07.png)可见 P-07、M、R2。[OCR 原始结果](../examples/fixture/plate-07.ocr.json)中 P-e7 和小写 m 需按原图校正。[配置表](../examples/fixture/D3.csv)第 2 行给出 R2 的原件 A，第 3 行 R3 排除。[替代表](../examples/fixture/D4.csv)第 2 行给出 A → B，要求型号 M、R2、dry。三跳路径采用 5 个证据编号，另有 1 个排除项。该数据是虚构案例，不能作为真实设备适用性或维修效果指标。

后续由另一名授权操作员在集成机执行[受控发布](#独立人工复核)。完成后再次运行带 --integration 的命令，将新摘要另存并保留批准阶段记录。不要在已批准的提案上重复执行待审用例，也不要提交原始日志、用户名或完整提案编号。

## 结果与证据

- D4 在表格第 2 行引入 CONDITIONAL_ALTERNATIVE，方向为 A 到 B，条件为 M、R2、dry。图谱提案已核对完整 proposal_id、领域、D4 证据、版本、首次对话时的待审状态和空回执。
- 根据独立给定的 dry 测试输入查图，D2 提供 3 个铭牌框，D3 提供 1 条 R2 配置，D4 提供 1 条替代关系。已核对三条边的关系编号和 5 个有效证据 ID。回答另引 1 条明确被排除的 R3 记录。未提供环境时为 pending，wet 时为 conflict，均无完整路径。
- 读图对照使用本体 v2。各边首次发布时的版本依次为 v1、v1、v2。回答提到原始发布版本不同，这不表示当前读取混用了多个快照。图谱查询不能代替独立的规范核验。
- 首次回执脚本将 Skill 配置读取视为额外工具操作，且没有区分排除项。修正后已使用相同的两次平台记录回查 Neo4j。核验程序拒绝多次提案、无来源的引用及未标明排除的 R3 证据。

## Windows 复跑

按 [Windows 环境](windows.md) 与 [隔离库说明](a2-b1.md) 配置 Python 3.11 和独立的 127.0.0.1:17687 测试实例。在根目录 .env 中设置 B1_TEST_PASSWORD、MCP_TRIAL_PROPOSER_TOKEN、MCP_TRIAL_READER_TOKEN。令牌应使用独立的随机值，至少 32 个 ASCII 字符。不要复用模型或数据库密钥。

首次准备模拟数据。脚本仅在新生成的随机测试命名空间内模拟审批。后续执行读取本地 build/fixture-services.json，复用已有状态，避免改写人工决定。切换测试实例前请保留旧的状态文件和测试数据。

~~~powershell
.\.venv\Scripts\python.exe -m scripts.prepare_trial --simulate
# 分别在两个 PowerShell 窗口运行
pwsh -File scripts/start_trial.ps1 -Role proposer
pwsh -File scripts/start_trial.ps1 -Role reader
~~~

在本机 Nexent 创建两个私有 MCP 服务，使用脚本输出的 WSL 网卡地址，鉴权填 Bearer 和对应令牌，中间留空格。配置后刷新工具。

| 服务名 | 端口 | 模型可调用 |
|---|---|---|
| evograph-trial-proposer | 8004 | propose_ontology_update |
| evograph-trial-reader | 8005 | query_graph |

以下命令会创建或复用草稿。省略 --run 时仅配置。添加该参数每条命令发起一次计费对话。保持同一资料域的测试窗口独占。若提案已有审核决定，本次待审断言应失败，应通过独立命名空间重新演练。

~~~powershell
.\.venv\Scripts\python.exe -m scripts.run_trial proposer --run
.\.venv\Scripts\python.exe -m scripts.run_trial reader --run
~~~

## A3 复核与 C3 交接

在集成机仓库根目录运行以下命令。默认按 [维修核验记录](review-traces.json) 和 [提案及读图记录](trial-traces.json) 中的编号定位四份原始回执。仅需本机 logs、build/fixture-services.json 和 17687 测试库，命令不会调用模型、写入图谱或代替人工审核。

~~~powershell
.\.venv\Scripts\python.exe -m scripts.check_handoff
~~~

核对输出中的 review、trials 与本机 Nexent 回答。维修核验原始回答位于 `logs/agent-<首个 request_id>.json`，另两份位于 `logs/trial-<run_id>.json`。脚本比对工具顺序、请求编号、日志、快照和证据，再直接查询两个图谱。dry、wet、missing 是三次图谱回查，只有 dry 有对应读图草稿对话。命令成功表示记录一致，待审或驳回也可能一致。

| 检查项 | 原文定位 | 核对内容 |
|---|---|---|
| 公开资料 | [S1 快照](run/public.json) 中的 111.30-15(a)、(b) | 适用前提缺失，定向补检一次，仍无命中后转人工 |
| 模拟工单 | [D1](../examples/fixture/D1.md) | H-01 与 P-01 属于同一历史记录 |
| 模拟三跳 | [D2 铭牌](../examples/fixture/plate-07.png)、[识别框](../examples/fixture/plate-07.ocr.json)、[D3](../examples/fixture/D3.csv) 第 2 行 | P-07、M、R2 与原件 A 相符，第 3 行 R3 应排除 |
| 模拟提案 | [D4](../examples/fixture/D4.csv) 第 2 行 | 方向 A → B，仅适用于 M、R2 和 dry |

只用 `proposer` 判断本次提案的进度。`separate_simulation` 是独立的 v2 模拟对照。下表按 dry、wet、missing 排列查询结果。

| proposer.state | 本体与已发布关系 | 回查结果 | 下一步 |
|---|---|---|---|
| pending | v1，7 条 | 全为 pending | 独立审核人核对原文并记录决定 |
| rejected | v1，7 条 | 全为 pending | 停止发布，查阅驳回理由 |
| approved | v1，7 条 | 全为 pending | 另一名授权操作员确认后发布 |
| applied | v2，8 条 | ok、conflict、pending | 核对原关系、审核记录与新边的发布回执 |

**独立复跑**　仅复制仓库无法读取集成机日志。需要新记录时，先按[维修核验](review.md)和上方 Windows 复跑步骤各运行两条草稿对话，涉及模型计费。提案复跑应在待审阶段进行。记录两个维修核验结果中各自的首个 request_id，以及提案、读图脚本输出的 debug 编号。使用下列命令明确选择新记录，审核和发布后仍使用同一组编号。

~~~powershell
$ids = @(
    (Read-Host '公开核验 req 编号')
    (Read-Host '模拟核验 req 编号')
    (Read-Host '提案 debug 编号')
    (Read-Host '读图 debug 编号')
)
.\.venv\Scripts\python.exe -m scripts.check_handoff --runs @ids
~~~

将输出摘要、执行时间、代码提交号、复跑人员和原文核对结果交给 C3。保留待审与审核后两次摘要。独立复跑人员需另行确认对话含义和原文是否一致。不要提交原始日志、完整提案编号、账号信息或密钥。缺少日志、出现重复回执或快照不符时，先查清差异，不能据此记录验收通过。

## 独立人工复核

仅用于隔离演练。审核人从提案草稿取得完整编号，在可信的集成机终端查看原文、图谱方向、适用条件及证据。通过 show 检查后才能选择 approve 或 reject 并记录理由。发布端从数据库读取审核凭据。review、publish 均不暴露给模型。此脚本以本机登录用户名区分操作人，仅用于测试，不能替代生产身份验证。

~~~powershell
# 核对默认记录。使用新记录时在末尾追加 --runs @ids
$id = & .\.venv\Scripts\python.exe -m scripts.check_handoff --proposal-id
if ($LASTEXITCODE -ne 0 -or $id -notmatch '^[a-f0-9]{64}$') { throw '核对失败，停止操作' }
.\.venv\Scripts\python.exe -m scripts.trial_operator show $id
.\.venv\Scripts\python.exe -m scripts.trial_operator check $id
# 仅由审核人员在核对完毕后执行
$decision = Read-Host 'approve 或 reject'
$reason = Read-Host '实际复核依据'
.\.venv\Scripts\python.exe -m scripts.trial_operator $decision $id --reason $reason
~~~

只有在确认批准后，另一位已获授权的操作员才能用不同的登录账号在同一集成机上运行发布命令。核对旧关系 P-07 → M 和新路径是否均可查到。驳回时停止，不要尝试发布。

~~~powershell
# 发布人员用同一组回执查回提案，避免从另一台电脑复制编号
$id = & .\.venv\Scripts\python.exe -m scripts.check_handoff --proposal-id
if ($LASTEXITCODE -ne 0 -or $id -notmatch '^[a-f0-9]{64}$') { throw '核对失败，停止操作' }
.\.venv\Scripts\python.exe -m scripts.trial_operator publish $id
if ($LASTEXITCODE -ne 0) { throw '发布未确认，先核对回执' }
.\.venv\Scripts\python.exe -m scripts.trial_operator check $id
~~~

命令 check 读取的是该提案所在的命名空间。8005 读取另一套固定的演示状态，不能拿来证明这次人工发布的结果。自动回归按照 [B1 测试配置](b1-neo4j.md#测试) 设置进程环境变量 B1_TEST_URI、B1_TEST_PASSWORD 等，执行 `python -m unittest discover -v`。本分支基于 dc345d0 的 113 项测试新增 3 项核验测试，连接独立测试库共通过 116 项。
