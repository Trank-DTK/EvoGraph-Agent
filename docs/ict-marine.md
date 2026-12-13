# ICT 展示 · 海事事故与电气证据库

从仓库根目录运行以下命令，输出目录须为新目录。生成工具仅用 Python 标准库。打开 build/ict/index.html 即可离线演示。页面内含图片，无需部署服务。查看原始报告需要联网。

~~~powershell
python -X utf8 -m scripts.ict_marine --out build/ict
python -X utf8 -m unittest tests.test_ict_marine -v
~~~

## 90 秒演示

1. 点「演示 · 电池火灾」。Genius Star XI 的两次火灾属于一个调查编号。查看报告第 82 页的事件卡、系固件照片和 PDF 第 84 页的调查结论，说明一条结论如何对应多份证据。
2. 搜索 DCA24FM035。Flagship 有年鉴和原有调查页两种来源。点「查看先前摘编」，再点「对照年鉴」。同一编号只计一次。搜索 American Mariner 可见同一船名下的两起独立调查。
3. 筛选「待确认」，查看 Lady Delray。保留两种可能原因。查看 Desperado 的液压油火灾作为对照，避免将机舱火灾一律归为电气故障。
4. 在法规索引输入 111.15，查看蓄电池主题和 XML 定位。主题相关不代表适用。可接续 [Skill 协同演示](skill-showcase.md) 展示模拟决策。

## 数量与证据范围

| 对象 | 统计口径 |
|---|---|
| 91 起去重事故 | 年鉴 34 + 49 起，另有原公开集和 #31 共 12 起，重合 4 起。以调查编号去重 |
| 38 张图像 | 新增 37 张有来源的 JPEG，另含既有 Columbia 图 6。照片仅用于定位，不识别备件适配 |
| 42 个法规节 | 2024 年版 46 CFR Part 111 的主题与原文定位。未经适用性审核，不作合规裁决 |
| 601 条扩展证据 | 83 × 6 个可定位字段、24 条可能原因摘编、37 张图片、42 个法规节。不是 601 个独立案例 |
| 510 个扩展实体 | 含调查、船名、地点、日期、船型组合、事故类别、报告、照片、法规节。船名不代表唯一船体 |
| 535 条候选关系 | 每起调查关联船名、类型、涉事船型组合、地点、日期及报告，另有 37 条照片关联。未写入 Neo4j |
| 166 次查询 | 逐案按船名和调查号交叉查找。仅验证固定样本的检索和来源关联，不作为模型回答准确率 |

年鉴档案中 6 起为电气主题，9 起保留不确定性，4 起为机械故障，5 起用于其他原因对照，59 起只建事件索引。分类由 C 组用于检索，非 NTSB 官方分类。案例关联照片可能显示其他涉事船舶、岸边设施或结构细部，不能作为该船型号的凭据。

## 接口与版本

- [案例表](../examples/ict-marine/cases.csv) 以 case_id 为主键，date 为事发日期，issued 为报告日期。page 和 finding_page 均为从 1 开始的 PDF 页码。多日事件保留原文。重点案例的 finding 为简短中文摘编。
- [图片目录](../examples/ict-marine/photos.json) 记录原始 JPEG 流的 SHA-256、长宽、来源及页面位置。box_pt 为 PDF 左下原点的左、下、右、上坐标，单位为点。仅关联到调查。
- [法规卡](../examples/ict-marine/sections.json) 按 2024-10-01 归档，引用原节编号与 XPath。校验文本为 SECTION.itertext() 拼接后折叠空白的 UTF-8 文本。scope、requires 是人工核对字段。即使填写了这些字段，卡片仍为 pending。
- graph.json 采用独立 ict-marine/1 展示格式。可用 EvidenceTools(build()) 调用 search_faultcase、search_documents、check_standard，build 从 scripts.ict_marine 导入。展示图使用专用类型，不能直接替换 B 组已有快照。previous.json 为 12 起原案例索引，metrics.json 记录去重口径。四个重合编号为 DCA23FM026、DCA24FM035、DCA24FM052、DCA24MM031。
- [主脚本](../scripts/ict_marine.py) 固定本批输入摘要，允许 Windows 文本换行差异。变更资料应重新复核、提升批次版本并更新摘要和测试。脚本不更改主线冻结数据，不访问模型、数据库或原始日志。

## 来源与复查

[2024 年卷](https://www.ntsb.gov/about/Documents/SPC2501.pdf) 与 [2025 年卷](https://www.ntsb.gov/about/organization/MS/Documents/SPC2601.pdf) 均来自 NTSB。图片署名 U.S. Coast Guard，见各页图注。按 [NTSB 图片政策](https://www.ntsb.gov/about/policies/pages/policies.aspx) 区分来源，未纳入船东、图库和商业摄影署名的图片。原件仅作研究展示，不暗示机构背书。法规以 [GovInfo 年度 XML](https://www.govinfo.gov/content/pkg/CFR-2024-title46-vol4/xml/CFR-2024-title46-vol4-part111.xml) 为准。

可选原件复查使用 [sources.json](../examples/ict-marine/sources.json) 对应的 y24.pdf、y25.pdf、part111.xml。将三份原件按这些文件名放在同一目录，在装有 pypdfium2 的环境运行以下命令（已用 5.13.0 复核）。

~~~powershell
python -X utf8 -m scripts.check_ict_sources D:\ict-sources
~~~

原件检查比对三份文件摘要、页面字段、可能原因段落位置、图片流和法规文本。对中文摘编的语义判断仍需人工回看原文。
