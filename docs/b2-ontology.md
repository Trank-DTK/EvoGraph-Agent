# B2 · 从资料样例归纳本体并审核发布

需要比较多种结构方案时，参见[创新 01 · 候选核验、最小变更与发布事件](b-minimal-evolution.md)。

[Issue #5](https://github.com/Trank-DTK/EvoGraph-Agent/issues/5) · [B1 图谱存储](b1-neo4j.md) · [演示运行记录](run/b2-evolution.json) · [交给 A 组的 Skill](../skills/knowledge-evolution/SKILL.md)

本体定义图谱可以表达哪些类型、哪些有向关系，以及哪些条件字段可以附在关系上。例子中“设备有型号”是结构，“P-07 的型号是 M”是事实。仅新增同类事实时，图谱会更新，本体版号保持不变。

## 演示结果

使用仓库内的模拟数据，在独立 Neo4j 2026.03.1 实例实际执行。审批身份由演示程序模拟，所有设备、工单、厂商说明均为测试夹具。该记录不代表真实业务审核、平台部署或准确率。

| 阶段 | 输入及结果 | 图谱快照 | 本体 |
|---|---|---|---|
| 初始归纳 | D1、D2、D2-08、D3 共 7 条有依据的关系，归纳 4 类实体与 4 种关系，经演示审核发布 | 1 | v0 → v1 |
| 复核已有事实 | 换为含 D4 的完整快照，重新核验原有 7 条关系。D4 仍未发布 | 2 | v1 |
| 发布结构变化 | [D4 第 2 行](../examples/fixture/D4.csv) 补充 Part → Part 的有向关系 CONDITIONAL_ALTERNATIVE，条件字段为 model、revision 和 environment | 2 | v1 → v2 |

查询 P-07 的型号，在初始状态、旧事实重新核验后、D4 发布后和追溯快照 1 时，结果均为 M，条件为 R2。查询 A 的有条件替代件，在 D4 获批前查不到，获批后可查到 B 及 M、R2、dry 三项条件。证据编号为 `ev-26f619b286145a88afeb3b23`。这里验证的是单跳事实，完整维修判断还要经过 B3 和规范核验。

## 一键复跑隔离演示

在仓库根目录使用 Python 3.12。指定单独测试库，初始化需要创建约束的权限。每次启动生成新的 demo 命名空间，演示命令只读取固定的 fixture 输入，不能用于审批业务提案。输出请写入 build，保留仓库原始记录。

```powershell
python -m pip install -r graph_reasoning/requirements.txt
$env:B1_TEST_URI = 'bolt://127.0.0.1:7687'
$env:B1_TEST_USER = 'neo4j'
$env:B1_TEST_PASSWORD = (Get-Credential -UserName $env:B1_TEST_USER -Message '独立测试库').GetNetworkCredential().Password
$env:PYTHONUTF8 = '1'
New-Item -ItemType Directory -Force build | Out-Null
python -B -m evolution.demo | Set-Content -Encoding utf8 build/b2-run.json
python -B -m unittest discover -v
Remove-Item Env:B1_TEST_PASSWORD
Remove-Item Env:B1_TEST_URI
```

复跑时比较 steps、schemas、before 和 after。时间、命名空间和提案编号按运行生成。原始记录中的每一步都含复核决定、发布回执和重放结果。未设置 B1_TEST_URI 时，数据库测试自动跳过。

## 手动审核一份草案

先按 [B1 环境说明](b1-neo4j.md) 配置 NEO4J_URI、NEO4J_USER、NEO4J_PASSWORD 和 NEO4J_DATABASE。以下步骤使用新的独立测试库和默认命名空间。已有数据时先核对图谱快照与本体版本，避免把旧文件导入正在使用的环境。

**提交提案并停下。** 操作员核对返回的事实、条件、来源、完整证据、审核范围和版本。图谱编号为整数，本体版本带 v 前缀。v0 仅表示尚未建立本体。

```powershell
python -m evolution fixture init
python -m graph_reasoning import docs/run/before.json
$draft = python -m evolution fixture propose --base v0 --asset D1 --asset D2 --asset D2-08 --asset D3 | ConvertFrom-Json
$id = $draft.data.proposal_id
python -m evolution fixture show $id
```

**独立记录决定。** 复核人核对无误后选择 approve 或 reject，并写下实际理由。命令行使用本机登录名作为演示身份。它没有提供网络身份认证，部署时应接入平台可信身份和权限检查。

```powershell
$decision = Read-Host 'approve 或 reject'
$reason = Read-Host '复核理由'
$review = python -m evolution fixture review $id $decision --reason $reason | ConvertFrom-Json
```

**授权发布和回查。** 提案获批后，由另一名有发布权限的成员用自己的账号登录，连接同一测试库。发布人在自己的终端重新读取提案和审核记录，核对提案编号、版本和审核人。审核人不能发布自己批准的提案。被驳回的决定不可改写，修正资料或范围后需重新提案。

```powershell
$id = Read-Host '粘贴已批准的提案编号'
$saved = python -m evolution fixture show $id | ConvertFrom-Json
if ($saved.state -eq 'approved' -and $saved.review.decision -eq 'approve') {
    $result = python -m evolution fixture apply $id --base $saved.data.base_version --review $saved.review.review_record_id | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $result.status -ne 'applied') { throw '发布未完成，请核对账号、版本和审批记录' }
    python -m evolution fixture ontology --version $result.data.ontology_version
    python -m graph_reasoning facts fixture --source P-07 --kind HAS_MODEL
}
```

确认 v1 发布后用 `python -m graph_reasoning import docs/run/fixture.json --expected-version 1` 导入下一快照。B1 会将所有新快照的关系置回待审。先按上面的流程以 v1 为基础复核原有四份资料，再用 `python -m evolution fixture propose --base v1 --asset D4` 单独提案。每次都重新取得提案号和审核记录号。发布后分别调用以下命令。

```powershell
python -m evolution fixture ontology --version v2
python -m graph_reasoning facts fixture --source A --kind CONDITIONAL_ALTERNATIVE
python -m graph_reasoning facts fixture --source P-07 --kind HAS_MODEL
python -m graph_reasoning facts fixture --version 1 --kind CONDITIONAL_ALTERNATIVE
Remove-Item Env:NEO4J_PASSWORD
```

## 接口与处理规则

B2 从 B1 已校验过的结构化候选中归纳类型、关系端点、方向和条件字段类型。来源限定为一个授权域的活动快照。关系涉及多份依据时，复核人须查看该关系的全部证据。

- **术语归一**　使用 C 组已确认的别名表。七号柜、P07 都归到 P-07。未知词保持未知，歧义拒绝自动归一。
- **新增事实**　端点类型、关系及条件结构已经可表达时记录 instance_only。不同型号、修订号或环境值本身不会扩大本体。即使是 D4，若已有相同结构，也只处理事实。
- **结构缺口**　支持新增实体类型、关系类型和条件字段。变化表保留触发关系 ID、来源 ID 及结构差异。端点冲突、条件类型冲突或资料不足返回 pending，不能自动改写原定义。
- **范围**　首版支持结构化样例和明确别名，不自动推断任意自由文本同义词，也不自动做本体删除、合并、复杂区间或标准合规认定。条件字段表示可表达的类型，具体取值及适用性由后续核验处理。

### A 组如何接入

[输入输出表](planning/interfaces.md) 中的两个方法由 `evolution.service.Evolution` 提供。以下 Python 对象由服务端绑定到同一个 GraphStore 和经过授权的数据域。角色与操作员身份必须来自可信会话。模型不能创建这些对象、切换角色、传数据库地址或直接执行 review。

| 入口 | 可信上下文 | 结果 |
|---|---|---|
| `propose_ontology_update(asset_ids, base_version)` | proposer | 五字段响应。proposed 表示改变结构，instance_only 也必须审核。pending 或 no_change 时无可发布提案 |
| `proposal(proposal_id)` | 指定资料域内的复核人 | 返回原始证据、提案内容、状态、决定与回执。用 state 判断重复提交的提案是否已驳回 |
| `review(proposal_id, decision, reason)` | reviewer 与真实 actor | 独立审核入口，不注册为 MCP 工具。不可替换已有决定 |
| `apply_ontology_update(proposal_id, base_version, review_record_id)` | publisher 与真实 actor | 只接受同域、同提案的批准。发布和重试时，发布人标识必须与审核人不同。返回 applied、pending、rejected 或 stale。权限和无效输入由 A 映射为工具错误 |
| `ontology(version=None)` | 只读查询 | 查询当前或指定版本的结构、变化和发布引用 |

数据入库、审核与发布沿用同一数据域写锁。发布时重新计算提案摘要，核对图谱版本、来源、条件、审批和基础本体。更新结构、发布事实、保存回执在同一 Neo4j 事务中完成。相同成功请求重放只返回原回执。新版本生效后旧提案不可继续执行。首次发布 v1 后，该域的 B1 临时基线审核入口停用，避免绕过演化流程。历史数据通过 B1 的指定版本查询。

交给 B3 的正式关系含 proposal_id、review_record_id、ontology_version 和 evidence_ids。平台只读查询应按活动快照取已发布事实。请 A 组部署 [Skill](../skills/knowledge-evolution/SKILL.md) 时把普通提案工具和授权发布工具放到不同权限范围，另行验证 Nexent 的真实调用记录。
