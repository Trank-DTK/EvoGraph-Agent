# EvoGraph 本地工作台

适用于 Windows 单机集成环境。服务只监听 `127.0.0.1:8787`，不需要域名、云端部署或入站防火墙规则。现有 8765 沙盘可单独使用。浏览器建议使用近期版本的 Edge 或 Chrome。

## 从项目根目录启动

1. 首次使用见 [Windows 环境](windows.md) 和 [隔离测试图谱](trial.md)。检查 Python 3.11、`.venv`、`.env`、本机 Neo4j 和已初始化的 reader 快照。已有集成库时不要重新初始化。
2. 在 A 组电脑上启动 `D:\Neo4j\启动Neo4j.cmd`。双击项目根目录下的 `start-evograph.cmd` 或运行下方命令。脚本复用已运行的工作台，不重启数据库或容器。
3. 打开 [工作台](http://127.0.0.1:8787/)。首次启动的终端需要保持运行，按 Ctrl+C 结束该服务。已有实例时再次双击只打开页面。

```powershell
Set-Location -LiteralPath 'D:\EvoGraph-Agent'
.\.venv\Scripts\python.exe -B -X utf8 -m workbench --open
```

## 本机验收

打开首页会只读查询 P-07 与候选件 B。中文条件识别限定在这组模拟对象，使用逗号分隔条件。先核对右侧识别值。未提供或无法识别的条件保留为未知。模拟结论只用于演示，不得用于实际维修批准。

| 操作 | 应看到的结果 |
| --- | --- |
| 选择「干燥 · 资料完整」 | 三跳 P-07 → M → A → B，模拟规则 TEST-01 适用 |
| 点击型号 M，再点 OCR 证据 | 铭牌图、定位框坐标、识别值和证据编号 |
| 点击原件 A 和候选件 B 下方的证据 | 配置清单或替代表的单元格、原文及脚注 |
| 切换「环境未知」 | 提示补充环境，展示定向补检。缺少依据的第三跳不连通 |
| 切换「潮湿环境」或「资料不全」 | 分别显示路径条件冲突或条款冲突 |
| 从干燥结果点「加入方案对比」，切换到潮湿并生成对照 | 并列显示基准与最新方案，标出路径、证据数、复用和重新计算的差异 |

首页查询不保存任务。「加入方案对比」会按识别出的条件重新核验并存入 `build/decision-ui.sqlite`，与 [完整沙盘](http://127.0.0.1:8787/sandbox) 共享。海事资料库使用隔离的公开资料快照。Skill 协同使用模拟归档，不更新平台或图谱。

## 多模态问答

新版入口位于左侧「多模态问答」。支持本机解析、可选媒体模型、Nexent 或直连回答，以及按次同意的联网配图。详见 [使用说明及限制](multimodal.md)。

### 可选的 Nexent 问答

在集成机启动 `D:\Nexent\启动Nexent.cmd`，检查 [Nexent](http://localhost:3000) 与 [维修核验草稿](review.md)。按需要运行 `pwsh -File scripts/start_fixture.ps1` 或 `pwsh -File scripts/start_public.ps1`。已经运行的服务无需重复启动。右上角只检查平台页面可达性。

选择对应资料范围，输入本机 Nexent 邮箱和密码。勾选同意后每次发送一个问题。平台可能将问题和检索片段发给在线模型并计费，只允许使用获授权的内容。工作台使用短期登录会话，校验草稿绑定、工具事件与 Skill 名称，结束后请求退出。工作台不保存密码或问答，平台和模型服务各自的日志策略仍适用。模型回答中的完整证据编号可查本域快照，编号匹配本身不能验证结论。

## 人工审核边界

「知识演化与审批」读取本机回执指定的原始 D4 提案。缺少回执时显示不可用。模拟读库与提案库分离，读库可见三跳不代表原提案已发布。

默认只读。仅在有待审提案且经授权时，审核人关闭现有工作台，在自己的 Windows 终端中运行 `.\.venv\Scripts\python.exe -B -X utf8 -m workbench --review`。核对提案、证据和变更，在页面填写理由、决定与控制台本次口令。确认后以服务进程用户身份记录，不能撤回。禁止共享口令或在共享账号下代签。工作台没有发布接口。正式发布与独立复跑仍由团队另行安排。

## 接口与测试

同源请求需带 `X-EvoGraph: sandbox`。POST 使用 JSON，流接口每行一个 JSON，先返回工具事件 `tool`，最后返回 `result` 或 `error`。未收到结果时不得采用中间事件作为核验结论。

| 路径 | 用途 |
| --- | --- |
| GET /api/status | 工作台标志与本机 Nexent 首页可达性 |
| POST /api/query | 输入 `question`，流式返回模拟图谱核验 |
| POST /api/nexent | 输入 `domain`、`question`、`email`、`password` 和 `consent=true`，流式返回平台调用、回答及本域引用 |
| GET /api/proposal | 读取原提案、审核状态和是否启用人工审核 |
| POST /api/proposal | 只接受待审核的原提案，输入 `proposal`、`decision`、`reason` 和本次 `token` |
| /api/tasks | 复用 [决策沙盘](decision-sandbox.md) 的创建、历史和派生方案接口 |

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m unittest tests.test_local_workbench tests.test_workbench tests.test_decision_ui
```

这些测试使用临时数据库、替身图谱和模拟模型响应，不发送付费请求。
