# A2 船舶 Markdown 表格定位

私有服务 evograph-docs 的 search_documents 增加可选参数 `table_only`。省略时仍使用原来的段落检索和证据编号。公开域和模拟域的工具接口保持原样。

## 查找单元格

在 8000 服务加载新代码并刷新工具描述后，传入以下参数。使用前可通过 tools/list 确认参数存在。

~~~json
{"query":"第2部分","asset_ids":["md-69f91dcaf6b26454"],"table_only":true,"limit":1}
~~~

该样例的证据编号是 `ev-3943cf2bb96e3114`。按对应资产版本的 Markdown 原文回查。

| locator 字段 | 样例 | 含义 |
|---|---|---|
| table | 6 | 文件内第六张 HTML 表格 |
| row、col | 1、3 | 表内第 1 行第 3 列，合并区域左上角 |
| rowspan、colspan | 1、2 | 横跨第 3、4 列，计为一条证据 |
| line、column | 1462、37 | Markdown 源文件中单元格开始标签的行和字符列 |

位置均从 1 开始。表格查询去除首尾空白后至少保留 2 个字符，原始输入最长 100 个字符。按区分大小写的原文子串匹配，按文件名和原文顺序返回。`°C` 和 `5*` 均可查，星号按字面匹配。普通段落仍按归一化后的关键词校验。空格位参与对齐，不会生成命中。未命中时返回 insufficient_evidence 和 matching_cell。空白名单、未映射设备继续限制检索。结构异常的表会跳过并提示人工查阅。HTML 实体转为可读文本。

适用于本批资料中的规则矩形 HTML 表格。暂不推断多级表头、单位、跨表关联或设备适用性，不解析图片表格或 Markdown 管道表格。嵌套、合并范围重叠、行列不齐等情况不进入单元格索引。证据保持 unreviewed，不能据此直接发布图谱变更。

## Windows 离线复验

~~~powershell
.\.venv\Scripts\python.exe -m scripts.check_tables
.\.venv\Scripts\python.exe -m unittest tests.test_tables tests.test_documents -v
~~~

第一条命令从 data/documents 读取原始版本，按标签起点和转义解码后的文本逐格比对，再用进程内 MCP 客户端对 4 份含表资料执行 7 次定点查询并核对脱敏审计。审计写入临时目录，不发起在线模型调用或访问图片。第二条命令使用构造的测试数据。

2026-12-13 在 Windows 上实测 106 张表、6,737 个单元格，其中空单元格 813 个，合并单元格 391 个。按合并范围展开后覆盖 7,458 个位置。全部起点及内容一致，7 条定点查询和审计均通过。其中 `°C` 首次命中第 33 张表第 7 行第 6 列，`5*` 命中第 69 张表第 6 行第 1 列，均来自资产 md-69f91dcaf6b26454。查看[脱敏结果](run/a2-tables.json)。该结果验证源文件定位和进程内工具，未覆盖 Nexent 对话或线上推理。

## 合并后的 Nexent 对话核验

2026-12-13，Windows 集成机使用主分支 dc345d0。重启本机私有文档服务后，在 Nexent 刷新 evograph-docs 服务及工具目录。确认草稿「EvoGraph 船舶资料检索」仅绑定该服务的 search_documents，参数中出现 table_only。原工具编号保持不变。8000 端口直接验证通过 7 次表格定位、9 次段落定位、9 次空白名单检查。以下对话另计。

| 输入 | 工具返回 | Nexent 最终答复 |
|---|---|---|
| °C | 表 33，第 7 行第 6 列 | 证据和原文位置一致 |
| 5* 首次 | 表 69，第 6 行第 1 列 | 未收到最终答复 |
| 5* 调整提示后重试 | 同一单元格 | 证据和原文位置一致 |

[脱敏对话记录](run/a2-table-dialogues.json)保留全部三次请求。每次使用 deepseek-flash，限定同一份资料和一条结果。两个查询首次都命中，首次收到完整答复的有一个。重试强调星号是实际字符并要求给出最终答复。样本不足以判断首次空答复的原因或证明提示词已解决问题。表格出处核验与 D4 的知识审批分开记录。

### 离线核对

在保存本次原始回执的集成机上执行以下命令，无需网络。核对通过表示与归档一致，输出中的 empty 仍表示没有收到最终答复。

~~~powershell
.\.venv\Scripts\python.exe -m scripts.check_table_runs
~~~

脚本核对 logs/table-debug-*.json、logs/search.jsonl 和表格存档。按固定格式核对整条答复的原文、证据编号、表号、表内行列及源文件行列。只允许附带已知格式的来源说明，并核对请求号和文件名对应的资产编号。追加更正或其他未验证文字会导致核验失败。空答复单列为 empty。仅克隆仓库无法取得原始日志。单元测试不需要登录或真实日志。

### 新对话复跑

仅在资料和模型均获授权的集成机上执行。先按 [Windows 说明](windows.md) 启动服务，确认草稿使用预期模型，复跑时独占 8000 服务。每条 run_table_dialogue 命令会发起一次计费对话，直接使用草稿配置，不自动重试。新版提示同时强调字面匹配和最终答复。命令输出调试编号，新记录可用 check_table_runs 后跟该编号单独复核。日志留在集成机，不提交仓库。

~~~powershell
.\.venv\Scripts\python.exe -m scripts.run_table_dialogue --run '°C'
.\.venv\Scripts\python.exe -m scripts.run_table_dialogue --run '5*'
~~~
