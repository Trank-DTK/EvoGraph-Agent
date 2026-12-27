"use strict";
// Uses desk.js for same-origin API requests, streams and the evidence dialog.
(() => {
  const items = [];
  let busy = false, recorder, timer;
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
  let profile, current=null, threads=[], epoch=0, selected=-1;
  const channel=new BroadcastChannel("eg-session");
  channel.onmessage=()=>location.replace("/");
  window.addEventListener("pageshow",e=>{if(e.persisted)location.reload();});
  function lock(value) {
    busy=value;
    $("exportChat").disabled=value;
    all("#chat input,#chat button,#chat textarea,#chat select,#vision,#asr,#video,#newChat,#addThread,#threads button,.suggestions button").forEach(b=>b.disabled=value);
    if(!value)modeHint();
  }
  const localMode=()=>$("answerModel").value==="local";
  // Never pass the local selector, attachments or conversation state to a model.
  function routeLocal(question){
    if(items.length)return note("本机分流只接收文字。请移除附件或切换回答方式。");
    const q=question.normalize("NFKC").trim();
    const device=/P-?\d+|[一二三四五六七八九十]+号柜/i.test(q.replace(/\s/g,""));
    const engine=q.match(/主机|滑油|排气温度|冷却水|增压器|柴油机|燃油泵|气缸套/g);
    const custom=q.match(/^轮机查证\s*:\s*(.*)$/s);
    const law=q.match(/\b111\.\d+(?:-\d+)?\b/);
    const vessel=q.match(/\b(?:DCA\w{7,12}|Columbia|Genius Star XI)\b/i);
    if(Number(device)+Number(!!(custom||engine))+Number(!!law)+Number(!!vessel)>1)
      return note("问题涉及多个检索范围，请拆成单独的问题。");
    if(device){
      if(running)return note("上一条核验还在进行，请稍后再试。");
      if(q.length>400)return note("适配问题请控制在 400 字以内。");
      $("question").value=q;
      return navigate("home",null,{verify:true});
    }
    if(custom||engine){
      const term=custom?custom[1].trim():[...new Set(engine)].join(" ");
      if(term.length<2||term.length>100)return note("轮机查证关键词需为 2 至 100 字。");
      return navigate("skills",null,{term});
    }
    if(law||vessel)return navigate("marine",null,{filter:law?"law":"case",term:(law||vessel)[0]});
    note("未识别本机任务。可用「轮机查证：关键词」或切换回答方式继续问答。");
  }
  function modeHint(){
    const agent=$("answerModel").value==="nexent";
    $("domain").hidden=!agent;
    $("pick").disabled=$("mic").disabled=busy||localMode();
    if(localMode()){
      $("modeHint").textContent="仅本机文字检索 · 输入 P-07 适配问题、轮机关键词、DCA 调查编号或 111 条款号";
      return;
    }
    const missing=agent&&!profile?.connected;
    $("modeHint").textContent=missing?"先绑定 Nexent 或选择直连模型。":"Enter 发送 · Shift + Enter 换行 · 含近期上下文，在线模型可能计费";
    if(missing){
      const link=make("button","用户配置","inlineLink");link.onclick=openSettings;
      $("modeHint").append(link);
    }
  }
  function showProfile(data){
    accountId=data.uid;profile=data;
    $("userName").textContent=data.username;
    $("avatar").textContent=Array.from(data.username)[0].toUpperCase();
    $("profileUser").textContent="本机账号 · "+data.username;
    $("binding").textContent=data.connected?"已绑定 "+data.email+"。留空密码可保留原绑定。":"填写一次，保存时验证并加密。也可直接使用已配置的直连模型。";
    $("unbind").hidden=!data.connected;
    modeHint();memoryState();
  }
  function openSettings(){
    if(!profile)return;
    $("email").value=profile.email;
    $("password").value="";
    $("memory").value=profile.memory;
    $("illustrations").checked=Boolean(profile.illustrations);
    $("profileError").textContent="";
    $("settings").showModal();
  }
  all("[data-settings]").forEach(b=>b.onclick=openSettings);
  $("closeSettings").onclick=()=>$("settings").close();
  $("settings").onclose=()=>{$("password").value="";};
  $("logout").onclick=()=>guard(async()=>{
    stop(true);await api("logout",{});channel.postMessage("logout");location.replace("/login");
  });
  async function saveProfile(remove=false){
    const email=$("email").value.trim(), password=$("password").value;
    const action=remove?"remove":password||email!==profile.email?"bind":"keep";
    $("saveProfile").disabled=$("unbind").disabled=true;
    $("profileError").textContent="";
    try{
      const data=await api("account",{action,email:action==="bind"?email:"",password:action==="bind"?password:"",memory:$("memory").value,illustrations:$("illustrations").checked});
      const changed=data.email!==profile.email;
      showProfile(data);
      if(changed&&!busy){fresh(!current);$("answerModel").value=data.connected?"nexent":$("answerModel").options[1]?.value||"nexent";modeHint();}
      $("settings").close();
    }catch(e){$("profileError").textContent=e.message;}
    finally{$("password").value="";$("saveProfile").disabled=$("unbind").disabled=false;}
  }
  $("profileForm").onsubmit=e=>{e.preventDefault();saveProfile();};
  $("unbind").onclick=()=>{if(confirm("删除本机保存的 Nexent 账号和密码？"))saveProfile(true);};

  function tab(id){
    all(".subPanel").forEach(el=>el.hidden=el.id!==id);
    all("[data-panel]").forEach(el=>el.classList.toggle("selected",el.dataset.panel===id));
  }
  all("[data-panel]").forEach(el=>el.onclick=()=>tab(el.dataset.panel));
  function tools(show){
    $("chatLayout").classList.toggle("folded",!show);
    $("togglePanel").setAttribute("aria-expanded",String(show));
  }
  const smallScreen=matchMedia("(max-width: 1100px)");
  tools(!smallScreen.matches);
  smallScreen.addEventListener("change",e=>tools(!e.matches));
  $("togglePanel").onclick=()=>tools($("chatLayout").classList.contains("folded"));
  $("closePanel").onclick=()=>tools(false);
  $("mobileThreads").onclick=()=>document.body.classList.toggle("showThreads");
  $("hideThreads").onclick=()=>document.body.classList.remove("showThreads");
  function memoryState(){
    const count=current?.turns?.slice(-8).filter(t=>!t.invalid_answer).length||0;
    $("exportChat").hidden=!current;
    $("memoryState").textContent=(count?"最多带入近期 "+count+" 轮 · 限 1.2 万字":"尚无历史上下文")+(profile?.memory?" · 已设长期偏好":"");
  }
  function scope(){
    return $("answerModel").value==="nexent"?$("domain").value:$("answerModel").value;
  }
  function viewScope(id){
    const agent=["public","fixture"].includes(id);
    if(!agent&&![...$("answerModel").options].some(o=>o.value===id))$("answerModel").add(new Option(id+" · 已停用",id));
    $("answerModel").value=agent?"nexent":id;
    if(agent)$("domain").value=id;
    modeHint();
  }
  function switchScope(){
    note("");
    if(current&&current.scope!==scope())fresh(true);
    modeHint();
  }
  $("answerModel").onchange=$("domain").onchange=switchScope;
  $("prompt").oninput=()=>{
    $("prompt").style.height="auto";$("prompt").style.height=Math.min(160,$("prompt").scrollHeight)+"px";
  };
  $("prompt").onkeydown=e=>{
    if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
      e.preventDefault();if(!busy)$("chat").requestSubmit();
    }
  };
  all("[data-prompt]").forEach(b=>b.onclick=()=>{
    $("prompt").value=b.dataset.prompt;$("prompt").oninput();$("prompt").focus();
  });

  async function initialize(){
    const [account,config]=await Promise.all([api("account"),api("providers")]);
    const {models,local_voice}=config;
    showProfile(account);
    for(const key of ["CHAT","ALT_CHAT","ASR","VIDEO","VISION"]){
      if(!models[key])continue;
      const chat=key.endsWith("CHAT"), select=chat?"answerModel":key.toLowerCase();
      $(select).add(new Option((chat?"直连 · ":"模型 · ")+models[key],chat?key:select));
    }
    $("modelState").textContent=local_voice?"中文语音已就绪":"缺少本地语音包";
    if(!account.connected&&$("answerModel").options.length>1)$("answerModel").selectedIndex=1;
    $("answerModel").add(new Option("本机分流","local"));
    modeHint();inspect(null);await listThreads();
  }
  const micIcon=$("mic").innerHTML;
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
    const item={name:file.name,field,previews:data.previews};
    items.push(item);
    remove.onclick=()=>{items.splice(items.indexOf(item),1);el.remove();};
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
    if(!profile||busy || !files.length)return;
    if(localMode())return note("本机分流只接收文字，未处理附件。");
    if(items.length+files.length>6){note("一次最多 6 份附件。");return;}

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
          const headers={"X-EvoGraph":"sandbox","X-Account":accountId,"Content-Type":"application/octet-stream"};
          if(mode!=="local"){
            const title=$(kind).selectedOptions[0].text;
            const material=mode==="vision"?"图片内容":mode==="asr"?"前 180 秒音频":"完整原视频";
            if(!confirm("同意把 "+file.name+" 的"+material+"发给 "+title+" 进行解析？可能计费，请确认已获授权。"))
              throw Error("已取消发送给媒体模型。");
            headers["X-Media-Consent"]="yes";
          }
          note("正在解析 "+file.name+" …");
          const response=await fetch("/api/media/"+ext+"?mode="+mode,{method:"POST",body:file,headers});
          if(response.status===401)location.replace("/login");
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
    if($("ask").hidden || document.querySelector("dialog[open]") || !e.clipboardData.files.length)return;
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
        recorder=null;clearTimeout(timer);lock(false);$("mic").innerHTML=micIcon;note("");
        if(!discard)upload([new File(chunks,"录音.weba",{type:"audio/webm"})]);
      };
      recorder.start();
      $("mic").disabled=false;$("mic").textContent="■";
      note("正在录音，最长 180 秒。切换页面会丢弃本段录音。");
      timer=setTimeout(()=>stop(false),180000);
    }catch{
      media?.getTracks().forEach(t=>t.stop());recorder=null;lock(false);
      note("无法启用麦克风，请检查浏览器权限或直接添加音频。");
    }
  };
  window.addEventListener("pagehide",()=>stop(true));
  all("[data-tab]").forEach(b=>b.addEventListener("click",()=>{if(b.dataset.tab!=="ask")stop(true);}));

  // Render a safe subset of Markdown as DOM nodes. Model HTML is never executed.
  // Every heading starts a .answerSection; the server groups illustrations by that index.
  function renderAnswer(text,answer,evidence=[],onEvidence){
    answer.replaceChildren();
    let section=null,index=-1;
    function newSection(){
      index++;section=make("div","","answerSection");
      section.dataset.section=String(index);answer.append(section);
    }
    const refs=new Map((evidence||[]).map(e=>[e.evidence_id,e]));
    const textInto=(node,s)=>{
      for(const part of String(s).split(/(ev-[a-f0-9]{24})/)){
        const ref=refs.get(part);
        if(!part)continue;
        if(ref&&onEvidence){
          const btn=make("button",part,"plain evidenceRef");
          btn.type="button";btn.title="查看证据 "+ref.asset_id;
          btn.onclick=()=>onEvidence(ref);
          node.append(btn);
        }else node.append(part);
      }
    };
    const inline=(node,s)=>{
      const pattern=/\*\*([^*]+)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)\s]+)\)/g;
      let last=0,m;
      while((m=pattern.exec(s))){
        if(m.index>last)textInto(node,s.slice(last,m.index));
        if(m[1]!==undefined){
          const strong=make("strong","");
          inline(strong,m[1]);node.append(strong);
        }else if(m[2]!==undefined){
          node.append(make("code",m[2]));
        }else{
          const label=m[3],url=m[4];
          if(/^https?:\/\//i.test(url)){
            const link=make("a","");
            link.href=url;link.target="_blank";link.rel="noopener noreferrer";
            inline(link,label);node.append(link);
          }else if(refs.has(url)&&onEvidence){
            const ref=refs.get(url);
            const btn=make("button",label,"plain evidenceRef");
            btn.type="button";btn.title="查看证据 "+ref.asset_id;
            btn.onclick=()=>onEvidence(ref);
            node.append(btn);
          }else textInto(node,m[0]);
        }
        last=pattern.lastIndex;
      }
      if(last<s.length)textInto(node,s.slice(last));
    };
    const lines=text.split(/\r?\n/);
    for(let i=0;i<lines.length;i++){
      const line=lines[i].trim();
      if(!line)continue;
      if(line.startsWith("```")||line.startsWith("~~~")){
        if(!section)newSection();
        const fence=line.slice(0,3),body=[];
        for(i++;i<lines.length&&!lines[i].trim().startsWith(fence);i++)body.push(lines[i]);
        const pre=make("pre",""),code=make("code","");
        code.textContent=body.join("\n");pre.append(code);section.append(pre);continue;
      }
      if(line.startsWith("|") && /^\|[ |:\-]+$/.test(lines[i+1]?.trim()||"")){
        if(!section)newSection();
        const box=make("div","","answerTable"),table=make("table","");
        let header=true;
        while(i<lines.length && lines[i].trim().startsWith("|")){
          const tr=table.insertRow();
          const cells=lines[i].trim().replace(/^\||\|$/g,"").split("|");
          cells.forEach(c=>tr.append(inline(make(header?"th":"td",""),c.trim())));
          i+=header?2:1;
          header=false;
        }
        box.append(table);section.append(box);i--;continue;
      }
      if(line.startsWith(">")){
        if(!section)newSection();
        const quote=[];
        while(i<lines.length&&lines[i].trim().startsWith(">")){
          quote.push(lines[i].trim().replace(/^>\s?/,""));i++;
        }
        const block=make("blockquote","");
        inline(block,quote.join("\n"));section.append(block);i--;continue;
      }
      const heading=/^#{1,5} |^\*\*[^*]+\*\*[：:]?$/.test(line);
      if(heading)newSection();
      else if(!section)newSection();
      const body=make(heading?"h3":"div","");
      inline(body,line.replace(/^#{1,5} /,"").replace(/^[-*] /,"• "));
      section.append(body);
    }
  }
  function illustrationFigure(item){
    const fig=make("figure","","illustration");
    const img=new Image();
    img.alt=item.title||"外部参考图";
    if(item.preview)img.src=item.preview;
    const open=make("button","");
    open.type="button";open.append(img);
    open.onclick=()=>{
      if(!item.preview)return;
      $("detailTitle").textContent="外部参考图";
      $("excerpt").replaceChildren(img.cloneNode(),make("p",item.title||""));
      $("detail").showModal();
    };
    const unavailable=()=>open.replaceChildren(make("span","图片暂不可用，可点击来源链接查看。","imgFallback"));
    img.onerror=unavailable;
    if(!item.preview)unavailable();
    const caption=make("figcaption","");
    if(/^https:\/\//i.test(item.source||"")){
      const link=make("a",(item.title||"查看来源")+" ↗");
      link.href=item.source;link.target="_blank";link.rel="noopener noreferrer";
      caption.append(link);
    }else caption.textContent=item.title||"查看来源";
    caption.append(make("small","外部参考图 · 未核验"));
    fig.append(open,caption);return fig;
  }
  function renderIllustrations(agent,data){
    const box=agent?.querySelector(".answerBody");
    if(!box||!data?.sections?.length)return;
    for(const group of data.sections){
      const target=box.querySelector('.answerSection[data-section="'+group.index+'"]');
      if(!target||target.querySelector(".sectionIllustrations"))continue;
      const wrap=make("div","","sectionIllustrations");
      wrap.append(make("div","外部示意图 · 未经图谱核验，不能作为事故现场证据","illustrationLabel"));
      for(const item of group.images||[])wrap.append(illustrationFigure(item));
      target.append(wrap);
    }
  }
  function inspect(turn,index=-1){
    selected=index;
    $("chatTrace").innerHTML=(turn?.trace||[]).map(traceItem).join("");
    $("traceEmpty").hidden=Boolean(turn?.trace?.length);
    $("refs").replaceChildren();
    for(const ref of turn?.evidence||[]){
      const link=make("button",ref.asset_id+" · "+ref.evidence_id.slice(-6)+" ↗","plain");
      link.onclick=()=>showEvidence([ref],"本地快照 · "+ref.asset_id);
      $("refs").append(link);
    }
    if(!$("refs").children.length)$("refs").append(make("p",turn?.context_only?"沿用对话上下文，本轮无新检索。":turn?.model?"直连模型未调用资料库。":"暂无可定位的本域引用。"));
    all(".inspect").forEach((btn,i)=>btn.classList.toggle("selected",i===selected));
    memoryState();
  }
  function scroll(){const box=$("scrollChat");box.scrollTop=box.scrollHeight;}
  function userTurn(question,context){
    $("welcome").hidden=true;
    const user=make("article","","bubble user");
    user.append(make("div",question));
    if(context){
      const file=make("details","");
      file.append(make("summary","查看附件文字"),make("div",context));
      user.append(file);
    }
    $("messages").append(user);
    return user;
  }
  function reply(turn,i,attachments=[]){
    const agent=make("article","","bubble agent");
    agent.dataset.turn=String(i+1);
    const head=make("div","","byline");
    const link=make("button","调用与证据 "+(turn.evidence?.length||"")+" ↗","inspect");
    link.onclick=()=>{inspect(turn,i);tab("runPanel");tools(true);};
    head.append(make("b","EvoGraph"),make("span",turn.model||(turn.context_only?"Nexent · 本轮无新检索":"Nexent")),link);
    const answer=make("div","","answerBody");
    renderAnswer(turn.answer,answer,turn.evidence||[],ref=>showEvidence([ref],"本地快照 · "+ref.asset_id));
    const gallery=make("div","","gallery");
    const shown=new Set();
    for(const ref of turn.evidence||[]){
      if(["D2","D2-08","D2-09"].includes(ref.asset_id)&&!shown.has(ref.asset_id)){
        shown.add(ref.asset_id);preview(gallery,"/plate/"+ref.asset_id,"证据 "+ref.asset_id);
      }
    }
    attachments.forEach((it,n)=>it.previews.forEach((url,j)=>preview(gallery,url,"附件 "+(n+1)+" · 图 "+(j+1))));
    agent.append(head,answer,gallery);
    renderIllustrations(agent,turn.illustrations);
    if(turn.invalid_answer){
      const retry=make("button","重新编辑问题","plain");
      retry.onclick=()=>{
        if(busy)return;
        if(($("prompt").value||items.length)&&!confirm("用原问题和附件文字替换当前草稿？"))return;
        resetDraft();
        $("prompt").value=turn.question;
        if(turn.context){
          const text=turn.context.replace(/^\[附件 1\]\n/,"");
          addItem({name:"上次发送的附件文字"},"md",{text,previews:[],notes:[]});
          items[0].field.maxLength=24000;
        }
        $("prompt").oninput();$("prompt").focus();
      };
      agent.append(retry);
    }
    $("messages").append(agent);
  }
  async function illustrateTurn(id,seq){
    try{
      const data=await api("threads/"+id+"/illustrations",{seq});
      // Later questions in this thread must not cancel earlier illustrations.
      if(current?.id!==id)return;
      const turn=current.turns.at(seq-current.revision-1);
      if(turn)turn.illustrations=data.illustrations;
      const node=$("messages").querySelector('.agent[data-turn="'+seq+'"]');
      if(node)renderIllustrations(node,data.illustrations);
    }catch(e){/* 配图是补充内容，失败或超时不影响已显示的文字回答。 */}
  }
  function drawThreads(){
    $("threads").replaceChildren();
    for(const item of threads){
      const row=make("div","","threadRow"+(item.id===current?.id?" active":""));
      const btn=make("button",item.title);btn.title=item.title;
      btn.onclick=()=>guard(()=>openThread(item.id));
      const del=make("button","×");del.title="删除对话";del.setAttribute("aria-label","删除对话 "+item.title);
      del.onclick=()=>guard(async()=>{
        if(busy||!confirm("删除这条对话及全部消息？此操作无法撤销。"))return;
        await api("threads/"+item.id+"/delete",{});
        if(current?.id===item.id)fresh();
        await listThreads();
      },del);
      row.append(btn,del);$("threads").append(row);
    }
    if(!threads.length)$("threads").append(make("p","还没有对话"));
  }
  async function listThreads(){threads=await api("threads");drawThreads();}
  function resetDraft(){
    items.length=0;$("attachments").replaceChildren();
    $("prompt").value="";$("prompt").oninput();note("");
  }
  function fresh(keepDraft=false){
    if(busy)return;
    epoch++;current=null;
    $("messages").replaceChildren();$("welcome").hidden=false;
    $("threadTitle").textContent="新对话";$("error").textContent="";
    if(!keepDraft)resetDraft();
    inspect(null);drawThreads();tab("runPanel");
    if($("ask").hidden)navigate("ask");
    document.body.classList.remove("showThreads");
  }
  async function openThread(id){
    if(busy)return;
    const version=++epoch;
    const data=await api("threads/"+id);
    if(version!==epoch||busy)return;
    fresh();current=data;viewScope(data.scope);
    $("threadTitle").textContent=data.title;
    data.turns.forEach((t,i)=>{userTurn(t.question,t.context);reply(t,i);});
    inspect(data.turns.at(-1),data.revision-1);drawThreads();scroll();
  }
  $("newChat").onclick=$("addThread").onclick=()=>{fresh();$("prompt").focus();};
  $("chat").onsubmit=async e=>{
    e.preventDefault();if(busy||!profile)return;
    const context=items.map((it,i)=>"[附件 "+(i+1)+"]\n"+it.field.value.trim()).join("\n\n");
    const question=$("prompt").value.trim()||(items.length?"请按材料逐项总结，标明来源与缺失信息。":"");
    if(!question){$("prompt").focus();return;}
    if(localMode()){
      epoch++;note("");
      return guard(()=>routeLocal(question));
    }
    if(context.length>24000||items.some(it=>!it.field.value.trim())){
      note("请检查附件文字，每份不能为空，合计最多 24000 字。");return;
    }
    if($("answerModel").value==="nexent"&&!profile.connected){openSettings();return;}
    const data={thread:current?.id||null,revision:current?.revision||0,slot:$("answerModel").value,domain:$("domain").value,question,context};
    epoch++;lock(true);note("");tab("runPanel");inspect(null);
    const user=userTurn(question,context);
    const pending=make("div","正在整理回答…","working");$("messages").append(pending);
    let live=null,liveBody=null,liveText="",paintQueued=false;
    function clearLive(){
      if(live)live.remove();
      live=null;liveBody=null;liveText="";
    }
    function ensureLive(){
      if(live)return;
      live=make("article","","bubble streaming");
      const head=make("div","","byline");
      head.append(make("b","EvoGraph"),make("span","正在生成回答…"));
      liveBody=make("div","","answerBody");
      live.append(head,liveBody);
      $("messages").append(live);
    }
    function paintLive(){
      paintQueued=false;
      if(!live)return;
      const box=$("scrollChat");
      const stick=box.scrollHeight-box.scrollTop-box.clientHeight<80;
      renderAnswer(liveText,liveBody);
      if(stick)scroll();
    }
    function showLive(e){
      if(e.event==="reset"){clearLive();return;}
      if(e.event!=="delta"||!e.text)return;
      ensureLive();pending.textContent="正在生成回答…";liveText+=e.text;
      if(!paintQueued){paintQueued=true;requestAnimationFrame(paintLive);}
    }
    $("prompt").value="";$("prompt").oninput();$("attachments").hidden=true;
    scroll();
    try{
      const v=await stream("chat",data,t=>{
        $("traceEmpty").hidden=true;
        $("chatTrace").insertAdjacentHTML("beforeend",traceItem(t));
        pending.textContent="正在调用 "+t.tool+" …";
      },undefined,showLive);
      pending.remove();clearLive();
      current={id:v.id,scope:scope(),revision:v.revision,title:current?.title||question.slice(0,48),
               turns:[...(current?.turns||[]).slice(-7),v.turn]};
      $("threadTitle").textContent=current.title;
      reply(v.turn,v.revision-1,items);
      inspect(v.turn,v.revision-1);resetDraft();scroll();
      if(profile?.illustrations)illustrateTurn(v.id,v.revision);
      listThreads().catch(()=>note("回答已保存，刷新后可查看历史。"));
    }catch(err){
      user.remove();pending.remove();clearLive();$("welcome").hidden=Boolean(current);
      $("prompt").value=question;$("prompt").oninput();note(err.message);
    }finally{
      $("attachments").hidden=false;lock(false);$("prompt").focus();
    }
  };
  $("exportChat").onclick=async()=>{
    const id=current?.id;
    if(!id||busy)return;
    $("exportChat").disabled=true;
    try{
      // Always fetch the complete saved history with the current session.
      const data=await api("threads/"+id);
      if(id===current?.id)downloadThread(data,renderAnswer);
    }catch(e){note("无法导出对话。"+e.message);}
    finally{$("exportChat").disabled=busy;}
  };
  setupEngineLibrary((name,text,suggestion)=>{
    if(!profile||busy)throw Error("请等待当前问答或附件处理完成。");
    if(items.length>=6)throw Error("本轮已有 6 份附件，请先移除一份。");
    if(text.length>16000)throw Error("选中内容过长，请减少引用数量。");
    if(suggestion&&!$("prompt").value.trim()){
      $("prompt").value=suggestion;
      $("prompt").oninput();
    }
    addItem({name},"md",{text,previews:[],notes:["未审核的本地摘录。发送前请核对内容及外发授权。"]});
    navigate("ask");
    $("prompt").focus();
  });
  initialize().catch(e=>note(e.message));
})();
