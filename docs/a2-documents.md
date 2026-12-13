# A2 船舶资料出处核验

2026-12-13 在 Windows 集成机上对私有资料服务执行了 18 次 MCP 检索，逐次核对请求编号、结果和本机审计记录。[脱敏记录](run/a2-documents.json)可供 C3 复核。每份资料固定一个原文短语和一个预期行号。查询明确指定单份资产，返回上限为 1。另用相同短语和空白名单验证资料隔离。

| 检查 | 实测 | 判定依据 |
|---|---|---|
| 预先指定的出处 | 9 / 9 | 版本、首条返回片段、文件、行列、证据编号和展示字段均一致 |
| 空白名单 | 9 / 9 | 返回 insufficient_evidence，缺少 asset_ids，命中项和证据均为空 |
| 服务记录 | 18 / 18 | 每次请求恰好对应一条 search_documents 日志，状态及来源一致 |

离线检索以相同输入得到相同出处，未重复计入样本。这里验证的是已知文本的定位能力，不能据此推算开放问题的回答准确率、跨文档召回率或设备诊断正确率。所有片段保留 unreviewed 状态。测试直接访问 8000 端口，不经过模型、Nexent 草稿或图谱审批，独立于 A3 复跑。

## 初赛展示候选

展示仅限已获授权的脱敏短摘。以下两例在表述中保留原文用词，省略文件路径、人员信息和外链。可将检索词、片段、版本和位置放在同一张演示页，按证据编号回到私有资料核对。

| 检索词 | 脱敏短摘 | 资料版本及位置 | 证据编号 |
|---|---|---|---|
| 传统故障诊断法 | 传统故障诊断法也叫作经验诊断法 | e0ace6356a072b0b，第 9 行第 1 列 | ev-39e311172909327e |
| 冷却系统 | 在冷却系统上，主要有水泵故障 节温器故障和散热器堵塞等问题。 | 2acd10ec6b05a057，第 37 行第 1 列 | ev-5d2eba12d2d02b96 |

## 数据边界

- 9 份 UTF-8 文件共生成 4,599 个可检索片段。原文含 938 个 Markdown 标题、106 个 HTML 表格起始标签和 308 处外部图片引用。这些是格式统计。未下载外部图片，也未验证图片内容、链接可用性或表格单元格识别。
- 资产 md-ae8fec59c16c0081 的第 9、27、95、117、125 行含可疑控制字符。当前样例命中第 15 行。已保留源文件字节，复核原件前不要引用异常行。修订时创建新版本并复核基准。
- 这组资料与公开资料、模拟工单分别统计。原文或原始日志不随初赛材料附送。

## Windows 复验

在私有仓库根目录执行。第一条仅使用本地文件。第二组命令需按 [Windows 说明](../windows.md) 启动本机 Markdown 服务、配置 MCP_TOKEN 并保留 logs/search.jsonl。两种方式均无需模型调用。

~~~powershell
.\.venv\Scripts\python.exe -m scripts.check_documents

$address = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
    $_.InterfaceAlias -like 'vEthernet (WSL*' -and $_.AddressState -eq 'Preferred'
})
if ($address.Count -ne 1) { throw '请检查 WSL 网卡' }
.\.venv\Scripts\python.exe -m scripts.check_documents --host ($address[0].IPAddress)
~~~

复验时请求编号会更新。按资产编号对比版本、行列及证据编号。更换源文件后，先复核变动和预期位置，再更新 [CASES](../scripts/check_documents.py) 并重启载入资料的服务。
