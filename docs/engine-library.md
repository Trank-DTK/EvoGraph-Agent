# 轮机资料库

在工作台登录后选择「轮机资料库」。输入「排气温度」或「主机 滑油」，点击「查看原文」可定位到高亮片段。检索和阅读在本机完成，所有登录到同一工作台的本地账号共享这份资料。它与海事公开档案、原有 9 篇资料和 P-07 图谱分开，文中描述未经审核。

「引用到问答」把摘录、分组、文件名、版本、章节、行列和证据编号放入当前草稿。先核对内容和授权，再决定是否发送。发送后摘录会作为附件文本进入对话历史，也可能出现在后续模型请求和导出文件里。

## 首次导入或更新

使用 Python 3.11，在项目根目录执行。将示例路径换成本机压缩包的位置。导入只用标准库，无需 Neo4j 或在线服务。工作台安装见 [快速开始](../README.md#启动本地工作台)。

~~~powershell
python -X utf8 -m scripts.import_engine 'D:\资料\All_data.zip'
.\start-evograph.cmd
~~~

导入器读取 ZIP 内的 UTF-8 Markdown，支持中文 Windows 文件名。目录为 `All_data/train/`、`All_data/val/`、`All_data/test/`，也可直接以三个分组为根目录。跳过其他扩展名。遇到同名文档、缺失分组或无可检索正文时停止，保留已有索引。单篇上限 2 MB，总计上限 100 MB 和 10,000 篇。

导入成功会替换本机的 `data_local/engine.sqlite`，刷新工作台可看到最新统计。该文件含原始文本，Git 默认忽略它，请勿上传。保留原压缩包以便重建历史版本。当前快照包含 1,275 篇文档和 74,622 个可检索片段，训练、验证、测试各为 1,020、127、128 篇。导入命令还输出压缩包的 SHA-256 供核对。

## 检索范围与接口

默认检索训练集。评估时保持此设置。若要浏览全部资料，请在工作台手动切换分组。关键词按空格分隔，忽略标点和大小写。各词须同时出现在同一片段、对应章节或文件名中。每篇返回一个优先匹配正文的片段。标注「含标题或章节匹配」时，需回看原文确认。定位从第 1 行、第 1 列开始。

工作台接口沿用[本地账号和请求头要求](local-workbench.md)，均需登录。

| 请求 | 内容 |
| --- | --- |
| GET /api/engine-library | 查看可用状态、分组统计、片段数和压缩包摘要 |
| POST /api/engine-library/search | 例如 `{"query":"主机 滑油","split":"train","offset":0}`，每页 10 篇。分组可选 train、val、test、all |
| GET /api/engine-library/{split}/{asset}/{version} | 使用命中条目的 locator.split、asset_id 和 asset_version，返回原文逐行文本 |

如需从 Nexent 核对训练集证据编号，参见[轮机证据定位](engine-agent.md)。独立的 8006 服务只返回编号和坐标。

如需在 MCP 客户端使用，先按 [Windows 环境说明](windows.md) 配置本机 MCP_TOKEN。使用下列命令启动私有文档服务，已有 8000 服务时先正常停止旧进程。

~~~powershell
.\.venv\Scripts\python.exe -m mcp_server.server --engine-library
~~~

此时 8000 端口的 MCP 服务增加只读工具 `search_engine_documents(query="排气温度", limit=5)`，固定检索训练集。调用方可获取原文摘录，请仅授权可信客户端。审计沿用原有日志，记录证据标识与坐标。默认启动命令、原有 search_documents 检索范围、Nexent 绑定及已发布图谱均保持不变。
