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

## 账号和记忆

1. 在 [登录页](http://127.0.0.1:8787/login) 选择「注册」。工作台账号由你自己创建，不设默认密码。用户名为 2–32 位，密码为 8–128 位。密码参与数据加密，目前没有找回功能，请妥善保存。
2. 登录后默认打开「多模态问答」。左下角「用户配置」中填写本机 Nexent 的邮箱和密码，点「保存配置」。验证通过后即可选择 Nexent，后续直接按 Enter 提问，Shift + Enter 换行。也可跳过绑定使用已配置的直连模型。
3. 在「长期记忆」记录称呼、语言或回答格式，最多 1200 字。保存后所有新问题都会携带这些偏好。清空并保存即可停止携带，已有回答仍会保留。不要填写密钥或敏感信息。
4. 左侧「历史对话」可打开旧对话继续提问。「新对话」不带入其他对话的问答。续问会取最近最多 8 轮，合计不超过 12000 字，长消息只取节选。长期偏好单独计算。切换回答方式或资料范围会新开对话。换绑其他 Nexent 账号、改变直连模型名或服务地址后，旧记录仍可阅读，需新建对话再提问。
5. 右侧「工具」可收起。点任一回答的「调用与证据」可回看该轮记录，切换「解析」或「配图」设置媒体处理和联网检索。窄屏时从顶部「历史」与「工具」打开相应内容。
6. 点对话右侧的 × 并确认可删除整条本机对话。用户配置中可解除 Nexent 绑定或退出登录。退出后重新登录即可继续使用已保存的配置。浏览器会话最长 12 小时，工作台服务重启后需要重新登录。

本机 SQLite 文件 `private/decision-ui-users.sqlite` 保存用户名、密码校验值、加密的 Nexent 凭据、偏好、会话标题与问答内容。历史含已发送的附件文字和工具记录，不保存原始附件、临时预览与联网配图。只保存完整回答。删除本机对话不会删除外部服务日志。注册对本机用户开放，所有账号共享本机配置的模型额度与资料源，请仅在受信任的本机环境使用。

## 本机验收

选择「决策工作台」会只读查询 P-07 与候选件 B。中文条件识别限定在这组模拟对象，使用逗号分隔条件。先核对右侧识别值。未提供或无法识别的条件保留为未知。模拟结论只用于演示，不得用于实际维修批准。

| 操作 | 应看到的结果 |
| --- | --- |
| 选择「干燥 · 资料完整」 | 三跳 P-07 → M → A → B，模拟规则 TEST-01 适用 |
| 点击型号 M，再点 OCR 证据 | 铭牌图、定位框坐标、识别值和证据编号 |
| 点击原件 A 和候选件 B 下方的证据 | 配置清单或替代表的单元格、原文及脚注 |
| 切换「环境未知」 | 提示补充环境，展示定向补检。缺少依据的第三跳不连通 |
| 切换「潮湿环境」或「资料不全」 | 分别显示路径条件冲突或条款冲突 |
| 从干燥结果点「加入方案对比」，切换到潮湿并生成对照 | 并列显示基准与最新方案，标出路径、证据数、复用和重新计算的差异 |

适配核验本身不保存任务。「加入方案对比」会按识别出的条件重新核验并按账号存入 `private/decision-ui-<用户ID>.sqlite`。原有单用户记录仍保留在独立 8765 沙盘的 `build/decision-ui.sqlite`，不自动导入。当前账号与 [完整沙盘](http://127.0.0.1:8787/sandbox) 共享。海事资料库使用隔离的公开资料快照。Skill 协同使用模拟归档，不更新平台或图谱。

## 多模态问答

登录后默认进入「多模态问答」。支持本机解析、可选媒体模型、Nexent 或直连回答，以及按次同意的联网配图。详见 [使用说明及限制](multimodal.md)。

### 可选的 Nexent 问答

在集成机启动 `D:\Nexent\启动Nexent.cmd`，检查 [Nexent](http://localhost:3000) 与 [维修核验草稿](review.md)。按需要运行 `pwsh -File scripts/start_fixture.ps1` 或 `pwsh -File scripts/start_public.ps1`。已经运行的服务无需重复启动。右上角只检查平台页面可达性。

绑定后选择资料范围并发送。平台可能将问题、近期上下文、长期偏好和检索片段发给在线模型并计费，只使用获授权的内容。工作台为每次调用建立短期 Nexent 会话，校验草稿绑定、Skill 与工具，逐项检查并行检索，结束后请求退出。若追问只沿用上下文，界面会注明本轮无新检索。只有本域中可匹配的完整证据编号才能关联原文，匹配本身不能验证结论。

如果 Nexent 把内部工具指令当作答复返回，工作台会拦截该轮内容，保留问题草稿并显示原因。并行工具请求校验失败时同样不会保存。旧对话中的异常答复在打开时会显示提示，不会加入后续模型上下文。点击「重新编辑问题」可恢复原问题和已发送的附件文字，补充设备或资料编号后再发送。原始附件不会自动恢复。

## 人工审核边界

「知识演化与审批」读取本机回执指定的原始 D4 提案。缺少回执时显示不可用。模拟读库与提案库分离，读库可见三跳不代表原提案已发布。

默认只读。仅在有待审提案且经授权时，审核人关闭现有工作台，在自己的 Windows 终端中运行 `.\.venv\Scripts\python.exe -B -X utf8 -m workbench --review`。核对提案、证据和变更，在页面填写理由、决定与控制台本次口令。确认后以服务进程用户身份记录，不能撤回。禁止共享口令或在共享账号下代签。工作台没有发布接口。正式发布与独立复跑仍由团队另行安排。

## 接口与测试

状态查询、注册和登录以外的 API 需携带工作台登录 Cookie。可附加 `X-Account` 指定已登录的 uid，账号不匹配时返回 401。同源请求需带 `X-EvoGraph: sandbox`。POST 使用 JSON，流接口每行一个 JSON，先返回工具事件 `tool`，最后返回 `result` 或 `error`。未收到结果时不得采用中间事件作为核验结论。

| 路径 | 用途 |
| --- | --- |
| GET /api/status | 工作台标志与本机 Nexent 首页可达性 |
| POST /api/auth/register 或 /api/auth/login | 输入 `username`、`password`，成功后设置 HttpOnly 会话 Cookie |
| POST /api/logout | 注销当前浏览器会话 |
| GET 或 POST /api/account | 读取用户资料或保存 `memory` 和 `action`。动作 keep、bind、remove 分别保留、绑定和解除 Nexent。bind 另需 email 和 password。读取不返回密码 |
| POST /api/chat | 传 `slot`（nexent、CHAT、ALT_CHAT）、`question`、可选 `context` 与 `domain`（public 或 fixture）。流末返回 id、revision 与 turn，续问附带 `thread`（上次的 id）和 `revision`。版本过旧返回 409 |
| GET /api/threads 或 /api/threads/{id} | 列出自己的对话或读取完整对话 |
| POST /api/threads/{id}/delete | 删除自己的对话与各轮消息 |
| POST /api/query | 输入 `question`，流式返回模拟图谱核验 |
| POST /api/nexent | 旧版单次调用，不保存对话。输入 `domain`、`question`、`email`、`password` 和 `consent=true`，流式返回平台调用、回答及本域引用 |
| GET /api/proposal | 读取原提案、审核状态和是否启用人工审核 |
| POST /api/proposal | 只接受待审核的原提案，输入 `proposal`、`decision`、`reason` 和本次 `token` |
| /api/tasks | 复用 [决策沙盘](decision-sandbox.md) 的创建、历史和派生方案接口 |

```powershell
.\.venv\Scripts\python.exe -B -X utf8 -m unittest tests.test_accounts_chat tests.test_local_workbench tests.test_workbench tests.test_decision_ui
```

这些测试使用临时数据库、替身图谱和模拟模型响应，不发送付费请求。
