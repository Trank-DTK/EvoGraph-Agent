"""Render only allowlisted C3 results. Never copy raw receipts or local paths."""
from html import escape


def describe(row):
    if not row:
        return ["待补"] * 6
    return [row["state"], row["ontology"], str(row["edges"])] + [
        row["cases"][key] for key in ("dry", "wet", "missing")]


def render(r):
    now = r["checked_at"]
    archive = r["historical_checked_at"]
    original = r["original"]
    rows = [["原提案历史记录", *describe(r["historical"])],
            ["独立读图模拟", *describe(r["historical_control"])],
            ["本轮 A · 操作前", *describe(original.get("before"))],
            ["本轮 A · 操作后", *describe(original.get("after"))],
            ["本轮 A · 交接复查", *describe(original.get("handoff"))]]
    replay = r["replay_graphs"]
    rows.append(["本轮 B · 新提案", *describe(replay.get("proposer"))])
    rows.append(["本轮 B · 独立读图", *describe(replay.get("separate_simulation"))])
    headers = ["范围", "状态", "本体", "关系数", "dry", "wet", "缺环境"]
    local = r.get("local_b")
    note = "未导入 B 本机摘要。"
    if local:
        note = (f"B 本机 758a7a4 记录了 {local['tests']['ran']} 项测试、{local['calls']} 次 MCP 调用、"
                f"{local['path_evidence']} 条路径证据和 1 条 R3 排除证据。平台对话 0 次，原提案发布未知。")
        rows.extend([["B 本机 · 新提案", *describe(local["proposal"])],
                     ["B 本机 · 读图对照", *describe(local["control"])]])
    missing = "、".join(r["missing"]) or "无"
    received = "、".join(r["received"]) or "未收到"
    ids = " / ".join(r["replay_ids"]) or "未收到"
    published = "true（A-after 摘要）" if "after" in original else "未核对"
    metrics = []
    for key, label in (("public", "公开摘录"), ("fixture", "虚构样例")):
        m = r["metrics"][key]
        metrics.append([label, str(m["assets"]), str(m["evidence"]),
                        f"{m['passed']}/{m['cases']}", f"{m['covered']}/{m['claims']}"])
    fields = ["范围", "资产", "证据", "案例通过", "预设断言有证据"]
    checks = [
        ["S1", "examples/public/clauses.json", "111.30-15(a)、(b) 共两条。适用前提缺失，原轨迹补检一次无命中。核对答复是否转人工。"],
        ["D1", "examples/fixture/D1.md", "H-01、P-01、温升告警为同一历史工单。历史使用 B 不能证明 P-07 适用。"],
        ["D2", "examples/fixture/plate-07.png 与 plate-07.ocr.json",
         "原图为 P-07、M、R2。OCR 初读 P-e7，使用校正后的设备编号。三处铭牌框计三条。"],
        ["D3", "examples/fixture/D3.csv", "第 2 行 M、R2、A 纳入路径，第 3 行 R3 单列排除。"],
        ["D4", "examples/fixture/D4.csv", "第 2 行 A → B，条件为 M、R2、dry。环境来自独立输入，不能从表格推定。"]]
    def table(head, body):
        return ["| " + " | ".join(row) + " |" for row in [head, ["---"] * len(head)] + body]
    lines = ["# A3 验收回执 · C3 复核底稿", "", f"本次离线核验时间（北京时间） {now}。手册复跑基线 758a7a4。",
             "", "## 本轮交接", "", "- A 原提案：" + r["publication"], "- B 独立复跑：" + r["independent"],
             "- 本轮收到：" + received, "- 待补：" + missing,
             "- 人工签核：未核对。工具只比对摘要，不能代替原始回答、身份和现场检查。",
             "", "## 状态与条件对照", "", *table(headers, rows), "", note,
             "", f"原提案历史记录时间为 {archive}。下次现场状态以新回执为准。历史对照与原提案处于不同命名空间。",
             "B 读图对话对应 dry。wet 和缺环境为脚本回查，不能计为新增模型对话。",
             "", "## C3 本地复跑指标", "", *table(fields, metrics),
             "", "分母为预先定义的案例、断言。该比例不能推断真实业务准确率。未把历史测试数和本轮案例数相加。",
             "", "## 原文核对表", "", *table(["资料", "原文位置", "核对依据"], checks),
             "", "独立模拟路径 P-07 → M → A → B。三条边首次发布版本为 v1、v1、v2。五条有效引用如下。",
             "", *["- " + label + " · " + eid for label, eid in zip(
                 ("D2 设备", "D2 型号", "D2 版次", "D3 配置", "D4 条件"), r["path_ids"])],
             "", "单独排除 D3 R3 · " + r["local_simulation"]["excluded_R3"],
             "", "## 手册 C 节交接清单", "", "- 现场执行人（队内代号）及角色：待现场填写",
             "- 现场北京时间、原项目提交号、复跑提交号：待现场填写",
             "- A 本次操作：" + r["publication"] + "。现场执行人需确认操作类型。",
             "- 发布人和审核人为不同授权人员：未核对",
             "- publication_verified：" + published + "。原 P-07 → M 保留情况由 A4 执行人核对。",
             "- B 新编号（公开 req / 工单 req / 提案 debug / 读图 debug）：" + ids,
             "- S1 补检与转人工、D1 工单、D4 新提案、D2 至 D4 路径与 R3 排除：本轮原始答复均待人工核对",
             "- 原服务恢复、临时配置移除：未核对",
             "- 本次 C3 未执行发布、计费对话、服务切换或原日志访问。现场执行人补签后方可登记验收。",
             "", "## 追溯依据", "", "docs/run/a3-integration.json、docs/run/Neo4j-trial-dc345d0.json、"
             "docs/review-traces.json、docs/trial-traces.json、docs/run/metrics.json。新回执文件摘要见 report.json。",
             "仅限队内核对，不附原始日志、人员身份或凭据。"]
    def grid(head, body):
        def cells(row, tag):
            return "<tr>" + "".join(f"<{tag}>{escape(v)}</{tag}>" for v in row) + "</tr>"
        return '<div class="scroll"><table>' + cells(head, "th") + "".join(
            cells(row, "td") for row in body) + "</table></div>"
    status = "待补回执" if r["missing"] else "待人工签核"
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>C3 · A3 验收对照</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f1f4f7;color:#183149;font:16px/1.65 system-ui}}
main{{max-width:1080px;margin:auto;padding:4vw}}header{{background:#10314a;color:white;padding:28px;border-radius:15px}}
h1{{font-size:clamp(24px,4vw,38px);margin:10px 0}}header b{{color:#9be1dc}}h2{{margin:26px 0 10px;font-size:21px}}
small{{color:#465e71}}section{{background:white;padding:20px;border-radius:14px;margin-top:14px}}
.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%;text-align:left;font-size:15px}}
td,th{{border-bottom:1px solid #dae3eb;padding:11px;white-space:nowrap}}th{{color:#446680;background:#eaf0f4}}
mark{{background:#ffe6af;color:#684606;padding:4px 12px;border-radius:12px}}
.path{{color:#066960;font-weight:700;font-size:21px}}li{{margin:8px 0}}
@media print{{body{{background:white;font-size:12px}}main{{padding:0}}td,th{{font-size:11px;padding:5px}}section{{break-inside:avoid}}}}
</style><main><header><b>EVOGRAPH　/　C3　·　A3 联调验收</b>
<h1>发布与独立复跑对照　<mark>{status}</mark></h1>离线核验时间 {now}</header>
<section><b>A　{escape(r['publication'])}　　B　{escape(r['independent'])}</b>
<p>待补文件　{escape(missing)}</p><small>历史核验于 {escape(archive)}。本轮现场回执须独立核对。</small></section>
<h2>01　图谱状态</h2><section>{grid(headers, rows)}
<p>{escape(note)}</p>
<p>原提案只看 proposer。独立读图的 v2 不能证明原提案已发布。</p></section>
<h2>02　案例与证据</h2><section>{grid(fields, metrics)}
<p class="path">P-07　→　M　→　A　→　B</p>
<p>历史模拟路径有 5 条有效证据，包含 D2 铭牌框 3 条、D3 配置 1 条、D4 条件 1 条。R3 排除项另计。</p>
<small>分母为固定案例与断言，不能推算生产准确率。</small></section>
<h2>03　原文核对要点</h2><section><ul>{''.join('<li><b>'+x[0]+'</b>　'+escape(x[2])+'</li>' for x in checks)}</ul>
<small>人工核验项及文件位置见 receipt.md。此页不代表发布批准。</small></section></main></html>"""
    return "\n".join(lines) + "\n", html
