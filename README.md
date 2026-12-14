<h1 align="center">EvoGraph-Agent</h1>

<p align="center"><strong>面向船舶电气设备维修的可进化决策智能体</strong></p>
<p align="center">Nexent · MCP · Skills · Neo4j · GraphRAG</p>
<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#决策沙盘">决策沙盘</a> ·
  <a href="#工作原理">工作原理</a> ·
  <a href="docs/windows.md">部署与联调</a> ·
  <a href="docs/API.md">接口文档</a> ·
  <a href="#参与开发">参与开发</a>
</p>

**七号配电柜出现温升告警，旧工单里用过的部件 B，这次还能列为候选吗？**

旧工单只能提供线索。EvoGraph-Agent 从铭牌确认型号和修订版，沿知识图谱查找原始配置与替代条件，再单独核对适用条款。每一步都能回查原图或表格。现场信息不足时，系统会列出缺失项。资料更新后，还能找出需要重新核验的历史判断。

> [!NOTE]
> 项目处于集成验证阶段，正在补充海事资料并联调两条 Nexent 工作流。下文的 P-07、部件和条款均为模拟数据，演示结果仅供复核，不能作为实际维修批准。

## Windows 本地工作台

新增 [多模态问答与联网配图](docs/multimodal.md)，支持文字、图片、语音、视频、PDF、MD 和 DOCX。可选择 Nexent 或自选模型。

