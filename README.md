<h1 align="center">EvoGraph-Agent</h1>

<p align="center"><strong>面向船舶设备的知识图谱与智能决策工作台</strong></p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="docs/local-workbench.md">工作台手册</a> ·
  <a href="#设备核验示例">设备核验示例</a> ·
  <a href="#系统架构">系统架构</a> ·
  <a href="docs/API.md">API 文档</a> ·
  <a href="#参与开发">参与开发</a>
</p>

**EvoGraph-Agent** 是一套在 Windows 本地运行的 Web 应用。它通过 Nexent、MCP 和 Skills 编排资料检索与核验，用 Neo4j 和 GraphRAG 追踪设备、配置和适用条件之间的关系。你可以从一次海事调查查到原报告和现场照片，也可以对比现场条件变化前后的设备核验结果。

[![EvoGraph 知识图谱中，Genius Star XI 调查与报告、照片、地点等八项记录相连](docs/marine-network.png)](docs/local-workbench.md#海事知识图谱)

<p align="center"><em>在「知识图谱」选择 Genius Star XI · DCA24FM013，点击相邻节点查看出处。</em></p>

## 主要功能

| 功能 | 可以做什么 |
| --- | --- |
| [多模态问答](docs/multimodal.md) | 输入文字、图片、语音、视频或 PDF、Markdown、DOCX 文件，校对解析结果后提问。查看当轮工具调用和引用，续问或导出 HTML 对话。 |
| [海事资料与知识图谱](docs/ict-marine.md) | 按调查编号、船名或事故类别检索。拖动、缩放和聚焦节点，从关联记录回查报告页码、照片与证据编号。 |
| [轮机资料库](docs/engine-library.md) | 本地导入 All_data.zip，按分组搜索型号和故障关键词。查看原文行号，将摘录引用到问答草稿。 |
| [决策工作台与方案对比](docs/decision-sandbox.md) | 从铭牌和配置表追踪候选件，修改现场条件，对比两份方案的匹配路径、冲突原因与缺失证据。 |
| [知识演化与审批](docs/b2-ontology.md) | 比较本体变更方案，记录提案、审核和发布过程，按证据和版次[回查受影响的历史判断](docs/c-lifecycle.md)。 |

## 快速开始

以下命令使用 Windows PowerShell。请先确认 `python --version` 指向 **Python 3.11**。已有仓库时，直接进入项目根目录。

```powershell
git clone https://github.com/Trank-DTK/EvoGraph-Agent.git
Set-Location .\EvoGraph-Agent
```

### 离线浏览海事资料

只需 Python 标准库。生成的网页包含资料摘编和图片，无需账号、数据库或模型密钥。

```powershell
python -X utf8 -m scripts.ict_marine --out build/ict
Start-Process .\build\ict\index.html
```

搜索 **DCA24FM013**，对照 Genius Star XI 的两次起火记录和现场照片，核对 12 月 25 日和 28 日的记录是否指向同一份报告。完整报告需联网打开。再次浏览可直接打开已有网页，重新生成时请指定新的输出目录。

当前[资料快照](docs/ict-marine.md#数量与证据范围)按调查编号去重后共 **91 起事故**。其中，交互图谱使用两份年鉴中的 **83 起调查**，包含 **510 个节点、535 条候选关系**。这些关系用于查找线索，与下文设备核验使用的已发布关系分开存储。

### 启动本地工作台

首次使用时，在项目根目录创建虚拟环境、检查依赖并启动工作台。已有环境可直接运行最后一行。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\check_env.py --packages-only
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\start-evograph.cmd
```

在 [127.0.0.1:8787](http://127.0.0.1:8787/) 注册本机账号。进入「知识图谱」，在顶部下拉框选择 **Genius Star XI · DCA24FM013** 即可复现上图。启动脚本只负责工作台，按需配置下列服务。

| 需要的功能 | 准备工作 |
| --- | --- |
| Nexent 问答 | 按 [Windows 环境说明](docs/windows.md) 启动本机 Nexent，配置模型并[绑定资料域和 MCP 工具](docs/review.md)。在工作台「用户配置」绑定 Nexent 账号。 |
| 直连模型与媒体解析 | 按[多模态指南](docs/multimodal.md)配置模型、OCR 或语音包。直连模式不调用 Nexent Skill 或图谱工具。 |
| 设备核验与方案对比 | 准备[独立 Neo4j 测试实例](docs/b1-neo4j.md)，按[初始化说明](docs/trial.md#windows-复跑)准备 `reader` 快照。已有集成库请复用现有状态。 |

> [!IMPORTANT]
> 工作台仅监听本机。使用在线模型、远程媒体解析或联网配图时，相关内容会发送给所选服务，可能产生费用。请先核对资料授权。导出的 HTML 为明文，分享前请检查对话和附件摘录。

## 设备核验示例

**旧工单中用过部件 B，这次还能列为候选吗？** 以模拟配电柜 P-07 为例，先从[铭牌](examples/fixture/plate-07.png)确认型号 M 和修订版 R2，再查[配置表](examples/fixture/D3.csv)定位原件 A。[适配表](examples/fixture/D4.csv)仅在指定条件下支持从 A 到 B 的单向替代。

保持型号、修订版和资料完整性相同，只修改现场环境，观察[三跳查询](docs/b3-graphrag.md)的最后一步。

| 现场环境 | 结果 | 判断依据 |
| --- | --- | --- |
| 干燥 | 支持列为候选 | 三跳均匹配，可回查 5 条路径证据 |
| 未知 | 待补证 | 已定位原件 A，缺少现场环境记录 |
| 潮湿 | 条件冲突 | 现场记录与适配表中的干燥要求冲突 |

[![决策沙盘对比干燥与环境未知时的路径和证据](docs/decision-sandbox.png)](docs/decision-sandbox.md)

P-07、部件和 [TEST-01 条款](examples/fixture/D5.json)均为模拟数据。实际维修决策须由具备相应资质的人员复核。

## 系统架构

| 模块 | 职责 | 技术文档 |
| --- | --- | --- |
| [工作台](workbench/) · [决策沙盘](decision_ui/) | 本机账号、会话记忆、图谱交互与方案对比 | [操作手册](docs/local-workbench.md) |
| [Skills](skills/) · [MCP 服务](mcp_server/) | 编排工作流，按资料域和权限提供检索、核验及提案工具 | [接口约定](docs/API.md) · [Nexent 集成](docs/integration.md) |
| [图谱推理](graph_reasoning/) · [本体演化](evolution/) | 查询已发布关系，比较变更方案，管理本体版本 | [多跳推理](docs/b3-graphrag.md) · [变更比较](docs/b-minimal-evolution.md) · [消融实验与公开案例](docs/b-validation.md) |
| [资料处理](data_pipeline/) · [证据索引](evidence/) | 解析文本、表格和铭牌，保留版次、原文位置与证据编号 | [证据包](docs/handoff.md) · [来源台账](docs/sources.md) |

Nexent 中的[维修核验](skills/maintenance-review/SKILL.md)与[知识演化](skills/knowledge-evolution/SKILL.md)分别运行。前者查证现有资料，后者将图谱暂时无法表达的关系或条件整理为待审提案。审核和发布由不同人员完成。工作台的 [Skill 协同](docs/local-workbench.md#skill-协同) 支持轮机训练资料查证、原文对照、个人 Nexent 调用回看和本地配置查看。右上角保留 [P-07 版本对照与核验记录](docs/skill-showcase.md)。

<details>
<summary><strong>离线查看 Skill 版本差异</strong></summary>

```powershell
python -X utf8 -m scripts.skill_showcase --drafts docs/run/a-skill-drafts.json --out build/skill-showcase.html
Start-Process .\build\skill-showcase.html
```

在「版本对照」中切换干燥、未知和潮湿，对比变更前后的证据路径。生成器保留已有文件。详见[知识与 Skill 双向联调](docs/a-skill-bridge.md)和[草稿核验与回退](docs/a-skill-drafts.md)。

</details>

<details>
<summary><strong>从命令行验证单条查询</strong></summary>

```powershell
python -X utf8 -m evidence demo
python -X utf8 -m evidence query build/demo/public.json search_faultcase build/demo/cases/public-01.json
python -X utf8 -m evidence query build/demo/fixture.json assess build/demo/cases/test-02.json
```

第一条命令在 `build/demo/` 生成资料快照与案例，后两条分别查询公开资料和模拟设备。打开 `build/demo/metrics.json` 对照[仓库基准](docs/run/metrics.json)。`assess` 只核对本地资料，不连接 Neo4j。

</details>

<details>
<summary><strong>接入新资料与核对证据</strong></summary>

将已获授权的资料放在 `data_local/`，参考[示例清单](examples/fixture/manifest.json)登记版本。Markdown 按标题分节，CSV 保留表头、单位和脚注。铭牌图片配套 [OCR 记录](examples/fixture/plate-07.ocr.json)，复核时保留原识别值和坐标。如需[重新识别铭牌](scripts/read_plate.ps1)，请使用 Windows PowerShell 5.1 和英语 OCR 语言包。

```powershell
python -X utf8 -m evidence build examples/fixture/manifest.json --exclude D4 --out build/base.json
python -X utf8 -m evidence build examples/fixture/manifest.json --previous build/base.json --out build/next.json
```

以上命令生成加入 D4 前后的两个快照。使用 `--previous` 保留历史引用。详见[文档核验](docs/a2-documents.md)与[表格核验](docs/a2-tables.md)。

</details>

## 参与开发

1. 参考[协作指南](docs/planning/README.md)，在 [Issues](https://github.com/Trank-DTK/EvoGraph-Agent/issues) 认领任务，跨模块修改先核对[接口约定](docs/planning/interfaces.md)。
2. 从最新的 `main` 创建 `feat/`、`fix/` 或 `docs/` 分支。安装依赖后，可用以下命令检查资料、证据、Skill 和工作台。
3. 提交 Pull Request 时关联 Issue，说明改动范围、验证命令和结果。涉及 Nexent 或 Neo4j 时，区分离线测试与实际服务验证。

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest tests.test_ict_marine tests.test_evidence tests.test_skill_showcase tests.test_local_workbench
```

**资料与凭据**　按 [.env.example](.env.example) 在本机配置服务。请勿提交密钥、原始对话日志或未授权材料。仓库中的[船舶文档](data/documents/)仅供团队联调，公开分发前须逐份核对授权和外链图片的使用范围。
