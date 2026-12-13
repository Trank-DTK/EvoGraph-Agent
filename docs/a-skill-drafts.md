# #21 · Nexent 新旧 Skill 草稿对照

2026-12-13，Windows 集成机。用 [B、C 组联调](a-skill-bridge.md) 的模拟审核输出生成两份独立的 Skill，导入本机 Nexent 并回读 SKILL.md、config.json。两份调试草稿均为 version_no=0，未发布。模型使用本机配置的 DeepSeek。原有维修核验和知识演化草稿保持不变。

## 实测结果

同一问题固定 P-07、B、温升告警、dry 和完整性记录。两份草稿都绑定独立模拟 v2 读图库及 fixture 文档工具。旧配置仅允许 HAS_MODEL、CONFIGURED_WITH。新配置追加 CONDITIONAL_ALTERNATIVE，逐边回查增加 D4。两版流程由固定测试模板根据关系配置生成，验证的是指定步骤在平台上的执行，并未测试模型自主发现本体变化的能力。

| 实际执行顺序 | 图谱状态 | search_documents 审计顺序 | 路径证据数 | 答复核对 | 调用顺序 |
|---|---|---|---:|---|---|
| 旧版首次 | pending | D2、D3、D2、D3 | 4 | 通过 | 未通过，出现 parallel_executor 和重复查询 |
| 新版 | ok | D2、D3、D4 | 5 | 通过 | 通过 |
| 切回旧版 | pending | D2、D3 | 4 | 通过 | 通过 |

3 次均执行历史检索和独立 TEST-01 T1 核验，条款状态均为 applicable。旧版核对的是部分路径，R3 排除项不计入路径证据。回退通过再次选用同一份旧版草稿验证。首轮重复调用计入实测，不据此宣称减少了工具调用。三次结果仅适用于这个模拟问题，不能推算通用准确率或维修效果。

[脱敏摘要](run/a-skill-drafts.json) 中 answer_checked 表示已核对完整 JSON 答复、路径状态、按边排序的证据和条款结果。sequence_matches 单列调试事件与来源调用顺序。程序也核对两份 MCP 审计日志、原始快照、工具域和参数。Nexent 的工具事件与本机新增日志依靠独占时段对应，不能凭原始回答单独确认平台执行。

## Windows 复核

在项目根目录执行。第一行使用模拟回执，不需要本机凭据。后三行使用集成机现存的原始回执和日志，不登录 Nexent、不调用模型。

~~~powershell
.\.venv\Scripts\python.exe -B -m unittest tests.test_skill_bridge.SkillBridgeTests tests.test_skill_drafts -v
$rows = Get-Content -Raw -Encoding utf8 docs/run/a-skill-drafts.json | ConvertFrom-Json
$ids = @($rows.run_id)
.\.venv\Scripts\python.exe -B -m scripts.skill_drafts --check @ids
~~~

请把旧版、新版和回退的三个调试编号放在同一次 `--check` 中。程序会检查调试编号是否重复，并核对不同对话的文档与图谱 MCP 请求编号是否有重叠。同一次图查询的开始和结束记录必须共用编号。单独核验一份回执无法证明多次运行相互独立。

若需新对话，先按 [维修核验](review.md) 和 [独立读图](trial.md) 确认本机 Nexent、8002 的 evograph-fixture 和 8005 的 evograph-trial-reader 可用。只使用 search_faultcase、query_graph、search_documents、check_standard 四个只读业务工具，不需要 8004。原项目 .env 的 CHAT_MODEL 对应平台模型显示名。Nexent 邮箱和密码在终端交互输入，不写入仓库。

~~~powershell
.\.venv\Scripts\python.exe -B -m scripts.skill_drafts --prepare
.\.venv\Scripts\python.exe -B -m scripts.skill_drafts --run before
.\.venv\Scripts\python.exe -B -m scripts.skill_drafts --run after
.\.venv\Scripts\python.exe -B -m scripts.skill_drafts --run before
~~~

--prepare 仅创建或校验草稿。每次 --run 发送一轮计费调试，不自动重试。逐条运行，遇到异常先检查日志。首次运行无需预建 fixture.jsonl 或 trial-reader.jsonl。程序分别从各文件原有末尾读取新增记录，缺失的文件从头读取。调用后任一文件缺失或无新增记录时会报错。两份日志都有新增记录后，程序在核验前保存本机 logs/skill-debug-*.json，若执行顺序异常则返回非零退出码。可使用 --check 加相应 debug 编号复核。原始回答、账号和密钥不交付。

## 边界与后续验收

- 仅含关系编号、类型缺失或格式异常的本体事件经域和摘要校验后进入 manual_scope，不生成补丁。事件摘要或域不符仍拒绝处理。
- 已验证本机 Skill 导入、草稿调用、切回旧版和工具来源。仍需真实人工确认才能按团队流程发布 Skill。没有覆盖其他团队成员的独立验收、线上订阅和原提案发布。
- 此处的新旧配置使用同一个独立 v2 库。A3 原提案的发布状态只认 [集成机原提案回执](trial.md)，不能用这三次对话代替。