在已配置本机 Neo4j 模拟读库的集成机双击 `start-evograph.cmd`，通过 [127.0.0.1:8787](http://127.0.0.1:8787/) 查看核验路径、证据、方案对比、海事资料与原提案状态。首次使用请注册本机账号，进入「用户配置」绑定 Nexent。可直接发送问题、恢复历史对话并设置长期偏好。打开首页不会调用在线模型。详见 [启动与操作手册](docs/local-workbench.md)。

## 快速开始

离线演示只需 **Python 3.11 标准库**，无需启动 Neo4j、Nexent 或配置模型密钥。以下命令使用 Windows PowerShell。已有本地仓库时，直接在项目根目录生成网页即可。

```powershell
git clone https://github.com/Trank-DTK/EvoGraph-Agent.git
cd EvoGraph-Agent
```

```powershell
python -X utf8 -m scripts.skill_showcase --drafts docs/run/a-skill-drafts.json --out build/skill-showcase.html
Start-Process .\build\skill-showcase.html
```

在 **版本对照** 中选「干燥」，查看新版 Skill 多查了哪一行适配表。再切换到「未知」和「潮湿」，观察最后一跳如何变化。**缺口反馈** 展示何时补查资料、何时提交本体变更建议。**核验记录** 展示已归档的三次 Nexent 草稿调试结果。

生成器会保留已有文件。再次生成时请更换 `--out` 文件名，或直接打开原网页。详见[离线演示指南](docs/skill-showcase.md)。

## 决策沙盘

[交互式沙盘](docs/decision-sandbox.md)连接独立的 Neo4j 模拟图谱，支持复制方案、修改条件、对照证据和全量复算。下图中，两份方案只有现场环境不同。

[![决策沙盘对比七号柜的两份方案。干燥时匹配三条关系，环境未知时最后一跳待补证。](docs/decision-sandbox.png)](docs/decision-sandbox.md)

**为什么最后一跳会消失？** [铭牌](examples/fixture/plate-07.png)确认 P-07 的型号为 M、修订版为 R2。[配置表](examples/fixture/D3.csv)将 M 的 R2 版本对应到原件 A。[适配表](examples/fixture/D4.csv)只在指定条件下支持从 A 到 B 的单向替代。表里写着「要求干燥」，现场是否干燥仍要单独确认。

| 现场环境 | 核验结果 | 依据 |
| --- | --- | --- |
| 干燥 | 支持列为候选 | 三跳均匹配，5 条路径证据可逐条回查 |
| 未知 | 待补证 | 前两跳匹配，缺少现场环境记录 |
| 潮湿 | 条件冲突 | 现场事实与适配表的干燥要求冲突 |

以上对照固定资料记录完整，另行核验[模拟条款](examples/fixture/D5.json)。[查看三跳查询与返回样例](docs/b3-graphrag.md)

## 工作原理

[维修核验](skills/maintenance-review/SKILL.md)和[知识演化](skills/knowledge-evolution/SKILL.md)是两条独立的工作流。前者通过 MCP 检索资料、查询已发布的图谱并核对条款。后者处理现有图谱无法表达的新关系或条件，生成提案，交由不同人员审核和发布。

| 能力 | 在项目中的作用 | 实现与验证 |
| --- | --- | --- |
| 本体变更方案比较 | 先排除遗漏方向、版次或条件的方案，再比较影响范围和修改成本 | [候选对比](docs/b-minimal-evolution.md) · [审核与发布](docs/b2-ontology.md) |
| 局部重推理 | 修改环境后复用仍有效的历史检索与条款结果，重查适配路径，再与全量复算对照 | [沙盘复跑](docs/decision-sandbox.md) |
| 知识与 Skill 双向协同 | 图谱变更后生成 Skill 调整建议。执行中发现表达缺口时，反向提交待审提案 | [双向联调](docs/a-skill-bridge.md) · [新旧草稿与回退](docs/a-skill-drafts.md) |
| 历史决策回溯 | 依据证据编号、版次和适用范围定位受影响的报告，保留原判断与复核记录 | [变更回放](docs/c-lifecycle.md) |

## 运行与验证

| 目标 | 环境与入口 |
| --- | --- |
| 核对公开事故资料 | 从 [Columbia 主配电板案例](docs/c-delivery.md)查看如何用事故编号和单元编号关联报告、摘编表与照片 |
| 在本机查询图谱 | 按[图谱导入](docs/b1-neo4j.md)准备独立 Neo4j 测试库，再运行[多跳查询](docs/b3-graphrag.md)或[决策沙盘](docs/decision-sandbox.md) |
| 在 Nexent 中运行工作流 | 按 [Windows 环境说明](docs/windows.md)安装[依赖](requirements.txt)并配置服务，再按[维修核验](docs/review.md)和[知识演化联调](docs/trial.md)复跑。在线模型调用可能计费 |

<details>
<summary><strong>离线测试与单条查询</strong></summary>

```powershell
python -X utf8 -m unittest tests.test_evidence tests.test_skill_showcase
python -X utf8 -m evidence demo
python -X utf8 -m evidence query build/demo/public.json search_faultcase build/demo/cases/public-01.json
python -X utf8 -m evidence query build/demo/fixture.json assess build/demo/cases/test-02.json
```

打开 `build/demo/metrics.json` 查看统计，或从 `build/demo/cases/` 核对输入、预期、实际输出与引用。[仓库基准](docs/run/metrics.json)包含 4 个公开资料案例和 6 个模拟案例。通过数只反映这组样例的核验结果。

- `public.json` 保存公开资料摘编，供检索和来源核对。
- `before.json` 和 `fixture.json` 是加入 D4 适配表前后的模拟快照。
- 对比 [test-02](docs/run/cases/test-02.json) 和 [test-05](docs/run/cases/test-05.json) 可查看环境信息对结论的影响。`assess` 只做本地资料预核验，不访问 Neo4j。当前版本还会在 `output.data.follow_up` 中记录补检情况，查看该字段请使用本地新生成的案例文件。

</details>

<details>
<summary><strong>接入新资料与复核 OCR</strong></summary>

参考 [示例清单](examples/fixture/manifest.json)，将新资料放在 `data_local/`，按 [资料台账](docs/sources.md) 核对来源和授权。每版清单描述完整快照，使用 `--previous` 保留历史引用。

```powershell
python -X utf8 -m evidence build examples/fixture/manifest.json --exclude D4 --out build/base.json
python -X utf8 -m evidence build examples/fixture/manifest.json --previous build/base.json --out build/next.json
```

- **文本**使用 UTF-8 Markdown，按标题分节，每节一张故障卡。
- **表格**使用 UTF-8 CSV，保留表头、单位和脚注。条件按 `key=value` 填写，用英文分号分隔。明确无限制填 `-`，空白不建立替代关系。配置和适配仅支持精确版次，区间与复杂例外保留为 `pending` 待人工复核。
- **铭牌**每张 PNG 对应一份 [OCR 记录](examples/fixture/plate-07.ocr.json)。核对原图 SHA-256、尺寸和以左上角为原点的像素框 `[左, 上, 右, 下]`。支持 DEVICE、MODEL、REV 或中文标签。低置信度、`uncertain` 或问号标为待核。复核时在 `reviewed_lines` 中按从 1 开始的行号填写完整校正文，保留原识别值。

如需重新识别，请使用 Windows PowerShell 5.1、英语 OCR 语言包和允许执行本地脚本的环境，输出到新文件。

```powershell
powershell.exe -NoProfile -File scripts/read_plate.ps1 -Image examples/fixture/plate-07.png -OutFile build/new-ocr.json
```

</details>

## 参与开发

| 模块 | 代码 | 开发文档 |
| --- | --- | --- |
| 数据解析与证据定位 | [data_pipeline/](data_pipeline/) · [evidence/](evidence/) | [证据包与验收](docs/handoff.md) |
| 图谱查询与本体演化 | [graph_reasoning/](graph_reasoning/) · [evolution/](evolution/) | [图谱存储](docs/b1-neo4j.md) · [本体版本](docs/b2-ontology.md) |
| 工具服务与工作流 | [mcp_server/](mcp_server/) · [skills/](skills/) · [scripts/](scripts/) | [API](docs/API.md) · [Nexent 实测](docs/integration.md) |
| 交互与回归测试 | [decision_ui/](decision_ui/) · [tests/](tests/) | [沙盘说明](docs/decision-sandbox.md) · [运行记录](docs/run/) |

1. 参考[任务分工](docs/planning/README.md)，在 [Issues](https://github.com/Trank-DTK/EvoGraph-Agent/issues) 认领任务。跨模块修改先核对[接口约定](docs/planning/interfaces.md)。
2. 从最新的 `main` 创建分支，例如 `feat/graph-query`、`fix/evidence-id` 或 `docs/quickstart`。
3. 提交 Pull Request 时关联 Issue，说明改动范围、复跑命令和结果。涉及外部服务时，注明哪些步骤使用模拟数据，哪些经过平台实测。

**数据与凭据**　按 [.env.example](.env.example) 在本机配置密钥。请勿提交 `.env`、原始对话日志或未授权资料。[船舶文档](data/documents/)仅供团队联调，公开分发前须逐份核对授权及外链图片的使用范围。
