const $ = id => document.getElementById(id);
const esc = value => String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
const env = {dry:"干燥", wet:"潮湿", null:"未知"};
const rec = {true:"完整", false:"不完整", null:"未知"};
const statusText = {supported:"有资料支持 · 候选", pending:"待补证", conflict:"条件冲突"};
const labels = {history:"历史检索", path:"配置与适配", standard:"条款核验", supplement:"定向补检", report:"报告汇总"};
const mode = {run:"执行", skip:"跳过", reuse:"复用"};
let plans = [], left = 0, right = 0, verification;
const taskPath = () => "/api/tasks/" + $("tasks").value;
const path = () => taskPath() + "/" + plans[right].plan_id;
const facts = () => ({environment:$("env").value === "null" ? null : $("env").value,
                      records_complete:JSON.parse($("rec").value)});

async function api(url, body) {
  const response = await fetch(url, {
    method: body ? "POST" : "GET",
    headers: {"X-EvoGraph":"sandbox", "Content-Type":"application/json"},
    body: JSON.stringify(body)
  });
  if (!response.ok) throw Error("核验未完成。请检查本机 A3 读图服务、模拟快照与测试库连接。");
  return response.json();
}

async function busy(fn) {
  if (document.body.getAttribute("aria-busy") === "true") return;
  document.body.setAttribute("aria-busy","true");
  $("workspace").inert = $("tasks").disabled = true;
  $("error").hidden = true;
  try { await fn(); }
  catch (e) { $("error").textContent = e.message; $("error").hidden = false; }
  finally {
    document.body.removeAttribute("aria-busy");
    $("workspace").inert = $("tasks").disabled = false;
  }
}

function displayValid(p) {
  return Object.hasOwn(statusText, p.status) && p.status === p.assessment?.status &&
    Array.isArray(p.missing_fields) &&
    JSON.stringify(p.missing_fields) === JSON.stringify(p.assessment.missing_fields) &&
    Array.isArray(p.path) && Array.isArray(p.dependencies?.path_evidence_ids);
}

function explain(p) {
  const data = p.assessment.data, lines = [];
  if (p.status === "supported") return "R2 配置匹配 A，干燥条件满足 A → B 的要求。模拟条款核验通过。";
  if (p.missing_fields.includes("environment")) lines.push("未确认环境是否干燥，A → B 暂缺依据。");
  if (p.missing_fields.includes("records_complete")) lines.push("待补资料完整性确认记录。");
  if (data.graph_status === "conflict") lines.push("当前环境与适配条件不符。");
  if (data.standard.status === "conflict") lines.push("记录不完整，与模拟条款冲突。");
  return lines.join("") || "证据不足，请人工复核。" + esc(p.missing_fields.join("、"));
}

function card(i, side) {
  const p = plans[i], a = p.assumptions;
  const options = plans.map((_,j) => `<option value="${j}" ${i === j ? "selected" : ""}>方案 ${j+1}</option>`).join("");
  if (!displayValid(p)) {
    return `<section class="card panel conflict">
      <div class="bar"><small>${side === "left" ? "对照" : "当前"}</small>
        <select id="${side}" aria-label="切换方案">${options}</select>
        <span class="tag">记录异常</span></div>
      <p class="reason">历史结论、缺失项或证据记录不完整或不一致。请选择该方案进行全量复算，或复制为新方案重新核验。</p></section>`;
  }
  const route = ["P-07","M","A","B"].map((n,j) => {
    const edge = j ? `<span class="edge ${j > p.path.length ? "gap" : ""}">${["","铭牌","配置","适配"][j]}</span>` : "";
    return edge + `<span class="node">${n}</span>`;
  }).join("");
  return `<section class="card panel ${p.status}">
    <div class="bar"><small>${side === "left" ? "对照" : "当前"}</small>
      <select id="${side}" aria-label="${side === "left" ? "对照方案" : "当前方案"}">${options}</select>
      <span class="tag">${statusText[p.status]}</span></div>
    <div class="facts"><small>方案假设</small>环境 · ${env[a.environment]}　记录 · ${rec[a.records_complete]}</div>
    <div class="route">${route}</div>
    <p class="reason">${explain(p)}</p>
    <div class="bar bottom"><small>已匹配 ${p.path.length} 条关系 · ${p.dependencies.path_evidence_ids.length} 条路径证据</small>
    <button class="link" data-plan="${i}">查看依据 ↗</button></div></section>`;
}

function show(title, html) {
  $("title").textContent = title;
  $("detail").innerHTML = html;
  $("modal").showModal();
  $("modal").scrollTop = 0;
}

