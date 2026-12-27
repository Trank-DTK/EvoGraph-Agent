"use strict";

// Keep display preferences separate from private conversation data.
const narrowNav = matchMedia("(max-width: 800px)");
const navButton = $("navToggle");
function setSidebar(folded){
  document.body.classList.toggle("compactNav",folded);
  document.body.classList.remove("showThreads");
  navButton.setAttribute("aria-expanded",String(!folded));
  navButton.title=folded?"展开左侧栏":"收起左侧栏";
  navButton.setAttribute("aria-label",navButton.title);
}
function navKey(){return narrowNav.matches?"eg-nav-mobile":"eg-nav-desktop";}
function restoreNav(){
  try{setSidebar(localStorage.getItem(navKey())==="1");}catch{setSidebar(false);}
}
all("nav button").forEach(b=>{b.title=b.textContent;b.setAttribute("aria-label",b.title);});
$("accountBtn").title="用户配置";
$("accountBtn").setAttribute("aria-label","用户配置");
navButton.onclick=()=>{
  setSidebar(!document.body.classList.contains("compactNav"));
  try{localStorage.setItem(navKey(),document.body.classList.contains("compactNav")?"1":"0");}catch{}
};
restoreNav();
narrowNav.addEventListener("change",restoreNav);

const mapCard=$("mapCard"), canvas=$("graph");
function expandMap(expanded){
  mapCard.classList.toggle("expanded",expanded);
  document.body.classList.toggle("mapOpen",expanded);
  $("expandMap").textContent=expanded?"退出大屏":"放大窗口";
  $("expandMap").setAttribute("aria-pressed",String(expanded));
  for(const el of all("#sidebar,main>header,#home>:not(#mapCard)"))el.inert=expanded;
}
$("expandMap").onclick=()=>expandMap(!mapCard.classList.contains("expanded"));
document.addEventListener("keydown",e=>{
  if(e.key==="Escape"&&mapCard.classList.contains("expanded")&&!document.querySelector("dialog[open]")){
    expandMap(false);$("expandMap").focus();
  }
});
let stopGraph=()=>{};
function clearMap(){
  stopGraph();
  stopGraph=()=>{};
  expandMap(false);
  mapCard.hidden=true;
}

