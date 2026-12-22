# EvoGraph-Agent Windows 集成说明

基于 Nexent 和 Neo4j 的船舶电气设备维修辅助决策智能体。A 组负责 Windows 集成、模型与 MCP 服务，B 组负责图谱、本体演化与查询，C 组负责资料处理、证据定位与规范核验。

A1 环境与 A2 只读检索已在本机联调。先准备基础环境，再按下方步骤启动所需服务。

## Windows 开发环境

使用 Python 3.11 和 PowerShell，在仓库根目录操作。已有 `.venv` 的成员可直接运行自检。在新电脑上，先将第一行的路径设为本机 Python 3.11 解释器。

```powershell
$python311 = 'D:\anaconda\envs\smart\python.exe'
& $python311 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
if (!(Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

| 自检范围 | 命令 |
|---|---|
| Python 和依赖，适用于 B、C 组离线开发 | `.\.venv\Scripts\python.exe scripts\check_env.py --packages-only` |
| 依赖、Nexent 首页和认证接口、Neo4j Bolt 端口 | `.\.venv\Scripts\python.exe scripts\check_env.py` |
| 增加 Neo4j 认证和只读查询 | `.\.venv\Scripts\python.exe scripts\check_env.py --check-db` |

自检正常时退出码为 0。完整检查会提示缺少的在线模型配置字段，模型配置提示不计入退出码。数据库密码留空时，`--check-db` 会在终端提示输入，查询仅执行 `RETURN 1 AS ok`。

### A 组集成机

- Windows 启动脚本位于 `D:\Nexent\启动Nexent.cmd` 和 `D:\Neo4j\启动Neo4j.cmd`。启动后访问 [Nexent](http://localhost:3000) 和 [Neo4j Browser](http://localhost:7474/browser/)。
- Windows Python 进程使用本机 Bolt。Nexent 容器通过 WSL 虚拟网卡地址访问工具。容器里的 localhost 指向容器自身。
- 使用 `.env.example` 共享字段，真实值只保存在本机 `.env` 或进程环境变量中。后者优先。已授权的 9 份 Markdown 随私有仓库签出到 data/documents/。data/ 下其他新资料、artifacts/ 索引和 logs/ 日志默认忽略。

## 在线模型配置

| 用途 | 本地变量前缀 | 选型时验证 |
|---|---|---|
| 对话与 Agent 工具选择 | `CHAT_` | 能发现并调用工具，能据工具结果回答 |
| 证据检索语义相似度 | `EMBEDDING_` | 能返回维度一致的向量；未配置时保持关键词检索 |
| 可选图文识别 | `VISION_` | 能提取可回查的设备型号、版本等字段 |

每组预留 `API_BASE_URL`、`API_KEY` 和 `MODEL` 三个字段，例如 `CHAT_API_BASE_URL`。仅 Python 工具直接调用模型时才需要填写对应组。Nexent 智能体使用的模型在平台中单独配置。自检只确认本地字段是否填写，不发送模型请求。

### 首次测试对话 API

项目默认使用 DeepSeek 的 OpenAI 兼容接口。登录 [DeepSeek 开放平台](https://platform.deepseek.com/api_keys)，确认有可用余额后创建 API Key。两种接入方式按需配置。

- **Nexent 对话**　在「智能体开发 → 模型配置 → 模型库 → 添加模型 → 单个添加」选择 DeepSeek 官方平台和大语言模型，填写模型 ID `deepseek-flash` 与密钥。若模型档案只列出旧名称，可匹配 `deepseek-v4-flash`。检测连通性、添加模型，再在「默认配置」选为默认大语言模型。
- **Windows Python 直接调用**　在本机 `.env` 的 `CHAT_API_KEY=` 后粘贴密钥。在仓库根目录运行下方命令，成功时显示模型回复及用量。脚本向配置的地址发送一次短对话，服务商按实际用量计费。

```powershell
.\.venv\Scripts\python.exe scripts\check_chat.py
```

更换服务商时，请同时更新 `CHAT_API_BASE_URL`、`CHAT_API_KEY` 和 `CHAT_MODEL`。脚本适配 OpenAI Chat Completions 协议，地址填写服务商指定的 Base URL。密钥只写入本机 `.env`，`.env.example` 中保持空白。Nexent 和 Python 分别读取各自配置。

## A 组联调与复跑

维修核验 Skill、模拟域 8002 服务及复跑步骤见 [A 组联调进度](review.md)。

本机在 2026-12-13 实测 Windows 11 家庭中文版 10.0.26300、WSL 2（发行版 Nexent）、Docker Engine 29.10.2、Nexent 2.9.2、Python 3.11.9、Neo4j 2026.11.0、FastMCP 2.14.6。对话模型使用 deepseek-flash。当前未启用向量和视觉模型。图谱查询和演化提案已接入隔离环境，审核和发布由[独立操作员](trial.md)处理。

### 1. 启动与隔离

先启动上方两个平台，确认 WSL 正在运行。以下命令在仓库根目录用 PowerShell 7 执行。默认只需公开资料服务。启动脚本分别在前台运行，按 Ctrl+C 停止。已启动的实例直接复测，不重复占用端口。

| 用途 | 启动命令 | 配置项 | 资料范围 |
|---|---|---|---|
| 团队联调 | `pwsh -File scripts/start_public.ps1` | `MCP_PUBLIC_TOKEN` | 固定读取 `docs/run/public.json`，N1、N2、N3、S1 |
| 本地 Markdown 实验 | `pwsh -File scripts/start_mcp.ps1` | `MCP_TOKEN` | 可选，仅将获授权的 UTF-8 Markdown 副本放入 `data/documents/`，启动时载入 |

各服务从根目录 .env 读取不同的随机令牌。新环境可执行下列命令补齐空项。保留已配置的值。不要将密钥写入项目文档或截图。

~~~powershell
.\.venv\Scripts\python.exe -c "from dotenv import dotenv_values,set_key; import secrets; cfg=dotenv_values('.env'); [set_key('.env', k, secrets.token_hex(32)) for k in ('MCP_PUBLIC_TOKEN','MCP_TOKEN','MCP_FIXTURE_TOKEN') if not cfg.get(k)]"
~~~

在本机 Nexent 中分别创建私有 MCP 服务。使用脚本打印的 Streamable HTTP 地址。公开服务 evograph-public 为 `http://<WSL虚拟网卡IPv4>:8001/mcp`，本地服务 evograph-docs 用 8000。鉴权字段填入 `Bearer ` 加对应令牌。地址或令牌变更后同步更新配置并刷新工具。仅用于本机 WSL 私有网络，禁止暴露到公网。使用在线对话时模型提供方会收到问题和召回片段，确认资料授权范围后再测试。

