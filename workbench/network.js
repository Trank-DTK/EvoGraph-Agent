"use strict";

const openNetworkView=(()=>{
  const kinds={
    Investigation:["事故调查","#af306c"],CasualtyType:["事故类别","#64bb65"],
    VesselName:["船舶","#20c3ad"],VesselGroups:["船型","#8472ce"],
    Location:["地点","#478bd2"],EventDate:["日期","#efae38"],
    Report:["调查报告","#eb7951"],Photograph:["现场图片","#2199a5"],
    RegulatorySection:["法规条款","#b68838"]
  };
  const relations={CLASSIFIED_AS:"事故分类",INVOLVES_GROUPS:"涉及船型",NAMES_VESSEL:"涉事船舶",
    OCCURRED_AT:"事发地点",OCCURRED_ON:"事发日期",DOCUMENTED_IN:"收录报告",HAS_PHOTO:"关联图片"};
  const surface=$("netSurface"),canvas=$("netCanvas"),ctx=canvas.getContext("2d");
  const layout=$("netLayout"),panel=$("netInfo"),tip=$("netTip");
  const mobile=matchMedia("(max-width:1000px)"),reduced=matchMedia("(prefers-reduced-motion: reduce)");
  let pivot=null;
  let data,loading,mode="link",filter="CLASSIFIED_AS",nodes=[],edges=[],selected,hover,drag;
  let width=0,height=0,scale=1,dx=0,dy=0,goal=null,frames=0,frame=0;
  const lookup=new Map(),byType=new Map(),byRelation=new Map();
  const el=(tag,text,parent)=>{
    const item=document.createElement(tag);
    item.textContent=text;parent.append(item);return item;
  };
  const key=n=>n.kind==="Investigation"?n.info["船名"]:n.kind==="Photograph"?n.info["图片标题"]:n.name;
  const label=n=>kinds[n.kind][0];
  const color=n=>kinds[n.kind][1];
  const radius=n=>n===selected?18:n===pivot||n.degree>2?12:width>600?10:8;
  const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
  function side(show){
    layout.classList.toggle("noPanel",!show);
    $("netFilterToggle").setAttribute("aria-expanded",String(show));
    $("netFilterToggle").textContent=show&&!(mobile.matches&&layout.classList.contains("showInfo"))?"收起":"筛选";
  }
  function maximize(on){
    $("networkView").classList.toggle("maximized",on);
    $("netExpand").textContent=on?"退出大屏":"放大窗口";
    $("netExpand").setAttribute("aria-pressed",String(on));
    for(const part of all("#sidebar,main>header"))part.inert=on;
  }
  function choose(nextKind,value,clear=false){
    pivot=null;$("netPivot").value="";
    mode=nextKind;filter=value;
    if(clear)$("netKeyword").value="";
    rebuild();
    if(mobile.matches)side(false);
  }
  function neighborhood(n){
    pivot=n;mode="all";filter="";
    $("netPivot").value=n.id;$("netKeyword").value="";
    rebuild();
    if(mobile.matches)side(false);
  }
  function populate(container,items,counts,type){
    const box=$(container);box.replaceChildren();
    for(const [id,name] of Object.entries(items)){
      const btn=el("button","",box);
      if(type==="node")el("i","",btn).style.background=name[1];
      btn.append(type==="node"?name[0]:name);
      el("span",counts.get(id)||0,btn);
      btn.dataset.value=id;
      btn.onclick=()=>choose(type,id);
    }
  }
  function init(pack){
    data=pack;
    for(const n of data.nodes){
      lookup.set(n.id,n);
      byType.set(n.kind,(byType.get(n.kind)||0)+1);
      n.index=[n.name,...Object.values(n.info)].join(" ").toLowerCase();
    }
    for(const e of data.links){
      byRelation.set(e.kind,(byRelation.get(e.kind)||0)+1);
      e.a=lookup.get(e.source);e.b=lookup.get(e.target);
    }
    for(const [kind,[title]] of Object.entries(kinds)){
      const group=el("optgroup","",$("netPivot"));group.label=title;
      for(const n of data.nodes.filter(n=>n.kind===kind).sort((a,b)=>key(a).localeCompare(key(b),"zh-CN"))){
        const option=key(n)+(n.kind==="Investigation"?" · "+n.name:"");
        el("option",option,group).value=n.id;
      }
    }
    populate("netKinds",kinds,byType,"node");
    populate("netRelations",relations,byRelation,"link");
    $("netSummary").textContent="海事档案 · "+data.nodes.length+" 个节点 · "+data.links.length+" 条候选关系";
    rebuild();
  }
  function rebuild(){
    if(!data)return;
    const term=$("netKeyword").value.trim().toLowerCase();
    const matches=n=>pivot?n===pivot:n.index.includes(term);
    layout.classList.remove("showInfo");
    const previous=new Set(nodes);
    edges=mode==="node"?[]:data.links.filter(e=>(!filter||e.kind===filter)&&(matches(e.a)||matches(e.b)));
    const connected=new Set(edges.flatMap(e=>[e.a,e.b]));
    nodes=data.nodes.filter(n=>connected.has(n)||((!filter||mode==="node"&&n.kind===filter)&&matches(n)));
    selected=hover=drag=null;tip.hidden=true;
    for(const n of nodes){n.adj=[];n.degree=0;n.fixed=false;}
    for(const e of edges){
      e.a.adj.push([e.b,e]);e.b.adj.push([e.a,e]);
      e.a.degree++;e.b.degree++;
    }
    for(const btn of all("#netKinds button,#netRelations button"))btn.setAttribute("aria-pressed",String(btn.dataset.value===filter));
    $("netTitle").textContent=pivot?"节点关联":!filter?"全部节点":mode==="node"?kinds[filter][0]:relations[filter];
    $("netCounts").textContent=nodes.length+" 个节点 · "+edges.length+" 条关系";
    $("netNotice").hidden=!!nodes.length;
    $("netNotice").textContent="未找到结果，请切换筛选条件或重置。";
    info();arrange(previous);
  }

  // Split the viewport by cluster weight, then seed the spokes in concentric
  // rings. The layout anchors are presentation-only, never extra graph edges.
  function packGroups(groups,x,y,w,h){
    if(!groups.length)return;
    if(groups.length===1){
      const group=groups[0];
      const leaves=group.slice(1),cx=x+w/2,cy=y+h/2;
      group[0].ax=cx;group[0].ay=cy;
      const rings=Math.max(1,Math.ceil((Math.sqrt(1+leaves.length)-1)/2));
      let index=0;
      for(let ring=1;ring<=rings;ring++){
        const count=Math.round(leaves.length*ring*2/(rings*(rings+1)));
        const size=ring===rings?leaves.length-index:count;
        for(let j=0;j<size;j++){
          const a=2*Math.PI*(j/size+ring*.091);
          const n=leaves[index++];
          n.ax=cx+w*.407*ring/rings*Math.cos(a);
          n.ay=cy+h*.407*ring/rings*Math.sin(a);
        }
      }
      return;
    }
    const total=groups.reduce((sum,g)=>sum+g.length+2,0);
    let split=0,weight=0;
    while(split<groups.length-1&&(split===0||weight+(groups[split].length+2)/2<total/2)){
      weight+=groups[split++].length+2;
    }
    const ratio=weight/total,wide=w>h;
    const a=wide?w*ratio:w,b=wide?h:h*ratio;
    packGroups(groups.slice(0,split),x,y,a,b);
    packGroups(groups.slice(split),wide?x+a:x,wide?y:y+b,wide?w-a:w,wide?h:h-b);
  }
  function arrange(previous){
    if(!width||!height)return;
    const w=Math.max(160,width-80),h=Math.max(140,height-80);
    const clusters=new Map();
    // Group by a shared value, such as the same accident category. The
    // single-type view and unlinked regulations remain independent points.
    const parent=n=>n.adj.find(([,edge])=>edge.kind===(filter||"CLASSIFIED_AS"))?.[0]||n;
    const free=[];
    for(const n of nodes){
      if(!n.degree){free.push(n);continue;}
      const root=n.kind==="Investigation"?parent(n):
        filter||n.kind==="CasualtyType"?n:parent(n.adj[0][0]);
      if(!clusters.has(root))clusters.set(root,[root]);
      if(n!==root)clusters.get(root).push(n);
    }
    const groups=pivot&&pivot.degree?
      [[pivot,...nodes.filter(n=>n!==pivot)]]:
      [...clusters.values()].sort((a,b)=>b.length-a.length);
    const band=groups.length&&free.length?h*.20:0;
    packGroups(groups,-w/2,-h/2,w,h-band);
    free.forEach((n,i)=>{
      const r=free.length===1?0:Math.sqrt((i+.6)/free.length)*.5;
      n.ax=w*r*Math.cos(i*2.39996);
      n.ay=(band?(h-band)/2:0)+(band||h)*r*Math.sin(i*2.39996);
    });
    for(const [i,n] of nodes.entries()){
      if(!previous?.has(n)||!Number.isFinite(n.x)||!Number.isFinite(n.y)){
        n.x=n.ax*.32+Math.cos(i*2.4)*25;n.y=n.ay*.32+Math.sin(i*2.4)*25;
      }else{
        n.x=n.x*scale+dx;n.y=n.y*scale+dy;
      }
      if(reduced.matches){n.x=n.ax;n.y=n.ay;}
      n.vx=n.vy=0;n.fixed=false;
    }
    dx=dy=0;scale=1;goal=null;
    if(reduced.matches)for(let i=0;i<24;i++)step();
    wake(reduced.matches?1:75);
  }
  function step(){
    // Damped springs pull neighboring nodes with a dragged hub. A local
    // collision grid avoids a quadratic scan over the full archive.
    const grid=new Map();
    const spacing=clamp(Math.sqrt(width*height/Math.max(nodes.length,1))*.45,22,56);
    for(const n of nodes){
      n.vx+=(n.ax-n.x)*.066;n.vy+=(n.ay-n.y)*.066;
      const gx=Math.floor(n.x/spacing),gy=Math.floor(n.y/spacing);
      for(let i=gx-1;i<=gx+1;i++)for(let j=gy-1;j<=gy+1;j++){
        const near=grid.get(i+","+j);
        if(!near)continue;
        for(const m of near){
          const x=n.x-m.x,y=n.y-m.y,d=Math.hypot(x,y)||.1;
          if(d>=spacing)continue;
          const push=(spacing-d)*.17/d;
          n.vx+=x*push;n.vy+=y*push;m.vx-=x*push;m.vy-=y*push;
        }
      }
      const cell=gx+","+gy;
      if(!grid.has(cell))grid.set(cell,[]);
      grid.get(cell).push(n);
    }
    for(const {a,b} of edges){
      const pull=.035/Math.max(a.degree,1);
      const x=(b.x-b.ax)-(a.x-a.ax),y=(b.y-b.ay)-(a.y-a.ay);
      a.vx+=pull*x;a.vy+=pull*y;b.vx-=.035*x/b.degree;b.vy-=.035*y/b.degree;
    }
    for(const n of nodes){
      if(n.fixed||drag?.node===n){n.vx=n.vy=0;continue;}
      n.vx*=.76;n.vy*=.76;
      n.x+=n.vx;n.y+=n.vy;
    }
  }
  function wake(count=1){
    frames=Math.max(count,frames);
    if(!frame)frame=requestAnimationFrame(tick);
  }
  function tick(){
    frame=0;
    if($("networkView").hidden)return;
    if(frames>1)step();
    if(goal){
      const f=reduced.matches?1:Math.min(1,(performance.now()-goal.time)/420);
      const t=1-(1-f)**3;
      scale=goal.from+(goal.scale-goal.from)*t;
      dx=goal.x+(-goal.node.x*scale-goal.x)*t;dy=goal.y+(-goal.node.y*scale-goal.y)*t;
      if(f===1)goal=null;
    }
    draw();
    frames=Math.max(0,frames-1);
    if(frames||goal)wake();
  }
  function draw(){
    ctx.clearRect(0,0,width,height);
    const active=hover||selected;
    const group=new Set(active?[active,...active.adj.map(([n])=>n)]:[]);
    for(const n of nodes){
      n.px=width/2+dx+n.x*scale;n.py=height/2+dy+n.y*scale;
      n.r=radius(n)*clamp(Math.sqrt(scale),.58,1.6)*(nodes.length>220 ? .66 : 1);
    }
    for(const e of edges){
      const {a,b}=e,x=b.px-a.px,y=b.py-a.py;
      const hot=active&&(active===a||active===b);
      ctx.beginPath();ctx.moveTo(a.px,a.py);
      ctx.quadraticCurveTo(a.px+x*.5-y*.18,a.py+y*.5+x*.18,b.px,b.py);
      ctx.lineWidth=hot?1.8:1;
      ctx.strokeStyle=hot?"#29796f":active?"#c7d4dc66":nodes.length>200?"#aac1c966":"#7a909abf";
      ctx.stroke();
    }
    const visible=nodes.filter(n=>n.px>-24&&n.px<width+24&&n.py>-24&&n.py<height+24);
    visible.sort((a,b)=>Number(group.has(a))-Number(group.has(b))||a.degree-b.degree);
    const boxes=[];
    for(const n of visible){
      const r=n.r;
      ctx.globalAlpha=active&&!group.has(n) ? .29 : 1;
      if(n===selected||n===hover){
        ctx.beginPath();ctx.arc(n.px,n.py,r+6,0,Math.PI*2);
        ctx.fillStyle=color(n)+"35";ctx.fill();
      }
      ctx.beginPath();ctx.arc(n.px,n.py,r,0,Math.PI*2);
      ctx.fillStyle=color(n);ctx.fill();ctx.strokeStyle="#fff";ctx.lineWidth=1.25;ctx.stroke();
      boxes.push([n.px-r,n.py-r,n.px+r,n.py+r]);
    }
    ctx.globalAlpha=1;ctx.textBaseline="middle";
    for(const n of visible.reverse()){
      if(active&&!group.has(n)&&scale<1.6)continue;
      const important=n===active||n.degree>2;
      const max=important||scale>1.6?20:11;
      let text=key(n);if(text.length>max)text=text.slice(0,max)+"…";
      ctx.font=(important?"600 13px":"12px")+' "Segoe UI","Microsoft YaHei UI",sans-serif';
      const w=ctx.measureText(text).width,x=n.px,y=n.py,r=n.r+4;
      for(const [u,v] of [[x+r,y],[x-r-w,y],[x-w/2,y+r+8],[x-w/2,y-r-8]]){
        if(u<1||u+w>width||v<9||v>height-9)continue;
        if(boxes.some(([l,t,a,b])=>l<u+w+2&&a>u-2&&t<v+9&&b>v-9))continue;
        boxes.push([u,v-8,u+w,v+8]);
        ctx.lineWidth=3;ctx.strokeStyle="#ffffffed";ctx.strokeText(text,u,v);
        ctx.fillStyle=important?"#112f40":"#405568";ctx.fillText(text,u,v);break;
      }
    }
  }
  function info(){
    panel.replaceChildren();
    const n=selected;
    if(!n){
      el("p","点击节点查看详情，悬停查看关联。",panel);
      el("p","关系来自公开海事档案，均为候选关系。",panel);
      return;
    }
    el("h3",key(n),panel);
    el("p",label(n)+" · 当前 "+n.degree+" 条候选关系",panel);
    const fields=el("dl","",panel);
    for(const [k,v] of Object.entries(n.info)){
      const line=el("div","",fields);line.className="line";
      el("dt",k,line);el("dd",v,line);
    }
    if(pivot!==n&&data.links.some(e=>e.a===n||e.b===n)){
      const jump=el("button","展开全部关联 ↗",panel);
      jump.className="expandLinks";jump.onclick=()=>neighborhood(n);
    }
    if(n.degree){
      el("b","相邻节点",panel);
      for(const [m,e] of n.adj){
        const btn=el("button",(e.a===n?"→ ":"← ")+key(m),panel);
        btn.title=relations[e.kind]+" · "+key(m);btn.onclick=()=>focus(m);
      }
    }
    const refs=n.degree?[...new Set(n.adj.flatMap(([,e])=>e.refs))]:n.refs;
    el("b","来源证据 · "+refs.length,panel);
    for(const id of refs){
      const ref=data.refs[id];
      const a=el("a",ref.asset+(ref.page?" · 第 "+ref.page+" 页":"")+" ↗",panel);
      a.title=ref.excerpt;a.href=ref.url;a.target="_blank";a.rel="noopener noreferrer";
      el("small",id,a);
    }
    panel.scrollTop=0;
    $("netSide").scrollTop=$("netSide").scrollHeight;
  }
  function focus(n){
    selected=n;hover=null;tip.hidden=true;
    layout.classList.toggle("showInfo",!!n);
    if(n){
      n.fixed=true;
      goal={node:n,from:scale,scale:Math.max(scale,1.22),x:dx,y:dy,time:performance.now()};
      side(true);
    }else goal=null;
    info();wake();
  }
  function fit(){
    if(!nodes.length)return;
    const xs=nodes.map(n=>n.x),ys=nodes.map(n=>n.y);
    const l=Math.min(...xs),r=Math.max(...xs),t=Math.min(...ys),b=Math.max(...ys);
    scale=Math.min(1.8,(width-20)/(r-l+75),(height-20)/(b-t+75));
    dx=-(l+r)*scale/2;dy=-(t+b)*scale/2;focus(null);
  }
  function zoom(by,x=width/2,y=height/2){
    goal=null;
    const next=clamp(scale*by,.15,8);
    dx=x-width/2-(x-width/2-dx)*next/scale;
    dy=y-height/2-(y-height/2-dy)*next/scale;
    scale=next;wake();
  }
  function hit(x,y){
    let nearest=null,d=Infinity;
    for(const n of nodes){
      const dist=Math.hypot(n.px-x,n.py-y);
      if(dist<d&&dist<Math.max(10,n.r+4)){nearest=n;d=dist;}
    }
    return nearest;
  }
  canvas.onwheel=e=>{
    if(e.ctrlKey)return;
    e.preventDefault();zoom(e.deltaY<0?1.16:1/1.16,e.offsetX,e.offsetY);
    hover=null;tip.hidden=true;
  };
  canvas.onpointerdown=e=>{
    if(drag||e.button!==0)return;
    const node=hit(e.offsetX,e.offsetY);
    drag={node,id:e.pointerId,x:e.clientX,y:e.clientY,moved:false};
    canvas.setPointerCapture(e.pointerId);canvas.style.cursor="grabbing";
    goal=null;tip.hidden=true;hover=null;
  };
  canvas.onpointermove=e=>{
    if(drag){
      if(drag.id!==e.pointerId)return;
      const x=e.clientX-drag.x,y=e.clientY-drag.y;
      if(!drag.moved&&Math.hypot(x,y)<4)return;
      drag.moved=true;drag.x=e.clientX;drag.y=e.clientY;
      if(drag.node){
        drag.node.fixed=true;
        drag.node.x+=x/scale;drag.node.y+=y/scale;wake(48);
      }else{dx+=x;dy+=y;wake();}
      return;
    }
    hover=hit(e.offsetX,e.offsetY);
    canvas.style.cursor=hover?"pointer":"grab";tip.hidden=!hover;
    if(hover){
      tip.textContent=label(hover)+" · "+key(hover)+(hover.kind==="Investigation"?"\n"+hover.name:"");
      tip.style.left=Math.max(4,Math.min(width-tip.offsetWidth-5,e.offsetX+15))+"px";
      tip.style.top=Math.max(4,Math.min(height-tip.offsetHeight-5,e.offsetY+15))+"px";
    }
    wake();
  };
  canvas.onpointerleave=()=>{hover=null;tip.hidden=true;wake();};
  canvas.onpointerup=canvas.onpointercancel=canvas.onlostpointercapture=e=>{
    if(!drag||drag.id!==e.pointerId)return;
    const last=drag;drag=null;canvas.style.cursor="grab";
    if(e.type==="pointerup"&&!last.moved)focus(last.node);
  };
  canvas.onkeydown=e=>{
    if(!nodes.length)return;
    if(["ArrowLeft","ArrowRight"].includes(e.key)){
      e.preventDefault();
      const i=nodes.indexOf(selected);
      focus(nodes[(i+(e.key==="ArrowLeft"?-1:1)+nodes.length)%nodes.length]);
    }else if(e.key==="Enter")focus(selected||nodes[0]);
    else if(e.key==="+"||e.key==="-")zoom(e.key==="+"?1.2:1/1.2);
  };
  function resize(){
    if(!surface.clientWidth||!surface.clientHeight)return;
    const ratio=Math.min(2,devicePixelRatio||1);
    const oldWidth=width,oldHeight=height;
    width=surface.clientWidth;height=surface.clientHeight;
    canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);
    ctx.setTransform(ratio,0,0,ratio,0,0);
    if(!drag&&(!selected||Math.abs(width-oldWidth)>oldWidth*.35||Math.abs(height-oldHeight)>oldHeight*.35)){
      arrange(new Set(nodes));
      if(selected)focus(selected);
    }else wake();
  }
  const observer=new ResizeObserver(resize);
  observer.observe(surface);
  mobile.addEventListener("change",()=>side(!mobile.matches));
  side(!mobile.matches);
  $("netClearType").onclick=$("netAll").onclick=()=>choose("all","");
  $("netFilter").onsubmit=e=>{
    e.preventDefault();
    if($("netKeyword").value.trim()){pivot=null;$("netPivot").value="";}
    rebuild();
    if(mobile.matches)side(false);
    if(nodes.length===1)focus(nodes[0]);
  };
  $("netPivot").onchange=e=>{
    const n=lookup.get(e.target.value);
    if(n)neighborhood(n);else choose("all","",true);
  };
  $("netKeyword").onsearch=()=>{if(!$("netKeyword").value)rebuild();};
  $("netFilterToggle").onclick=()=>{
    if(mobile.matches&&layout.classList.contains("showInfo")){
      layout.classList.remove("showInfo");
      side(true);
    }else side(layout.classList.contains("noPanel"));
  };
  $("netCloseSide").onclick=()=>side(false);
  $("netExpand").onclick=()=>maximize(!$("networkView").classList.contains("maximized"));
  document.addEventListener("keydown",e=>{
    if(e.key==="Escape"&&$("networkView").classList.contains("maximized"))maximize(false);
  });
  $("netReset").onclick=()=>choose("link","CLASSIFIED_AS",true);
  $("netMinus").onclick=()=>zoom(1/1.25);
  $("netPlus").onclick=()=>zoom(1.25);
  $("netFit").onclick=fit;
  $("openNetwork").onclick=()=>guard(()=>navigate("networkView"));
  return async function(){
    if(data){resize();wake();return;}
    if(loading)return;
    loading=true;
    try{init(await api("marine-network"));}
    catch(e){
      $("netSummary").textContent="海事图谱未加载";
      $("netNotice").textContent=e.message;$("netNotice").hidden=false;
    }finally{loading=false;}
  };
})();
