"use strict";
const $ = id => document.getElementById(id);
const all = selector => [...document.querySelectorAll(selector)];
const esc = value => String(value ?? "").replace(/[&<>"']/g, x => "&#"+x.charCodeAt(0)+";");
const icons = {
 home:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
 ask:"M21 14a4 4 0 0 1-4 4H9l-6 4V6a3 3 0 0 1 3-3h12a3 3 0 0 1 3 3zM8 9h8M8 13h5",
 compare:"M3 7h17l-4-4M21 17H4l4 4M4 11V7M20 13v4",
 book:"M3 4q5-2 9 1 4-3 9-1v16q-5-2-9 1-4-3-9-1zM12 5v16",
 check:"M12 2 4 5v6q0 7 8 11 8-4 8-11V5zM8 11l3 3 5-5",
 skill:"M12 2l10 6-10 6L2 8ZM2 12l10 6 10-6M2 16l10 6 10-6",
 graph:"M12 8a3 3 0 1 0-.01 0M5 21a3 3 0 1 0-.01 0M19 21a3 3 0 1 0-.01 0M10 8l-4 7m8-7 4 7M8 18h8",
 pulse:"M2 12h5l3-9 4 18 3-9h5",
 arrow:"M4 12h16m-6-6 6 6-6 6",search:"M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6"
};
all("[data-icon]").forEach(el=>el.insertAdjacentHTML("afterbegin",'<svg aria-hidden="true" viewBox="0 0 24 24" class="icon" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[el.dataset.icon]+'"/></svg>'));
const presets = [$("question").value, "P-07 环境潮湿，资料完整，B 能否列入候选？", "七号柜环境未知，资料完整，候选件 B 是否适配？", "P-07 环境干燥，资料不全，能否使用候选件 B？"];
const labels = {supported:"支持列为候选",conflict:"条件冲突",pending:"需补充证据"};
const assets = {D1:"历史工单",D2:"设备铭牌",D3:"配置清单",D4:"替代条件",D5:"模拟条款"};
const fields = {environment:"环境",records_complete:"资料完整性",published_path:"已发布路径",fitment_evidence:"适配证据",applicable_clause:"适用条款"};
const steps = {history:"历史案例检索",path:"图谱路径查询",standard:"适用条款核对",supplement:"缺失信息补检",report:"决策汇总"};
const states = {start:"执行中",called:"已调用",ok:"完成",applicable:"适用",conflict:"冲突",pending:"待补充",not_found:"无结果",not_applicable:"不适用",run:"计算",skip:"跳过",reuse:"复用"};
const gap = p => p.missing_fields.map(k=>fields[k]||k).join("、") || "无";
const env = p => ({dry:"干燥",wet:"潮湿"})[p.assumptions.environment]||"未知";
const records = p => ({true:"完整",false:"不全"})[p.assumptions.records_complete]||"未知";
const row = (a,b,changed=false)=>'<div class="line '+(changed?'changed':'')+'"><dt>'+esc(a)+'</dt><dd>'+esc(b)+'</dd></div>';
const button = (id,txt)=>'<button data-evidence="'+esc(id)+'">'+esc(txt)+' ↗</button>';
let plan, historyPlans = [], running = false;

async function request(path, data) {
  const options={headers:{"X-EvoGraph":"sandbox"}};
  if(data) Object.assign(options,{method:"POST",body:JSON.stringify(data),headers:{...options.headers,"Content-Type":"application/json"}});
  const response = await fetch("/api/"+path,options);
  if(!response.ok) throw Error((await response.json().catch(()=>({}))).detail||"本地服务未响应");
  return response;
}
const api = async (path, data)=>(await request(path,data)).json();
async function stream(path,data,trace) {
  const response = await request(path,data);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "", result;
  while(true) {
    const {done,value} = await reader.read();
    if(done) break;
    pending+=value;
    const lines = pending.split("\n");
    pending = lines.pop();
    for(const line of lines){
      const e = JSON.parse(line);
      if(e.event==="error") throw Error(e.message);
      if(e.event==="tool") trace(e);
      if(e.event==="result") result=e.value;
    }
  }
  if(!result) throw Error("响应中断，请检查服务后重试。");
  return result;
}
function traceItem(e){
  return '<li class="'+(e.state==="start"?"busy":"")+'"><div class="line"><b>'+esc(steps[e.step]||e.tool)+'</b><span>'+esc(states[e.state]||e.state)+'</span></div><code>'+esc(e.step?e.tool:"Nexent · Skill")+'</code></li>';
}
function showEvidence(list,title) {
  $("detailTitle").textContent=title;
  $("excerpt").innerHTML=list.map(e=>{
    const l=e.locator;
    let location="";
    if(l.image_size) location='<img src="/plate/'+esc(e.asset_id)+'" alt="模拟设备铭牌">'+row("识别区域",l.box.join(", "))+row("OCR 原文",l.ocr_text)+row("核对值",l.corrected||l.ocr_text);
    else if(l.cells) location=Object.entries(l.cells).map(([k,v])=>row(l.columns[k]+" · "+k,v)).join("");
    else if(l.section) location=row(l.section,"第 "+l.line_start+"–"+l.line_end+" 行");
    else if(l.clause) location=row("条款",l.clause);
    return '<b>'+esc(e.asset_id+" · "+e.source_uri)+'</b><dl>'+location+'</dl><blockquote>'+esc(e.excerpt)+'</blockquote><code>'+esc(e.evidence_id)+'</code><hr>';
  }).join("");
  all("#excerpt img").forEach(img=>img.onerror=()=>img.replaceWith("原图不可用，请核对文件摘要。"));
  $("detail").showModal();
  $("detail").scrollTop=0;
}
$("close").onclick=()=>$("detail").close();
function graph(p) {
  const edges=p.path, names=["设备","型号","原件","候选件"],rels=["铭牌型号","原始配置","条件替代"];
  const nodes=["P-07",...edges.map(e=>e.target)];
  const points=[[75,119],[268,64],[461,119],[654,64]];
  let svg='<svg viewBox="0 0 729 182" aria-label="适配证据路径"><defs><marker id="tip" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="#459e95"/></marker></defs>';
  for(let j=0;j<3;j++){
    const [x,y]=points[j], [u,v]=points[j+1];
    const dash=edges[j]?'stroke="#459e95" marker-end="url(#tip)"':'stroke="#a6b9c3" stroke-dasharray="5 6"';
    svg+='<path d="M'+(x+58)+' '+y+' C'+(x+96)+' '+y+' '+(u-96)+' '+v+' '+(u-60)+' '+v+'" fill="none" stroke-width="2" '+dash+'/><text x="'+(x+96)+'" y="'+(j===1?145:43)+'">'+(edges[j]?rels[j]:"未连通")+'</text>';
  }
  points.forEach(([x,y],i)=>{
    const n=nodes[i];
    svg+='<g transform="translate('+x+' '+y+')" '+(n?'class="node" role="button" tabindex="0" data-node="'+i+'"':'opacity=".56"')+'><rect x="-55" y="-36" width="110" height="72" rx="13" '+(n?'':'stroke="#acc1cd" stroke-dasharray="5 4" fill="#edf2f6"')+'/><text y="-8">'+names[i]+'</text><text class="code" y="18">'+esc(n||(i===3?"B":"?"))+'</text></g>';
  });
  $("graph").innerHTML=svg+"</svg>";
  function pick(i){
    const edge=edges[Math.max(0,i-1)];
    all(".node").forEach((el,k)=>el.classList.toggle("on",k===i));
    if(!edge){$("edge").textContent="未找到可核对的路径。";return;}
    const ids=edge.evidence_ids;
    const refs=p.assessment.evidence.filter(e=>ids.includes(e.evidence_id));
    $("edge").innerHTML='<div class="relation"><b>'+esc(edge.source+" → "+edge.target+" · "+rels[Math.max(0,i-1)])+'</b>'+refs.map(e=>button(e.evidence_id,e.locator.corrected||e.locator.ocr_text||assets[e.asset_id])).join("")+'</div>';
  }
  all(".node").forEach(el=>{
    el.onclick=()=>pick(+el.dataset.node);
    el.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();el.onclick();}};
  });
  pick(edges.length);
}
function display(p) {
  const supported=p.status==="supported";
  const why=supported?"三跳关系与模拟条款均满足，仍需人工复核。":p.status==="pending"?"待补充 "+gap(p)+"。历史案例不能补齐现场条件。":[env(p)==="潮湿"?"替代关系限干燥环境":"",records(p)==="不全"?"模拟条款要求资料完整":""].filter(Boolean).join("，")||"请检查路径及条款。";
  $("result").innerHTML='<div class="summary"><span class="tag symbol '+p.status+'">'+(supported?"✓":"!")+'</span><div><h3>'+esc(labels[p.status])+'</h3><p>'+esc(why)+'</p></div><button class="plain" id="save">加入方案对比 →</button></div>';
  $("save").onclick=save;
  $("facts").innerHTML='<dl>'+row("设备 / 候选件","P-07  /  B")+row("现场环境",env(p))+row("资料状态",records(p))+row("模拟规则","TEST-01 · T1")+row("缺失字段",gap(p))+'</dl>';
  $("version").textContent="读库 v"+p.knowledge.graph_version+"  ·  "+p.path.length+" 跳  ·  点击节点查证";
  graph(p);
  const refs=p.assessment.evidence;
  $("count").textContent=refs.length+" 条来源记录";
  $("sources").innerHTML=[...new Set(refs.map(e=>e.asset_id))].sort().map(id=>'<button class="source" data-asset="'+esc(id)+'"><strong>'+esc(id)+'</strong>'+esc(assets[id])+'<span>↗</span></button>').join("");
  $("home").querySelectorAll("[data-asset]").forEach(el=>el.onclick=()=>showEvidence(refs.filter(e=>e.asset_id===el.dataset.asset),assets[el.dataset.asset]));
}
$("edge").onclick=e=>{
  const id=e.target.dataset.evidence;
  if(id) showEvidence(plan.assessment.evidence.filter(r=>r.evidence_id===id),"路径证据");
};
async function query(){
  if(running)return;
  running=true;
  const q=$("question").value;
  $("home").classList.remove("edited");
  all("#query button,#query input").forEach(b=>b.disabled=true);
  all("[data-preset]").forEach(b=>b.classList.toggle("selected",presets[b.dataset.preset]===q));
  const trace={};
  for(const id of ["notice","sources","trace","version","facts","edge","count","graph"]) $(id).replaceChildren();
  $("phase").textContent="查询中";
  $("result").innerHTML='<div class="summary">正在核对模拟读库与知识版本…</div>';
  try{
    plan=await stream("query",{question:q},e=>{
      trace[e.step]=e;
      $("trace").innerHTML=Object.values(trace).map(traceItem).join("");
    });
    display(plan);
    $("phase").textContent=Object.keys(trace).length+" 次调用";
    $("trace").insertAdjacentHTML("beforeend",traceItem({tool:"retrieve",step:"report",state:"ok"}));
  }catch(e){
    $("notice").textContent=e.message;
    $("phase").textContent="未完成";
    $("result").innerHTML='<div class="summary">未生成结论。可在左侧查看海事资料或 Skill 协同。</div>';
  }finally{
    running=false;
    all("#query button,#query input").forEach(b=>b.disabled=false);
  }
}
$("question").oninput=()=>{
  if(!$("home").classList.contains("edited")){
    $("home").classList.add("edited");
    $("notice").textContent="问题已修改。请重新核验后查看结果。";
  }
};
$("query").onsubmit=e=>{e.preventDefault();query();};
all("[data-preset]").forEach(b=>b.onclick=()=>{$("question").value=presets[b.dataset.preset];query();});

async function guard(work,btn){
  if(btn)btn.disabled=true;
  $("error").textContent="";
  try{await work();}catch(e){$("error").textContent=e.message;}
  finally{if(btn)btn.disabled=false;}
}
function save(){
  const current=plan;
  guard(async()=>{
    const name="P-07 · "+env(current)+" · "+records(current)+" · "+new Date().toLocaleTimeString();
    const saved=await api("tasks",{name,...current.assumptions});
    await navigate("compare",saved.task_id);
    if(saved.checksum!==current.checksum || saved.knowledge.graph_digest!==current.knowledge.graph_digest)
      $("error").textContent="保存时重新查询的结果或版本有变化，请以新基准为准。";
  },$("save"));
}
function compare(){
  const a=historyPlans[$("base").value], b=historyPlans.at(-1);
  function card(p,other,title){
    const prop=(k,f)=>row(k,f(p),f(p)!==f(other));
    return '<article class="card pad"><h2>'+title+' · 方案 '+(historyPlans.indexOf(p)+1)+'</h2><span class="tag '+p.status+'">'+esc(labels[p.status])+'</span><dl>'+
      prop("环境",env)+prop("资料",records)+prop("已验证路径",v=>["P-07",...v.path.map(e=>e.target)].join(" → "))+prop("缺失项",gap)+
      prop("图谱版本",v=>"v"+v.knowledge.graph_version)+prop("路径证据",v=>v.dependencies.path_evidence_ids.length+" 条")+
      Object.entries(steps).map(([k,label])=>prop(label,v=>states[v.steps[k].action])).join("")+'</dl><button class="plain" data-ref="'+p.plan_id+'">查看本方案路径证据</button></article>';
  }
  $("comparison").innerHTML='<div class="pair">'+card(a,b,"基准")+(a===b?'<article class="card pad">选择新条件，点击「生成对照方案」。</article>':card(b,a,"最新"))+'</div>';
  all("[data-ref]").forEach(btn=>btn.onclick=()=>{
    const p=historyPlans.find(v=>v.plan_id===btn.dataset.ref);
    showEvidence(p.assessment.evidence.filter(e=>p.dependencies.path_evidence_ids.includes(e.evidence_id)),"方案路径证据");
  });
}
async function loadPlans(index=0){
  const id=$("tasks").value;
  const plans=id?await api("tasks/"+encodeURIComponent(id)):[];
  if(id!==$("tasks").value)return;
  historyPlans=plans;
  $("base").replaceChildren(...plans.map((p,i)=>new Option("方案 "+(i+1)+" · "+env(p)+" / "+records(p),i)));
  $("copy").disabled=!plans.length;
  if(!plans.length){$("comparison").textContent="请先在工作台核验，再点击「加入方案对比」。";return;}
  $("base").value=index;
  compare();
}
$("tasks").onchange=()=>guard(()=>loadPlans());
$("base").onchange=compare;
$("copy").onclick=()=>guard(async()=>{
  const idx=$("base").value, p=historyPlans[idx];
  await api("tasks/"+p.task_id+"/"+p.plan_id+"/copy",{environment:$("env").value||null,records_complete:$("records").value?$("records").value==="yes":null});
  if($("tasks").value===p.task_id)await loadPlans(idx);
},$("copy"));

$("domain").onchange=()=>{
  $("prompt").value=$("domain").value==="public"?"请核验公开资料中的 SwitchboardBreaker 铭牌条款，列出前提和证据编号。":"查一下模拟历史工单 H-01 的温升告警，列出来源。";
  $("consent").checked=false;
};
$("chat").onsubmit=async e=>{
  e.preventDefault();
  const data={email:$("email").value,password:$("password").value,domain:$("domain").value,question:$("prompt").value,consent:$("consent").checked};
  $("password").value="";$("consent").checked=false;
  $("chatTrace").replaceChildren();
  $("answer").textContent="等待本机 Nexent 返回已核验的工具事件和回答…";
  all("#chat input,#chat button,#chat textarea,#chat select").forEach(b=>b.disabled=true);
  try{
    const v=await stream("nexent",data,t=>$("chatTrace").insertAdjacentHTML("beforeend",traceItem(t)));
    $("answer").textContent=v.answer+"\n\n"+v.skill+"\n";
    const links=document.createElement("div");
    links.className="relation";
    for(const ref of v.evidence){
      const link=document.createElement("button");
      link.className="plain";
      link.textContent=ref.asset_id+" · "+ref.evidence_id.slice(-6)+" ↗";
      link.onclick=()=>showEvidence([ref],"本地快照 · "+ref.asset_id);
      links.append(link);
    }
    $("answer").append(v.evidence.length?"本域快照中找到以下引用，请核对原文。":"回答中未匹配到本域完整证据编号。",links);
  }catch(err){$("answer").textContent=err.message;}
  finally{all("#chat input,#chat button,#chat textarea,#chat select").forEach(b=>b.disabled=false);}
};

async function review(){
  $("proposal").textContent="正在核对本机回执与提案…";
  let r;
  try{r=await api("proposal");}
  catch(e){$("proposal").textContent="本机原提案不可用，未推断审核结果。";throw e;}
  const status={approved:"已批准 · 尚未发布",applied:"已发布",rejected:"已驳回",pending:"待审核"};
  $("proposal").innerHTML='<article class="card pad"><div class="line"><h2>D4 · 新增条件替代关系</h2><span class="tag">'+esc(status[r.state])+'</span></div><p>提案库与工作台读库相互隔离。读库中的三跳结果不能证明此提案已发布。</p><dl>'+
    row("原提案",r.id)+row("本体基线",r.base)+row("模拟快照",r.version)+row("证据编号",r.evidence.join("、"))+
    (r.review?row("审核人",r.review.reviewer)+row("审核时间",new Date(r.review.reviewed_at).toLocaleString())+row("意见",r.review.reason):"")+'</dl><details><summary>查看变更内容</summary><pre>'+esc(JSON.stringify(r.changes,null,2))+'</pre></details></article>';
  if(r.state!=="pending")return;
  if(!r.enabled){
    $("proposal").insertAdjacentHTML("beforeend","<p>当前只读。审核人须在本机控制台以 --review 模式重新启动工作台。</p>");return;
  }
  $("proposal").insertAdjacentHTML("beforeend",'<form id="decision" class="card pad" autocomplete="off"><h2>人工审核 · 保存后不可撤回</h2><textarea id="reason" required maxlength="500" placeholder="填写判断及依据"></textarea><div class="controls"><select id="choice" required aria-label="审核决定"><option value="">选择决定</option><option value="approve">批准</option><option value="reject">驳回</option></select><input type="password" id="token" autocomplete="off" required placeholder="本机控制台审核口令"><button class="primary">提交审核</button></div></form>');
  $("decision").onsubmit=e=>{
    e.preventDefault();
    if(!confirm("确认以当前 Windows 服务进程用户身份记录审核决定？决定不可撤回。"))return;
    guard(async()=>{
      const token=$("token").value;$("token").value="";
      await api("proposal",{proposal:r.id,token,decision:$("choice").value,reason:$("reason").value});
      await review();
    },e.submitter);
  };
}
$("refresh").onclick=()=>guard(review,$("refresh"));
async function navigate(tab,task){
  const viewer=["skills","marine"].includes(tab);
  const name=document.querySelector('[data-tab="'+tab+'"]').textContent;
  $("error").textContent="";
  all("nav button").forEach(b=>b.classList.toggle("active",b.dataset.tab===tab));
  all("section").forEach(s=>s.hidden=s.id!==(viewer?"viewer":tab));
  $("crumb").textContent="EvoGraph  /  "+name;
  if(tab!=="ask"){$("password").value="";$("consent").checked=false;}
  if(tab!=="review")$("proposal").replaceChildren();
  if(viewer){
    $("viewTitle").textContent=name;
    $("scope").textContent=tab==="skills"?"模拟归档 · 不发布":"公开资料 · 独立快照";
    document.querySelector("iframe").src="/"+tab;
  }else if(tab==="compare"){
    const tasks=await api("tasks");
    $("tasks").replaceChildren(...tasks.map(t=>new Option(t.name,t.id)));
    if(task)$("tasks").value=task;
    await loadPlans();
  }else if(tab==="review")await review();
}
all("nav button").forEach(b=>b.onclick=()=>guard(()=>navigate(b.dataset.tab)));
navigate("home");
query();
api("status").then(s=>{$("network").innerHTML=s.nexent_web?"<i></i>Nexent 页面在线":"Nexent 页面离线";}).catch(()=>{$("network").textContent="状态不可用";});
