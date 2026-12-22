# EvoGraph-Agent 接口文档

[轮机资料库](engine-library.md)提供工作台检索与原文定位接口，可单独启用训练集 MCP 工具。

[Skill 协同](local-workbench.md#skill-协同)沿用工作台登录态与请求头。GET `/api/skill-hub` 返回本地三份 Skill 配置、规则摘要、维修核验预期包名和允许的工具。POST `/api/skill-hub/check` 仅接受 `{"query":"排气温度"}`，固定在本机训练集查证，返回 `source`（资料包 SHA-256）、`version`（规则摘要）、`total`（匹配文档数）、`evidence`（核对的片段）、`elapsed_ms`（准备、检索、原文核对耗时）。未导入返回 404，版本或定位不一致返回 409，非法入参返回 422。执行记录复用按账号隔离的会话接口。

附件、媒体模型和外部配图接口见 [多模态问答](multimodal.md#接口与测试)。

本机 8787 的注册登录、用户配置、对话记忆、查询流、Nexent 问答、方案与人工审核接口见 [本地工作台](local-workbench.md#接口与测试)。

**2026-12-13 · A 组接口更新**

当前公开接口以 [三组接口约定](planning/interfaces.md#2-从一条真实查询开始) 和 [C 组交接](handoff.md) 为准。启动步骤见 [Windows 联调](windows.md)，对话验收见 [实测记录](integration.md)。

| 服务 | 已实现工具 | 参数与返回 |
|---|---|---|
| evograph-public，8001/mcp | search_documents、search_faultcase、check_standard | 保留 C 组原有参数与五字段响应。request_id 放在 MCP 结果的 _meta 中，输入错误与运行失败以 isError 和追踪编号返回。 |
| evograph-docs，8000/mcp | search_documents | 仅供本机 Markdown 实验。query 采用 2～100 字符的短语，limit 默认为 5，范围 1～20。可指定 asset_ids。传入 table_only=true 可[定位 HTML 表格单元格](a2-tables.md)。尚无 equipment_id 映射，带此过滤条件时返回 insufficient_evidence。 |

公开资料请求示例为 `{"question":"Columbia","asset_ids":["N2"],"roles":["observation"]}`。data 为数组，条目通过 evidence_id 关联 evidence。表格定位用 locator.columns、row、page 和 figure。范围为空返回 not_found。条款状态必须保留 C 组语义。

本地资料请求示例为 `{"query":"传统故障诊断法","limit":1}`。按短语与中文相邻字匹配原文。data.matches 中 field 为 excerpt。定位使用 locator.filename、section、line 和 column，行列从 1 开始。asset_id 来自文件名摘要，asset_version 来自原件 SHA-256 前 16 位。重命名视为新资产。review_status 固定为 unreviewed，不作为已审核证据。无结果时给出 missing_fields，request_id 位于业务对象内。

模拟域 evograph-fixture 在 8002/mcp 提供与 8001 相同的三个只读方法，绑定独立的模拟快照。图谱三项工具已实现传输层与角色隔离。B1 单跳读取已通过 [隔离库联调](a2-b1.md)，[B2 与 B3](trial.md) 的隔离模拟服务已接入，8004 仅允许提案，8005 仅允许查询。审批与发布不开放给智能体。详见 [核验流程和 B 组联调入口](review.md)。

## 附录 · A01 早期设计存档

以下第 1 节是基础脚本说明。第 2～6 节为旧版协议讨论稿，包含未实现接口与演示数据。实现、调用及验收均以上方现行约定为准。

| 入口 | 状态 | 负责方 |
|---|---|---|
| [环境自检](../scripts/check_env.py) | 已有，检查依赖、Nexent、Neo4j | A |
| [对话连通性测试](../scripts/check_chat.py) | 已有，向配置的在线服务发起一次短请求 | A |
| [search_documents](#search_documents)、[search_faultcase](#search_faultcase) | 拟开发，先接文档检索 | C 供数据和检索，A 封装 |
| [query_graph](#query_graph) | 拟开发，返回带来源的受限路径 | B 实现，A 封装 |
| [check_standard](#check_standard) | 拟开发，核验条款适用范围 | C 实现，B 对齐本体 |
| [propose_ontology_update](#propose_ontology_update)、[apply_ontology_update](#apply_ontology_update) | 拟开发，提案和受控发布 | B 实现，C 复核依据，A 管理接入权限 |

## 1. 已有接口与本地配置

### 1.1 Windows 运行入口

在 PowerShell 中进入 `D:\EvoGraph-Agent`。按需选择下列命令。最后一条会调用在线模型，可能产生费用。

```powershell
.\.venv\Scripts\python.exe scripts\check_env.py --packages-only
.\.venv\Scripts\python.exe scripts\check_env.py
.\.venv\Scripts\python.exe scripts\check_env.py --check-db
.\.venv\Scripts\python.exe scripts\check_chat.py
```

| 入口 | 实际请求或检查 | 成功判据 |
|---|---|---|
| `--packages-only` | 检查 Python 3.11 和所需包的导入 | 打印版本与依赖检查结果 |
| 默认环境自检 | 请求 Nexent 的 `GET /` 和 `GET /api/user/service_health`，尝试连接 Neo4j Bolt 端口 | HTTP 成功、认证服务返回预期消息、TCP 可达 |
| `--check-db` | 在默认检查基础上登录 Neo4j，执行 `RETURN 1 AS ok` | 查询返回 1。未配置数据库密码时终端提示输入 |
| `check_chat.py` | OpenAI 兼容 Chat Completions 单次请求 | 输出非空回复，服务商返回用量时同时显示 token 数 |

脚本以退出码 0 表示通过，非零表示失败。环境自检的模型字段提示只反映配置完整性。模型可用性由真实调用验证。Nexent 平台在“智能体开发 → 模型配置”中单独管理模型。

### 1.2 配置项

使用 [配置模板](../.env.example) 创建仓库根目录的 `.env`，进程环境变量优先。真实凭证只在使用它的环境中配置。提交示例、日志和截图时移除令牌和原始敏感资料。

| 变量 | 默认值或填写方式 | 使用方 |
|---|---|---|
| `NEXENT_URL` | `http://localhost:3000` | Windows 自检脚本 |
| `NEO4J_URI` | `bolt://127.0.0.1:7687` | Windows Python 工具 |
| `NEO4J_DATABASE`、`NEO4J_USER` | 均为 `neo4j` | 图数据库会话 |
| `NEO4J_PASSWORD` | 本地填写或自检时交互输入 | Neo4j 身份认证 |
| `CHAT_API_BASE_URL` | `https://api.deepseek.com` | Python 对话测试 |
| `CHAT_API_KEY` | 当前服务商提供的 API Key | Python 对话测试 |
| `CHAT_MODEL` | `deepseek-flash` | Python 对话测试 |
| `EMBEDDING_API_BASE_URL`、`EMBEDDING_API_KEY`、`EMBEDDING_MODEL` | 填写 OpenAI 兼容的 `/embeddings` 服务前缀、密钥与模型名 | 证据检索的语义相似度（混合排序）；未填写时仅用关键词 |
| `VISION_*` | 预留 `API_BASE_URL`、`API_KEY`、`MODEL` | 图像服务待接入 |

### 1.2.1 语义检索（可选）

`search_documents` 与 `search_faultcase` 默认使用 [evidence/tools.py](../evidence/tools.py) 的词项打分。在 `.env` 或进程环境变量中完整填写 `EMBEDDING_API_BASE_URL`、`EMBEDDING_MODEL`（远程服务还需 `EMBEDDING_API_KEY`）后，`evograph-public`、`evograph-fixture` 服务及工作台决策核验会为每条资料计算查询向量与资料向量的余弦相似度，并与词项分按 `词项分 + 100 × 相似度` 合并排序。相似度为负时按 0 计；只有余弦相似度达到 0.35 且词项分为 0 的资料才会被单独召回。`asset_ids`、`roles`、`missing_fields` 等硬性筛选与证据状态判定不变，返回的 `score` 为合并后的排序分数。

嵌入地址只接受 HTTPS，或本机回环地址的 HTTP；密钥可为空。调用超时、接口报错或返回格式异常时自动退回纯词项排序，并在 `warnings` 中追加“语义检索不可用，已退回关键词检索”，不改变检索状态。向量按资料文本缓存在当前进程内，不写入磁盘。离线基线脚本与归档输出默认不启用语义排序，以保持可复现。

### 1.3 对话调用

默认请求为 `POST https://api.deepseek.com/chat/completions`。SDK 从 `CHAT_API_KEY` 构造 Bearer 认证，超时 30 秒，自动重试次数为 0。切换 OpenAI 兼容服务时同时更新地址、密钥和模型名。Base URL 填服务商提供的根地址，SDK 追加调用路径。以下是默认请求体，脚本仅向 DeepSeek 官方域名添加 `thinking` 字段。

```json
{
  "model": "deepseek-flash",
  "messages": [{"role": "user", "content": "请只回复：连接成功"}],
  "max_tokens": 128,
  "thinking": {"type": "disabled"}
}
```

解析字段为 `choices[0].message.content`、`model` 以及可选的 `usage.total_tokens`。若调用失败，按返回码排查。

| 现象 | 检查项 |
|---|---|
| 未发送请求 | 当前进程或本地 `.env` 是否提供全部三个 `CHAT_*` 字段 |
| HTTP 400 / 404 | 模型 ID、请求参数、Base URL，尤其是是否重复拼接接口路径 |
| HTTP 401 / 402 | 密钥是否正确、所属账号是否有可用余额 |
| HTTP 429 / 超时 | 调用频率、并发、网络或服务状态 |

参考 [DeepSeek 首次调用](https://api-docs.deepseek.com/zh-cn/) 与 [错误码说明](https://api-docs.deepseek.com/zh-cn/quick_start/error_codes/)。

## 2. 拟开发的 MCP 接入方式

**调用方向**　Nexent 容器 → Windows Python MCP 服务 → 文档索引、图谱模块与规范核验模块。Neo4j 由 Windows 工具进程访问。

- 首选 Streamable HTTP，建议联调地址为 `http://<容器可达的 Windows 主机地址>:8000/mcp`。主机地址、监听接口、端口和传输方式以 A02 实际部署为准。容器内的 `localhost` 指向容器自身。
- A 组负责 MCP 请求鉴权与角色检查。将查询、提案、发布分权，使用独立的 MCP 服务凭证。DeepSeek 密钥只用于模型服务。工具参数中禁止传入密钥、数据库密码、任意本地路径或原始 Cypher。
- 客户端通过 MCP SDK 初始化会话，再用 `tools/list` 发现工具，使用 `tools/call` 调用。下方展示初始化后的逻辑消息。HTTP 请求头、会话 ID 和协议协商由 SDK 处理。

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "search_documents",
    "arguments": {
      "query": "这台设备的修订版记录在哪里？",
      "equipment_id": "DEMO-01"
    }
  }
}
```

工具成功执行后，在 `result.structuredContent` 中返回第 3 节的业务对象，并在 `result.content` 中提供同一对象的 JSON 文本以兼容客户端。JSON-RPC 的 `id` 对应协议消息，业务 `request_id` 由服务端生成并用于定位日志。后续示例只给出 `arguments` 和业务返回对象。

参考 [MCP 工具规范](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) 与 [传输规范](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)。

## 3. 公共业务契约（草案）

### 3.1 返回结构

六个工具均返回以下字段。除 `data` 的具体结构随工具变化外，其余字段保持统一。空集合返回 `[]`，空对象返回 `{}`。

| 字段 | 类型 | 含义 |
|---|---|---|
| `request_id` | string | 每次调用唯一编号，供调用方与服务端查找对应记录 |
| `status` | string | `ok` 成功、`insufficient_evidence` 证据不足、`conflict` 冲突、`error` 执行失败 |
| `data` | object | 查询结果、条件判断、提案或发布回执。失败时含 `code`、`message`、`retryable` |
| `evidence` | object[] | 本次返回引用的证据，按 `evidence_id` 去重 |
| `warnings` | string[] | 范围限制、人工修正或复核提示 |
| `missing_fields` | string[] | 下次需要补充或检索的业务字段 |

`ok` 表示当前工具完成任务，例如成功找到过往工单。最终判断还须核对设备条件、图谱和条款。缺证与冲突属于可交给智能体处理的业务结果，MCP 层返回 `isError: false`。工具执行失败时使用 `isError: true` 并提供可读错误信息。未知工具、格式无效等协议错误交给 MCP SDK 处理。

### 3.2 跨组数据对象

| 对象 | 必要字段与约定 |
|---|---|
| 资产（C） | `asset_id` 稳定标识资料，`version` 标记文件版本，另含 `modality`、`source_uri`、`content_hash`。工具通过授权的资产 ID 读取内容 |
| 证据（C） | `evidence_id`、`asset_id`、`asset_version`、`locator`、`excerpt`、`review_status`。修订后生成新证据 ID，旧引用保留 |
| 实体（B/C） | `entity_id`、`type`、`name`、`aliases`、`properties`、`evidence_ids`。从 `equipment_id` 对应的设备业务编号解析到图内实体 ID |
| 关系（B） | `relation_id`、`source_entity_id`、`target_entity_id`、`type`、`conditions`、`evidence_ids`、`ontology_version` |
| 本体（B） | `version`、`entity_types`、`relation_types`、`constraints`、`standard_mappings`。发布后使用已生效版本解释关系方向和条件 |
| 提案（B） | `proposal_id`、`base_version`、`changes`、`evidence_ids`、`status`、`review_record`。审核身份及时间来自受控记录 |

`locator` 根据资料类型填写。文本使用 `page`、`section`，表格使用 `sheet`、`cells`，图像使用 `page` 和 `bbox`。页码从 1 开始，矩形以原图像素表示为 `[左, 上, 右, 下]`，原点为左上角。所有关系及结论中的 `evidence_ids` 都应能在当次响应中解析。

## 4. 六个工具的输入输出（草案）

字段后的 `?` 表示可省略，ID 与版本统一使用字符串。数量限制是首版建议，服务端根据资源和权限强制执行。示例用于前后端联调，未接入真实船舶数据。

### search_documents

**文档与片段检索 · A02 首个工具**　只读。按问题与可选的设备、资产范围召回原始片段。C 组实现。

- **输入**　`query: string` 必填。`equipment_id?: string`、`asset_ids?: string[]`、`limit?: integer` 可选，默认 5 条，范围 1～20。
- **输出**　`matches[]` 列出命中字段、值与证据 ID。无法从授权资料确定目标字段时，返回缺证状态和待补字段。

请求参数

```json
{
  "query": "这台设备的修订版记录在哪里？",
  "equipment_id": "DEMO-01"
}
```

业务返回

```json
{
  "request_id": "demo-req-01",
  "status": "ok",
  "data": {
    "matches": [
      {
        "field": "revision",
        "value": "R2",
        "evidence_ids": ["ev-demo-02"]
      }
    ]
  },
  "evidence": [
    {
      "evidence_id": "ev-demo-02",
      "asset_id": "asset-demo-02",
      "asset_version": "1",
      "locator": {
        "page": 1,
        "bbox": [24,32,280,146]
      },
      "excerpt": "DEMO-01，型号 M，修订版 R2。",
      "review_status": "verified"
    }
  ],
  "warnings": [],
  "missing_fields": []
}
```

### search_faultcase

**历史故障卡片**　只读。C 组提供历史案例，B 组提供设备别名规则。历史设备与当前设备分开标识。

- **输入**　`equipment_id: string`、`symptom: string` 必填。`limit?: integer` 默认 5 条，范围 1～20。
- **输出**　`cases[]` 包含历史案例编号、历史设备、曾用部件、差异和出处。历史记录用于生成候选，需再确认适用范围。

请求参数

```json
{
  "equipment_id": "DEMO-01",
  "symptom": "类似告警"
}
```

业务返回

```json
{
  "request_id": "demo-req-02",
  "status": "ok",
  "data": {
    "cases": [
      {
        "case_id": "case-demo-01",
        "historical_equipment_id": "DEMO-02",
        "candidate_part_id": "part-B",
        "differences": ["设备编号不同"],
        "evidence_ids": ["ev-demo-01"]
      }
    ]
  },
  "evidence": [
    {
      "evidence_id": "ev-demo-01",
      "asset_id": "asset-demo-01",
      "asset_version": "1",
      "locator": {
        "page": 1,
        "section": "历史工单示例"
      },
      "excerpt": "DEMO-02 曾发生类似告警，工单记录部件 B。",
      "review_status": "verified"
    }
  ],
  "warnings": [],
  "missing_fields": []
}
```

### query_graph

**受限图谱路径查询**　只读。B 组实现。以已解析的图内实体 ID 为输入，服务端按本体白名单、方向、证据和业务条件筛选路径。

- **输入**　`source_entity_id: string`、`target_entity_id: string` 必填。`conditions?: object`、`allowed_relations?: string[]` 可选。`max_hops?: integer` 默认 3，首版范围 1～3。`max_paths?: integer` 默认 5，范围 1～10。
- **输出**　`paths[]` 逐边给出证据和匹配状态，`excluded[]` 记录可披露的排除理由。条件未知时保留缺失字段。下面展示提案发布后的查询。

请求参数

```json
{
  "source_entity_id": "eq-demo-01",
  "target_entity_id": "part-B",
  "conditions": {
    "model": "M",
    "revision": "R2"
  },
  "max_hops": 3
}
```

业务返回

```json
{
  "request_id": "demo-req-03",
  "status": "ok",
  "data": {
    "ontology_version": "demo-v2",
    "paths": [
      {
        "match": "matched",
        "edges": [
          {
            "relation_id": "rel-demo-1",
            "source_entity_id": "eq-demo-01",
            "target_entity_id": "model-M",
            "type": "HAS_MODEL",
            "conditions": {},
            "evidence_ids": ["ev-demo-02"],
            "ontology_version": "demo-v2"
          },
          {
            "relation_id": "rel-demo-2",
            "source_entity_id": "model-M",
            "target_entity_id": "part-A",
            "type": "CONFIGURED_WITH",
            "conditions": {
              "revision": "R2"
            },
            "evidence_ids": ["ev-demo-03"],
            "ontology_version": "demo-v2"
          },
          {
            "relation_id": "rel-demo-3",
            "source_entity_id": "part-A",
            "target_entity_id": "part-B",
            "type": "HAS_CONDITIONAL_ALTERNATIVE",
            "conditions": {
              "model": "M",
              "revision": "R2"
            },
            "evidence_ids": ["ev-demo-04"],
            "ontology_version": "demo-v2"
          }
        ]
      }
    ],
    "excluded": []
  },
  "evidence": [
    {
      "evidence_id": "ev-demo-02",
      "asset_id": "asset-demo-02",
      "asset_version": "1",
      "locator": {
        "page": 1,
        "bbox": [24,32,280,146]
      },
      "excerpt": "DEMO-01，型号 M，修订版 R2。",
      "review_status": "verified"
    },
    {
      "evidence_id": "ev-demo-03",
      "asset_id": "asset-demo-03",
      "asset_version": "1",
      "locator": {
        "sheet": "配置表",
        "cells": "A4:C4"
      },
      "excerpt": "M，R2，配置部件 A。",
      "review_status": "verified"
    },
    {
      "evidence_id": "ev-demo-04",
      "asset_id": "asset-demo-04",
      "asset_version": "1",
      "locator": {
        "page": 3,
        "section": "适配说明"
      },
      "excerpt": "型号 M 的 R2 版中，B 可作为 A 的候选替代件。",
      "review_status": "verified"
    }
  ],
  "warnings": [],
  "missing_fields": []
}
```

### check_standard

**条款适用性核查**　只读。C 组核对本次业务条件，B 组维护本体与规范的映射。示例条款完全虚构，供接口调试使用。

- **输入**　`equipment_id: string`、`subject: string`、`conditions: object` 必填。`standard_id?: string`、`standard_version?: string` 可选。
- **输出**　`clauses[]` 返回标准编号、版本、条款、范围和依据。`applicability` 取 `applicable`、`not_applicable`、`pending` 或 `conflict`。条款适用性与具体备件适配性分别展示。

请求参数

```json
{
  "equipment_id": "DEMO-01",
  "subject": "资料核验要求",
  "conditions": {
    "model": "M",
    "revision": "R2"
  }
}
```

业务返回

```json
{
  "request_id": "demo-req-04",
  "status": "ok",
  "data": {
    "clauses": [
      {
        "standard_id": "DEMO-STD",
        "standard_version": "demo-1",
        "clause": "DEMO-5",
        "scope": "型号 M 的资料核验",
        "applicability": "applicable",
        "evidence_ids": ["ev-demo-05"]
      }
    ]
  },
  "evidence": [
    {
      "evidence_id": "ev-demo-05",
      "asset_id": "asset-demo-05",
      "asset_version": "1",
      "locator": {
        "page": 2,
        "section": "DEMO-5"
      },
      "excerpt": "示例条款要求核对设备修订版及资料版本。",
      "review_status": "verified"
    }
  ],
  "warnings": [],
  "missing_fields": []
}
```

### propose_ontology_update

**生成本体变更提案**　需要提案权限。C 组提供授权资产，B 组判断已有结构是否能表达新语义。提案生成后等待人工审核。

- **输入**　`asset_id: string`、`asset_version: string`、`base_version: string` 必填，分别指输入资料、资料版本和当前本体版本。
- **输出**　`action` 取 `propose_schema_change`、`stage_instance_update`、`needs_review` 或 `no_change`。只有结构变更才需要 `proposal`。提案状态与最外层工具执行状态独立。

请求参数

```json
{
  "asset_id": "asset-demo-04",
  "asset_version": "1",
  "base_version": "demo-v1"
}
```

业务返回

```json
{
  "request_id": "demo-req-05",
  "status": "ok",
  "data": {
    "action": "propose_schema_change",
    "proposal": {
      "proposal_id": "proposal-demo-01",
      "base_version": "demo-v1",
      "status": "pending_review",
      "changes": [
        {
          "operation": "add_relation_type",
          "type": "HAS_CONDITIONAL_ALTERNATIVE",
          "source_type": "Part",
          "target_type": "Part",
          "required_conditions": ["model","revision"]
        }
      ],
      "evidence_ids": ["ev-demo-04"],
      "review_record": null
    }
  },
  "evidence": [
    {
      "evidence_id": "ev-demo-04",
      "asset_id": "asset-demo-04",
      "asset_version": "1",
      "locator": {
        "page": 3,
        "section": "适配说明"
      },
      "excerpt": "型号 M 的 R2 版中，B 可作为 A 的候选替代件。",
      "review_status": "verified"
    }
  ],
  "warnings": [],
  "missing_fields": []
}
```

### apply_ontology_update

**审核后发布**　只允许授权发布端调用。审批由独立人工流程完成，首版可使用受控审核命令。智能体可提交提案并查询处理结果，发布动作由具备权限的操作者发起。

- **输入**　`proposal_id: string`、`base_version: string`、`review_record_id: string` 必填。第三项是服务端已经保存的真实审核记录引用。
- **输出**　返回提案状态、发布前后版本、受影响的关系和 `replayed`。同一已发布提案的相同请求返回原回执并置 `replayed=true`，不重复写入。

请求参数

```json
{
  "proposal_id": "proposal-demo-01",
  "base_version": "demo-v1",
  "review_record_id": "review-demo-01"
}
```

业务返回

```json
{
  "request_id": "demo-req-06",
  "status": "ok",
  "data": {
    "proposal_id": "proposal-demo-01",
    "status": "published",
    "previous_version": "demo-v1",
    "ontology_version": "demo-v2",
    "affected_relation_ids": ["rel-demo-3"],
    "replayed": false
  },
  "evidence": [
    {
      "evidence_id": "ev-demo-04",
      "asset_id": "asset-demo-04",
      "asset_version": "1",
      "locator": {
        "page": 3,
        "section": "适配说明"
      },
      "excerpt": "型号 M 的 R2 版中，B 可作为 A 的候选替代件。",
      "review_status": "verified"
    }
  ],
  "warnings": [],
  "missing_fields": []
}
```

## 5. 失败处理与发布约束（草案）

### 5.1 证据不足

设备修订版未知时，保留待补字段。下面的结果允许维修决策 Skill 按 `revision` 补检一次，仍无依据时应明确告知用户需要哪份资料。

```json
{
  "request_id": "demo-req-07",
  "status": "insufficient_evidence",
  "data": {},
  "evidence": [],
  "warnings": ["缺少可核实的设备修订版"],
  "missing_fields": ["revision"]
}
```

### 5.2 发布被拒绝

```json
{
  "request_id": "demo-req-08",
  "status": "error",
  "data": {
    "code": "APPROVAL_REQUIRED",
    "message": "提案缺少有效审核记录",
    "retryable": false
  },
  "evidence": [],
  "warnings": [],
  "missing_fields": []
}
```

| 情形 | 返回约定 | 调用方处理 |
|---|---|---|
| 资料缺失或无法定位 | `insufficient_evidence`，列出 `missing_fields` | 在预算内按缺口补检，仍缺失时保留判断 |
| 来源冲突或条件明确不符 | `conflict`，提供冲突字段、相应证据与原因 | 展示不一致之处并转人工复核 |
| 未授权 | 传输层拒绝或工具错误 `FORBIDDEN` | 停止调用，检查执行角色 |
| 审核缺失或已驳回 | `error`，`APPROVAL_REQUIRED` 或 `PROPOSAL_REJECTED` | 终止发布，交复核人处理 |
| 基础版本已变化 | `conflict`，`data.code=STALE_VERSION`，返回当前版本 | 基于新版本重新计算差异并复审 |
| 下游暂时不可用 | `error`，`UPSTREAM_TIMEOUT` 或 `UNAVAILABLE` | 只读调用按 `retryable` 有限重试。发布超时先核查提案状态 |

### 5.3 审核与并发

1. 发布端先校验身份、权限和提案归属。审核记录须绑定同一提案、基础版本及变更内容，审核人、审核时间和意见由服务端保存。模型输出的批准标志无授权效力。
2. 核对提案是否已发布。已成功的同一提案和相同参数返回原版本回执。参数发生变化时拒绝复用旧审批。
3. 对待发布提案，在 Neo4j 同一事务内核对当前版本与审核状态，写入版本、关系实例及发布回执。并发发布只允许一次生效，失败时回滚。
4. 发布后重新读取本体约束，通过 `query_graph` 核验新增关系、来源和条件。发布回执和业务回查结果分别记录。

## 6. 两个 Skill 的联调顺序（草案）

### 维修决策

1. C 组提供脱敏的资料与期望定位，B 组约定 `equipment_id` 与图中实体 ID 的对应关系。A 组先接通 `search_documents`，从 Nexent 中提问并找回原文。
2. 查询历史经验时调用 `search_faultcase` 提取候选，再调用 `query_graph` 核对路径。简单问题已有直接依据时即可结束。
3. 涉及规范时调用 `check_standard`。最终报告列出判断、适用条件、关系路径、逐项证据、冲突与待补资料。维修人员负责最终复核。

### 知识演化

1. 导入已授权资料，先调用 `propose_ontology_update`。已有结构能表达的事实走实例更新流程。
2. 结构提案等待人工确认。获批后，授权发布端调用 `apply_ontology_update`。记录版本变化、审批依据和发布回执。
3. 用原问题回查新关系，再核对一条原有事实，检查新旧引用都可定位。

### A02 首次联调验收

- [ ] 在实际调用工具的 Nexent 容器中确认服务可达，完成 MCP 初始化，能发现已授权的只读工具。
- [ ] Nexent 对话真实触发 `search_documents`。用 `request_id` 对上调用记录，用 `evidence_id` 找到资料原文和版本。
- [ ] 资料不足时返回待补字段，调用异常时显示失败原因。记录一次正常流程和已验证的异常分支。
- [ ] A 组保存脱敏调用记录，B 组核对实体标识和关系方向，C 组核对来源与适用范围。

联调后按服务实际公布的 `inputSchema`、`outputSchema` 和传输方式更新本文，并将通过验收的工具逐项标记为已实现。
