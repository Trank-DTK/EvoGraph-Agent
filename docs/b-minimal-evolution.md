# 创新 01 · 选出必要且可解释的本体变更

[任务 #19](https://github.com/Trank-DTK/EvoGraph-Agent/issues/19) · [B2 审核流程](b2-ontology.md) · [脱敏实测记录](run/b-minimal-evolution.json) · [回归用例](../tests/test_comparison.py)

## 一次 D4 模拟复跑

本体规定图谱能表达哪些关系和条件。模拟本体 v1 能表示型号和原件，尚不能表示 [D4 第 2 行](../examples/fixture/D4.csv)的有条件替代关系。该行的必要语义是从 A 指向 B，仅限 M、R2、dry。模拟条款 TEST-01 T1 另外要求确认资料完整。这里仅测试资料表达与查询，不提供真实维修批准。

2026-12-13 在 Windows、Python 3.11.17 和独立 Neo4j 2026.03.1 复跑。程序生成两个结构方案，模拟回调另提供一个缺条件的反例。使用固定值模拟逐项语义核验和两名操作员，在线模型调用 0 次。

| 候选 | 处理方式 | 影响计数 | 修改成本 | 复用数 | 结果 |
|---|---|---:|---:|---:|---|
| edge | 新增带条件的有向关系 | 2 | 5 | 1 | 推荐，沿用现有图查询 |
| rule | 新增规则实体及两条连接关系 | 4 | 10 | 1 | 语义通过，需要另做图谱迁移 |
| extra-1 | 有向关系省略 R2 | 2 | 4 | 1 | 淘汰，不能用低成本抵消条件缺失 |

按以下次序筛选，复跑结果只代表这些候选。

1. 从同一活动证据包重建关系，检查原文、引用、方向、端点类型、条件的键、类型和值及所选强制条款。未通过的方案没有可执行差异。若配置了语义评判，每个必需项都要有明确肯定判断及非空理由。
2. 影响计数为涉及的不同定义数加直接影响的关系实例数。给原有关系增加条件时纳入同类型实例。未知的外部查询、未登记的 Skill 与迁移工作量单列，不估算节省比例。
3. 影响相同时比较成本。新增实体类型计 3，新增关系类型计 2，每个新增条件字段计 1。仍相同时优先复用更多已有定义，端点类型去重，两个 Part 计 1。该口径用于 B 组结构比较，与 C 组独立演示中的估值分开记录。
4. 可以由现有本体表达时直接走 `instance_only`，跳过生成和模型调用。若只有规则实体方案可用，返回 `pending`，保留迁移建议，不自动改写存量查询。

### 发布与回查

| 阶段 | 本体 | 结果 |
|---|---|---|
| 快照 2 提案待审或仅获批 | v1 | P-07 → M 可查，通往 B 的查询均为 pending |
| 快照 2 分人模拟发布 | v2 | 增加 1 种关系。dry 为 ok，wet 为 conflict，未提供环境为 pending |
| 快照 4 重新引入同一 D4 | v2 | 仅更新事实，结构变更 0 项，原型号及三种条件查询符合预期 |

两次发布均重放同一请求，分别得到与首次相同的事件。详见存档的 `comparison`、`published` 和 `instance_only`。时间、事件编号和来源摘要随新演练变化。原始提案号、账号和令牌不写入演示报告。

## 复跑

按 [B1 测试环境说明](b1-neo4j.md) 在当前终端设置 B1_TEST_URI 及独立库凭据。演示只在新建的随机命名空间内模拟审核。

~~~powershell
New-Item -ItemType Directory -Force build | Out-Null
python -X utf8 -m evolution.comparison_demo | Set-Content -Encoding utf8 build/innovation-01.json
python -X utf8 -m unittest tests.test_comparison -v
~~~

没有 B1_TEST_URI 时数据库测试会跳过，演示入口会停止。仅运行离线规则可用 `python -m unittest tests.test_comparison.ComparisonTests`。

## 交给 A 组和审核人员

原 B2 提案接口与 MCP 输出不变。新入口由可信后端绑定证据包、条款、独立事实以及可用模型。每次比较一条关系，多条混合请求先拆分或转人工。示例从 [B2](b2-ontology.md) 已复核原有七条关系、D4 尚未发布的快照 2 开始。

~~~powershell
python -m evolution fixture compare --base v1 --asset D4 --bundle docs/run/fixture.json --case docs/run/cases/test-02.json
~~~

该命令采用确定性模板。有效提案使用原有 `show`、`review`、`apply` 流程。审核人核对 `data.comparison` 的条款、原始语义、候选差异、淘汰理由和排序，发布人使用另一授权身份。未生成提案编号时不要继续审核。快照不一致时从活动版本重新取数。

### 可选模型回调

~~~python
from evolution.comparison import model_callbacks

generate, judge = model_callbacks(complete_json)
result = proposer.propose_compared_update(
    ["D4"], "v1", bundle=pack, standard=case["standard"], facts=case["facts"],
    generate=generate, judge=judge,
)
~~~

`proposer` 为 B2 的 Evolution 对象，`pack` 为导入的证据包，`case` 对应案例中的 inputs。由集成方注入已获授权的 `complete_json(payload)`，返回解码后的 JSON。生成步骤允许返回空数组，最多 8 个补充表达。评判步骤独立接收候选、原文、基础结构、条款、差异和必需项，输出每项的 valid 和 reason。外部服务异常时停止本次请求。未实测在线模型质量。

候选与核验记录在写事务外产生。基础版本、快照、证据、候选、条款和审核理由均可追溯。发布时在原 B2 锁内重建提案并核对摘要，不重调模型。审核后发生换版、评分规则改变导致摘要变化或审核记录不匹配时，原提案不能发布。

## 交给创新 03、04

在同一数据域内用 `proposer.publication_event(proposal_id)` 或 `python -m evolution fixture event <已发布的比较提案号>` 读取事件。新入口从已提交的发布回执计算事件，不另写一份易失状态。未发布时拒绝读取。消费者以 event_id 去重，调用方负责取回与投递。

- dataset、kind、before、after 分别表示数据域、变更类型和前后本体版号。事实更新两个版号相同。
- refs 包含关系、证据和类型编号。scope 保存适用条件，有条件替代关系还带候选件。effective 取原发布时刻。
- source 来自原提案及复核记录的组合摘要。event_id 为除自身外整条事件的规范 JSON 摘要。重试使用原回执时间，确保编号稳定。

以上仅验证模拟案例和离线接口，不代表已部署 Nexent、完成集成机提案发布或获得真实业务授权。
