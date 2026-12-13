# EvoGraph · Skill 双向协同演示

供 [创新 03](https://github.com/Trank-DTK/EvoGraph-Agent/issues/21) 与 [初赛材料](https://github.com/Trank-DTK/EvoGraph-Agent/issues/9) 使用。离线网页包含模拟铭牌图、表格证据、变更前后配置摘要、反馈分流及验证范围。用浏览器打开 HTML 即可，无需联网、登录、运行 Nexent 或 Neo4j。转发时只需发送生成的 HTML，接收人保存到本机后用 Edge 打开。

## 90 秒讲解顺序

| 时间 | 点击位置 | 讲解要点 |
|---|---|---|
| 0–20 秒 | 版本对照 → 干燥 → D2、D3 | 同一台 P-07，铭牌确认 M 和 R2，配置表第 2 行定位原件 A。第 3 行属于 R3，历史使用过 B 也不能证明适配。 |
| 20–40 秒 | D4 → 展开版本差异 | 两版都在 v2 模拟图谱上核验。旧 Skill 只允许查询前两跳。新版多查了 A 到 B 的有条件替代关系，并回查 D4 第 2 行，路径证据由 4 条增加到 5 条。 |
| 40–55 秒 | 环境未知 → 潮湿 | 未知时缺少现场环境信息。潮湿时与资料要求冲突。两种情况下都不会把 D4 算作已匹配依据。 |
| 55–75 秒 | 缺口反馈 → 依次切换四种原因 | 另一份 v1 模拟图谱无法表达 D4 的必要条件，知识演化端据此提交待审请求。资料缺失、工具超时和模型误读分别走补检、重试和澄清。 |
| 75–90 秒 | 核验记录 | 说明 6 组离线条件、独立图谱回查和可选的 3 条 Nexent 调试结果各自代表什么。首次旧版重复查询，答复正确，执行顺序有偏差。 |

## 生成与复核

在 Windows 项目根目录使用 Python 3.11 执行。测试与页面生成只读本地材料，输出使用新文件名，重复运行不会覆盖已有文件。

~~~powershell
.\.venv\Scripts\python.exe -B -m unittest tests.test_skill_showcase -v
.\.venv\Scripts\python.exe -B -m scripts.skill_showcase --out build/skill-showcase.html
~~~

默认版只使用主分支中的模拟资料与独立测试库摘要。可选版附加 [586903e 的脱敏草稿记录](https://github.com/Trank-DTK/EvoGraph-Agent/blob/586903e/docs/run/a-skill-drafts.json)。如果本地没有这份 JSON，且已拉取该提交，可以用下面的方式提取，无需合并对应分支。

~~~powershell
$rows = git show 586903e:docs/run/a-skill-drafts.json
if ($LASTEXITCODE -ne 0) { throw '本地缺少可选记录，请先使用默认版' }
$rows | Set-Content -LiteralPath build/skill-showcase-586903e.json -Encoding utf8
.\.venv\Scripts\python.exe -B -m scripts.skill_showcase --drafts build/skill-showcase-586903e.json --out build/skill-showcase-with-drafts.html
~~~

可选输入限定为上述三次脱敏记录，按规范 JSON 摘要核对，再比对资料快照和路径证据。不要传入原始日志、账号文件或任意导出包。若草稿记录缺失，默认版会显示“未加载”，不能用离线组合填补平台实测。

## 证据范围

- 生成器调用 Task 和现有 Skill 联调代码，重新计算两个配置与三种环境的组合。网页切换时只展示生成时的结果，不发起模型请求。
- 原始依据来自仓库的 examples/fixture、docs/run/fixture.json 和 docs/run/a-skill-bridge.json。生成前检查铭牌图摘要、配置、来源编号、独立读图回退和待审状态。其他模拟状态与旧版说明不一致时停止生成。
- 反向流程只读档案中的待审结果。此演示不执行审批或发布，不能代替集成机原 D4 的发布回执、队友的独立平台复跑或真实人工 Skill 审核。模拟候选结果不能作为维修批准。
