# 从适配表到交接记录

对应 #49、#50。可编辑稿见 [开发设计文档](EvoGraph-Agent-design.docx)。[输入和真值](../examples/b-validation.json) 与 [本次运行记录](run/b-validation.json) 分开保存。公开调查和模拟设备使用不同的资料包。

## 重建样本与运行

在仓库根目录或样本包解压目录中使用 Python 3.11 执行以下命令。已有开发环境可跳过第一行。复核直接读取归档响应，无需模型密钥、Nexent 或 Neo4j。

~~~powershell
python -m pip install -r requirements.txt
python -X utf8 -m scripts.b_validation --traces docs/run/d4-traces.json --out build/b-device.json
python -X utf8 -m unittest tests.test_b_validation tests.test_d4_device
~~~

对照 build/b-device.json 与 docs/run/b-validation.json，检查 snapshot、options、screening、arms、evidence 及 device。归档的模型耗时应完全一致，本机筛选和检索耗时会有波动。不带 `--traces` 时仅评测离线样本，device 留空。不要用 Excel 另存 CSV，字节变化可能改变证据编号。

如需重新分发，在已提交改动的 Git 仓库根目录执行以下 PowerShell 命令。压缩包包含评测所需的源码、样本、原始响应、逐次记录、测试和设计文档。

