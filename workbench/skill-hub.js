"use strict";

let openSkillHub;
function setupSkillHub({original,citation,attach}){
  const el=(tag,text,cls)=>{
    const node=document.createElement(tag);
    if(text!=null)node.textContent=text;
    if(cls)node.className=cls;
    return node;
  };
  const fold=(title,body)=>{
    const box=el("details");
    box.append(el("summary",title),el("pre",body));
    return box;
  };
  const query=$("skillTerm"),run=$("skillRun"),status=$("skillStatus"),result=$("skillResult");
  const selection=new Set(),send=$("skillAttach");
  let view="skillCheck",revision=0,active=null,logVersion=0,opening=0;
  const compact=matchMedia("(max-width:650px)");
  $("skillSteps").open=!compact.matches;
  compact.addEventListener("change",()=>{$("skillSteps").open=!compact.matches;});
  const labels={public:"公开资料",fixture:"模拟设备"};
  const fmt=n=>n.toLocaleString("zh-CN");

  function reset(){
    revision++;active=null;selection.clear();
    result.hidden=true;status.textContent="";run.disabled=false;
    $("skillAttachError").textContent="";
  }
  function update(){
    const picked=active.evidence.filter(e=>selection.has(e.evidence_id));
    $("skillSelected").textContent=picked.length+" / "+active.maximum;
    $("skillBasket").replaceChildren(...picked.map(e=>el("div",e.locator.filename,"pickedSource")));
    send.disabled=!picked.length;
    $("skillCompare").hidden=picked.length<2;
    all("#skillHits input").forEach(input=>{
      input.disabled=!input.checked&&selection.size>=active.maximum;
      input.closest("article").classList.toggle("picked",input.checked);
    });
  }
  function highlighted(text){
    const block=el("blockquote");
    const terms=active.query.split(/\s+/).filter(Boolean);
    const pattern=new RegExp(terms.map(t=>t.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")).join("|"),"giu");
    let start=0;
    for(const hit of text.matchAll(pattern)){
      block.append(text.slice(start,hit.index),el("mark",hit[0]));
      start=hit.index+hit[0].length;
    }
    block.append(text.slice(start));
    return block;
  }
  $("skillCompare").onclick=()=>{
    const box=el("div",null,"skillComparison");
    for(const e of active.evidence.filter(e=>selection.has(e.evidence_id))){
      const col=el("article"),loc=e.locator;
      col.append(el("h2",loc.filename),el("p",[loc.section,"第 "+loc.line+" 行第 "+loc.column+" 列"].filter(Boolean).join(" · ")),
                 highlighted(e.excerpt),el("code",e.evidence_id+" · "+e.asset_version));
      box.append(col);
    }
    $("detailTitle").textContent="原文对照 · "+active.query;
    $("excerpt").replaceChildren(box,el("p","高亮原文中连续出现的关键词。摘录未经审核，请核对型号、工况和上下文。"));
    $("detail").showModal();
    $("detail").scrollTop=0;
  };
  function source(e){
    const loc=e.locator,card=el("article",null,"card pad");
    const head=el("div",null,"skillRow");
    head.append(el("b",loc.filename));
    if(e.match==="excerpt"){
      const choice=el("label","选作引用"),check=el("input");
      check.type="checkbox";
      check.onchange=()=>{
        if(check.checked)selection.add(e.evidence_id);else selection.delete(e.evidence_id);
        update();
      };
      choice.prepend(check);head.append(choice);
    }else head.append(el("span","依赖标题或章节","tag amber"));
    const foot=el("div",null,"skillRow");
    const link=el("button","定位原文 ↗","plain");
    link.onclick=()=>guard(()=>original(e),link);
    foot.append(el("code",e.evidence_id),link);
    card.append(head,el("div",[loc.section,"第 "+loc.line+" 行 · 第 "+loc.column+" 列",
      "版本 "+e.asset_version].filter(Boolean).join("  /  "),"muted"),highlighted(e.excerpt),foot);
    return card;
  }
  function present(data){
    active=data;
    const hits=data.evidence,body=hits.filter(e=>e.match==="excerpt").length;
    $("skillMatches").textContent="匹配 "+fmt(data.total)+" 篇";
    $("skillHint").textContent="已核对 "+hits.length+" 条 · 正文命中 "+body+" 条";
    $("skillHits").replaceChildren(...hits.map(source));
    if(!body)$("skillHits").prepend(el("p",hits.length?
      "关键词依赖标题或章节，请查看原文后调整检索词。":"没有可引用的正文。请减少关键词或使用资料中的设备名称。","card pad"));
    const steps=[
      ["载入查证规则","engine-evidence · "+data.version,
       "资料包 SHA-256\n"+data.source+"\n\n训练集 "+fmt(data.train)+" 篇，最多核对 "+data.limit+" 条。"],
      ["检索训练集",fmt(data.total)+" 篇匹配 · 取回 "+hits.length+" 条",
       "EngineLibrary.search\n"+JSON.stringify({query:data.query,split:"train",limit:data.limit},null,2)],
      ["核对原文",hits.length?"位置一致 "+hits.length+" 条 · 可选 "+body+" 条":"无片段可核对",
       "从原始 Markdown 重新计算版本、行列、摘录和证据编号。仅正文包含全部关键词的片段可选。"]
    ];
    $("skillTrace").replaceChildren(...steps.map(([name,summary,detail],i)=>{
      const box=fold(name+" · "+data.elapsed_ms[i]+" ms",detail);
      box.firstChild.append(el("div",summary,"muted"));
      return box;
    }));
    update();result.hidden=false;
  }
  async function search(){
    reset();
    if(query.value.trim().length<2){status.textContent="请至少输入两个有效字符。";return;}
    const id=revision;
    run.disabled=true;status.textContent="正在检索训练集并核对原文…";
    try{
      const data=await api("skill-hub/check",{query:query.value.trim()});
      if(id!==revision)return;
      status.textContent="";present(data);
    }catch(e){if(id===revision)status.textContent=e.message;}
    finally{if(id===revision)run.disabled=false;}
  }
  $("skillQuery").onsubmit=e=>{e.preventDefault();search();};
  query.oninput=reset;
  all("#skillQuery .presets button").forEach(b=>b.onclick=()=>{query.value=b.textContent;search();});
  send.onclick=async()=>{
    const saved=active,ids=[...selection],id=revision;
    send.disabled=true;$("skillAttachError").textContent="";
    try{
      const fresh=await api("skill-hub/check",{query:saved.query});
      if(id!==revision||$("skills").hidden||view!=="skillCheck")return;
      const picked=fresh.evidence.filter(e=>ids.includes(e.evidence_id)&&e.match==="excerpt");
      if(fresh.source!==saved.source||fresh.version!==saved.version||picked.length!==ids.length)
        throw Error("资料或规则已变化，请重新查证。");
      if(ids.length!==selection.size||ids.some(v=>!selection.has(v)))return;
      attach("轮机查证 · "+picked.length+" 份来源",picked.map(citation).join("\n\n"),
        "围绕「"+saved.query+"」对照附件原文，逐项标注证据编号，列出一致点、差异和仍需确认的条件。");
    }catch(e){if(id===revision)$("skillAttachError").textContent=e.message;}
    finally{if(id===revision)send.disabled=!selection.size;}
  };

  const threads=$("skillThread"),log=$("skillLog");
  function showTurn(turn){
    const trace=(turn.trace||[]).filter(t=>t.event==="tool"&&!t.direct);
    const panel=el("article",null,"card pad");
    panel.append(el("h2",turn.question),el("p",new Date(turn.time).toLocaleString("zh-CN")+" · "+
      (turn.skill|| (turn.context_only?"上下文续问 · 无新检索":"无 Skill 标识"))));
    const list=el("ol",null,"skillTools");
    for(const event of trace)list.append(el("li",event.tool+(event.parallel?" · 并行检索":" · 已调用")));
    panel.append(list);
    const refs=turn.evidence||[];
    panel.append(el("h2","可定位引用 · "+refs.length));
    for(const ref of refs){
      const btn=el("button",ref.asset_id+" · "+ref.evidence_id+" ↗","plain");
      btn.onclick=()=>showEvidence([ref],"本地快照 · "+ref.asset_id);
      panel.append(btn);
    }
    if(turn.context?.includes("轮机资料 · 未审核 · "))
      panel.append(fold("本轮附件文字（含轮机摘录，用户可编辑）",turn.context));
    panel.append(fold("查看回答",turn.answer));
    return panel;
  }
  async function loadThread(){
    const id=++logVersion;
    log.textContent="正在读取对话…";
    try{
      const data=await api("threads/"+threads.value);
      if(id!==logVersion)return;
      const turns=data.turns.map((turn,i)=>({turn,i})).reverse().filter(({turn})=>!turn.invalid_answer);
      if(!turns.length){log.textContent="本对话没有有效回答。";return;}
      const select=el("select"),detail=el("div");
      select.setAttribute("aria-label","选择对话轮次");
      turns.forEach(({turn,i})=>select.add(new Option("第 "+(i+1)+" 轮 · "+turn.question.slice(0,58),i)));
      select.onchange=()=>{
        const index=Number(select.value),current=data.turns[index];
        detail.replaceChildren(showTurn(current));
        const previous=data.turns.slice(0,index).reverse().find(t=>t.skill&&!t.invalid_answer);
        if(!previous||!current.skill)return;
        const ids=turn=>(turn.evidence||[]).map(e=>e.evidence_id);
        const calls=turn=>(turn.trace||[]).filter(e=>e.event==="tool"&&!e.direct).map(e=>e.tool);
        const a=ids(previous),b=ids(current);
        const delta=el("article",null,"card pad");
        delta.append(el("h2","与上一次 Skill 调用对照"),el("p","上次提问 · "+previous.question),
          el("div","加载包 · "+previous.skill+" → "+current.skill),
          el("div","工具事件 · "+calls(previous).length+" → "+calls(current).length),
          el("p","新增引用 · "+(b.filter(x=>!a.includes(x)).join("、")||"无")),
          el("p","本轮未再引用 · "+(a.filter(x=>!b.includes(x)).join("、")||"无")));
        detail.append(delta);
      };
      log.replaceChildren(select,detail);select.onchange();
    }catch(e){if(id===logVersion)log.textContent=e.message;}
  }
  async function history(){
    const id=++logVersion,selected=threads.value;
    threads.hidden=true;threads.replaceChildren();log.textContent="正在读取本人对话…";
    try{
      const items=(await api("threads")).filter(t=>Object.hasOwn(labels,t.scope));
      if(id!==logVersion)return;
      if(!items.length){
        log.textContent="当前账号还没有 Nexent 执行记录。绑定账号并完成 Nexent 问答后可在这里查看。";
        return;
      }
      items.forEach(t=>threads.add(new Option(labels[t.scope]+" · "+t.title,t.id)));
      if(items.some(t=>t.id===selected))threads.value=selected;
      threads.hidden=false;await loadThread();
    }catch(e){if(id===logVersion)log.textContent=e.message;}
  }
  threads.onchange=loadThread;
  $("skillRefresh").onclick=history;

  async function catalog(){
    const box=$("skillConfig");
    box.textContent="正在读取本地配置…";
    try{
      const data=await api("skill-hub");
      box.replaceChildren(el("p","版本摘要来自本地 SKILL.md 和 config.json。实际加载的包名以 Nexent 执行记录为准。"));
      for(const skill of data.skills){
        const card=el("article",null,"card pad");
        const heading=el("div",null,"skillRow");
        heading.append(el("h2",skill.name),el("code",skill.version));
        card.append(heading,el("p",skill.instructions.match(/^description: (.+)$/m)?.[1]));
        if(skill.name==="maintenance-review"){
          card.append(el("p","问答允许的工具 · "+data.tools.join(" / ")));
          for(const [domain,name] of Object.entries(data.packages))
            card.append(el("div",labels[domain]+" · "+name,"muted"));
        }
        card.append(fold("查看配置",JSON.stringify(skill.config,null,2)),fold("查看 Skill 原文",skill.instructions));
        box.append(card);
      }
    }catch(e){box.textContent=e.message;}
  }
  openSkillHub=async term=>{
    if(term){
      reset();
      query.value=term;
      selectView("skillCheck");
    }
    const id=++opening;
    if(view==="skillHistory")return history();
    if(view==="skillConfig")return catalog();
    const stats=$("skillStats");
    try{
      const info=await api("engine-library");
      if(id!==opening)return;
      if(!info.ready){
        reset();$("skillQuery").hidden=true;
        status.textContent="尚未导入轮机资料。请在项目根目录运行 python -m scripts.import_engine All_data.zip，完成后重新进入。";
        return;
      }
      if(active&&active.source!==info.sha256)reset();
      stats.textContent=fmt(info.documents)+" 篇本地文档 · "+fmt(info.passages)+" 个片段 · 本次范围 "+fmt(info.splits.train)+" 篇训练资料";
      if($("skillQuery").hidden)status.textContent="";
      $("skillQuery").hidden=false;
      if(!active&&!run.disabled&&query.value.trim())search();
    }catch(e){if(id===opening)stats.textContent=e.message;}
  };
  function selectView(next){
    view=next;
    all("#skillTabs button").forEach(b=>{
      b.setAttribute("aria-pressed",String(b.dataset.view===view));
      $(b.dataset.view).hidden=b.dataset.view!==view;
    });
  }
  all("#skillTabs button").forEach(btn=>btn.onclick=()=>{
    selectView(btn.dataset.view);
    openSkillHub();
  });
}
