# C 组四项创新演示与接口

本演示使用公开归档和虚构的 fixture。运行前保留原始文件换行。Python 标准库即可运行，无需数据库、模型密钥或外网。结果只用于资料复核，不能授权实际操作。

~~~powershell
python -X utf8 -m unittest tests.test_evidence tests.test_crosscheck tests.test_innovation tests.test_alignment tests.test_workbench
python -X utf8 -m evidence.workbench --out build/workbench.json
python -X utf8 -m evidence.workbench --interactive
~~~

命令会先执行原有跨组归档检查。导出采用独占新建，第二次运行请使用其他文件名。查看 [跨组接口](c-alignment.md) 可复跑原有轨迹核验。

## 1. 交互演示

初始模拟条件为七号柜、B、干燥环境、记录完整，报价 12000 分，预算 15000 分。逐行输入下面内容即可分别从初始结果创建分支。星号标记当前方案，@0 返回初始方案，q 退出。

~~~text
{"business":{"budget":9000}}
@0
{"facts":{"environment":null}}
@0
{"facts":{"revision":"R3"}}
@0
{"candidate":"C"}
@0
{"facts":{"records_complete":false}}
q
~~~

| 变化 | 总状态 | 触发原因 | 可复用部分 |
|---|---|---|---|
| 初始 | supported | 三跳齐全，模拟条款适用 | 首次计算 |
| 降低预算 | conflict | over_budget，技术判断保留 | 路径、条款、证据汇总 |
| 删除环境 | pending | 缺 environment | 条款和业务 |
| 改为 R3 | conflict | 与已复核铭牌 R2 不符 | 条款和业务 |
| 改候选件 | pending | 旧报价与库存清除，缺新报价及适配证据 | 条款 |
| 记录不完整 | conflict | 模拟条款冲突 | 路径和业务 |

evidence.sandbox.Session(pack, version) 固定输入快照。decide 接收现有 assess 参数和 business 字典，支持 budget、price 非负整数分及 in_stock 布尔值。edit(id, **patch) 可以修改 device、candidate、symptom、facts、standard 和 business。嵌套字段传 null 表示删除。更换设备清除原设备事实。compare(*ids) 返回各分支的路径、条款、冲突与证据。difference 记录输入与证据增减。会话缓存以路径、条款、业务和判断汇总为单位，修改路径条件仍会重算整条本地路径。退出后会话不保留。

## 2. 最小化本体演化

evidence.proposals.evaluate(pack, base, required, standard=..., facts=...) 接收 B 组基础 schema 和所需关系 ID。程序生成最小范围、批量和暂缓三个方案。候选只能引用已核验证据支持的关系。使用 B 组 infer 重建操作，不接受外部直接提供的 schema。缺失必需关系、端点或类型冲突、选定条款不适用或缺证时不能入选。模拟 TEST-01 只检查记录完整性，不能代表真实行业规范审核。

程序优先选择修改成本低、影响关系少、额外引入关系少的方案。新增实体类型、关系类型、条件分别计 3、2、1。综合分包含覆盖率、既有关系类型复用率、修改成本、影响范围和可选模型分。模型评分仅在前三项排序相同时参与比较。分值用于该演示内部排序，未通过实际行业数据标定。

~~~python
from evidence.proposals import evaluate, model_callbacks

def rank_with_model(complete_json, pack, base, required, standard, facts):
    generate, judge = model_callbacks(complete_json)
    return evaluate(pack, base, required, standard=standard, facts=facts,
                    generate=generate, judge=judge)
~~~

由集成方注入已授权的 complete_json(payload) 客户端。第一轮返回 2～8 项数组，每项只含唯一名称 name 和关系编号数组 ids。第二轮只接收合格方案，返回覆盖所有合格名称的 0～100 整数评分对象。输入含候选关系、端点、基础结构和条款，请仅在资料授权范围内启用。默认演示为 deterministic，hybrid 使用模拟回调测试，尚未开展真实模型质量评测。没有候选满足约束时 selected 为空。所有输出均需人工复核，没有写入 B 组发布库。

## 3. 知识与 Skill 双向建议

skill_plan(pack, schema, config, execution=...) 校验域、版本、别名、标准配置和允许的关系范围。演示将模拟快照中的 D4 作为 v1 表达能力探针，标出无法表达的 CONDITIONAL_ALTERNATIVE 及关联执行 ID。随后从独立归档读取 v2，模拟旧 Skill 缺少第三跳，生成局部添加建议。不会把两步描述为同一提案真实发布。

reviewed_config(pack, schema, config, proposal, approval) 重新生成提案并检查 proposal_id、approved、proposer、reviewer，要求提议人和审核人不同。只返回新配置副本。身份真实性、外部授权、审批和部署仍由集成平台负责。没有修改线上 Skill。

## 4. 历史决策回溯

recall(records, before, after, old_version, new_version) 需要完整 decide 结果和对应的可信原始快照。先验证记录摘要并重放旧输入，再按证据、关系、设备、别名、条款和版本标记复核原因。版本或条款变化时保守复核全部传入记录。新知识可能补齐历史缺口，因此同时检查新增关系。命中后生成独立 recheck，保留原始记录。摘要只验证一致性，不能证明签名或审核身份。

导出文件的 history、recall 展示 D4 补齐后 pending 变为 supported。撤回路径、版本改变和历史篡改见 tests/test_workbench.py。当前实现基于调用方提供的快照离线运行，没有接入实时事件订阅或生产历史库。
