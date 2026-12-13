# C 组四项创新验收与跨组交接

基于 #15 的 f2c2797，供 #9 复跑。全部输入为仓库 fixture、公开摘录和脱敏归档。Python 标准库即可运行。新一轮候选规则及发布范围以下文为准，早期 [沙盘文档](c-workbench.md) 仅描述资料预判。

~~~powershell
python -X utf8 -m unittest tests.test_evidence tests.test_crosscheck tests.test_innovation tests.test_alignment tests.test_workbench tests.test_lifecycle
python -X utf8 -m evidence.acceptance --out build/acceptance-01
python -X utf8 -m evidence.workbench --interactive
~~~

首条命令覆盖 124 个 C 组及接口测试。第二条命令生成新目录，重复运行时更换目录名称。comparison.html 可离线选择并排展示的方案，summary.md 提供统计，report.json 保存完整模拟输入、输出、差异、版本和授权演练。交互命令仅用于本地证据预判。不要用本地 supported 代替图谱发布、专业判断或实际批准。

## 对接 A3

可选命令为 `python -X utf8 -m evidence.acceptance --handoff build/handoff.json --out build/acceptance-02`。只接收 [A 组交接](trial.md) 默认四次运行的脱敏 check_handoff JSON。C 侧核对其中两条 trial 记录的角色、调用、证据与编号及两组图状态。另两条维修记录由归档检查独立核验。自定义新运行需先同步可信归档。输入应由集成机可信人员交付，格式校验无法鉴别伪造摘要。

仅 imported_handoff 使用导入结果。其余为固定模拟对照。未导入时该字段为空。A 组 proposer 的 pending、approved、rejected 均为 v1，7 条边，替代关系不可见。applied 对应 v2、8 条边。separate_simulation 是独立演练。缺交接信息时 Task 返回待核验且全量重算。交接摘要只提供模拟 P-07 的发布范围，复算使用本地证据，不会远程调用 Neo4j。

## #19 演化选择

[release.py](../evidence/release.py) 将模拟 D4 表格第 2 行的 A → B、Part → Part、M、R2、dry 和独立 TEST-01 条款作为硬约束。支持输入候选及逐项语义回调，空候选或语义不清转人工。默认离线样例没有调用模型。按受影响结构定义数、修改成本、结构复用率依次比较。成本为定义数乘 2 再加条件数，复用以沿用的两个端点相对表述所需结构数计算。权重为演示假设，实际迁移成本和模型质量未知。

|候选|定义数|成本|结果|
|---|---:|---:|---|
|有向条件边|1|5|保留并推荐|
|规则实体和两条关系|3|9|语义可表达，需另做 B2 迁移|
|省略 R2 的关系|1|4|硬约束淘汰|

既有结构可表达时走 instance_only，不抬升版本。只有 B2 可执行的有向边候选允许交接。依次由不同角色调用 bind_pending、review_bound、publish_reviewed。审核理由绑定比较摘要，B2 重新检查当前快照、审核与发布分离及幂等性。receipt_event 以同一回执生成稳定事件编号。实际发布由 B2 负责，服务端应保留原回执以便消息投递失败时重放。归档演示通过既有 B2 模拟审核检查，未把该审核当作本轮候选评审。适配器使用模拟服务测试。

## #20 方案对照

[Task](../evidence/task.py) 用 run(inputs) 创建方案，run(parent=plan_id, edits={"facts":{"environment":None}}) 派生方案。refresh(summary, event) 切换知识依赖。新建任务隔离资料域、快照、Skill、图状态与缓存。条件仅进入方案，不写入图。记录六个阶段、输入摘要、依赖、重算与复用原因以及任务、方案、报告 ID。切换版本或交接范围保守全量失效。

|快照 2 下的情景|结果|缺口|复用 / 重算|
|---|---|---|---|
|v1 待审，dry|pending|fitment_evidence|0 / 6|
|v2 已发布模拟，dry|supported|无|0 / 6|
|v2 删除环境|pending|environment|3 / 3|
|v2 wet|conflict|无|3 / 3|

本轮 Windows Python 3.8.9 同机运行，dry 切换到未知 15 轮。局部组复用 45 步、重算 45 步，均值 909.43 微秒。全量组重算 90 步，均值 872.96 微秒。逐轮完整记录一致。计时覆盖决策与结果复制，排除会话初始化、外围报告包装、网络与模型。此次局部组耗时略高，不能据此声称端到端加速。

## #21 技能更新

[coordination.py](../evidence/coordination.py) 读取 maintenance-review 与 knowledge-evolution 的模板和配置。限定 fixture 关系白名单、工具参数、必需核验步骤、域与摘要。旧配置模拟缺少第三跳，局部更新追加 CONDITIONAL_ALTERNATIVE。模拟审核导出新配置和回退副本，同一任务从 pending 变为 supported，本地 search_documents 逐边回查从 2 次变为 3 次，新增 D4。无关变化跳过，未知范围转人工。维修流程只读。结构缺口交给知识演化工作流生成待审建议，普通缺证、超时和误读分别进入补检、重试和澄清。未自动导入 Nexent。

## #22 历史影响

[Ledger](../evidence/ledger.py) 将现有决策快照及其反向索引保存在 SQLite。按授权域、原编号、资料版次、条款、实体、适用字段和本体版本查询。事件包含旧版、新版、生效时间、来源与变更摘要。按旧 ID 命中直接引用，按全部 scope 条件匹配新增限制。到期前不入账，需由上游在生效后再次送达。原判断时间早于变更时仅标记再次使用的风险。待复核、人工授权记录和新报告分别保存。新报告仍需人工确认，不能自动推翻旧判断。

模拟报告 A 对应 P-07/B，B 对应 P-07/C，C 对应 P-08/C。三项事件在同一组报告各回放两次。

|变更|应命中|实际|误报 / 漏报 / 重复提示|
|---|---|---|---|
|旧 D4 证据撤换|A|A|0 / 0 / 0|
|新增 P-07、M、R2 限制|A、B|A、B|0 / 0 / 0|
|无关设备 P-99|无|无|0 / 0 / 0|

模拟撤回同时移除 D4 活动证据并核对图中第三跳不可见，授权后 A 从 supported 变为 pending。示例使用临时 SQLite 文件并导出结果，持久使用应由可信宿主提供数据库位置、事件来源与操作员授权。该集合只有 3 份报告，不能推断生产准确率。

### PR #24 复核修复

~~~powershell
python -X utf8 -m unittest tests.test_lifecycle.RecheckRegression -v
~~~

本组回归从 P-07 的 TEST-01@T1/1 报告开始。仅刷新 P-99、只提供事件编号、传入错误版本或其他条款时，原报告保持 needs_review，不写入新报告或签核记录。其他事件加载的同名版次也不能替代目标变更。

在可信本机准备仅含 D5 的独立 fixture 清单和新版条款 JSON，调用 `task.refresh(summary, event, standard_manifest=path)`。程序按原始快照验证 A3 交接，并单独从清单构建本地条款。不会改写 A3 归档或声称其已验证 T2。随后使用原任务和目标事件的人工授权调用 `ledger.recheck`，全量重算时只替换原标准版次。写库前核验新报告的标准编号、条款、发布方、核对项、适用对象和实际引用证据。

正例中新版要求额外确认，原判断 supported 变为 pending，缺少 second_confirmation。该结果表示已执行新版判断，仍需人工签核，不是合规批准。重复调用返回首次复核记录。当前 fixture 支持 D5 标准换版、D4 显式撤回和本体版本变化。其他尚无可信加载入口的事件仅保留待复核提示。
