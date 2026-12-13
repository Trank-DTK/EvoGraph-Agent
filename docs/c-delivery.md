# C 组交付与复核说明

[核验结果](run/C1-C2-C3.json) · [Word 复核稿](作品信息收集表_C组复核稿.docx) · [离线脚本](../scripts/c_delivery.py)

## C1 · Columbia 主配电板

公开资料中的 COL-MSB 通过事故编号 DCA00MM030、设备名称和单元编号关联。供 B 按 C1.entity_id、C1.table 和 C1.photo_reference 查证。N4 单独交接，未改写已发布的 public.json、历史快照或图谱。

| 资料 | 核对位置 | 能支持的结论 |
|---|---|---|
| [N1 摘要](../examples/public/columbia.md) | [NTSB 事件页](https://www.ntsb.gov/investigations/Pages/DCA00MM030.aspx) | 事故涉及 Columbia 主配电板 |
| [N2 摘编表](../examples/public/units.csv) | B2、B3 对照[原报告图 6](https://www.ntsb.gov/investigations/AccidentReports/Reports/MAR0102.pdf#page=25) | 10 号与 12 号单元属于同一设备，分别保留证据编号 |
| N4 实景 | 印刷页 17，PDF 第 25 页，图 6，原图对象 /Im9 | 图注列出 8 至 12 号单元。照片不是铭牌，不能判定型号、版次或替代适配 |
| 布置与制造商 | [印刷页 13 及图 5](https://www.ntsb.gov/investigations/AccidentReports/Reports/MAR0102.pdf#page=21) | 报告记载 Federal Pacific Electric Company of New Jersey，限作设备背景 |

![NTSB 图 6，Columbia 主配电板 8 至 12 号单元](../examples/public-linked/N4-columbia-figure6.jpg)

Courtesy: National Transportation Safety Board. 出自 NTSB/MAR-01/02。按 [NTSB 图片使用政策](https://www.ntsb.gov/about/policies/pages/policies.aspx) 标注来源，图 6 未见另列第三方署名。仅使用报告内这张原始 JPEG，不扩展至厂商手册或其他第三方图片。

Windows OCR（en-US，144 dpi）在**图注**中把 10 读作 IO。原读数保留在 JSON 的 ocr 字段。[A 组于 2026-12-13 确认](https://github.com/Trank-DTK/EvoGraph-Agent/issues/7#issuecomment-7671450044)原图、图注校正及 B2、B3 与 10、12 号单元的关联。图 5 标出的 9、11 是间隔位置。此次沿用原 OCR，未重新识别。确认只涵盖 2c376ba 中的 N4，不涵盖年鉴图片或适配关系。

复核状态为 confirmed_reference_only。报告按已核对的 N1、N2 版本和文件摘要重新构建来源，核对调查页、表格坐标与 N4 证据编号。若资料发生变化，需重新核对，不能沿用旧的确认。[项目负责人已确认本次收集的厂商资料可用于本项目](https://github.com/Trank-DTK/EvoGraph-Agent/issues/7)，此记录不推定其他用途或再分发权利。

[NTSB 报告印刷页 13](https://www.ntsb.gov/investigations/AccidentReports/Reports/MAR0102.pdf#page=21) 可确认主配电板制造商为 Federal Pacific Electric Company of New Jersey。验收时须将独立厂商图纸或配置表的编号、版次、页码和适用型号或序列范围与 COL-MSB 的设备记录逐项比对，记录覆盖的单元、排除项及复核依据。同厂商或同单元编号不足以证明适配。在关联与范围核实前，fitment 保持 pending，snapshot_update 保持 on_hold。N4 不进入活动快照。

## C2 · 报告判断与引用复核

- [A 组轨迹](trial-traces.json) 与 [B 组图查询归档](run/b3-graph.json) 按快照和引用交叉检查。P-07 → M → A → B 三条边首次发布于 v1、v1、v2。五条路径证据来自 D2 三个框、D3 和 D4 各一行。R3 是单独排除项。C2.B_graph_archive 保存逐边来源。该结果复核已有 [Neo4j 记录](run/Neo4j-trial-dc345d0.json)，本轮未连接现场数据库。
- [B 组最小演化](run/b-minimal-evolution.json) 中 3 个候选有 2 个通过约束，选中 edge，新增 CONDITIONAL_ALTERNATIVE。比对条款、条件、变更和证据，实例更新后仍为 v2。模拟审核，模型调用 0 次。原平台提案与读图属于不同运行。
- C2.local 保存 [六个本地用例](run/cases/) 的证据和冲突。01 缺适配证据，02 支持，03 修订冲突，04 缺修订，05 缺环境，06 条款冲突。S1 采用 2024-10-01 版，111.30-15(a)、(b) 缺 subchapter_j_applicable 时保留 pending。

### B 组本机实测与平台回执

[脱敏摘要](run/c-local-b-summary.json) 取自 #27 的 report.json 中 local_b 字段。原文件 SHA-256 随摘要保存，不附请求编号。B 在 758a7a4 上报告 190 项通过、6 次 MCP 调用，C 逐条核对两份快照、五项有效引用及 R3 排除项。新提案仍为 pending，独立读图为 simulation。第三个空间的自动化发布仅用于测试。同一测试身份审核后发布被拒绝，旧关系得到保留。

平台新对话为 0，原提案发布状态未知。C2.B_local 对照本批摘要、来源文件摘要和图谱基线。若收到新批次，应先单独审核版本和计数，保留现有历史记录。

## C3 · 复跑与统计

| 固定样本 | 案例通过 | 有证据的预设断言 | 统计范围 |
|---|---:|---:|---|
| 公开摘录 | 4/4 | 5/5 | 冻结快照内的文本、表格，不含新附图 N4 |
| 模拟样例 | 6/6 | 11/11 | 含模拟铭牌，不能计作真实案例 |

分母见 [metrics.json](run/metrics.json)。覆盖数不能推断生产准确率。Word 附页列出真实照片与图注校正。四份现场摘要和签核按 [PR #27](https://github.com/Trank-DTK/EvoGraph-Agent/pull/27) 单独交接。参赛通知、模板及附件由团队终核，报名负责人提交并留存回执。

### 新增公开检索样本

[独立清单](../examples/public-marine/manifest.json) 包含 10 份 NTSB 调查摘编，6 份给出可能原因，3 份未能确定具体电气起火源，另有 1 份非电气起火对照。船名和调查编号分别调用 search_faultcase 与 search_documents，共核对 20 次检索是否落到同一条原始记录。该检查验证来源关联，不评价开放式回答准确率。所有关系均为历史线索，不能据此判断备件适配。

| 船名与本地摘编 | NTSB 调查页 | 主题 | 结论与限制 |
|---|---|---|---|
| [Flagship](../examples/public-marine/DCA24FM035.md) | [DCA24FM035](https://www.ntsb.gov/investigations/pages/dca24fm035.aspx) | 24 V 锂电池组 | 调查认为电池管理系统失效后改用便携充电器，监控能力受限，电池组发生热失控。 |
| [Ocean Alexander 85E06](../examples/public-marine/DCA13LM029.md) | [DCA13LM029](https://www.ntsb.gov/investigations/Pages/DCA13LM029.aspx) | 前部住舱 | 调查指向前部住舱内的电气故障，具体电源未确定。 |
| [La Dolce Vita](../examples/public-marine/DCA21FM020.md) | [DCA21FM020](https://www.ntsb.gov/investigations/pages/dca21fm020.aspx) | 右舷发电机隔音罩 | 调查把范围缩小到右舷发电机隔音罩内，具体电气起火源未确定。 |
| [S-Trust](../examples/public-marine/DCA23FM005.md) | [DCA23FM005](https://www.ntsb.gov/investigations/pages/dca23fm005.aspx) | 手持电台电池 | 调查认为手持电台锂离子电池中的一个电芯发生热失控。 |
| [Algoma Discovery](../examples/public-marine/DCA24FM052.md) | [DCA24FM052](https://www.ntsb.gov/investigations/pages/DCA24FM052.aspx) | 发电机自动电压调节器 | 调查认为早先的调压器异常未得到充分评估和处理。随后控制空气压力低与再次失去推进有关。 |
| [Dali](../examples/public-marine/DCA24MM031.md) | [DCA24MM031](https://www.ntsb.gov/investigations/Pages/DCA24MM031.aspx/) | 端子排信号线 | 调查将失电与端子排信号线连接松动联系起来，指出线号标识带安装存在问题。 |
| [Marquette Warrior](../examples/public-marine/DCA22FM005.md) | [DCA22FM005](https://www.ntsb.gov/investigations/pages/dca22fm005.aspx) | 发电机线束 | 调查认为发电机内的线束可能因位置不当接触接线柱，导致操舵泵电机失去三相供电。 |
| [Rose Marie](../examples/public-marine/DCA18FM033.md) | [DCA18FM033](https://www.ntsb.gov/investigations/pages/DCA18FM033.aspx) | 机舱顶部电线 | 调查认为机舱顶部电线起弧后引燃木质电缆槽。 |
| [Kodiak Enterprise](../examples/public-marine/DCA23FM026.md) | [DCA23FM026](https://www.ntsb.gov/investigations/pages/DCA23FM026.aspx) | 干货储藏室 | 调查指向干货储藏室，具体电气起火源未确定。报警问题与事故严重程度有关。 |
| [Andiamo](../examples/public-marine/DCA20FM007.md) | [DCA20FM007](https://www.ntsb.gov/investigations/pages/dca20fm007.aspx) | 客舱及火灾报警系统 | 调查认为无人看管的蜡烛引发火灾，报警系统失效加重后果。不能把报警故障列为起火原因。 |

编号 SHIP- 加调查号仅用于项目内检索。样本均为中文摘编，原始出处见各调查页的原因分析段落。Andiamo 页面正文与事件日期字段不一致，本组按调查编号建档，不以日期作匹配条件。新增记录单独保存在 public_extension，不计入原 4/4 和 6/6。

### 复现

在仓库根目录运行，保留快照原始换行。输出路径须为新文件。

~~~powershell
python -X utf8 -m unittest tests.test_c_delivery tests.test_c_marine -v
python -X utf8 -m scripts.c_delivery --out build/c-offline.json
~~~

离线运行会检查仓库内 JPEG 的 SHA-256。复核原报告时另需 pypdf 及上方链接的原版 PDF。下列命令同时检查 PDF 摘要、图 6 的 590 × 443 像素尺寸及图片字节。归档结果按此方式生成。

~~~powershell
python -X utf8 -m scripts.c_delivery --pdf MAR0102.pdf --out build/c-source.json
~~~

image_verified 表示仓库 JPEG 校验通过，verified_this_run 仅表示本次实际比对过 PDF。A 组复核依据单独见 photo_reference.review.source。
