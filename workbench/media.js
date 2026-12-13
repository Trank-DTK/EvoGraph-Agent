"use strict";
// Uses desk.js for same-origin API requests, streams and the evidence dialog.
(() => {
  const items = [];
  let busy = false, recorder, timer, searchId = 0;
  const categories = {
    vision: ["png","jpg","jpeg","webp"], asr:["mp3","wav","ogg","weba","m4a"],
    video:["mp4","webm","mov"], docs:["pdf","md","docx"]
  };
  const category = ext => Object.keys(categories).find(k=>categories[k].includes(ext));
  const make = (tag,txt,cls) => {
    const el=document.createElement(tag);
    el.textContent=txt;
    if(cls) el.className=cls;
    return el;
  };
  const note = txt => $("mediaMessage").textContent=txt;
  function lock(value) {
    busy=value;
    all("#chat input,#chat button,#chat textarea,#chat select,#vision,#asr,#video").forEach(b=>b.disabled=value);
    if(!value) modeHint();
  }
  function modeHint(){
    const useAgent=$("answerModel").value==="nexent";
    all(".nex").forEach(el=>el.hidden=!useAgent);
    for(const id of ["email","password"]) $(id).required=useAgent;
    $("modeHint").textContent=useAgent?
      "仅核对所选资料域。通用附件分析可切换到直连模型。":"直连模型分析附件文字，本次不使用 Nexent 工具或图谱。";
  }
  function invalidate(){ $("consent").checked=false; }
  $("answerModel").onchange=()=>{invalidate();$("password").value="";modeHint();};
  $("domain").onchange=invalidate;
  $("prompt").oninput=invalidate;
  $("example").onclick=()=>{
    $("prompt").value=$("answerModel").value!=="nexent"?"请汇总各份附件的设备编号、型号和版本，指出不一致之处，逐项注明来源。":
      $("domain").value==="fixture"?"查询模拟历史工单 H-01 的记录，列出完整证据编号及来源。":
      "请核验公开资料中的 SwitchboardBreaker 铭牌条款，列出前提和证据编号。";
    invalidate();
  };
  modeHint();
  api("providers").then(({models,local_voice,tavily})=>{
    for(const key of ["CHAT","ALT_CHAT","ASR","VIDEO","VISION"]){
      if(!models[key]) continue;
      const chat=key.endsWith("CHAT");
      const select=chat?"answerModel":key.toLowerCase();
      $(select).add(new Option((chat?"直连 · ":"模型 · ")+models[key],chat?key:select));
    }
    $("modelState").textContent="本机解析 · "+(local_voice?"中文语音就绪":"缺少本地语音包");
    const t=$("imageSource").querySelector('[value="tavily"]');
    if(!tavily) t.textContent+="（需配置密钥）";
  }).catch(()=>{$("modelState").textContent="未连接媒体服务";});

  function preview(target,src,title,href){
    const fig=make("figure","");
    const img=new Image();
    img.alt=title; img.src=src;
    const open=make("button","");
    open.type="button";
    open.append(img);
    open.onclick=()=>{
      $("detailTitle").textContent="图片预览";
      $("excerpt").replaceChildren(img.cloneNode(),make("p",title));
      $("detail").showModal();
    };
    const caption=make("figcaption","");
    if(href){
      const link=make("a",title+" ↗");
      link.href=href; link.target="_blank";link.rel="noopener noreferrer";
      caption.append(link);
    }else caption.textContent=title;
    fig.append(open,caption);
    target.append(fig);
  }

  function addItem(file,ext,data){
    const el=make("article","","fileItem");
    const bar=make("div","","line");
    const remove=make("button","移除","plain");remove.type="button";
    bar.append(make("b",file.name),remove);
    const field=make("textarea","");
    field.placeholder="未识别到文字，请补充可见信息或重新选择媒体模型。";field.rows=3;field.maxLength=16000;field.value=data.text;
    field.setAttribute("aria-label","校对 "+file.name);
    field.oninput=invalidate;
    const item={name:file.name,field,previews:data.previews};
    items.push(item);
    remove.onclick=()=>{items.splice(items.indexOf(item),1);el.remove();invalidate();};
    el.append(bar);
    if(data.previews.length){
      const thumbs=make("div","","gallery thumbs");
      data.previews.forEach((url,i)=>preview(thumbs,url,category(ext)==="video"?"约 "+6*i+" 秒":"上传图片"));
      el.append(thumbs);
    }
    if(data.notes.length) el.append(make("div",data.notes.join(" "),"muted"));
    el.append(field);
    if(category(ext)==="asr"){
      const use=make("button","将转写用作提问","plain");use.type="button";
      use.onclick=()=>{
        if(field.value.length>1200){note("请将转写缩短至 1200 字以内。");return;}
        $("prompt").value=field.value;
        remove.click();
      };
      el.append(use);
    }
    $("attachments").append(el);
  }

  async function upload(files){
    if(busy || !files.length)return;
    if(items.length+files.length>6){note("一次最多 6 份附件。");return;}
    invalidate();
    lock(true);
    const failures=[];
    try{
      for(const file of files){
        try{
          let ext=file.name.toLowerCase().split(".").pop();
          if(ext==="webm" && file.type.startsWith("audio/"))ext="weba";
          const kind=category(ext);
          if(!kind||(!file.name.includes(".")))throw Error("不支持该格式。");
          if(!file.size||file.size>20*1024*1024)throw Error("文件为空或超过 20 MiB。");
          const mode=kind==="docs"?"local":$(kind).value;
          const headers={"X-EvoGraph":"sandbox","Content-Type":"application/octet-stream"};
          if(mode!=="local"){
            const title=$(kind).selectedOptions[0].text;
            const material=mode==="vision"?"图片内容":mode==="asr"?"前 180 秒音频":"完整原视频";
            if(!confirm("同意把 "+file.name+" 的"+material+"发给 "+title+" 进行解析？可能计费，请确认已获授权。"))
              throw Error("已取消发送给媒体模型。");
            headers["X-Media-Consent"]="yes";
          }
          note("正在解析 "+file.name+" …");
          const response=await fetch("/api/media/"+ext+"?mode="+mode,{method:"POST",body:file,headers});
          const data=await response.json();
          if(!response.ok)throw Error(data.detail||"解析失败。");
          addItem(file,ext,data);
        }catch(e){failures.push(file.name+" · "+e.message);}
      }
      note(failures.join("\n")||"已提取文字。请核对下方内容后发送，合计最多 24000 字。");
    }finally{lock(false);}
  }
  $("pick").onclick=()=>$("files").click();
  $("files").onchange=()=>{const files=Array.from($("files").files);$("files").value="";upload(files);};
  $("drop").ondragover=e=>{e.preventDefault();$("drop").classList.add("drag");};
  $("drop").ondragleave=()=>$("drop").classList.remove("drag");
  $("drop").ondrop=e=>{e.preventDefault();$("drop").ondragleave();upload(Array.from(e.dataTransfer.files));};
  document.addEventListener("paste",e=>{
    if($("ask").hidden || !e.clipboardData.files.length)return;
    e.preventDefault();upload(Array.from(e.clipboardData.files));
  });
  function stop(discard){
    if(recorder && recorder.state!=="inactive"){
      recorder.discard=discard;
      recorder.stop();
      recorder.stream.getTracks().forEach(t=>t.stop());
    }
    clearTimeout(timer);
  }
  $("mic").onclick=async()=>{
    if(recorder){stop(false);return;}
    let media;
    lock(true);
    try{
      media=await navigator.mediaDevices.getUserMedia({audio:true});
      if($("ask").hidden)throw Error();
      recorder=new MediaRecorder(media,{mimeType:"audio/webm"});
      const chunks=[];
      recorder.ondataavailable=e=>chunks.push(e.data);
      recorder.onstop=()=>{
        const discard=recorder.discard;
        media.getTracks().forEach(t=>t.stop());
        recorder=null;clearTimeout(timer);lock(false);$("mic").textContent="● 录音";note("");
        if(!discard)upload([new File(chunks,"录音.weba",{type:"audio/webm"})]);
      };
      recorder.start();
      $("mic").disabled=false;$("mic").textContent="■ 结束";
      note("正在录音，最长 180 秒。切换页面会丢弃本段录音。");
      timer=setTimeout(()=>stop(false),180000);
    }catch{
      media?.getTracks().forEach(t=>t.stop());recorder=null;lock(false);
      note("无法启用麦克风，请检查浏览器权限或直接添加音频。");
    }
  };
  window.addEventListener("pagehide",()=>stop(true));
  all("[data-tab]").forEach(b=>b.addEventListener("click",()=>{if(b.dataset.tab!=="ask")stop(true);}));

  function resetWeb(){
    searchId++;
    $("onlinePictures").replaceChildren();
    $("netConsent").checked=false;
    $("lookup").disabled=false;$("netMessage").textContent="";
  }
  $("resetChat").onclick=()=>{
    $("chat").reset(); items.length=0;note("");invalidate();
    for(const id of ["vision","asr","video","imageSource","imageTerm"]) $(id).value=id==="imageSource"||id==="imageTerm"?"":"local";
    $("imageSource").onchange();
    for(const id of ["attachments","localPictures","chatTrace","answerBy"]) $(id).replaceChildren();
    $("answer").textContent="等待提问";modeHint();
  };
  $("imageSource").onchange=()=>{
    resetWeb();
    const v=$("imageSource").value;
    $("searchPanel").hidden=!v;
    $("imageTerm").value="";
    $("imageTerm").placeholder=v==="page"?"https://… 公开网页":"例如 ship engine room";
    $("netNote").textContent=v==="tavily"?"需配置 TAVILY_API_KEY，可能计费。":
      v==="page"?"仅支持有权访问的公开 HTTPS 网页，不运行网页脚本。":"仅查询 Wikimedia Commons。";
  };
  $("imageTerm").oninput=resetWeb;
  $("lookup").onclick=async()=>{
    const source=$("imageSource").value,term=$("imageTerm").value.trim();
    if(!term || !$("netConsent").checked){$("netMessage").textContent="请填写检索内容并确认联网。";return;}
    resetWeb();
    const id=searchId;
    $("netMessage").textContent="正在查找公开配图…";$("lookup").disabled=true;
    try{
      const v=await api("illustrations",{source,term,consent:true});
      if(id!==searchId)return;
      if(!v.images.length)throw Error("未找到可展示图片。请更换关键词，或检查网站访问与代理设置。");
      const gallery=make("div","","gallery");
      for(const img of v.images)preview(gallery,img.preview,img.title,img.source);
      $("onlinePictures").append(make("h3","外部配图 · "+term),make("p","仅供参考，未经图谱核验。点击标题查看来源，使用前核实许可。"),gallery);
      $("netMessage").textContent="已找到 "+v.images.length+" 张参考图。";
      $("onlinePictures").scrollIntoView({block:"nearest"});
    }catch(e){if(id===searchId)$("netMessage").textContent=e.message;}
    finally{if(id===searchId)$("lookup").disabled=false;}
  };
  // Render headings, emphasis and tables as DOM nodes. Never execute model HTML or links.
  function renderAnswer(text){
    const answer=$("answer");
    answer.replaceChildren();
    const lines=text.split(/\r?\n/);
    function inline(node,s){
      for(const part of s.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)){
        if(/^\*\*[^*]+\*\*$/.test(part))node.append(make("strong",part.slice(2,-2)));
        else if(/^`[^`]+`$/.test(part))node.append(make("code",part.slice(1,-1)));
        else node.append(part);
      }
      return node;
    }
    for(let i=0;i<lines.length;i++){
      const line=lines[i].trim();
      if(line.startsWith("|") && /^\|[ |:\-]+$/.test(lines[i+1]?.trim()||"")){
        const box=make("div","","answerTable"),table=make("table","");
        let header=true;
        while(i<lines.length && lines[i].trim().startsWith("|")){
          const tr=table.insertRow();
          const cells=lines[i].trim().replace(/^\||\|$/g,"").split("|");
          cells.forEach(c=>tr.append(inline(make(header?"th":"td",""),c.trim())));
          i+=header?2:1;
          header=false;
        }
        box.append(table);answer.append(box);i--;continue;
      }
      const heading=/^#{1,5} /.test(line);
      if(line)answer.append(inline(make(heading?"h3":"div",""),line.replace(/^#{1,5} /,"").replace(/^[-*] /,"• ")));
    }
  }
  $("chat").onsubmit=async e=>{
    e.preventDefault();
    if(busy)return;
    const context=items.map((it,i)=>"[附件 "+(i+1)+"]\n"+it.field.value.trim()).join("\n\n");
    const question=$("prompt").value.trim();
    if(!question&&!items.length){note("请输入问题或添加材料。");return;}
    if(context.length>24000 || items.some(it=>!it.field.value.trim())){
      note("请检查附件文字。每份不能为空，合计不得超过 24000 字。");return;
    }
    const slot=$("answerModel").value;
    const agent=slot==="nexent";
    const data={question:question||"请按材料逐项总结，标明来源与缺失信息。",context,consent:$("consent").checked};
    if(agent) Object.assign(data,{email:$("email").value,password:$("password").value,domain:$("domain").value});
    else data.slot=slot;
    $("password").value="";invalidate();note("");lock(true);
    $("chatTrace").replaceChildren();$("localPictures").replaceChildren();
    $("answer").textContent="正在等待模型回答…";$("answerBy").textContent="";
    $("answerCard").scrollIntoView({block:"nearest"});
    try{
      const v=await stream(agent?"nexent":"direct",data,t=>$("chatTrace").insertAdjacentHTML("beforeend",traceItem({...t,direct:!agent})));
      $("answerBy").textContent=agent?v.skill:"直连 · "+v.model;
      renderAnswer(v.answer);
      const links=make("div","","relation");
      const shown=new Set();
      for(const ref of v.evidence||[]){
        const link=make("button",ref.asset_id+" · "+ref.evidence_id.slice(-6)+" ↗","plain");
        link.onclick=()=>showEvidence([ref],"本地快照 · "+ref.asset_id);
        links.append(link);
        if(["D2","D2-08","D2-09"].includes(ref.asset_id)&&!shown.has(ref.asset_id)){
          shown.add(ref.asset_id);
          preview($("localPictures"),"/plate/"+ref.asset_id,"本域证据 "+ref.asset_id);
        }
      }
      if(agent)$("answer").append(make("p",v.evidence.length?"本域快照引用，请核对原文。":"未匹配到本域完整证据编号。"),links);
      items.forEach((it,i)=>it.previews.forEach((url,j)=>preview($("localPictures"),url,"附件 "+(i+1)+" · "+it.name+" · 图 "+(j+1))));
    }catch(err){$("answer").textContent=err.message;}
    finally{lock(false);}
  };
})();
