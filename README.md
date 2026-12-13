# EvoGraph-Agent

[任务分工](docs/planning/README.md) · [三组接口](docs/planning/interfaces.md) · [B1 图谱存储](docs/b1-neo4j.md) · [B2 本体演化与审核](docs/b2-ontology.md) · [B3 多跳查询与复跑](docs/b3-graphrag.md)

## C 组数据与知识工程 v0.3.0

在 Windows 仓库根目录执行。C 组独立测试仅依赖 Python 标准库，实测 3.8.9 和 3.12.16。

~~~powershell
python -m unittest tests.test_evidence -v
python -m evidence demo
python -m evidence query build/demo/public.json search_faultcase build/demo/cases/public-01.json
python -m evidence query build/demo/fixture.json assess build/demo/cases/test-02.json
~~~

查看 build/demo/metrics.json 和 cases/*.json。public 为公开摘编，before 为缺 D4 的测试快照，fixture 含全部测试资料。案例记录含输入、预期、实际输出、证据和缺失项。交付时的结果在 docs/run/。代码版本见 evidence/__init__.py。

## 新增资料

复制 examples 下对应样例至 data_local/，按 manifest.json 维护完整快照。UTF-8 文本按 Markdown 标题划分，故障卡一节一条，使用样例中文字段。表格另存 UTF-8 CSV，保留表头、单位和脚注。条件按 key=value 用英文分号分隔，明确无限制填 -，空白不建立替代关系。适配和配置只支持精确版次，含区间、例外或复杂脚注的行请保留 pending 并人工拆解。

~~~powershell
python -m evidence build examples/fixture/manifest.json --exclude D4 --out build/base.json
python -m evidence build examples/fixture/manifest.json --previous build/base.json --out build/next.json
powershell.exe -NoProfile -File scripts/read_plate.ps1 -Image examples/fixture/plate-07.png -OutFile build/new-ocr.json
~~~

最后一条需 Windows PowerShell、英语 OCR 语言包和允许执行本地脚本的环境。输出请选择新文件。A 组也可直接按 plate-07.ocr.json 回传结果，每张 PNG 一份，左上原点像素框 [左,上,右,下]。原图 SHA-256 和尺寸必须相符。名称行支持 DEVICE、MODEL、REV 或中文标签。复核后在 reviewed_lines 按从 1 开始的行号写完整校正文，保存原识别值。低置信度、uncertain 或问号按待核处理。禁止猜测缺失版本。

## 三组联调

见 [接口与验收](docs/handoff.md)、[资料台账](docs/sources.md) 和 [维修决策 Skill](skills/maintenance-review/SKILL.md)。C 组的本地预核验可独立运行。A 组已完成 Nexent 维修核验、分域 MCP 和 B1 单跳查询联调。本私有仓库包含团队指定的 [9 份船舶 Markdown](data/documents/)，供联调使用。部分图片为外部链接。公开发布前需逐份核对再分发授权。

B1 的 `graph_reasoning/` 提供 Neo4j 快照导入、人工基线审核与来源回查。B2 的 `evolution/` 提供本体归纳、独立审核与版本发布，附[知识演化 Skill](skills/knowledge-evolution/SKILL.md)。B3 的 `GraphTools.query_graph` 查询已发布的有向路径，逐条返回证据和条件。[B2 提案与 B3 三跳查询已完成 Nexent 模拟联调](docs/trial.md)，可对照[公开查询与六组模拟结果](docs/run/b3-graph.json)和[复跑说明](docs/b3-graphrag.md)。

## A 组 Windows 集成

[启动和复测](docs/windows.md) · [当前接口](docs/API.md) · [Nexent 实测记录](docs/integration.md) · [三组接口约定](docs/planning/interfaces.md)

C 组离线流程仍可独立运行。MCP 集成请使用 Python 3.11 和 requirements.txt 中的依赖。

[A 组维修核验 Skill、图谱接口与复跑](docs/review.md) · [可核对的两份脱敏轨迹](docs/review-traces.json)

[Nexent 调用 B1 单跳图谱并回查 N2 的实测记录与复跑](docs/a2-b1.md)
