# 工程结构与三组接口

[返回任务总表](README.md) · [C 组交接说明](https://github.com/Trank-DTK/EvoGraph-Agent/blob/61f4c92443771d8f26e2b0b52b071c86d342e729/docs/handoff.md) · [已有维修 Skill](https://github.com/Trank-DTK/EvoGraph-Agent/blob/61f4c92443771d8f26e2b0b52b071c86d342e729/skills/maintenance-review/SKILL.md)

**联调基线**　C 组已有接口按 `api.md` 0.3.0 与[代码版本 61f4c92](https://github.com/Trank-DTK/EvoGraph-Agent/tree/61f4c92443771d8f26e2b0b52b071c86d342e729) 核对。证据包格式为 `evograph-c/0.3`。平台联调结果需另行记录。

| 交接内容 | 当前状态 | 对应任务 |
|---|---|---|
| C → A 的文档检索、历史工单检索与规范核验 | Python 方法已实现。封装 MCP 时保留第 2 节的参数、返回结构和业务状态 | C2 [#8](https://github.com/Trank-DTK/EvoGraph-Agent/issues/8)、A2 [#2](https://github.com/Trank-DTK/EvoGraph-Agent/issues/2) |
| C → B 的证据包及增量同步 | 按第 3 节读取当前快照，候选关系需审核后发布 | C1 [#7](https://github.com/Trank-DTK/EvoGraph-Agent/issues/7)、B1 [#4](https://github.com/Trank-DTK/EvoGraph-Agent/issues/4) |
| B → A 的图查询、变更提案与受控发布 | [B2 提案与发布](../b2-ontology.md)、[B3 多跳查询](../b3-graphrag.md)已接入 [MCP 联调](../trial.md)，发布接口仅在可信端测试 | B2 [#5](https://github.com/Trank-DTK/EvoGraph-Agent/issues/5)、B3 [#6](https://github.com/Trank-DTK/EvoGraph-Agent/issues/6)、A2 [#2](https://github.com/Trank-DTK/EvoGraph-Agent/issues/2) |

如需修改接口，请在对应 Issue 中说明变化、受影响的调用方和新旧样例，并随代码同步更新本页及测试。

## 1. 代码放在哪里

方案 V0.3 中的旧 GraphRAG 目录仅作复用线索。开发以 EvoGraph-Agent 现有目录为起点，按任务新增模块。新目录在对应功能落地时再建。

| 路径 | 状态、负责人 | 边界 |
|---|---|---|
| `data_pipeline/parsers.py`、`evidence/bundle.py` | 已有，C | 解析资料、分配 ID、显式别名归一、生成候选。原始快照只读 |
| `evidence/tools.py`、`evidence/review.py` | 已有，C | 三个只读方法和本地预核验。C 不负责监听网络端口 |
| `examples/public/`、`examples/fixture/`、`docs/run/` | 已有，C | 前两者为输入，后者保存交付时的快照和预期。复跑输出写到 `build/` |
| `skills/maintenance-review/` | 已有，C 起草、A 部署 | 提问分流、只读工具、报告和缺证处理。由 B 核对图谱条件 |
| `scripts/`、`tests/` | 已有，分模块维护 | 沿用读图脚本、现有单元测试。A 补 Windows 入口，B、C 补各自的业务测试 |
| `contracts/` | 提议，A 维护、三组评审 | 共用请求、返回和错误样例。直接引用现有证据包，避免维护第二套格式 |
| `graph_reasoning/` | B1、B3 已实现，B | 导入校验、Neo4j 存取、快照差异、已发布事实查询、多跳条件核对与证据回查 |
| `evolution/` | B2 已实现，B | 本体草案、表达缺口、提案、审核校验、版本和事务发布 |
| `mcp_server/` | 已实现，A | 工具注册、鉴权、参数校验、快照绑定、超时和日志。业务判断调用 B、C 的函数 |
| `skills/knowledge-evolution/` | 已部署为本机模拟草稿 | 发起提案、等待独立人工审核、受控发布、回查。C 复核来源与规范 |
| `data_local/`、`build/` | 本地使用 | 分别保存受限资料和运行产物。不要提交原件、密钥、模型凭据和未脱敏日志 |

旧项目中的 MiniRAG 仅在确认来源、许可、版本和复用价值后引入。现有检索方法可先支撑联调，无需把旧项目全量合入。

## 2. 从一条真实查询开始

**首个共同验收点**　让 Nexent 对话发起 `search_documents`，在公开资料 N2 中查到 Columbia 相关单元并展示原文位置。A 保留真实工具轨迹，C 核对返回表格，B 随后用同一证据验证已发布的 `HAS_UNIT`。

```text
Windows 集成机（建议部署）
  WSL 2 / Docker 内的 Nexent
    └─ Skill 选择工具 → Windows 上的 MCP 服务（A）
         ├─ EvidenceTools（C）→ 服务端绑定的授权快照
         ├─ query_graph（B）→ Neo4j 已发布的关系与版本
         └─ 演化提案（B）→ 等待独立人工审核 → 受控发布 → 回查
```

A 先验证 Windows 进程可查本机 Neo4j，再从实际请求容器验证 MCP 服务可达，最后从 Nexent 对话复跑。容器内的 localhost 指向容器本身。传输方式、端口、模型名和鉴权以联调结果填写。C 的文档没有约定 HTTP 地址。

### 已有的 Python 调用

在包含上述远程提交的仓库根目录，用已授权的公开快照试读。服务端为每个授权范围绑定独立的包。切换快照时重新构建工具实例，不能让模型传入文件路径。

```python
from evidence.bundle import load
from evidence.tools import EvidenceTools

tools = EvidenceTools(load("docs/run/public.json"))
reply = tools.search_documents(
    question="Columbia", asset_ids=["N2"], missing_fields=["unit_id"], limit=1
)
by_id = {row["evidence_id"]: row for row in reply["evidence"]}
for hit in reply["data"]:
    row = by_id[hit["evidence_id"]]
    print(row["asset_id"], row["asset_version"], row["locator"], row["review_status"])
```

`api.md` 的单条示例预期命中 N2，版次 `extract-1`。已有 [public-02](https://github.com/Trank-DTK/EvoGraph-Agent/blob/61f4c92443771d8f26e2b0b52b071c86d342e729/docs/run/cases/public-02.json) 用 `roles=["observation"]`，未限制为一条。核对时使用各自的请求和断言。

| C 的现有方法 | 请求字段与默认值 | A 需要保留的语义 |
|---|---|---|
| `search_faultcase` | device、symptom、model、revision 默认空串，aliases 默认 null，limit 默认 5 | 设备或现象任一命中即可召回。仅型号与版次不召回。保留 fields、similarities、differences、evidence_ids |
| `search_documents` | question 默认空串，asset_ids、missing_fields、roles 默认 null，limit 默认 8 | 范围取交集，null 表示该维度不再缩小，空的资产或角色列表无命中。score 是排序分。按 ID 关联证据 |
| `check_standard` | object_type、version、item、standard_id 默认空串，facts 默认 null | 明确对象、条款版次和核对项。多标准时指定标准号。未知事实省略，布尔值不当作整数或文本 |
| `evidence.review.assess` | bundle、device 必填，candidate、symptom 默认空串，facts、standard 默认 None | C 的本地预核验。返回 data.source 为 local_evidence_only，不注册为图查询，不充当平台运行结果 |

两个检索方法的 limit 都是 1 至 100 的整数。文档角色为 fault、document、observation、configuration、fitment、plate、standard。资料权限由服务端限定，不能仅靠模型传过滤条件。故障卡和条款方法没有 asset_ids 参数，必要时应提前装载范围更小的授权包。

**统一返回**　`{status, data, evidence, warnings, missing_fields}`。三个只读工具的 data 是数组，assess 的 data 是对象。evidence 按 ID 去重。warnings 给复核人看，missing_fields 去重排序。空缺失列表无法单独证明合规。

| 场景 | 状态与处理 |
|---|---|
| 检索 | `ok / pending / not_found`。ok 也可能包含未复核项，逐项检查。补检只计算截断后已核对的字段 |
| 条款 | 汇总优先级为 `conflict > pending > applicable > not_applicable`，保留逐条 card、matched、conflicts、missing_fields、evidence_ids。范围不符与违反要求分开解释 |
| 本地预核验 | `supported / pending / conflict`。supported 仅表示本地资料支持列为候选 |
| 运行异常 | 参数类型、范围或文件异常由 A 转为工具错误，保留追踪编号，隐藏本机路径和凭据。不要伪造业务结果 |

**证据回查**　图谱边有 evidence_ids，文档检索没有 evidence_id 入参。按同域同版资料限定范围，再用 ID 匹配。若排序截断导致目标缺失，服务端可通过已授权的活动证据索引核对，仍找不到则标为待核。业务缺口最多补检一次。

## 3. C 到 B 的快照交接

以 [bundle.py](https://github.com/Trank-DTK/EvoGraph-Agent/blob/61f4c92443771d8f26e2b0b52b071c86d342e729/evidence/bundle.py) 为准。load 读取现有快照。build 使用完整清单和可选的 previous 旧包对象。assets 与 evidence 可保留历史，active_versions 决定当前活动版次。schema 是格式版本，asset_version 是资料版本，revision 是设备修订版，标准 version 及图谱 ontology_version 各自独立。

| 数据域 | 可用的复核标记 | 演示边界 |
|---|---|---|
| public | source_checked | 已有 Columbia、Argo 摘编和条款。文本、表格可查。不能据此宣称真实适配或事故发生时已满足所选规范 |
| fixture | fixture_checked | 自制图文、工单和模拟条款。before 与 fixture 均属此域，用于验证缺证、变化及边界 |
| local | reviewed | 只在获授权环境处理，默认 pending。授权与脱敏由人工复核 |

1. 先核对 schema、dataset、active_versions。用 `active(bundle)` 选择活动证据，再用 `checked(record)` 判断复核状态。禁止跨域合并。按域和版本保留历史。
2. 继承 entities 的 entity_id、type、name、aliases、properties、evidence_ids。只用明确别名归一，版本冲突留待核对。
3. 按 relations 的 relation_id、source_entity_id、target_entity_id、type、conditions、evidence_ids 导入候选。C 输出的 status 为 candidate，ontology_version 为 null。B 保留原记录，在独立的发布记录里绑定审核、版本和来源。
4. 新旧包按关系 ID 比较，另查同一 ID 的证据集增减、复核变化、退出活动范围的证据和条款映射。失去有效来源的边要退出当前判断，历史仍可审计。
5. standard_mappings 关联 issuer、standard_id、title、version、clause、object_type、item、scope、requires、text、evidence_ids。分别检查本体映射是否有效及本次事实是否适用。

**图像交接**　A 输出 engine、image_sha256、width、height、lines。每行保留 text 和以左上角为原点的像素框 box，可附 confidence、uncertain。C 以从 1 开始的行号写 reviewed_lines，保留原值。原图尺寸、摘要均须吻合。

**新增资料的实际差异**　提交内的 before 有 7 条候选关系，fixture 有 8 条。唯一新增的 `rel-f3517229b65e525a36cb2896` 类型为 `CONDITIONAL_ALTERNATIVE`，条件为 model=M、revision=R2、environment=dry。它是模拟事实。只有当前本体缺少这种关系或约束时，才需要结构变更。

## 4. A 与 B 的工具接口

以下工具沿用五字段返回。身份、数据域、快照、运行编号与权限由服务端注入。模型不能提供数据库语句、批准标记或任意文件路径。B2 对应 `evolution.service.Evolution` 的两个同名方法，初始版本传 v0。审核命令不能注册为智能体工具。A 组接入时分开构造提案端和授权发布端，详见[交接说明](../b2-ontology.md)。

图查询入口为 `graph_reasoning.query.GraphTools.query_graph`，A2 可绑定同模块的异步只读后端 `GraphReader`。每条边含 `status=published` 和发布时的 `published_ontology_version`。单项事实查文档，历史线索查工单，涉及适配时再查图并单独核对规范。详见[分流规则与接入示例](../b3-graphrag.md)和[可复跑的输入输出](../run/b3-graph.json)。

| 工具与角色 | 请求 | 返回 data 与状态 |
|---|---|---|
| `query_graph` 只读 | start 必填，target 可选，relations 是关系白名单子集，max_hops 为 1 至 3，默认 3，facts 为核实过的条件 | 对象含 dataset、snapshot_version、ontology_version、paths、partial_path、excluded。逐边含 relation_id、type、source、target、conditions、matched、ontology_version、evidence_ids。状态 ok、pending、conflict、not_found |
| `propose_ontology_update` 提案 | asset_ids 非空数组、base_version 必填 | 对象含 classification、proposal_id、changes、evidence_ids、base_version。状态 proposed、instance_only、no_change、pending。未生成提案时 proposal_id 为空 |
| `apply_ontology_update` 受控发布 | proposal_id、base_version、review_record_id 必填 | 对象含 proposal_id、ontology_version、affected_ids、replayed。状态 applied、rejected、stale、pending。权限错误单独返回 |

例一，在测试域向已发布图谱查路径。start、target 由 B 解析为域内实体，调用端提供的条件需有可核对来源。

```json
{"start":"P-07","target":"B","relations":["HAS_MODEL","CONFIGURED_WITH","CONDITIONAL_ALTERNATIVE"],"max_hops":3,"facts":{"environment":"dry"}}
```

例二，在测试域针对新增 D4 提案。下列 v1 是示例值，实际取当前已发布版本。

```json
{"asset_ids":["D4"],"base_version":"v1"}
```

**发布流程**　审批记录绑定数据域、提案内容、基础版本、审核人、决定和时间。发布前检查活动证据、提案状态和版本。重复提交同一项已成功的批准请求返回已有结果。其余变更在同一事务中写入版本、关系、审核状态。保留驳回与失效原因。

**配置差异**　现有 [config.json](https://github.com/Trank-DTK/EvoGraph-Agent/blob/61f4c92443771d8f26e2b0b52b071c86d342e729/skills/maintenance-review/config.json) 选择 public 和 N1、N2、N3、S1，但关系列表是模拟适配路径的三种关系。public 快照实际只有 HAS_HISTORY 和 HAS_UNIT 两种候选关系。A 应给公开查询和模拟演化分别配置授权包、关系、条款与版本。不可为跑通测试直接混用两套资料。

## 5. 联调验收顺序

| 检查 | 执行者 | 可以证明什么 |
|---|---|---|
| public-01、02、03 与 test-02 离线重跑 | C，另一名队员复核 | 现有方法预期依次为 ok、ok、pending、supported。最后一项仅为本地模拟判断 |
| Nexent → MCP → public N2 | A、C | 平台真实调用成功，有可定位的证据 ID |
| 公开 HAS_UNIT 审核入库并回查 | B、A | 图谱返回的来源与 C 的活动证据同域同版 |
| 缺 D4 → 加入 D4 → 审核发布 → 换版本或缺字段 | B、A、C | 在隔离的测试域内验证流程和边界，另记本体究竟有无结构变化 |
| 获授权的真实多模态核验 | C、A | 真实设备的文本、图像与表格可以相互核对。缺失材料如实登记 |

最终报告应给出判断与适用范围、关键证据、实际路径、规范核验和待确认事项。历史工单只提供线索。正式维修和合规决定留给授权人员。
