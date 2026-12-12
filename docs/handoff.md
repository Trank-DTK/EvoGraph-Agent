# C 组交接与验收

## A 组只读接口

~~~python
from evidence.bundle import load
from evidence.tools import EvidenceTools
tools = EvidenceTools(load("build/demo/public.json"))
tools.search_faultcase(device="Columbia", symptom="", aliases=[], model="", revision="", limit=5)
tools.search_documents(question="Columbia", asset_ids=["N2"], missing_fields=["unit_id"], roles=["observation"], limit=8)
tools.check_standard(object_type="SwitchboardBreaker", version="2024-10-01",
                     item="nameplate", facts={}, standard_id="46 CFR")
~~~

依次预期返回主配电板历史卡、报告第 17 页图 6 的两条记录、缺 subchapter_j_applicable 的待确认结果。按方法名封装，服务端固定证据包、鉴权和资料白名单，不向模型开放文件路径。参数错误映射为输入错误。返回 status、data、evidence、warnings、missing_fields。检索为 ok / pending / not_found，按词项和中文二元组打分。历史卡按设备或现象召回。规范为 applicable / not_applicable / pending / conflict，先筛条款对象与适用前提，再检查必备事实。布尔值须为 JSON 布尔。多条款按冲突、待确认、适用、不适用顺序汇总，逐条结果保留。调用方负责核实 facts 出处。

## B 组证据包

assets 和 evidence 含历史，默认仅 active_versions 可用。资产 ID 由资料管理员稳定分配，相同 ID 和版次不可改写。证据 ID 由域、资产、版本和定位计算。采用 --previous 保留历史引用，未列入新清单的资产退出活动检索。旧原件和旧快照另存归档。实体键区分域、类型、规范编号，设备只用显式 aliases 对齐。型号与修订版作为有向边约束。standard_mappings 将条款映射到对象、核对项、范围、要求及出处。

relations 是有证据的候选断言。比较 before.json 与 fixture.json 的 relation_id，D4 提供 CONDITIONAL_ALTERNATIVE 和条件，交 B 组做表达缺口识别、审核、发布与回查。ontology_version 为空，不代表图谱已更新。禁止自动发布。assess 只预核验本地资料，未调用 query_graph。测试多原件时保留人工消歧。

## 复核口径

public-01 至 04 分别检查主案例、受损单元、适用前提缺失及备选事故。test-01 至 06 依次为缺 D4、资料支持、修订冲突、缺版次、缺环境、模拟规则冲突。完成数按实际状态、必缺字段、预期路径长度与证据检查共同统计。覆盖分母为 demo.py 逐场预列的字段断言次数，分子要求返回同一活动资料、字段值与预期相符、摘录及定位非空且已核对。重复出现按次计，不衡量行业准确率。资料数按最新快照去重，OCR 附件不另计。

提交前由 A 补平台真实轨迹、异常恢复及另一台机器复跑，B 补审批记录、图谱版本和逐边查询。C 复核授权、真实业务样本与指标，按正式模板填入团队信息。不得把模拟结果当作业务效果。