function evidence(i) {
  const p = plans[i], d = p.assessment.data;
  const edgeLabel = e => {
    const terms = [e.conditions.revision, env[e.conditions.environment]].filter(Boolean);
    if (e.reason) terms.push(e.reason === "missing_condition" ? "条件未知" : "条件不符");
    return esc(e.source + " → " + e.target + (terms.length ? "（" + terms.join(" · ") + "）" : ""));
  };
  const matched = p.dependencies.path_evidence_ids;
  const clauses = d.standard.clauses.flatMap(c => c.evidence_ids);
  const rows = p.assessment.evidence.map(e => {
    const type = matched.includes(e.evidence_id) ? "路径依据" :
      clauses.includes(e.evidence_id) ? "独立条款" : e.role === "fault" ? "历史线索" : "未用于路径";
    return `<article><b>${type} · ${esc(e.asset_id)} / v${esc(e.asset_version)}</b>
      <pre>${esc(e.excerpt)}</pre><small>${esc(JSON.stringify(e.locator))}<br>${esc(e.evidence_id)}</small></article>`;
  }).join("");
  show("方案 " + (i+1) + " · 核验依据", `<p>${explain(p)}</p>
    <p>已核验关系　${p.path.map(edgeLabel).join("、") || "无"}</p>
    <p>排除项　${d.graph.excluded.map(edgeLabel).join("、") || "无"}</p>
    <p>条款　TEST-01 / T1 §1 · ${esc(d.standard.status)}</p>
    <small>${esc(p.created_at)} · 图谱 #${p.knowledge.graph_version} · ${esc(p.knowledge.ontology_version)}<br>决策 ID　${p.decision_id}</small>${rows}`);
}

function render() {
  const p = plans[right], k = p.knowledge, c = p.counts;
  const parent = plans.findIndex(x => x.plan_id === p.parent_id);
  $("workspace").hidden = false;
  $("compare").innerHTML = card(left,"left") + card(right,"right");
  $("left").onchange = e => { left = +e.target.value; render(); };
  $("right").onchange = e => { right = +e.target.value; render(); };
  document.querySelectorAll("[data-plan]").forEach(el => el.onclick = () => evidence(+el.dataset.plan));
  $("env").value = String(p.assumptions.environment);
  $("rec").value = String(p.assumptions.records_complete);
  $("copyLabel").textContent = "基于方案 " + (right+1) + " 修改假设";
  $("meta").textContent = "图谱 #" + k.graph_version + "　·　本体 " + k.ontology_version + "　·　TEST-01 / T1";
  $("counts").textContent = "方案 " + (right+1) + (parent < 0 ? " 初次核验" : " 源自方案 " + (parent+1)) +
    "　复用 " + c.reuse + "　执行 " + c.run + "　跳过 " + c.skip;
  $("trace").innerHTML = Object.entries(p.steps).map(([key,s],i) =>
    `<div class="step"><small>0${i+1}</small><b>${labels[key]}</b><code>${esc(s.tool)}</code>
    <span class="${s.action}">${mode[s.action]}</span><span class="sub">${esc(s.reason)}</span></div>`).join("");
  verification = null;
  $("check").hidden = true;
}

async function refresh(current) {
  let tasks = await api("/api/tasks");
  if (!tasks.length) {
    await api("/api/tasks",{name:"配电柜核验 · 示例", environment:"dry", records_complete:true, example:true});
    tasks = await api("/api/tasks");
  }
  $("tasks").replaceChildren(...tasks.map(t => new Option(t.name+"  ("+t.total+")", t.id)));
  if (current) $("tasks").value = current.task_id;
  await load(current?.plan_id);
}

async function load(id) {
  $("workspace").hidden = true;
  plans = await api(taskPath());
  right = id ? plans.findIndex(p => p.plan_id === id) : plans.length - 1;
  left = Math.max(0, plans.findIndex(p => p.plan_id === plans[right].parent_id));
  render();
}

$("tasks").onchange = () => busy(() => load());
$("edit").onsubmit = e => {
  e.preventDefault();
  busy(async () => refresh(await api(path()+"/copy", facts())));
};
$("verify").onclick = () => busy(async () => {
  $("check").hidden = true;
  verification = null;
  verification = await api(path()+"/verify",{});
  $("check").className = verification.matched ? "" : "warn";
  $("check").textContent = verification.matched ? "全量复算一致 · 结论、证据与缺失项均相同，复用 0 步。" :
    verification.same_version ? "复算不一致，请人工复核。" : "知识版本已变化，请复制方案重新核验。";
  $("check").hidden = false;
});
$("close").onclick = () => $("modal").close();
$("new").onclick = () => {
  show("新建核验任务", '<form id="create"><p>以 P-07 和候选件 B 为起点，默认假设环境干燥、记录完整。</p><input name="title" placeholder="任务名称" aria-label="任务名称" maxlength="40" required><p><button class="primary">新建并核验</button></p></form>');
  $("create").onsubmit = e => {
    e.preventDefault();
    const name = e.target.elements.title.value.trim();
    if (!name) return;
    $("modal").close();
    busy(async () => refresh(await api("/api/tasks",{name,environment:"dry",records_complete:true})));
  };
};
$("export").onclick = () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify({plans,left,right,verification},null,2)],{type:"application/json"}));
  link.download = "P-07-" + $("tasks").value + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href),1000);
};
busy(() => refresh());
