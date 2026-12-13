# A 组联调进度 · 2026-12-13

基线 `19a63e0`。本地开发分支 `feat/a-mcp`。平台使用 Nexent 草稿调试模式，未发布智能体。C 组可以使用[脱敏轨迹](review-traces.json)核对展示材料。轨迹只包含本次验收用例的核验摘要，不含原始回答、凭据或用户资料。

| Issue | 本机可验证 | 仍待完成 |
|---|---|---|
| [#1](https://github.com/Trank-DTK/EvoGraph-Agent/issues/1) | Windows 环境、模型工具调用、容器访问 MCP、Neo4j 临时查询与事务回滚 | 团队已确认独立复跑完成，#1 已验收 |
| [#2](https://github.com/Trank-DTK/EvoGraph-Agent/issues/2) | 三个 C 组工具，N2 单元格与证据，B1 已发布单跳路径和证据回查 | [B2 提案、模拟受控发布、B3 三跳已验](trial.md)，待团队验收 |
| [#3](https://github.com/Trank-DTK/EvoGraph-Agent/issues/3) | 维修核验 Skill 已按公开、模拟两域分别部署，完成缺证和历史卡调试 | [知识演化 Skill 已部署](trial.md)，本机提案已批准，待另一名授权人员发布、回查及团队复跑确认 |

## 1. 已验收的对话

在 [本机 Nexent](http://localhost:3000) 的智能体开发中，按名称选择以下草稿。原有「EvoGraph 公开资料核验」及「EvoGraph 船舶资料检索」保留。新建的两个草稿均使用 deepseek-flash。它们共享同一份 C 组维修核验流程，绑定不同的配置和资料。

| 草稿 | 实测问题 | 结果 |
|---|---|---|
| EvoGraph 维修核验 · 公开资料 0d3c43f2 | 请核验公开快照中 46 CFR（2024-10-01）关于 SwitchboardBreaker 的 nameplate 资料。我没有提供适用前提，现有资料足够判断吗？请写出缺失字段、证据编号及补检结果。 | 加载 Skill，check_standard 返回 pending。search_documents 仅补检一次，实际传入 missing_fields 为 subchapter_j_applicable，返回 not_found。回答引用两条 S1 证据，列明缺口并要求人工复核。 |
| EvoGraph 维修核验 · 模拟案例 2ddb8771 | 这是模拟测试。请查模拟历史工单 H-01 中，设备 P-01 温升告警的历史记录，给出工单来源和证据编号。只问历史，不判断适配。 | 加载 Skill，search_faultcase 和 search_documents 均命中 D1，回答引用工单 H-01 的证据并标明模拟用途。 |

此次实际核验的是工具选择、证据引用和缺证处理。补检次数由提示词约束并由脚本事后断言。模型输出可能波动，当前没有在平台全局强制截断重试。文字与证据 ID 比对无法替代人工核实。尚未将模拟资料作为实际业务效果统计。

## 2. Windows 复跑

先按 [Windows 环境说明](windows.md) 启动平台并配置对话模型。命令从仓库根目录执行。确认 `.env` 中三个 MCP 令牌互异。已启动的服务不要重复启动。服务绑定脚本输出的 WSL 虚拟网卡地址。

| 域 | 启动命令 | 私有 MCP 名称 | 端口和令牌 | 活动资料 |
|---|---|---|---|---|
| public | `pwsh -File scripts/start_public.ps1` | evograph-public | 8001，MCP_PUBLIC_TOKEN | N1、N2、N3、S1 |
| fixture | `pwsh -File scripts/start_fixture.ps1` | evograph-fixture | 8002，MCP_FIXTURE_TOKEN | D1、D2、D2-08、D2-09、D3、D4、D5 |

Nexent 中分别设置地址 `http://<WSL 虚拟网卡 IPv4>:<端口>/mcp`，私有鉴权字段填 Bearer 和对应令牌，中间留一个空格。刷新后各自应有 search_documents、search_faultcase、check_standard。不能将两个同名工具挂在同一个智能体。8000 端口保留给本地 Markdown，两个新流程均不读取该目录。

~~~powershell
# 仅本机验证，不使用模型。需要安装 requirements.txt
.\.venv\Scripts\python.exe -m unittest discover
# 在本次集成机校验已有回执
.\.venv\Scripts\python.exe -m scripts.check_review public req-03f76f7dd88c444e
.\.venv\Scripts\python.exe -m scripts.check_review fixture req-6219f81326c748ce
# 在新环境部署或核对绑定。交互输入本机 Nexent 账号和密码
.\.venv\Scripts\python.exe -m scripts.deploy_review public
.\.venv\Scripts\python.exe -m scripts.deploy_review fixture
# 各发起一次真实对话，产生模型费用。一次只复跑一个案例
.\.venv\Scripts\python.exe -m scripts.run_review public
.\.venv\Scripts\python.exe -m scripts.run_review fixture
~~~

脚本按模型显示名选取已连通的模型，默认来自 CHAT_MODEL，可使用 --model 指定。生成包仅含 SKILL.md 与 config.json，内容摘要用于区别版本，重复执行复用同版本草稿并核对绑定。公开域关系为 HAS_HISTORY、HAS_UNIT。模拟域使用 HAS_MODEL、CONFIGURED_WITH、CONDITIONAL_ALTERNATIVE 和 TEST-01/T1。关系为查询范围，不能据此认定边已发布。

复跑脚本按独占测试时段关联 Nexent 工具事件和本机新增日志。若同时有人使用同一域，记录可能无法唯一关联，应重新在空闲时段核验。离线脚本从 logs 读取回执和工具日志，核对快照 SHA-256、活动版次、证据集合、工具调用与必要文字。直接复制仓库到其他电脑没有本机日志，应先复跑真实对话。单元测试不需要凭据。

## 3. B 组联调入口

[图谱适配器](../mcp_server/graph.py) 实现[三组接口约定](planning/interfaces.md#4-a-与-b-的工具接口)中的 MCP 边界。[测试](../tests/test_graph_boundary.py) 使用 AsyncMock 模拟业务返回。另有独立的 [B1 单跳查询草稿](a2-b1.md)，使用真实 Neo4j 与模拟基线审核。普通智能体不开放审批工具。

- 服务端用 create_graph_apps 注入固定域的快照字节、异步 Backend 实现、角色对应的独立服务身份与令牌，以及审计路径。仅创建传入的角色，每个应用只暴露一个工具。Context 包含服务身份、角色、域、快照摘要和请求编号。跨域也需使用独立凭据。
- reader 只读 query_graph，关系必须属于本域，最多 3 跳。paths 为有序边数组的数组。每条边需显式返回 status 为 published，ontology_version 与路径版本相同。边中条件和匹配值使用对象。成功路径必须可回查已核对的同域活动证据。B3 已提供[只读后端 GraphReader](b3-graphrag.md)，已通过 [Nexent 模拟对话](trial.md)。
- proposer 只允许向 propose_ontology_update 提交当前快照中的资产和基础版次。publisher 仅用于独立受控发布端。apply_ontology_update 接受提案、基础版次和已有审批记录的标识。普通智能体没有发布凭据。
- 真实权限、审核人、审批状态、版本锁、幂等和事务一致性由 B 组后端验证。后端须独立核实传入条件、发布状态与授权范围。传输层不会自动重试写操作。若写请求中断，先查审批和发布回执再判断是否需要重试。

N2 模拟审核的 HAS_UNIT 来源已核对。独立模拟环境已演练缺 D4、加入 D4、模拟审核、发布、重复提交与条件冲突。Nexent 提案已批准，尚未发布。见[两台机器的核对结果](trial.md#2026-12-13-两台机器的核对结果)。不得直接把快照 candidate 边当成已发布事实。
