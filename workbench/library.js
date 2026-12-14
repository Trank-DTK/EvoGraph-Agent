"use strict";

let openEngineLibrary;
function setupEngineLibrary(attach){
  const form=$("librarySearch"), split=$("librarySplit"), input=$("libraryTerm");
  const results=$("libraryHits"), count=$("libraryCount"), pages=$("libraryPages");
  const labels={train:"训练集",val:"验证集",test:"测试集",all:"全部分组"};
  const node=(tag,text,cls)=>{
    const el=document.createElement(tag);
    el.textContent=text;
    if(cls)el.className=cls;
    return el;
  };
  let offset=0, requestId=0, loading=false;

  async function original(e){
    const loc=e.locator;
    const {lines}=await api("engine-library/"+loc.split+"/"+e.asset_id+"/"+e.asset_version);
    if($("engineLibrary").hidden&&$("skills").hidden)return;
    const box=$("excerpt");
    box.replaceChildren(node("code",loc.filename+" · "+e.asset_version+" · "+e.evidence_id));
    const body=node("div","","libraryText");
    let selected;
    lines.forEach((line,i)=>{
      if(!line.trim())return;
      const p=node("div","");
      p.append(node("small",String(i+1)));
      const text=node("span",line);
      if(i+1===loc.line){
        const chars=Array.from(line),start=loc.column-1;
        if(chars.slice(start,start+Array.from(e.excerpt).length).join("")!==e.excerpt)
          throw Error("原文位置已变化，请重新检索。");
        selected=node("mark",e.excerpt);
        text.replaceChildren(chars.slice(0,start).join(""),selected,chars.slice(start+Array.from(e.excerpt).length).join(""));
      }
      p.append(text);body.append(p);
    });
    box.append(body);
    $("detailTitle").textContent="原文 · 第 "+loc.line+" 行";
    $("detail").showModal();
    selected?.scrollIntoView({block:"center"});
  }

  function citation(e){
    const l=e.locator;
    const pos=labels[l.split]+" · 第 "+l.line+" 行第 "+l.column+" 列";
    return ["轮机资料 · 未审核 · "+l.filename, pos+" · "+e.asset_version,
            e.evidence_id,l.section,e.excerpt].filter(Boolean).join("\n");
  }
  setupSkillHub({original,citation,attach});

  function hit(e){
    const l=e.locator, title=l.filename.slice(0,-3);
    const pos=labels[l.split]+" · 第 "+l.line+" 行第 "+l.column+" 列";
    const card=node("article","","card pad");
    const source=node("button",title+" ↗","libraryTitle");
    source.onclick=()=>guard(()=>original(e),source);
    const note=e.match==="metadata"?" · 含标题或章节匹配":"";
    card.append(node("small",pos+note),source);
    if(l.section)card.append(node("div",l.section,"librarySection"));
    card.append(node("blockquote",e.excerpt));
    const footer=node("div","","line"), actions=node("div","","relation");
    const read=node("button","查看原文","plain"), cite=node("button","引用到问答","plain");
    read.onclick=()=>guard(()=>original(e),read);
    cite.onclick=()=>guard(()=>{
      attach(title,citation(e));
    },cite);
    actions.append(read,cite);
    footer.append(node("code",e.evidence_id),actions);
    card.append(footer);
    return card;
  }

  async function search(start=0){
    const id=++requestId, query=input.value.trim(), scope=split.value;
    pages.hidden=true;
    results.replaceChildren();
    count.textContent="正在检索…";
    try{
      if(query.length<2)throw Error("请至少输入两个有效字符。");
      const data=await api("engine-library/search",{query,split:scope,offset:start});
      if(id!==requestId)return;
      offset=start;
      const end=start+data.evidence.length;
      count.textContent=labels[scope]+" · "+(data.total?
        "共 "+data.total+" 篇，显示 "+(start+1)+"–"+end+" 篇":"未找到匹配资料，试试缩短关键词或切换分组。");
      pages.hidden=data.total<=10;
      $("libraryPrev").disabled=start===0;
      $("libraryNext").disabled=end>=data.total;
      results.replaceChildren(...data.evidence.map(hit));
    }catch(e){if(id===requestId)count.textContent=e.message;}
  }
  form.onsubmit=e=>{e.preventDefault();search();};
  split.onchange=()=>search();
  input.oninput=()=>{
    requestId++;
    pages.hidden=true;
    results.replaceChildren();
    count.textContent="按 Enter 开始检索";
  };
  for(const b of form.querySelectorAll(".presets button")){
    b.onclick=()=>{input.value=b.textContent;search();};
  }
  $("libraryPrev").onclick=()=>search(Math.max(0,offset-10));
  $("libraryNext").onclick=()=>search(offset+10);
  openEngineLibrary=async()=>{
    if(loading||!form.hidden)return;
    loading=true;
    try{
      const info=await api("engine-library");
      if(!info.ready){
        $("libraryStats").textContent="尚未导入。请在项目根目录执行 python -m scripts.import_engine All_data.zip，完成后重新进入此页。";
        return;
      }
      $("libraryStats").textContent=info.documents.toLocaleString()+" 篇文档 · "+
        info.passages.toLocaleString()+" 个片段 · 每篇显示一条最匹配的摘录。引用只加入草稿，发送时才会交给所选模型。";
      for(const option of split.options){
        option.textContent=labels[option.value]+" ("+(info.splits[option.value]??info.documents)+")";
      }
      form.hidden=false;
      await search();
    }catch(e){$("libraryStats").textContent=e.message;}
    finally{loading=false;}
  };
}
