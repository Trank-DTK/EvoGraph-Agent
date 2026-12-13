# A2 / A3 · 知识演化与多跳推理联调

2026-12-13，Windows 本机 Nexent 草稿、DeepSeek Flash、独立 Neo4j 测试实例。所有设备、审核演练和规则均为 fixture 模拟数据。两个草稿分别绑定不同的 Neo4j 命名空间、令牌和工具。原始问题与回答留在本机，见[可共享调用摘要](trial-traces.json)。

| 草稿 | 图谱状态 | 实际平台调用及结果 |
|---|---|---|
| EvoGraph 知识演化提案（模拟） | 快照 2，本体 v1，7 条已发布关系 | 加载 knowledge-evolution，读取配置，调用 propose_ontology_update 一次。新增 D4 的提案处于 pending，尚无审核或发布记录。 |
| EvoGraph 三跳路径核验（模拟） | 快照 2，本体 v2，8 条已发布关系 | 在另一个命名空间中，已用离线模拟审批准备数据。调用 query_graph 一次，回查 P-07 → M → A → B。 |

**不能把这两次对话拼成一次人工批准并发布的记录。** 实际待审提案留给独立复核人员处理。离线测试另在全新数据域完成同一提案的待审、审核、受控发布、幂等重放、回查。真实业务授权仍须接入可信的组织身份与权限体系。

## 结果与证据

- D4 在表格第 2 行引入 CONDITIONAL_ALTERNATIVE，方向为 A 到 B，条件为 M、R2、dry。图谱提案已核对完整 proposal_id、领域、D4 证据、版本、待审状态和空回执。
- 根据独立给定的 dry 测试输入查图，D2 提供 3 个铭牌框，D3 提供 1 条 R2 配置，D4 提供 1 条替代关系。已核对三条边的关系编号和 5 个有效证据 ID。回答另引 1 条明确被排除的 R3 记录。未提供环境时为 pending，wet 时为 conflict，均无完整路径。
- 当前使用本体 v2。各边首次发布时的版本依次为 v1、v1、v2。回答提到原始发布版本不同，这不表示当前读取混用了多个快照。图谱查询不能代替独立的规范核验。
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

## 独立人工复核

仅用于隔离演练。审核人从提案草稿取得完整编号，在可信的集成机终端查看原文、图谱方向、适用条件及证据。通过 show 检查后才能选择 approve 或 reject 并记录理由。发布端从数据库读取审核凭据。review、publish 均不暴露给模型。此脚本以本机登录用户名区分操作人，仅用于测试，不能替代生产身份验证。

~~~powershell
$id = Read-Host '粘贴本机提案编号'
.\.venv\Scripts\python.exe -m scripts.trial_operator show $id
.\.venv\Scripts\python.exe -m scripts.trial_operator check $id
# 仅由审核人员在核对完毕后执行
$decision = Read-Host 'approve 或 reject'
$reason = Read-Host '实际复核依据'
.\.venv\Scripts\python.exe -m scripts.trial_operator $decision $id --reason $reason
~~~

只有在确认批准后，另一位已获授权的操作员才能用不同的登录账号在同一集成机上运行发布命令。核对旧关系 P-07 → M 和新路径是否均可查到。驳回时停止，不要尝试发布。

~~~powershell
$id = Read-Host '已批准的提案编号'
.\.venv\Scripts\python.exe -m scripts.trial_operator publish $id
.\.venv\Scripts\python.exe -m scripts.trial_operator check $id
~~~

命令 check 读取的是该提案所在的命名空间。8005 读取另一套固定的演示状态，不能拿来证明这次人工发布的结果。自动回归按照 [B1 测试配置](b1-neo4j.md#测试) 设置进程环境变量 B1_TEST_URI、B1_TEST_PASSWORD 等，执行 `python -m unittest discover -v`。本次连接独立测试库共通过 98 项。
