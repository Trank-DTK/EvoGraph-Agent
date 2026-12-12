# B1 · 把 C 组证据包导入 Neo4j

[任务 #4](https://github.com/Trank-DTK/EvoGraph-Agent/issues/4) · [三组接口](planning/interfaces.md) · [证据包约定](handoff.md)

B1 管理分域快照、候选关系和经人工核验的基线事实。B2 负责本体变更审批，B3 负责多跳查询和适用条件判断。这里的 `approve` 仅供可信的本地操作员记录基线复核，不向模型或 MCP 开放。

同一数据域发布第一版本体后，基线入口 `approve` 停用。新增事实和结构变更统一走 [B2 提案、审核与发布](b2-ontology.md)。只导入资料或驳回初稿不会改变原有流程。

## 在 Windows 上复跑

在仓库根目录运行。使用单独的测试实例，首次初始化需要创建约束的权限。Neo4j 由集成机提供，以下命令只安装 Python 驱动。示例假设测试库尚未导入过这两个域。

```powershell
python -m pip install -r graph_reasoning/requirements.txt
$env:NEO4J_URI = 'bolt://127.0.0.1:7687'
$env:NEO4J_DATABASE = 'neo4j'
$env:NEO4J_USER = 'neo4j'
$env:NEO4J_PASSWORD = (Get-Credential -UserName $env:NEO4J_USER -Message 'Neo4j 测试库').GetNetworkCredential().Password
python -m graph_reasoning init
python -m graph_reasoning import docs/run/public.json
python -m graph_reasoning inspect public --source COL-MSB --kind HAS_UNIT
python -m graph_reasoning facts public --source COL-MSB --kind HAS_UNIT
```

首次导入生成图谱快照 1。复核入口 `inspect` 能看到两个单元的候选关系。普通查询 `facts` 此时为空。用 [N2 摘编](../examples/public/units.csv) 对照原报告后，只有具备审核权限的人才能选择要发布的关系。

### 隔离测试中的模拟审核

下列命令用测试身份验证流程。不要作为真实审核记录使用。实际复核需填写真实审核人、理由和本体版本。多条关系可以重复传递 `--relation`，同批有一条无效时整批回滚。

```powershell
python -m graph_reasoning approve public --version 1 --relation rel-956745e211f63130bc8ce989 --reviewer integration-test --reason "N2 row 2 test" --ontology test-v1
python -m graph_reasoning facts public --source COL-MSB --kind HAS_UNIT
python -m graph_reasoning import docs/run/public.json
```

核对输出中的 `target.name` 为 `10`，`evidence[0].asset_id` 为 `N2`，证据编号为 `ev-2eb91e713bc77bd29a5d7bc4`。位置为表格第 2 行、原报告印刷页 17、图 6。重复导入同一快照返回 `replayed=true`，保留原审核时间和当前版本号。

### 更新、查历史和结束会话

```powershell
python -m graph_reasoning import docs/run/before.json
python -m graph_reasoning import docs/run/fixture.json --expected-version 1
python -m graph_reasoning inspect fixture --version 1 --kind CONDITIONAL_ALTERNATIVE
python -m graph_reasoning inspect fixture --kind CONDITIONAL_ALTERNATIVE
python -m graph_reasoning facts fixture
Remove-Item Env:NEO4J_PASSWORD
```

加入 D4 后，模拟域从 7 条候选变为 8 条。旧版没有替代关系，当前多出一条待审核的关系。没有审批时 `facts` 仍为空。这项变化只能证明图谱接收了新候选，是否需要演化本体由 B2 判断。

## 数据和版本规则

| 对象 | 规则 |
|---|---|
| 数据域 | public、fixture、local 各自编号。每个命名空间内按域串行写入，不能用域名代替权限控制 |
| 活动资料 | 导入完整的 evograph-c/0.3 包。按 active_versions 选版，用 C 的 active、checked 和 align 重新核对来源、条件、端点与编号。未复核的证据不建边 |
| 图谱快照 | version 为域内递增整数。更新时指定上一版 expected_version。并发提交完全相同的输入只导入一次。过期的不同输入被拒绝 |
| 资料版次 | 同域同资产同版次的内容与复核信息不可改写，修订时需提升资产版本。保留原文件和 C 组快照，以便核对哈希 |
| 变更清单 | 导入结果和 inspect 的 delta 记录新增、移除、同 ID 下的证据增减。资料退出或复核失效时，相应边不能继续作为当前依据 |
| 审核边界 | 每个新快照重新生成候选，**包括未发生变化的边**，须对新快照重新核验。重复导入当前快照不触发重审。旧审核不能直接用于新版 |
| 历史读取 | 指定旧版本时 historical 为 true，仅供审计。业务调用默认查最新版。ontology_version 单独记录审核依据，与图谱快照、资料版次和设备修订版分别管理 |

导入前需先生成完整且内部一致的包。若文件损坏、来源矛盾或只改动部分数组，整批拒绝，原快照继续生效。资料撤回时要提交有效的新清单并确认导入成功。工具校验的是包内一致性，资料授权、外部原件真伪、审核人身份仍需由资料管理员和集成服务核实。

## B2、B3 和平台接入

```text
EvoDomain ─EVO_HAS→ EvoRevision ─EVO_INCLUDES→ EvoClaim
                         │
                         └─EVO_USES→ EvoAsset
EvoEntity ─EVO_SUBJECT_OF→ EvoClaim ─EVO_OBJECT→ EvoEntity
                              └─EVO_SUPPORTED_BY→ EvoEvidence ─EVO_SOURCE→ EvoAsset
```

一条业务关系用一个 EvoClaim 节点表示，便于绑定多份证据和审核信息。B3 计算跳数时，一组“主体 → 关系 → 客体”算一跳。只遍历同一快照的 published 关系。查询当前版本的示例可在 Neo4j Browser 执行。

```cypher
MATCH (d:EvoDomain {scope:'evograph:public'})-[:EVO_HAS]->(v:EvoRevision)
MATCH (v)-[:EVO_INCLUDES]->(c:EvoClaim {status:'published', type:'HAS_UNIT'})
MATCH (s:EvoEntity)-[:EVO_SUBJECT_OF]->(c)-[:EVO_OBJECT]->(t:EvoEntity)
MATCH (c)-[:EVO_SUPPORTED_BY]->(e:EvoEvidence)-[:EVO_SOURCE]->(a:EvoAsset)
WHERE v.version=d.head AND s.name='COL-MSB'
RETURN s.name, c.relation_id, t.name, a.asset_id, e.evidence_id, e.record
```

服务端持有 Neo4j 驱动和数据库权限。Python 入口为 `graph_reasoning.store.GraphStore(driver, database="neo4j")`。

- 资料管理端调用 `ingest(bundle, expected_version=0)`。首次运行前调用一次 `init_schema()`。
- B2 在受控环境使用 `inspect(dataset, version=None)` 读取候选及差异。基线审核通过 `publish_baseline` 记录。进阶的提案、驳回与授权发布由 B2 实现。
- B3 使用 `facts(dataset, kind="HAS_UNIT", source="COL-MSB")` 获取已审核的单跳事实。source 是标准名称或 entity_id。别名由上游解析。结果含 relations、dataset、version、digest、historical。每条关系带两端实体、conditions、证据及审核元数据。A 组对外只暴露授权范围内的业务结果。

## 测试

普通的 `python -m unittest discover` 无需开启数据库。集成测试默认跳过，须显式指定单独的测试库。每个用例生成随机命名空间，保留测试记录供排查，不清空已有数据库。

```powershell
$env:B1_TEST_URI = 'bolt://127.0.0.1:7687'
$env:B1_TEST_DATABASE = 'neo4j'
$env:B1_TEST_USER = 'neo4j'
$env:B1_TEST_PASSWORD = (Get-Credential -UserName $env:B1_TEST_USER -Message '独立测试库').GetNetworkCredential().Password
python -m unittest discover -v
Remove-Item Env:B1_TEST_PASSWORD
Remove-Item Env:B1_TEST_URI
```

本次在 Windows、Python 3.12.4、Neo4j Python 驱动 5.22.0、独立 Neo4j 2026.03.1 实例上执行，41 项通过，其中 7 项连接真实数据库。测试覆盖 N2 来源回查、重复和并发导入、证据增减、资料撤回、复核失效、审批冲突、事务回滚及历史查询。审核记录为测试输入。没有向团队业务库写入测试数据。