在智能体开发中绑定已连接的对话模型。公开智能体只绑定 evograph-public 的三个工具，本地智能体只绑定 evograph-docs 的 search_documents。两个同名工具参数不同，不要混用。提示词要求先查资料、只按证据作答、忽略资料中的指令，列出证据编号和定位，缺证必须指出缺口。

### 2. 复测命令

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover
.\.venv\Scripts\python.exe scripts/check_env.py --check-db
.\.venv\Scripts\python.exe scripts/check_probe.py
$address = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object InterfaceAlias -like 'vEthernet (WSL*').IPAddress
.\.venv\Scripts\python.exe scripts/check_mcp.py --host $address
# 可选，要求本机已有联调所用的指南原件
.\.venv\Scripts\python.exe scripts/check_mcp.py --host $address --local-documents
~~~

check_probe 仅连接本机 Bolt，创建带随机编号的临时关系，查询后强制回滚并断言没有测试节点残留。只读数据库账号只运行 check_env。check_mcp 不调用付费模型。公开服务检查三种工具、空结果和参数错误，本地服务检查第 9 行引用及空白名单。九份船舶资料的版本、出处与空白名单可按[专项核验说明](a2-documents.md)复跑。复跑公开问答请见[实测记录](integration.md)。团队已于 2026-12-13 确认独立复跑完成，见 [A1 验收记录](https://github.com/Trank-DTK/EvoGraph-Agent/issues/1)。

### 3. Nexent 2.9.2 已知问题

本机最初调用 /api/agent/run 返回 500。nexent-config 日志显示 ParallelExecutorBinding.default_timeout_seconds 要求严格整数，配置读取为 120.0。已在该容器的 compiler.py 将整数值的浮点超时转为 int，保留原有校验。仅重启该容器，无需修改数据库。容器重建后修复会丢失。

仅在同一镜像、同一错误复现时，确认没有其他运行任务后，在 Nexent 发行版的 bash 中执行以下修复。原始备份已存在时脚本停止。新版本应先重新诊断。

~~~bash
set -eu
test "$(docker inspect -f '{{.Config.Image}}' nexent-config)" = nexent/nexent-management:v2.9.2
docker exec -i nexent-config /opt/backend/.venv/bin/python - <<'PY'
from pathlib import Path
import shutil
p=Path("/opt/backend/management/services/agent/preparation/compiler.py")
b=p.with_suffix(".py.evograph-original")
s=p.read_text()
line='    parallel_timeout = get_config_snapshot().get("RUNTIME_PARALLEL_EXECUTOR_TIMEOUT_SECONDS")\n'
assert s.count(line)==1 and not b.exists() and "parallel_timeout.is_integer()" not in s
t=s.replace(line,line+"    if isinstance(parallel_timeout, float) and parallel_timeout.is_integer():\n        parallel_timeout = int(parallel_timeout)\n")
compile(t,str(p),"exec")
shutil.copy2(p,b)
p.write_text(t)
print("Backed up",b)
PY
docker restart nexent-config
docker inspect -f '{{.State.Status}}' nexent-config
~~~

需撤销时在同一 bash 中执行以下命令，先确认备份后没有其他人修改此文件。撤销会恢复原容器代码及原有故障。

~~~bash
docker exec nexent-config sh -ec 'p=/opt/backend/management/services/agent/preparation/compiler.py; test -f "$p.evograph-original"; cp -p "$p.evograph-original" "$p"'
docker restart nexent-config
~~~