function graph(p){
  stopGraph();
  mapCard.hidden=false;
  const edges=p.path, roles=["设备","型号","原件","候选件"],relations=["铭牌型号","原始配置","条件替代"];
  const nodes=roles.map((role,i)=>({
    role, name:i===0?"P-07":edges[i-1]?.target||(i===3?"B":"?"),
    missing:i>edges.length, refs:[], links:[], type:"entity"
  }));
  const links=relations.map((name,i)=>({from:i,to:i+1,name:edges[i]?name:"未连通",kind:edges[i]?"path":"gap"}));
  // Only attach citations supplied by the actual edge. Other search hits stay in the evidence list.
  edges.forEach((edge,i)=>{
    const refs=p.assessment.evidence.filter(r=>edge.evidence_ids.includes(r.evidence_id));
    for(const j of [i,i+1]){
      nodes[j].links.push(i);
      nodes[j].refs.push(...refs);
    }
    for(const id of new Set(refs.map(r=>r.asset_id))){
      const refsForAsset=refs.filter(r=>r.asset_id===id);
      const index=nodes.length;
      nodes.push({name:id,role:assets[id]||"来源",type:"sourceNode",refs:refsForAsset,links:[i],anchor:i});
      links.push({from:i===0?0:i+1,to:index,kind:"citation",name:""});
    }
  });
  canvas.innerHTML='<svg width="100%" height="100%" aria-label="设备关系与引用证据"><defs><marker id="tip" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto"><path d="M0 0L6 3L0 6Z" fill="#308e87"/></marker></defs><g id="world"></g></svg>';
  const world=$("world");
  world.innerHTML=links.map(l=>'<g class="wire '+l.kind+'"><line '+(l.kind==="path"?'marker-end="url(#tip)"':'')+'/>'+
    (l.name?'<g><rect x="-35" y="-11" width="70" height="22" rx="6"/><text y="4">'+l.name+'</text></g>':'')+'</g>').join("")+
    nodes.map((n,i)=>'<g class="node '+n.type+(n.missing?' missing':'')+'" role="button" tabindex="0" data-node="'+i+'" aria-pressed="false" aria-label="'+esc(n.role+" "+n.name+(n.missing?" 未连通":""))+'"><g class="disc">'+
      (n.type==="entity"?'<circle r="44" class="halo"/><circle r="37"/>':'<rect x="-50" y="-28" width="100" height="56" rx="13"/>')+
      '<text class="key" y="-2">'+esc(n.name)+'</text><text y="17">'+esc(n.role)+'</text></g></g>').join("");
  const elements=all("#world .node"), wires=all("#world .wire");
  let w=0,h=0,zoom=1,tx=0,ty=0,selected=-1,drag=null,portrait=null,layoutChanged=false,centered=false;
  function details(i){
    if(i<0){
      $("edge").innerHTML='<small>关系概览</small><h3>设备适配路径</h3><p>选择节点，查看关联条件和原始证据。</p><div class="nodeList">'+nodes.slice(0,4).map((n,j)=>
        '<button data-focus="'+j+'"><span>'+n.role+'</span><b>'+esc(n.name)+'</b>'+(n.missing?"未连通":"↗")+'</button>').join("")+'</div>';
      return;
    }
    const n=nodes[i];
    const ids=[...new Set(n.refs.map(r=>r.evidence_id))];
    let body='<small>'+esc(n.role)+' · '+(n.missing?"未连通":n.type==="entity"?"实体节点":"来源证据")+'</small><h3>'+esc(n.name)+'</h3>';
    if(n.missing)body+='<p>当前条件下未连通，不能据此认定关系成立。</p>';
    if(!n.links.length)body+='<p>'+esc(labels[p.status])+' · '+esc(gap(p))+'</p>';
    for(const j of n.links){
      const e=edges[j];
      const fields={revision:"修订版",environment:"环境",model:"型号",records_complete:"资料完整"};
      body+='<div class="nodeFact"><b>'+esc(e.source+" → "+e.target)+'</b> · '+relations[j];
      const facts={...e.conditions,...e.matched};
      for(const [key,v] of Object.entries(facts)){
        const value=key==="environment"?({dry:"干燥",wet:"潮湿"}[v]||v):v;
        body+='<div>'+esc(fields[key]||key)+'　'+esc(typeof value==="object"?JSON.stringify(value):value)+'</div>';
      }
      body+='</div>';
    }
    if(ids.length)body+='<h4>关联证据 · '+ids.length+'</h4><div class="relation">'+ids.map(id=>{
      const ref=n.refs.find(r=>r.evidence_id===id);
      return button(id,ref.locator.corrected||ref.locator.ocr_text||assets[ref.asset_id]||ref.asset_id);
    }).join("")+'</div>';
    if(n.type==="sourceNode")body+='<p>'+esc(n.refs.map(r=>r.excerpt).join(" · "))+'</p>';
    $("edge").innerHTML=body;
    $("edge").scrollTop=0;
  }
  function highlight(i){
    selected=i;
    elements.forEach((el,j)=>{
      el.classList.toggle("on",i===j);
      el.setAttribute("aria-pressed",String(i===j));
    });
    wires.forEach((el,j)=>el.classList.toggle("hot",links[j].from===i||links[j].to===i));
    details(i);
  }
  function position(){
    elements.forEach((el,i)=>el.setAttribute("transform","translate("+nodes[i].x+" "+nodes[i].y+")"));
    wires.forEach((el,j)=>{
      const {from,to}=links[j],a=nodes[from],b=nodes[to];
      const dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy)||1;
      const start=from===selected?52:39,end=to===selected?55:42;
      el.style.visibility=d<start+end?"hidden":"visible";
      const line=el.firstElementChild;
      for(const [key,v] of Object.entries({x1:a.x+dx*start/d,y1:a.y+dy*start/d,x2:b.x-dx*end/d,y2:b.y-dy*end/d}))line.setAttribute(key,v);
      const label=el.querySelector("g");
      if(label)label.setAttribute("transform","translate("+((a.x+b.x)/2+(Math.abs(dx)<95?43:0))+" "+((a.y+b.y)/2-(Math.abs(dx)<95?0:14))+")");
    });
  }
  function camera(animate=false){
    world.classList.toggle("smooth",animate);
    world.style.transform="translate("+tx+"px,"+ty+"px) scale("+zoom+")";
    $("scale").textContent=Math.round(zoom*100)+"%";
  }
  function focus(i){
    const n=nodes[i];
    highlight(i);position();
    centered=true;
    zoom=Math.max(zoom,1);
    tx=w/2-n.x*zoom;ty=h/2-n.y*zoom;
    camera(true);
  }
  function fit(animate=true){
    const xs=nodes.map(n=>n.x),ys=nodes.map(n=>n.y);
    const left=Math.min(...xs),right=Math.max(...xs),top=Math.min(...ys),bottom=Math.max(...ys);
    zoom=Math.min(1.45,w/(right-left+154),h/(bottom-top+124));
    tx=w/2-(right+left)*zoom/2;ty=h/2-(bottom+top)*zoom/2;
    highlight(-1);position();centered=false;camera(animate);
  }
  function arrange(){
    portrait=w<575;
    const locations=portrait?[[0,0],[110,113],[0,226],[110,339]]:[[0,0],[192,-52],[384,0],[576,-52]];
    const docs=portrait?[[144,-12],[146,215],[-34,350]]:[[65,-136],[304,114],[510,-176]];
    const used=new Map();
    nodes.forEach((n,i)=>{
      const point=i<4?locations[i]:docs[n.anchor];
      [n.x,n.y]=point;
      if(i>=4){
        const offset=used.get(n.anchor)||0;
        n.x+=offset*110;used.set(n.anchor,offset+1);
      }
    });
    layoutChanged=false;
  }
  function resize(){
    const width=canvas.clientWidth,height=canvas.clientHeight;
    if(!width||!height)return;
    tx+=(width-w)/2;ty+=(height-h)/2;
    w=width;h=height;
    if(portrait===null||(!layoutChanged&&portrait!==(w<575)))arrange();
    if(centered)focus(selected);
    else if(selected===-1&&!layoutChanged)fit(false);
    else camera();
  }
  function scaleBy(factor,x=w/2,y=h/2){
    const next=Math.max(Math.min(zoom,0.2),Math.min(3,zoom*factor));
    tx=x-(x-tx)*next/zoom;ty=y-(y-ty)*next/zoom;
    centered=false;zoom=next;camera();
  }
  // Pointer capture keeps drag events on the canvas. A keyboard or assistive
  // click can still reach a node without a pointerup.
  const controller=new AbortController();
  const listen=(el,type,fn,options={})=>el.addEventListener(type,fn,{...options,signal:controller.signal});
  listen($("zoomIn"),"click",()=>scaleBy(1.2));
  listen($("zoomOut"),"click",()=>scaleBy(1/1.2));
  listen($("fit"),"click",()=>fit());
  listen($("resetMap"),"click",()=>{arrange();fit(false);});
  listen($("edge"),"click",e=>{
    const btn=e.target.closest("[data-focus]");
    if(btn)focus(+btn.dataset.focus);
  });
  listen(canvas,"wheel",e=>{
    if(e.ctrlKey||!e.deltaY)return;
    e.preventDefault();
    const r=canvas.getBoundingClientRect();
    scaleBy(e.deltaY>0?1/1.12:1.12,e.clientX-r.left,e.clientY-r.top);
  },{passive:false});
  listen(canvas,"click",e=>{
    const el=e.target.closest(".node");
    if(el&&e.detail===0)focus(+el.dataset.node);
  });
  listen(canvas,"keydown",e=>{
    const i=e.target.closest(".node")?.dataset.node;
    if(i!==undefined&&(e.key==="Enter"||e.key===" ")){e.preventDefault();focus(+i);return;}
    const move={ArrowUp:[0,32],ArrowDown:[0,-32],ArrowLeft:[32,0],ArrowRight:[-32,0]}[e.key];
    if(move){e.preventDefault();tx+=move[0];ty+=move[1];centered=false;camera();}
  });
  listen(canvas,"pointerdown",e=>{
    if(drag||e.button!==0)return;
    const el=e.target.closest(".node");
    drag={id:e.pointerId,x:e.clientX,y:e.clientY,index:el?+el.dataset.node:-1,moved:false};
    canvas.setPointerCapture(e.pointerId);
    canvas.classList.add("grabbing");
  });
  listen(canvas,"pointermove",e=>{
    if(drag?.id!==e.pointerId)return;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if(!drag.moved&&Math.hypot(dx,dy)<4)return;
    drag.moved=true;drag.x=e.clientX;drag.y=e.clientY;centered=false;
    if(drag.index<0){tx+=dx;ty+=dy;camera();}
    else{
      const n=nodes[drag.index];
      n.x+=dx/zoom;n.y+=dy/zoom;
      layoutChanged=true;position();
    }
  });
  function release(e){
    if(drag?.id!==e.pointerId)return;
    if(e.type==="pointerup"&&!drag.moved&&drag.index>=0)focus(drag.index);
    canvas.classList.remove("grabbing");drag=null;
  }
  for(const type of ["pointerup","pointercancel","lostpointercapture"])listen(canvas,type,release);
  const observer=new ResizeObserver(resize);
  observer.observe(canvas);resize();
  stopGraph=()=>{controller.abort();observer.disconnect();canvas.classList.remove("grabbing");};
}

