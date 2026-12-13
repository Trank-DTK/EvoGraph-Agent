# A 组 · 知识变更与 Skill 双向联调

[任务 #21](https://github.com/Trank-DTK/EvoGraph-Agent/issues/21) · [运行入口](../scripts/skill_bridge.py) · [本机脱敏记录](run/a-skill-bridge.json) · [回归测试](../tests/test_skill_bridge.py)

## 已验证范围

2026-12-13 在 Windows 上使用 test-02 固定输入，P-07、候选 B、dry、记录完整。图谱与规则均为虚构示例。三个环节的数据来源不同，不能拼成同一次人工发布。

| 环节 | 输入及操作 | 实测结果 |
|---|---|---|
| 变更建议 | 读取 [B 组 #19 模拟发布事件](run/b-minimal-evolution.json) 的 published.event，调用 [C 组协作模块](../evidence/coordination.py) | 本体 v1 → v2，模拟旧配置仅允许前两跳。局部更新增加 CONDITIONAL_ALTERNATIVE，保留原配置和必要核验。instance_only 事件不改配置 |
| 正向复核 | 在独立 v2 读图空间依次加载旧配置、模拟审核导出的新配置、回退配置，使用相同输入调用本地工具实现 | 旧配置为 pending，缺 fitment_evidence，核对 D2 与 D3。新配置为 ok，增加一次 D4 原文回查，三跳合计 5 个证据。两轮历史检索成功，条款均为 applicable。回退后结果恢复，图谱未变 |
| 反向反馈 | 将模拟 v1 结构缺口、执行摘要、D4 证据、方向和条件交给知识演化端，在新建的随机测试空间调用 B 组 propose_compared_update | 推荐有向边，提案为 pending，未审核、未发布，本体 v1、7 条已发布关系。重复送达返回相同提案编号 |

维修工作流只读。反馈由独立的知识演化端处理，提交前重建原始执行和候选建议。缺证走补检、工具超时走重试、误读走澄清。事件摘要、条件或域不符会停止，有关性未知则交人工。脚本核对本地工具签名，Skill 审核使用模拟身份。记录中的 supported 仅表示有资料支持列为候选。

## Windows 复跑

在仓库根目录执行。前两行只用本地文件，第三行读取测试库并创建独立的模拟空间。输出路径须尚未存在。

~~~powershell
.\.venv\Scripts\python.exe -B -m unittest tests.test_skill_bridge.SkillBridgeTests -v
.\.venv\Scripts\python.exe -B -m scripts.skill_bridge --out build/skill-offline.json
.\.venv\Scripts\python.exe -B -m scripts.skill_bridge --test-db --out build/skill-neo4j.json
~~~

第三行使用 [A3 演练](trial.md) 已有的独立 reader、build/fixture-services.json 与 .env 中的 B1_TEST_PASSWORD。固定测试端口 17687。初始化仅在新空间模拟原七条关系的基线，不读取原提案空间的审核凭据。每次带 --test-db 执行都会新建一个空间，待审记录留在测试库。按 [B1](b1-neo4j.md) 配置测试进程环境变量后可单独运行 `python -m unittest tests.test_skill_bridge.PendingBridgeTests -v` 检查重复反馈。

## 给 C3 的材料

- 对照 config、rollback 和 steps 查看配置差异与原因。skill_versions 是模板及配置的摘要，local_replay 中的 skill_version 是执行配置摘要。
- 对照 neo4j.reader.before / after 的 source_checks 查看真实工具返回的证据编号。neo4j 为 null 表示仅跑了离线检查。
- feedback 保存执行摘要与必要语义，neo4j.fresh_namespace.submission 标明待审状态。完整提案号、凭据与登录身份不进入报告。
- 此入口只消费仓库固定模拟事件，未做在线事件订阅、真实人工 Skill 审核或 Nexent 草稿导入。未调用在线模型，未发布集成机 D4。后续的 [Nexent 草稿实测与回退](a-skill-drafts.md) 单独记录，真实人工审核仍需另行确认。