~~~powershell
git archive --format=zip --output=EvoGraph-samples.zip HEAD `
  requirements.txt examples/public examples/fixture examples/b-validation.json `
  docs/sources.md docs/b-validation.md docs/EvoGraph-Agent-design.docx `
  docs/run/b-validation.json docs/run/d4-traces.json docs/run/d4-calls.json `
  scripts/b_validation.py scripts/d4_device.py `
  tests/__init__.py tests/test_b_validation.py tests/test_d4_device.py `
  data_pipeline/__init__.py data_pipeline/parsers.py `
  evidence/__init__.py evidence/bundle.py evidence/demo.py evidence/lineage.py evidence/review.py evidence/tools.py `
  evolution/__init__.py evolution/comparison.py evolution/inference.py evolution/service.py `
  graph_reasoning/__init__.py graph_reasoning/snapshot.py graph_reasoning/store.py
~~~

- [公开资料清单](../examples/public/manifest.json) 收录 N1、N3 事故摘要、N2 团队摘编表和 S1 条款。原始报告、位置和使用范围见 [来源清单](sources.md)。重建 N2 时在印刷页 17 查图 6 和受损情况，再分别读第 18、20 页的单元说明，沿用 units.csv 中的列名、行序和脚注。
- [模拟资料清单](../examples/fixture/manifest.json) 收录工单、三张合成铭牌及识别记录、配置表、适配表和测试条款。均为项目自制。样本不含私有轮机语料、原始会话、账号或凭据。

## B1　少量样例下的本体构建与消融

1. 先排除 D4，用 D1、D2、D2-08 和 D3 中的 7 条关系建立 v1。设备关联型号和历史工单，型号关联配置部件，工单关联曾用部件。实体用稳定编号连接，别名须由清单明确声明。每条关系带证据编号，能查回资产版本和位置。旧工单无法单独证明当前适配性。
2. 加入 D4，读取第 2 行。A2、B2 指定 A 到 B 的方向，C2 至 E2 要求型号 M、修订版 R2、环境 dry。F2 限制方向。D5 单独检查资料是否完整。评测复用项目的建包、快照、提案和比较逻辑，在内存中计算。实际入库和分权发布流程见 [建图](b3-graphrag.md) 和 [本体审核](b2-ontology.md)。
3. 两个模板分别用有向边、规则节点表达同一事实。补入五个反例，依次漏掉修订版、型号、环境，反转方向，删除证据。先比对关系、方向、端点类型、证据和条件，再按影响计数、结构成本、复用量排序。影响计数等于改变的定义数加直接涉及的关系实例数。新增实体类型、关系类型和条件字段分别计 3、2、1 分。
4. 三种策略共用本次评估的候选及得分，两个对照只重选结果，不改变发布规则。去掉筛选时三个漏项候选同分，按输入顺序先取漏修订版项。去掉排序时预设规则节点优先，若把有向边排在首位则与完整策略一致。

|策略|选中方案|保留条件|影响计数|结构成本|
|---|---|---:|---:|---:|
|先筛选再排序|有向边|3/3|2|5|
|跳过语义筛选|漏 R2 的边|2/3|2|4|
|只筛选，取首个合格项|规则节点|3/3|4|10|

以 D4 单条事实为单位，字段名和值均正确才计入保留数。方向和证据另由 exact 检查。完整流程排除五个反例。31 次 evaluate 调用的中位耗时为 0.0812 ms，只含离线评估，未计入建包、模型生成或审核。一次构造实验不能外推总体准确率、节省工时或线上成功率。规则节点仅供设计比较。

### A 组实机提案记录

2026 年 12 月 15 日在 Windows 集成机上直连 DeepSeek，使用 deepseek-flash 对同一条模拟 D4 事实执行 5 次独立会话。每次先抽取提案，再带初稿回看同一原表并返回完整定稿。仅传入 D4 表头、单元格、脚注和由资料包生成的证据编号。提示提供关系词表、类型词表与字段命名规则。采集程序不读取评测真值。模型温度为 0，关闭思考和自动重试。

|试验|初稿完成 ms|定稿累计 ms|初稿及定稿条件保留|实际修订|
|---|---:|---:|---:|---:|
|d4-7ed3863fe7d7|2617.0799|3200.839|3/3|0|
|d4-e1f59a87224d|640.3807|1175.7285|3/3|0|
|d4-cf3e264238d5|703.296|1387.1644|3/3|0|
|d4-360558277be9|523.862|1125.4124|3/3|0|
|d4-ec12e893ec94|525.5886|1123.199|3/3|0|

5 次初稿与定稿均完全匹配，方向、端点类型、条件和证据编号均一致。末稿共保留 15/15 个条件，5 次复核没有产生内容变化。首次发起请求前到收到第二次完整响应的中位耗时为 1175.7285 ms。该时间含网络、模型生成和两轮之间的处理，不含建包、人工审批或发布。直连实验没有经过 Nexent 编排、MCP 或 Neo4j，不代表线上全流程耗时。仅重复测量同一条模拟记录，不能推断跨资料准确率或改稿节省量。

[两轮返回与计时](run/d4-calls.json)保存请求配置、输入、原始响应正文、摘要和累计时间。[逐次版本](run/d4-traces.json)用于评分。[汇总](run/b-validation.json)仅新增 device，保留原有离线与公开案例测量。可离线执行以下命令复核。

```powershell
python -X utf8 -m scripts.b_validation --traces docs/run/d4-traces.json --out build/b-device.json
python -X utf8 -m unittest tests.test_b_validation tests.test_d4_device
```

若需另行采集，配置本机 .env 后运行 `python -m scripts.d4_device --run`。此操作会产生 10 次计费请求，结果写入独立 build 子目录。

#### 接入其他真实记录

用 `python -X utf8 -m scripts.b_validation --traces private/d4-traces.json --out build/b-device.json`。提供 JSON 数组，每项为一次真实 D4 试验。

|字段|记录方法|
|---|---|
|trace_id、model、asset|去标识且唯一的运行编号、实测模型名称、固定值 D4|
|versions|按顺序记录初稿和每次实际改稿，结构沿用输入文件的 truth 对象。缺失条件从 conditions 中省略。不得以真值代填模型输出|
|elapsed_ms|首次请求发出至最后一次定稿的总毫秒数，包括中间修订|

按末稿汇总条件保留数，耗时取各次试验的中位数。相邻两稿中，关系、方向、端点类型、适用条件或证据编号任一变化，计一次修订。仅修改时间戳、备注等附加字段不计修订。完全相同的相邻稿件应在采集时去重。没有实机记录时 device 留空。A 组 #51 的四组现场条件核验测的是查询流程，无法从中推算本体提案的改稿次数与耗时。

## B2　Columbia 公开事故查证与交接

**核对问题**　Columbia 主配电板受损区域中，哪些单元有独立小节，并被收入项目摘编表？

|环节|查证经过|结果|
|---|---|---|
|按人工查阅步骤独立读原文，由 AI 执行|在 [NTSB/MAR-01/02](https://www.ntsb.gov/investigations/AccidentReports/Reports/MAR0102.pdf#page=25) 印刷页 17 读图 6 和正文，再查第 18 页 Unit 12 和第 20 页 Unit 10|正文提到 9 至 12 号，9 和 11 为空隔。摘编对象为 10、12 号|
|查摘编表|逐行核对 [units.csv](../examples/public/units.csv) 的单元列与脚注|B2 为 10，B3 为 12|
|系统查证|对公开包调用 search_documents，检索词 Columbia，角色 observation。核对返回的页码、图号、列和单元编号|B2 对应 ev-2eb91e713bc77bd29a5d7bc4，B3 对应 ev-dff5ecc9b24d0fd71474d34a|

本地已建包后单次检索用时 0.0329 ms。查阅工作由 AI 辅助完成，未采集真人用时，不计算人工提速比例。系统实际检索的是已摘编记录，不具备从整份报告自动辨认照片内容的证据。

**交接单 COL-MSB / DCA00MM030**　资料整理岗向机务复核岗交接 N2 两条记录及上述原页、图号和证据编号。用于核对事故资料中的设备位置。两条记录与对应小节一致。复核时须保留原报告对 9、11 号空隔的说明，不应将摘编表当作完整损伤清单。若原页与摘编不一致，退回资料整理岗修订并重新建包。当前为公开案例复核记录，未取得现场签收。
