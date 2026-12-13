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

Windows OCR（en-US，144 dpi）在**图注**中把 10 读作 IO。已按图注原文与布局更正，原读数保留在 JSON 的 ocr 字段。请 A 核对原图摘要、图号、单元和图注校正结果。独立厂商配置及适配文件的适用性和再分发许可仍待确认，B 不应将 N4 作为适配关系依据。

## C2 · 报告判断与引用复核

- [A 组轨迹](trial-traces.json) 与 [B 组图查询归档](run/b3-graph.json) 按快照和引用交叉检查。P-07 → M → A → B 三条边首次发布于 v1、v1、v2。五条路径证据来自 D2 三个框、D3 和 D4 各一行。R3 是单独排除项。C2.B_graph_archive 保存逐边来源。该结果复核已有 [Neo4j 记录](run/Neo4j-trial-dc345d0.json)，本轮未连接现场数据库。
- [B 组最小演化](run/b-minimal-evolution.json) 中 3 个候选有 2 个通过约束，选中 edge，新增 CONDITIONAL_ALTERNATIVE。比对条款、条件、变更和证据，实例更新后仍为 v2。模拟审核，模型调用 0 次。原平台提案与读图属于不同运行。
- C2.local 保存 [六个本地用例](run/cases/) 的证据和冲突。01 缺适配证据，02 支持，03 修订冲突，04 缺修订，05 缺环境，06 条款冲突。S1 采用 2024-10-01 版，111.30-15(a)、(b) 缺 subchapter_j_applicable 时保留 pending。

## C3 · 复跑与统计

| 固定样本 | 案例通过 | 有证据的预设断言 | 统计范围 |
|---|---:|---:|---|
| 公开摘录 | 4/4 | 5/5 | 冻结快照内的文本、表格，不含新附图 N4 |
| 模拟样例 | 6/6 | 11/11 | 含模拟铭牌，不能计作真实案例 |

分母见 [metrics.json](run/metrics.json)。覆盖数不能推断生产准确率。Word 附页列出真实照片与图注校正。四份现场摘要和签核按 [PR #27](https://github.com/Trank-DTK/EvoGraph-Agent/pull/27) 单独交接。参赛通知、模板及附件由团队终核，报名负责人提交并留存回执。

### 复现

在仓库根目录运行，保留快照原始换行。输出路径须为新文件。

~~~powershell
python -X utf8 -m unittest tests.test_c_delivery -v
python -X utf8 -m scripts.c_delivery --out build/c-offline.json
~~~

离线运行会检查仓库内 JPEG 的 SHA-256。复核原报告时另需 pypdf 及上方链接的原版 PDF。下列命令同时检查 PDF 摘要、图 6 的 590 × 443 像素尺寸及图片字节。归档结果按此方式生成。

~~~powershell
python -X utf8 -m scripts.c_delivery --pdf MAR0102.pdf --out build/c-source.json
~~~

image_verified 表示仓库 JPEG 校验通过，verified_this_run 仅表示本次实际比对过 PDF。两者均不代替 A 组人工复核。
