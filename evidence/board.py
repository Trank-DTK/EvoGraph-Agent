"""Static, offline side-by-side comparison for the four recorded fixture branches."""
from html import escape


def page(out):
    choices = {"before": "待发布 · dry", "dry": "已发布 · dry",
               "missing": "已发布 · 未知", "wet": "已发布 · wet"}
    labels = {"pending": "待补证", "supported": "支持列为候选", "conflict": "条件冲突"}
    steps = dict(history="历史", path="路径", standard="条款", business="预算",
                 assessment="汇总", report="报告")
    tabs, cards, rules = [], [], []
    for key, label in choices.items():
        row = out["scenarios"][key]
        data = row["decision"]["record"]["assessment"]["data"]
        tabs.append(f'<input id="{key}" type="checkbox" checked><label for="{key}">{label}</label>')
        rules.append(f'#{key}:not(:checked)~main .{key}{{display:none}}')
        path = " → ".join([data["scope"]["device"]] + [r["target"] for r in data["path"]])
        badges = "".join('<span class="{}">{}</span>'.format(s["action"], steps[s["step"]])
                         for s in row["steps"])
        ids = sorted({i for e in data["path"] for i in e["evidence_ids"]})
        why = ", ".join(row["missing"]) or ("environment ≠ dry" if key == "wet" else "三跳与模拟条款匹配")
        cards.append(f"""<article class="{key}"><b>{label}</b><h2>{labels[row['status']]}</h2>
        <p>{escape(why)}</p><strong>{escape(path)}</strong><p>本体 {escape(row['graph']['ontology'])}
        · 路径引用 {len(ids)} 条</p><section>{badges}</section>
        <details><summary>查看引用编号</summary><code>{'<br>'.join(map(escape, ids))}</code></details></article>""")
    return """<!doctype html><html lang="zh"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>决策对照 · P-07</title>
<style>body{background:#f2f5f6;color:#132f40;font:16px/1.6 system-ui;margin:5vw}
h1{font-size:clamp(24px,4vw,46px);margin-bottom:8px}h2{margin:20px 0 0}
label{margin-right:20px}input{accent-color:#007769}main{margin:25px 0;display:grid;gap:14px;
grid-template-columns:repeat(auto-fit,minmax(min(246px,100%),1fr))}
article{background:white;padding:22px;border-radius:12px;border-top:5px solid #bf8117}
article.dry{border-color:#007769}article.wet{border-color:#b04a37}
section{display:grid;gap:5px;grid-template-columns:repeat(3,1fr);text-align:center}
span{background:#e7edf5;padding:4px 8px;border-radius:6px}
.reuse{background:#cef3e8;color:#005847}details{margin-top:16px}summary{cursor:pointer}
code{overflow-wrap:anywhere}""" + "".join(rules) + """</style><body>
<b>EVOGRAPH / C · 模拟资料</b><h1>P-07 与候选件 B 的条件对照</h1>
<p>同一资料快照，改变发布状态或环境。勾选要并排查看的已运行方案。</p>
""" + "".join(tabs) + "<main>" + "".join(cards) + """</main>
<span class="reuse">复用</span> <span>重算</span>
<p>本页为离线回放。候选判断未经实际维修授权。新增方案可运行 python -m evidence.workbench --interactive。</p>
</body></html>"""
