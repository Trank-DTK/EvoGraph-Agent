# B3 · 用 GraphRAG 核对跨文档路径

[任务 #6](https://github.com/Trank-DTK/EvoGraph-Agent/issues/6) · [三组接口](planning/interfaces.md) · [示例输入和实测输出](run/b3-graph.json)

以测试问题“七号柜的候选件 B 有哪些依据”为例。别名表将七号柜指向 P-07。图查询沿三条已发布关系查找，每经过一条关系算一跳。

| 跳数 | 查到的事实 | 核对位置 |
|---|---|---|
| 1 | P-07 → 型号 M，修订版 R2 | D2 铭牌图的设备、型号、修订版三个框 |
| 2 | M 的 R2 配置 → 原件 A | D3 配置表第 2 行。R3 行被排除 |
| 3 | A → 候选件 B，限 M、R2、dry | D4 适配表第 2 行。只允许表中方向 |

如果没有独立提供环境事实，第三跳会停在待核状态。D4 的 dry 是适用条件，不能证明现场环境。即使三跳都成立，仍需单独核对规范。这里的设备和条款均为模拟数据。

## A2 如何选择工具

由调用方从问题中提取设备、候选件、现象、已核实事实和条款范围。[retrieve](../graph_reasoning/retrieval.py) 是基于结构化输入的分流示例，保留 `data.calls` 调用记录。Nexent 对话解析、MCP 注册与实际平台日志由 A 组接入。

| 需求 | 调用顺序与停止条件 |
|---|---|
| 单项资料、原文位置 | `search_documents`。证据足够即停止 |
| 只有历史或故障现象 | `search_faultcase`。工单只能提供线索 |
| 指定关系或跨资料路径 | `query_graph`。用每条边的 `evidence_ids` 在顶层 `evidence` 内按编号回查，检查来源、版次、定位和复核状态 |
| 仅核对条款 | `check_standard`。缺范围或事实时保留缺失字段 |
| 设备和候选件的综合核对 | 查工单、查三跳路径、核对规范。资料有缺口时按字段和角色最多补检一次，结果只作线索。路径完整且规范适用并通过才返回 `supported`，仅供人工复核 |

服务端为每个授权范围分别构造 `GraphTools`，切换快照需重新构造。公开域绑定 `public.json` 和 `HAS_UNIT`、`HAS_HISTORY`。模拟域绑定 `fixture.json` 和 `FITMENT` 三种关系。现有维修 Skill 配置中的公开域与模拟关系不能直接配套使用。数据库、命名空间、来源文件、权限和发布身份均由服务端控制。只向查询角色暴露绑定后的只读方法。

### 接入 A2 的只读后端

按 [A 组 PR #12 的接口](https://github.com/Trank-DTK/EvoGraph-Agent/blob/104ddd2e7325bc04dc6d39123536c1bcc1225dc2/mcp_server/graph.py)使用 Python 3.11。A 侧先选定已授权的 `domain`、`store` 和证据包原始字节 `raw`，再将同一份字节传给两处。以下示例在 A 组模块就绪后使用。

```python
from graph_reasoning.query import GraphReader
from mcp_server.domains import RELATIONS
from mcp_server.graph import create_graph_apps

backend = GraphReader(store, raw, allowed_relations=RELATIONS[domain])
apps = create_graph_apps(raw, domain, backend, {"reader": (principal, token)}, audit)
```

`principal`、`token` 和审计文件路径 `audit` 由 A 侧提供。适配器校验 reader 角色、数据域及原始字节摘要，随后异步调用查询。每条边的 `status` 为 `published`，`ontology_version` 表示本次读取使用的本体版本，`published_ontology_version` 保留该边获批发布时的版本。测试覆盖 Python 后端调用，Nexent 经 MCP 调用 B3 仍待实测。

## 在 Windows 复跑

在仓库根目录使用专用 Neo4j 测试实例。下面的命令会建约束、创建随机命名空间、导入示例并模拟审核发布，保留数据供回查。仅在测试库执行，真实审核按 [B2 流程](b2-ontology.md)进行。

```powershell
python -m pip install -r graph_reasoning/requirements.txt
$env:B1_TEST_URI = 'bolt://127.0.0.1:7687'
$env:B1_TEST_DATABASE = 'neo4j'
$env:B1_TEST_USER = 'neo4j'
$env:B1_TEST_PASSWORD = (Get-Credential -UserName $env:B1_TEST_USER -Message 'Neo4j 测试库').GetNetworkCredential().Password
$env:PYTHONUTF8 = '1'
New-Item -ItemType Directory -Force -Path build | Out-Null
python -m graph_reasoning.demo | Set-Content -Encoding utf8 -LiteralPath build/b3-graph.json
python -m unittest tests.test_query -v
```

未设 `B1_TEST_URI` 时，单元测试只运行离线部分，演示入口拒绝写库。每次运行的 `namespace` 会变化。比较 [参考输出](run/b3-graph.json) 时看路径、证据编号、状态和缺失项。公开示例应命中 N2 的单元 10，原报告印刷页 17。模拟示例中的 D4 在审核前应为 `pending`，发布后查询使用 v2，三条边的发布版本依次为 v1、v1、v2。

以下 Python 代码在同一个测试环境回查刚才生成的命名空间。输入取自本次运行，避免用仓库中旧的命名空间连接新库。

```python
import os
from neo4j import GraphDatabase
from evidence.bundle import load
from graph_reasoning.query import FITMENT, GraphTools
from graph_reasoning.store import GraphStore

report = load("build/b3-graph.json")
password = os.getenv("B1_TEST_PASSWORD")
auth = (os.getenv("B1_TEST_USER", "neo4j"), password) if password else None
with GraphDatabase.driver(os.environ["B1_TEST_URI"], auth=auth) as driver:
    store = GraphStore(driver, os.getenv("B1_TEST_DATABASE", "neo4j"), report["namespace"])
    for domain, allowed in [("public", ["HAS_UNIT", "HAS_HISTORY"]), ("fixture", FITMENT)]:
        tool = GraphTools(store, load(f"docs/run/{domain}.json"), allowed_relations=allowed)
        answer = tool.query_graph(**report[domain]["inputs"])
        assert answer == report[domain]["output"]
        print(domain, answer["status"], [e["type"] for e in answer["data"]["paths"][0]])
```

## 读懂返回值

`query_graph(start, target=None, relations=None, max_hops=3, facts=None)` 接受实体编号、名称或明确登记的设备别名。省略目标会列出范围内的可达路径。关系只能缩小服务端许可范围，按正向查询 1 至 3 跳。不会沿环路重复实体，也不会把两条替代关系串成新的替代关系。超出 128 条边或路径预算（32）时返回待核。传入越权关系、非法跳数等参数会抛出异常，A2 应转成工具错误。

- `ok` 表示 `data.paths` 至少有一条匹配路径。每条路径是按顺序排列的边数组。每条边的 `conditions` 为限制，`matched` 为实际匹配值。
- `conflict` 表示存在明确不符。查看 `data.excluded` 的 `reason`、`conflicts` 和证据编号。成功路径旁也可能有被排除的其他版本。
- `pending` 表示需补证或复核。查看 `missing_fields`。快照过期、来源不一致或歧义也会阻止采用相关路径。
- `not_found` 表示指定范围内未找到实体或路径。不能据此断言存在冲突。未走完的 `partial_path` 只能说明已核对到哪一步。

[六组模拟输入](run/cases/)通过 `retrieve` 复跑。下表列出综合判断，跳数包括失败前已核对的部分。

| 用例 | 跳数 | 综合状态 | 原因 |
|---|---:|---|---|
| test-01 | 2 | pending | 缺 D4，无法证明 A 到 B |
| test-02 | 3 | supported | 路径匹配，模拟条款核验通过 |
| test-03 | 2 | conflict | P-08 为 R3，D4 要求 R2 |
| test-04 | 0 | pending | P-09 铭牌缺修订版 |
| test-05 | 2 | pending | 未提供环境事实 |
| test-06 | 3 | conflict | 路径成立，模拟条款核验冲突 |
