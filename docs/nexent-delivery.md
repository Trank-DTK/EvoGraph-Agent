# EvoGraph Agent · Nexent 配置与依赖说明

本附件来自本机 Nexent 草稿导出。每个目录提供脱敏的原生格式 nexent.zip、同一份 agent.json，以及便于审阅的 SKILL.md 和 config.json。bindings.json 汇总模型、Skill 和工具归属。SHA256SUMS.txt 覆盖其余文件。原服务地址已换成不可访问的 .invalid 占位地址，租户标识已替换，作者字段清空。附件不含登录凭据、模型密钥、原始轮机资料或数据库。

## 调用关系

| 入口 | Skill 与 MCP 服务 | 数据和输出 |
| --- | --- | --- |
| public 公开资料问答 | maintenance-review-public → evograph-public 8001 | 公开事故、条款、证据编号。缺字段时定向补检一次 |
| fixture 模拟案例问答 | maintenance-review-fixture → evograph-fixture 8002 | 模拟设备资料预核验，缺少路径时交人工复核 |
| fitment 现场条件核验 | evo-fitment → evograph-fixture 8002 ＋ evograph-trial-reader 8005 | 历史工单 → 图谱路径 → 逐段证据 → TEST-01 条款。工作台比对参数与证据，输出本地规则结论 |
| engine 轮机证据定位 | evo-engine → evograph-engine 8006 | 仅查询授权训练集，返回证据编号和行列。原文留在本机 Skill 协同页面 |

四个入口相互隔离。8001 与 8002 提供同名工具，按服务名区分。8005 连接独立模拟图谱，不表示生产发布。8006 只返回坐标。知识库由 MCP 访问，无需把私有文档上传至模型平台。模型显示名见 bindings.json，目标机需自行配置模型服务。

## 在目标机核对

1. 先阅读项目 docs/windows.md、docs/trial.md、docs/engine-agent.md。按授权范围准备公开快照、模拟数据、隔离图谱及可选轮机索引。缺少轮机数据时跳过 engine，禁止用其他数据冒充。
2. 按项目脚本启动所需服务。图谱仅启动 reader。将对应服务注册到目标 Nexent，使用本机容器可达地址与 /mcp 路径。轮机服务采用私有权限和本机新令牌。
3. 在隔离环境按需导入单个目录中的 nexent.zip。导入前将内部 agent.json 的 mcp_info 中占位地址替换为目标服务实际地址，保持 agent.json 和 skills/ 在压缩包根目录。遇到同名草稿先核对版本，不覆盖已有配置。重新选择本机模型、核实工具归属与 Skill 绑定。导出时的数字 ID 只在源环境有效。
4. 使用平台调试窗口检查 read_skill_md 及后续 MCP 事件。使用工作台自动绑定时请按源码对应的部署脚本创建配置，跨机导入可能改变名称和 ID。未验证异机直接导入。调用在线模型可能计费。
5. 核验示例可用“P-07 环境干燥，资料完整，B 能否列入候选？”在工作台分别改成环境未知和潮湿，检查待补证及冲突分支。轮机可用“排气温度”核对坐标，勿在问题中粘贴受限原文。

## 重新生成

在 Windows 项目根目录运行 `.\.venv\Scripts\python.exe -B -m scripts.nexent_delivery`，输入本机 Nexent 账号。生成 build/Nexent-config.zip。仅导出已有配置，不执行发布或模型推理。导出时逐字核对部署提示词，并按字段白名单检查智能体、工具和 MCP 服务。服务仅允许 mcp_server_name 和 mcp_url。若存在额外请求头、开启请求头透传或提示词发生变更，程序会停止。请先检查平台配置，再重新导出。提交前应人工复核自由文本及资料授权。