// Serialize an allowlist of saved fields. No application scripts, session data or network resources.
function downloadThread(thread,render){
  const doc=document.implementation.createHTMLDocument(thread.title+" · EvoGraph");
  doc.documentElement.lang="zh-CN";
  const add=(parent,tag,text,cls)=>{
    const n=doc.createElement(tag);
    if(text!==undefined)n.textContent=text;
    if(cls)n.className=cls;
    parent.append(n);return n;
  };
  const charset=doc.createElement("meta");
  charset.setAttribute("charset","utf-8");doc.head.prepend(charset);
  const policy=add(doc.head,"meta");
  policy.httpEquiv="Content-Security-Policy";
  policy.content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'";
  const viewport=add(doc.head,"meta");
  viewport.name="viewport";viewport.content="width=device-width,initial-scale=1";
  const style=`<style>
    *{box-sizing:border-box}body{max-width:910px;margin:auto;padding:5% 4%;color:#173548;font:16px/1.8 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
    header{border-bottom:2px solid #0c8378;padding-bottom:20px}small,summary{color:#48707a;font-size:13px}
    h1{font-size:26px;margin:12px 0}h2{font-size:15px;color:#08786e;margin:14px 0 4px}h3{font-size:17px}
    article{padding:18px 0;border-bottom:1px solid #dbe6ea}.question{background:#e8f6f3;padding:14px 17px;border-radius:12px}
    .question,pre{white-space:pre-wrap}pre{font:inherit;white-space:pre-wrap}details{padding:8px 0}summary{cursor:pointer}
    td,th{border:1px solid #cbdce0;text-align:left;padding:6px}table{border-collapse:collapse;width:100%}
    code{font-size:14px}li{margin:6px 0}footer{margin:30px 0;color:#597580;font-size:13px}
    blockquote{border-left:3px solid #5ec4b3;background:#f4f8fa;padding:10px 14px;margin:10px 0}
    @media print{body{padding:0}details>*,details::details-content{display:block;content-visibility:visible}}
  </style>`;
  const header=add(doc.body,"header");
  add(header,"small","EVOGRAPH　/　船舶设备智能决策");
  add(header,"h1",thread.title);
  const source={public:"Nexent · 公开资料",fixture:"Nexent · 虚构案例",CHAT:"直连模型",ALT_CHAT:"直连模型"};
  add(header,"small",source[thread.scope]+"　·　"+thread.turns.length+" 轮　·　导出于 "+new Date().toLocaleString("zh-CN"));
  for(const [i,t] of thread.turns.entries()){
    const part=add(doc.body,"article");
    add(part,"h2","提问 "+(i+1)+"　·　"+new Date(t.time).toLocaleString("zh-CN"));
    add(part,"div",t.question,"question");
    if(t.context){
      const files=add(part,"details");add(files,"summary","已发送的附件文字");add(files,"pre",t.context);
    }
    add(part,"h2","EvoGraph　·　"+(t.model||"Nexent")+(t.context_only?" · 本轮无新检索":""));
    render(t.answer,add(part,"div"));
    if(t.trace?.length){
      const trace=add(part,"details");add(trace,"summary","调用记录 · "+t.trace.length);
      const list=add(trace,"ol");
      for(const e of t.trace)add(list,"li",e.tool+(e.parallel?" · 并行检索":""));
    }
    if(t.evidence?.length){
      const refs=add(part,"details");add(refs,"summary","证据与原文 · "+t.evidence.length);
      const list=add(refs,"ol");
      for(const r of t.evidence){
        const item=add(list,"li");
        add(item,"b",[r.asset_id,r.evidence_id].join(" · "));
        add(item,"div",r.excerpt);
        add(item,"small",[r.source_uri,JSON.stringify(r.locator)].filter(Boolean).join(" · "));
      }
    }
    const figures=(t.illustrations?.sections||[]).flatMap(g=>g.images||[]);
    if(figures.length){
      const refs=add(part,"details");add(refs,"summary","外部参考图 · "+figures.length+"（未经图谱核验）");
      const list=add(refs,"ol");
      for(const img of figures){
        const item=add(list,"li");
        add(item,"b",img.title||"外部参考图");
        add(item,"small","来源："+(img.source||img.image||""));
      }
    }
  }
  add(doc.body,"footer","本文件含对话及已发送的附件文字，不含原始附件；外部参考图仅保留说明与来源链接。分享前请检查内容。");
  // Keep the offline stylesheet out of the workbench's strict style policy.
  const html=doc.documentElement.outerHTML.replace("</head>",style+"</head>");
  const data=new Blob(["<!doctype html>\n",html],{type:"text/html;charset=utf-8"});
  const a=document.createElement("a");
  a.href=URL.createObjectURL(data);
  a.download="EvoGraph-"+new Date().toISOString().slice(0,10)+"-"+thread.id.slice(0,8)+".html";
  document.body.append(a);a.click();a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}
