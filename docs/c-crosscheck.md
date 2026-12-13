# C 组联调复核与初赛指标底稿

2026-12-13，基于主线 366d6ca。复核脚本只读仓库内的归档，重新运行 C 组案例。未连接比赛平台或业务数据库，未代替团队异机复跑。

## 如何复现

仓库根目录使用 Python 标准库。保留 Git 检出的原始换行，A 组轨迹按文件字节计算 SHA-256。若提示 snapshot mismatch，先检查换行和快照版本，不要改写历史轨迹。

~~~powershell
python -X utf8 -m unittest tests.test_evidence tests.test_crosscheck tests.test_innovation
python -X utf8 -m evidence.crosscheck
~~~

[结果 JSON](run/c-crosscheck.json) 与 [代码](../evidence/crosscheck.py) 对应。遇到不一致，程序报错并以非零状态退出。脚本对照固定验收案例，新增轨迹或更换测试输入时应同步更新预期。

## PR #15 评审复验

单独运行 `python -X utf8 -m unittest tests.test_crosscheck.ArchiveRegressionTests -v`。异常输入只修改内存副本。测试调用完整 audit() 检查错误记录被拒绝，并将正常复跑结果与 c-crosscheck.json 逐字段比较。

|核查点|反例|修复后的行为|
|---|---|---|
|[跨边版次](https://github.com/Trank-DTK/EvoGraph-Agent/pull/15#discussion_r4901525112)|输入 M2 或 R3，或将第二跳换成有真实证据的 R3 配置并同步 matched|按每条路径的铭牌关系绑定型号和版次，独立比较输入、各跳条件和匹配值。R3 可作为排除项，不能作为 R2 路径的中间边。assess 返回 conflict，并列出双方的值和铭牌证据|
|[关系引用](https://github.com/Trank-DTK/EvoGraph-Agent/pull/15#discussion_r4901525113)|D4 引用有效的 D1 工单，或将关系和出处同时换成另一组有效编号|快照 1 使用 before.json，快照 2 使用 fixture.json。核对该步资料、受影响的关系集合及每条关系的完整证据，再用 B2 的 infer 复算结构变化及版本|
|[审核分离](https://github.com/Trank-DTK/EvoGraph-Agent/pull/15#discussion_r4901525116)|审核和发布同人、空白身份或实例更新跳过复核|三个步骤均检查非空身份，按统一字符宽度、首尾空白和大小写比较。另核对审核记录摘要、提案编号与回执的快照及本体版本|
|[历史工单](https://github.com/Trank-DTK/EvoGraph-Agent/pull/15#discussion_r4901525118)|只替换 D1 摘录，或在原文中改掉设备号|使用数据流水线的 sections 解析单条工单并核对结构化字段。资料不一致时本地预核验返回 pending 和 snapshot_review|

核验只证明测试归档内的对应关系。身份字符串和摘要不能证明真实操作者身份或组织权限，仍须由发布服务执行鉴权。此复跑依赖仓库内的 evolution/inference.py 和 graph_reasoning/snapshot.py，无需启动 Neo4j。

## #7　Columbia 资料核查

|对象|可回查来源|可支持的判断|
|---|---|---|
|COL-MSB|[N1 事故摘要](https://www.ntsb.gov/investigations/Pages/DCA00MM030.aspx)，[中文卡片](../examples/public/columbia.md)|主配电板事故，保留原因的不确定性|
|单元 10 和 12|[N2 摘编表](../examples/public/units.csv) extract-1，B2 与 B3|两行均属于同一项目编号，单元编号不同|
|配电板图像线索|[NTSB/MAR-01/02 的 PDF 第 25 页](https://www.ntsb.gov/investigations/AccidentReports/Reports/MAR0102.pdf#page=25)，印刷页 17，Wreckage 首段及图 6 图注|图注涉及 8 至 12 号单元，不能由此确认具体型号、修订版或备件适配|

已核对报告正文和图注，仅保留定位。依据 [NTSB 使用说明](https://www.ntsb.gov/about/policies/pages/policies.aspx)，照片需另核权属。目前无已授权的同对象铭牌、配置和厂商适配文件，公开域只统计文本与表格。模拟域 D2 的 Windows OCR 和校正记录不得用于补齐公开域。取得真实图后，A 回传图像哈希、尺寸及逐行像素框，C 核对编号、型号和版次后才交 B 更新快照。

## #2、#3、#8　接口与判定

- [A 组两份脱敏轨迹](review-traces.json) 各含两次工具调用。公开域核对 46 CFR 2024-10-01，缺 subchapter_j_applicable，补检一次无结果，维持待确认。模拟域历史卡和文档均指 D1，只能说明历史线索。该轨迹仅含摘要，不能证明最终回答的每个字句。
- [A2/B1 单跳记录](a2-b1.md) 和 [B3 公开路径](run/b3-graph.json) 可按 N2、B2、ev-2eb91e713bc77bd29a5d7bc4 人工对照。公开表有两行，该次图查询只返回单元 10。不要将另一行作为已发布结论。A2/B1 的文字记录不计作第三份机器校验轨迹。
- 基础 Skill 关系修正为 HAS_HISTORY、HAS_UNIT。A 的 skill_config 已按域覆盖关系，保留模拟域 3 跳上限。三个 C 组接口及 evograph-c/0.3 无变更。继续使用 [A 组部署流程](review.md)，避免同一智能体挂两个同名工具。
- 图查询样例复核公开 1 条边、模拟 3 条边及模拟 1 条排除边。核对源和目标、条件、版次、复核状态及对应摘录和定位。v2 查询可包含在 v1 发布且仍有效的边。模拟环境 dry 必须来自独立事实。
- 六个 [模拟案例](run/cases/) 与 B3 汇总的输入、状态、缺失字段和跳数一致。test-01 缺 D4，02 支持候选，03 修订冲突，04 缺修订版，05 缺环境，06 路径完整但条款冲突。汇总记录只检查调用证据集合，完整逐边检查使用 B3 两份含 paths 的输出。

## #9　可用于作品信息表的统计

|数据域|本地场景通过|预列字段有据|活动资产 / 片段|已保存的平台轨迹|
|---|---:|---:|---:|---:|
|公开摘编|4 / 4|5 / 5|4 / 6|1|
|模拟测试|6 / 6|11 / 11|7 / 17|1|

[统计代码](../evidence/demo.py) 按预列字段断言次数计数，重复出现分别计。案例通过包含预期的冲突和缺证，不代表诊断准确率。[B2 演化记录](run/b2-evolution.json) 含 3 个模拟审批步骤。v1 初始化 8 项结构，另一次仅更新实例，v2 增加 1 种条件替代关系。审批前与旧快照均查不到该关系，发布后能查到。重复回放不重复计数。没有真实业务审批数量可报。

提交前仍需核对正式模板、资料展示许可、团队异机复跑、B2/B3 的 Nexent 调用与审批回执，之后由报名负责人核对正式通知并提交。
