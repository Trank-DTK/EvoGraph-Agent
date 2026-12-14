# Nexent 轮机证据定位

## 使用范围

在本机 Nexent 的智能体开发页打开「EvoGraph 轮机证据定位」草稿，在调试窗口输入“请定位轮机训练集正文。检索词只用排气温度，列出证据编号及行列。”在线模型会收到用户问题及检索坐标，可能产生费用。请勿在问题中粘贴受限资料。

将答复中的检索词填入本地工作台「Skill 协同 → 轮机查证」，对照完整证据编号、版本及行列，点击「定位原文」。若资料更新导致编号变化，应重新检索。检索结果未经专业审核。工作台的普通问答及原有 8000 服务不自动使用该草稿。

## 首次部署及重启

1. 按 [轮机资料导入](engine-library.md) 准备授权索引。启动本地 Nexent，并确保项目 .env 的 CHAT_MODEL 与平台可用模型显示名一致。
2. 在 Windows 项目根目录用 PowerShell 执行 `pwsh -File scripts/start_engine.ps1`，保持终端运行。服务仅监听本机 WSL 虚拟网卡 8006 端口，首次运行生成独立的 private/engine-mcp.token。
3. 首次部署时另开终端执行 `pwsh -File scripts/start_engine.ps1 -Register`，输入本机 Nexent 账号。脚本注册私有 evograph-engine 服务、刷新平台工具目录、上传 Skill 并核对调试草稿。重复运行会复用相同配置。不会自动发布。
4. 重启后通常只需要第 2 步。若 WSL 网卡地址变化，在 Nexent 中将原私有服务地址改成当前 WSL 网卡 IPv4 对应的 8006 端口 /mcp 路径，再运行第 3 步。注册脚本遇到同名异址会停止。令牌不要加入代码库或参赛附件。

## 处理与验收

- 仅开放 search_engine_documents(query)。工具固定读取 train，沿用 engine-evidence 规则。默认重建并核对前 6 条片段的原始版本、编号与位置，最多返回 3 条正文命中。只命中标题或章节时不提供引用。
- 输出含请求编号、命中状态、分组、未审核标记和证据列表。每项仅含 evidence_id、asset_id、asset_version、line、column。工具和项目审计日志均不输出正文、文件名或章节标题。
- 2026-12-15 用 deepseek-flash 联调。草稿加载 Skill 后调用一次检索工具，返回的 3 个证据编号均出现在答复中。仅核实本例的编号匹配，未评估任意问法下的准确率。
- 用 `python -B -m unittest tests.test_engine_locator -v` 在合成资料上验证未授权请求、分组隔离、标题命中、索引损坏、返回字段和审计记录。
