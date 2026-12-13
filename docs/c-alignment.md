# C 组跨组复核与证据定位

本轮基于 PR #15 的 a95801c。只使用公开摘录、模拟样例与仓库内脱敏轨迹。所有命令在仓库根目录执行，使用 Python 标准库，保留原始文件换行。无需启动数据库。

~~~powershell
python -X utf8 -m unittest tests.test_evidence tests.test_crosscheck tests.test_innovation tests.test_alignment
python -X utf8 -m evidence.crosscheck
python -X utf8 -m evidence.impact --out build/review.md
~~~

报告采用独占新建，重复运行请换文件名。先重放归档与条款，再输出变更、六个模拟案例、逐跳匹配、补检、冲突、引用索引和两次独立平台运行。输出包含模拟摘录，不能当作生产发布回执。

## 复核规则

- 固定演示基线的公开图为快照 1、v1。模拟图从 B2 回执推导末次快照 2 和本体 v2，逐个关系保留首次发布版本，排除边同查。正常路径为 v1、v1、v2。此核对仅适用于这套演示归档，跨环境发布仍要核对同一提案和实际回执。
- 历史调用只能引用本案召回的 fault，不能借用 D4。分别验证路径包含的引用、条款证据与补检响应。旧 B3 归档中不完整路径可能未调用标准工具，按已有轨迹核对，不向历史记录补写调用。
- graph_reasoning.retrieval.retrieve 在候选件复核中保留 data.graph_status，显式传入非空 standard 后读取 data.standard.status。明确冲突优先，缺口继续返回。仅完整发布路径、条款适用、无缺口时可得到 supported。下表采用 test-05 的模拟缺环境图返回。

| records_complete | 图状态 | 条款 | 总状态 | 缺口 | 补检次数 |
|---|---|---|---|---|---:|
| false | pending | conflict | conflict | environment | 0 |
| true | pending | applicable | pending | environment | 1 |

本地 assess 使用证据包预核验。B 组实际图查询仍须在隔离环境中联调。新增显式条款检查会改变部分调用顺序和次数，回放旧记录时应保留原始语义。

## 检索与定位接口

~~~python
from evidence.locations import arguments, locations, scan
from mcp_server.documents import Documents
from pathlib import Path
from tempfile import TemporaryDirectory

with TemporaryDirectory() as tmp:
    path = Path(tmp) / "sample.md"
    path.write_text("# 示例\n模拟资料\n![模拟图](example.png)", encoding="utf8")
    rows = scan(path)
    reply = Documents(path.parent).search(**arguments(8000, "模拟资料"))
    leads = locations(8000, reply)
    assert leads["leads"][0]["evidence_id"] == rows[0]["evidence_id"]
~~~

| 端口 | 请求文本 | 命中 | 追踪编号 | 无结果或待核对 |
|---|---|---|---|---|
| 8000 | query | data.matches | 业务对象 request_id | insufficient_evidence |
| 8001、8002 | question | data 数组 | MCP result._meta.request_id | not_found、pending |

arguments 保留显式空 asset_ids。locations 接收 search_documents 的 MCP result 对象，8000 也接受业务对象。返回 retrieval_only、leads、status、missing_fields、warnings、port 和 request_id。8001 仅接受 public，8002 仅接受 fixture。原始命中不赋予审核权限。

scan 读取单个 UTF-8 Markdown 文件，复用 A 组段落定位和 ev- 编号。附加 loc- 编号仅标识位置，不进入已审核证据包。段落和结构化位置可能指向相同原文，不可合计为独立证据。line、column 和表格 row、grid_column 均从 1 开始。支持显式闭合的单层 HTML 表格、rowspan、colspan、简单内联 Markdown 图片与 HTML img。图片只登记地址及替代文本，不联网、不执行 OCR。复杂嵌套语法、同对象关联及原图真实性仍需人工复核。

## 快照影响

evidence.impact.impact(before, after) 校验同域证据包，列出有效证据、关系、条款的新增、更新和撤回。设备范围只沿 HAS_MODEL → CONFIGURED_WITH → CONDITIONAL_ALTERNATIVE 按型号、版次回溯，不推断现场环境或审批结果。模拟 D4 新增、撤回均定位到 P-07，排除版次不同的 P-08。未关联设备的关系与条款保留清单供复核。
