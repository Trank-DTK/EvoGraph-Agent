"use strict";

window.approvals = (() => {
  const host = $("proposal");
  const create = $("newProposal");
  const labels = {all:"全部",pending:"待审核",approved:"待发布",applied:"已发布",rejected:"已驳回",stale:"已过期"};
  const roles = {member:"成员",reviewer:"审核人",publisher:"发布人"};
  const kinds = {HAS_MODEL:"设备型号",CONFIGURED_WITH:"配置部件",HAS_HISTORY:"历史工单",
    HISTORICAL_PART:"工单用件",CONDITIONAL_ALTERNATIVE:"有条件替代"};
  const changes = {add_entity_type:"新增实体类型",add_relation_type:"新增关系类型",add_condition:"新增条件"};
  const state = p => p.stale ? "stale" : p.state;
  const title = p => p.title || p.assets.join("、")+" · "+(p.changes.length?"本体变更":"关系更新");
  const time = value => value ? new Date(value).toLocaleString("zh-CN",{hour12:false}) : "未记录时间";
  const badge = p => `<span class="apBadge ${state(p)}">${labels[state(p)]}</span>`;
  const conditions = data => Object.entries(data).map(([k,v]) =>
    (fields[k] || ({revision:"修订版",model:"型号"})[k] || k)+" = "+(({dry:"干燥",wet:"潮湿"})[v] || v)).join("，");
  const fact = f => `<div class="apFact"><b>${esc(f.source_name || f.source)}</b>
    <span> → ${esc(kinds[f.type || f.kind] || f.type || f.kind)} → </span><b>${esc(f.target_name || f.target)}</b>
    ${Object.keys(f.conditions).length?`<small>${esc(conditions(f.conditions))}</small>`:""}</div>`;
  let data, selected, filter="all", generation=0, busy=false;

  function close(){
    generation++;
    host.replaceChildren();
    create.disabled=true;
    busy=false;
    $("refresh").disabled=false;
    selected=null;
    filter="all";
    data=null;
  }

  async function open(message=""){
    busy=false;
    $("refresh").disabled=false;
    const ticket=++generation;
    create.disabled=true;
    host.innerHTML='<div class="card pad apMuted" role="status">正在读取提案库…</div>';
    try{
      const response=await api("proposals");
      if(ticket!==generation)return;
      data=response;
      create.disabled=!Object.keys(data.choices).length;
      host.innerHTML=`<div class="apMeta"><span>模拟提案库　·　本体 ${esc(data.version)}　·　资料版本 ${data.snapshot}</span>
        <span>${esc(data.username)}　/　${roles[data.role]}</span></div>
        <div class="apNotice" role="status">${esc(message)}</div>
        <div class="apGrid"><div class="card apQueue">
          <div id="apFilters" aria-label="提案状态"></div>
          <input type="search" id="apSearch" aria-label="搜索提案" placeholder="搜索标题、资料编号或提交人">
          <div id="apList"></div></div>
          <article class="card pad" id="apDetail"></article></div>
        <details class="apHelp"><summary>审批权限与数据范围</summary>
        <p>成员可根据已入库的候选关系创建提案。审核人核对证据并填写意见，由另一位发布人确认发布。角色由本机管理员分配。</p>
        <p>这里展示模拟提案库的记录。发布只更新此库，独立的演示读库不会随之改变。</p></details>`;
      if(create.disabled&&!message)host.querySelector(".apNotice").textContent="当前没有可提交的候选关系。";
      $("apSearch").oninput=draw;
      draw();
    }catch(e){
      if(ticket!==generation)return;
      host.innerHTML=`<div class="card pad"><h2>暂时无法读取提案库</h2><p>${esc(e.message)}</p>
        <p class="apMuted">请检查本机部署文档中的提案库配置，恢复后点击刷新。</p></div>`;
    }
  }

  function draw(){
    const q=$("apSearch").value.trim().toLowerCase();
    const found=data.items.filter(p=>[title(p),p.creator,p.id,...p.assets].join(" ").toLowerCase().includes(q));
    const list=found.filter(p=>filter==="all"||state(p)===filter);
    $("apFilters").innerHTML=Object.entries(labels).map(([key,label])=>{
      const n=key==="all"?found.length:found.filter(p=>state(p)===key).length;
      return `<button data-status="${key}" aria-pressed="${key===filter}">${label} <b>${n}</b></button>`;
    }).join("");
    $("apFilters").onclick=e=>{
      const btn=e.target.closest("[data-status]");
      if(btn&&!busy){filter=btn.dataset.status;draw();}
    };
    const current=list.find(p=>p.id===selected)||list[0];
    selected=current?.id;
    $("apList").innerHTML=list.map(p=>`<button data-pid="${esc(p.id)}" aria-pressed="${p===current}">
      <span>${esc(title(p))}</span>${badge(p)}
      <small>${esc(p.creator||"未记录提交人")} · ${esc(time(p.created))}</small></button>`).join("") ||
      '<p class="pad apMuted">暂无符合条件的提案</p>';
    $("apList").onclick=e=>{
      const btn=e.target.closest("[data-pid]");
      if(btn&&!busy){selected=btn.dataset.pid;draw();focusDetail();}
    };
    if(current)detail(current);
    else $("apDetail").innerHTML=`<div class="apEmpty"><h2>${data.items.length?"没有匹配的提案":"暂无提案"}</h2>
      <p>${data.items.length?"请切换状态或调整搜索词。":create.disabled?"资料入库并产生候选关系后，即可新建提案。":"点击「新建提案」，选择需要核对的资料。"}</p></div>`;
  }

  function focusDetail(){
    if(matchMedia("(max-width: 900px)").matches)$("apDetail").scrollIntoView({block:"start"});
  }

  function detail(p){
    const review=p.review, receipt=p.receipt;
    const trail=(label,who,when,note)=>`<li><strong>${label} · ${esc(who||"未记录账号")}</strong>
      <small>${esc(time(when))}</small><p>${esc(note)}</p></li>`;
    $("apDetail").innerHTML=`<div class="apHead"><h2>${esc(title(p))}</h2>${badge(p)}</div>
      <p class="apMuted">资料 ${esc(p.assets.join("、"))}　·　基于 ${esc(p.version)}　·　资料版本 ${p.snapshot}</p>
      <h3>变更内容</h3>
      ${p.changes.map(c=>`<p>${esc(changes[c.op]||c.op)}　${esc(c.name)}</p>`).join("")}
      ${p.facts.map(fact).join("")}
      <details class="apSources"><summary>查看证据（${p.evidence.length}）</summary>
        ${p.evidence.map(e=>`<div><b>${esc(e.asset_id)} · ${esc(e.asset_version)}</b>
          <p>${esc(e.excerpt)}</p><small>${esc(e.source_uri)} · ${esc(e.evidence_id)}</small>
          <small>${esc(JSON.stringify(e.locator))}</small></div>`).join("")}</details>
      <h3>操作记录</h3><ol class="apTrail">
        ${trail("提交",p.creator,p.created,"")}
        ${review?trail(review.decision==="approve"?"审核通过":"驳回",review.reviewer,review.reviewed_at,review.reason):""}
        ${receipt?trail("发布",receipt.publisher,receipt.applied_at,"本体 "+receipt.ontology_version+"，发布 "+receipt.affected_ids.length+" 条关系"):""}
      </ol>
      <details><summary>提案编号与完整变更记录</summary><pre>${esc(JSON.stringify(p,null,2))}</pre></details>
      <div id="apAction"></div>`;
    const box=$("apAction");
    if(p.stale)box.textContent="资料或本体已更新。请核对最新依据后重新提交。";
    else if(p.state==="pending"){
      if(data.role!=="reviewer"){box.textContent="等待审核人核对证据并填写意见。";return;}
      box.innerHTML=`<form id="apReview"><label>审核意见<textarea name="reason" maxlength="500" required
        placeholder="请说明判断依据，提交后不能撤回"></textarea></label>
        <div class="approvalActions"><button class="plain" value="reject">驳回</button>
        <button class="primary" value="approve">审核通过</button></div></form>`;
      $("apReview").onsubmit=e=>{
        e.preventDefault();
        const reason=e.target.elements.reason.value.trim();
        const decision=e.submitter?.value;
        if(!reason){$("apError").textContent="请填写审核意见。";return;}
        if(decision&&confirm((decision==="approve"?"确认通过":"确认驳回")+"这条提案？提交后无法更改。"))
          save("proposals/"+p.id+"/review",{decision,reason},"已保存审核意见。");
      };
    }else if(p.state==="approved"){
      if(review.reviewer===data.username){box.textContent="你已审核此提案，请由另一位发布人确认。";return;}
      if(data.role!=="publisher"){box.textContent="审核已通过，等待发布人确认。";return;}
      box.innerHTML='<button class="primary" id="apPublish">确认发布</button>';
      $("apPublish").onclick=()=>{
        if(confirm("确认将这条提案发布到模拟提案库？独立演示读库保持不变。"))
          save("proposals/"+p.id+"/publish",{review_id:review.review_record_id},"已发布到模拟提案库。");
      };
    }
    box.insertAdjacentHTML("beforeend",'<p id="apError" role="alert"></p>');
  }

  async function save(path,body,message){
    if(busy)return;
    const ticket=generation;
    const controls=host.querySelectorAll("button,input,textarea");
    controls.forEach(node=>node.disabled=true);
    busy=true;
    create.disabled=$("refresh").disabled=true;
    try{
      const result=await api(path,body);
      if(ticket!==generation)return;
      if(result.id){
        selected=result.id;
        if(data.items.some(p=>p.id===selected)||result.state!=="pending")
          message="相同变更已有提案，已打开原记录。";
      }
      filter="all";
      await open(message);
    }catch(e){
      if(ticket===generation){
        controls.forEach(node=>node.disabled=false);
        create.disabled=!Object.keys(data.choices).length;
        $("apError").textContent=e.message;
      }
    }finally{
      if(ticket===generation){
        busy=false;
        $("refresh").disabled=false;
      }
    }
  }

  create.onclick=()=>{
    if(!data||busy)return;
    $("apDetail").innerHTML=`<form id="apCreate">
      <div class="apHead"><h2>新建提案</h2><button type="button" class="plain" id="apCancel">取消</button></div>
      <label>提案标题<input name="title" required maxlength="100" placeholder="简述本次变更及适用范围"></label>
      <h3>选择候选资料</h3><p class="apMuted">系统将根据勾选资料生成关系和证据清单。重复提交相同变更会打开原记录。</p>
      ${Object.entries(data.choices).map(([id,facts])=>`<label class="apChoice">
        <input type="checkbox" name="asset" value="${esc(id)}"><span><b>${esc(id)}</b>
        ${facts.map(fact).join("")}</span></label>`).join("")}
      <p id="apError" role="alert"></p>
      <button class="primary">提交审核</button></form>`;
    $("apCancel").onclick=draw;
    $("apCreate").onsubmit=e=>{
      e.preventDefault();
      const form=new FormData(e.target), title=form.get("title").trim(), assets=form.getAll("asset");
      if(!title||!assets.length){$("apError").textContent="请填写标题并至少选择一份资料。";return;}
      save("proposals",{title,assets,version:data.version,snapshot:data.snapshot},"提案已提交，等待审核。");
    };
    focusDetail();
    $("apCreate").elements.title.focus({preventScroll:true});
  };
  $("refresh").onclick=()=>open();
  return {open,close};
})();
