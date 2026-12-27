"use strict";
const {chromium}=require("playwright");
const assert=require("node:assert/strict");
const {pathToFileURL}=require("node:url");

async function verify(browser){
  const page=await browser.newPage({viewport:{width:1450,height:990},reducedMotion:"reduce"});
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("console",e=>{if(e.type()==="error")errors.push(e.text());});
  await page.goto("http://127.0.0.1:"+process.argv[2]+"/");
  await page.click("#toRegister");
  const pass=require("node:crypto").randomUUID();
  await page.fill("#username","local-test");
  await page.fill("#pass",pass);
  await page.fill("#repeat",pass);
  await page.click("#go");
  await page.waitForSelector("#answerModel option[value=CHAT]",{state:"attached"});
  await page.click('[data-tab="skills"]');
  await page.waitForSelector("#skillHits input");
  const choices=page.locator("#skillHits input");
  assert.equal(await choices.count(),4);
  assert.equal(await page.locator("#skillHits blockquote b").count(),0);
  await choices.first().check();
  await choices.nth(1).check();
  await page.click("#skillCompare");
  assert.equal(await page.locator(".skillComparison article").count(),2);
  await page.click("#close");
  await choices.nth(2).check();
  assert(await choices.nth(3).isDisabled());
  await page.locator("#skillHits button").first().click();
  await page.waitForSelector("#detail[open] mark");
  assert.match(await page.innerText("#detail mark"),/排气温度/);
  await page.click("#close");
  await page.setViewportSize({width:390,height:844});
  await page.waitForSelector("#skillSteps:not([open])");
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.click("#skillAttach");
  await page.waitForSelector("#attachments textarea");
  assert.equal((await page.inputValue("#attachments textarea")).split("ev-").length-1,3);
  assert.match(await page.inputValue("#prompt"),/排气温度/);
  await page.selectOption("#answerModel","local");
  await page.press("#prompt","Enter");
  assert.match(await page.innerText("#mediaMessage"),/移除附件/);
  await page.selectOption("#answerModel","CHAT");
  assert(await page.isEnabled("#mic"));
  assert.equal(await page.locator("#messages article").count(),0);
  await page.setViewportSize({width:1450,height:990});
  await page.click("#newChat");
  await page.click('[data-tab="skills"]');
  await page.click('[data-view="skillConfig"]');
  await page.waitForSelector("#skillConfig article");
  assert.equal(await page.locator("#skillConfig article").count(),3);
  await page.click('[data-view="skillHistory"]');
  await page.waitForFunction(()=>document.querySelector("#skillLog").textContent.includes("当前账号"));
  await page.click('[data-tab="ask"]');
  let chatCalls=0,checks=0;
  page.on("request",r=>{
    if(r.url().endsWith("/api/chat"))chatCalls++;
    if(r.url().endsWith("/api/query"))checks++;
  });
  await page.selectOption("#answerModel","local");
  const route=async text=>{
    await page.fill("#prompt",text);
    await page.press("#prompt","Enter");
  };
  assert(await page.isDisabled("#mic"));
  await route("P-07 排气温度");
  assert.match(await page.innerText("#mediaMessage"),/多个检索范围/);
  await route("不确定的问题");
  assert.match(await page.innerText("#mediaMessage"),/未识别/);
  await route("查一下排气温度");
  await page.waitForSelector("#skillHits input");
  assert.equal(await page.inputValue("#skillTerm"),"排气温度");
  await page.click('[data-tab="ask"]');
  assert.equal(await page.inputValue("#prompt"),"查一下排气温度");
  await route("查 DCA24FM013");
  const marine=page.frameLocator("iframe");
  await marine.locator('#q').waitFor();
  assert.equal(await marine.locator("#q").inputValue(),"DCA24FM013");
  await page.click('[data-tab="ask"]');
  await route("查看 111.01-3");
  await marine.locator('[data-tab="law"][aria-pressed="true"]').waitFor();
  assert.equal(await marine.locator("#q").inputValue(),"111.01-3");
  await page.click('[data-tab="ask"]');
  await route("P-07 环境干燥，资料完整，B 能否列入候选？");
  const node=page.locator('[data-node="1"]');
  await node.waitFor();
  assert.equal(checks,1);
  assert.equal(chatCalls,0);
  await page.click(".fitment button");
  await page.waitForFunction(()=>document.querySelector(".fitment span").textContent.includes("绑定本机 Nexent"));
  await page.waitForSelector(".fitment button:enabled");
  const before=await node.boundingBox();
  await node.click();
  const canvas=await page.locator("#graph").boundingBox();
  const rect=await node.boundingBox();
  assert(rect.width>before.width);
  for(const [key,dim] of [["x","width"],["y","height"]]){
    assert(Math.abs(rect[key]+rect[dim]/2-canvas[key]-canvas[dim]/2)<2);
  }
  await page.locator("#edge [data-evidence]").first().click();
  await page.waitForSelector("#detail[open]");
  await page.click("#close");
  await page.click("#expandMap");
  await page.waitForFunction(()=>document.querySelector("#graph").clientHeight>600);
  const selected=await node.boundingBox();
  const drag=async(x,y,dx,dy)=>{
    await page.mouse.move(x,y);
    await page.mouse.down();
    await page.mouse.move(x+dx,y+dy,{steps:6});
    await page.mouse.up();
  };
  await drag(selected.x+selected.width/2,selected.y+selected.height/2,50,40);
  assert(Math.abs((await node.boundingBox()).x-selected.x-50)<2);
  const big=await page.locator("#graph").boundingBox();
  await drag(big.x+20,big.y+20,80,20);
  assert(Math.abs((await node.boundingBox()).x-selected.x-130)<2);
  await page.click("#resetMap");
  await page.keyboard.press("Escape");
  await page.click('[data-preset="2"]');
  await page.waitForSelector(".wire.gap");
  await page.click("#navToggle");
  await page.reload();
  await page.waitForSelector("#answerModel option[value=CHAT]",{state:"attached"});
  assert.equal(await page.getAttribute("#navToggle","aria-expanded"),"false");
  await page.click('[data-tab="networkView"]');
  await page.waitForSelector('#netRelations button');
  const network=page.locator("#netCanvas");
  const pixels=async()=>network.evaluate(c=>{
    const {data}=c.getContext("2d").getImageData(0,0,c.width,c.height);
    let count=0,x=0,y=0;
    for(let i=0;i<data.length;i+=4){
      if(data[i]===175&&data[i+1]===48&&data[i+2]===108){
        if(!count){
          x=(i/4%c.width)*c.clientWidth/c.width;
          y=(Math.floor(i/4/c.width)+6)*c.clientHeight/c.height;
        }
        count++;
      }
    }
    return {count,x,y};
  });
  const settle=()=>page.waitForTimeout(1550);
  await settle();
  assert.match(await page.innerText("#netCounts"),/92 个节点 · 83 条关系/);
  const pos=await pixels();
  assert(pos.count>1000,"missing investigation nodes");
  const area=await network.boundingBox();
  await page.mouse.move(area.x+pos.x,area.y+pos.y);
  await page.waitForSelector("#netTip");
  await page.mouse.click(area.x+pos.x,area.y+pos.y);
  await page.waitForSelector("#netInfo a");
  await page.waitForTimeout(600);
  assert.match(await page.innerText("#netInfo"),/调查编号/);
  const center=()=>network.evaluate(c=>Array.from(c.getContext("2d").getImageData(c.width/2,c.height/2,1,1).data).slice(0,3));
  assert.deepEqual(await center(),[175,48,108]);
  await drag(area.x+area.width/2,area.y+area.height/2,80,45);
  await page.waitForTimeout(200);
  assert.notDeepEqual(await center(),[175,48,108]);
  await page.click("#netKinds [data-value=VesselName]");
  assert.match(await page.innerText("#netCounts"),/82 个节点 · 0 条关系/);
  await page.click("#netRelations [data-value=INVOLVES_GROUPS]");
  assert.match(await page.innerText("#netCounts"),/97 个节点 · 83 条关系/);
  await page.selectOption("#netPivot",{label:"Genius Star XI · DCA24FM013"});
  assert.match(await page.innerText("#netCounts"),/9 个节点 · 8 条关系/);
  await page.click("#netAll");
  assert.match(await page.innerText("#netCounts"),/510 个节点 · 535 条关系/);
  await page.fill("#netKeyword","DCA24FM013");
  await page.press("#netKeyword","Enter");
  assert.match(await page.innerText("#netCounts"),/9 个节点 · 8 条关系/);
  await page.click("#netExpand");
  await page.keyboard.press("Escape");
  assert.equal(await page.getAttribute("#netExpand","aria-pressed"),"false");
  await page.fill("#netKeyword","no-such-case-111");
  await page.press("#netKeyword","Enter");
  await page.waitForSelector("#netNotice");
  await page.click("#netReset");
  await page.setViewportSize({width:390,height:844});
  await page.click("#netFilterToggle");
  await page.click("#netKinds [data-value=RegulatorySection]");
  assert.match(await page.innerText("#netCounts"),/42 个节点 · 0 条关系/);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.setViewportSize({width:1450,height:990});
  await page.click('[data-tab="marine"]');
  const frame=page.frameLocator("iframe");
  await frame.locator('[data-tab="law"]').click();
  await frame.locator("#q").fill("111.01-3");
  assert.match(await frame.locator("#detail").innerText(),/111\.01-3/);
  await page.setViewportSize({width:390,height:844});
  assert(await frame.locator("body").evaluate(b=>b.scrollWidth<=innerWidth));
  await page.click('[data-tab="ask"]');
  await page.evaluate(async()=>{
    let value;
    for(let i=0;i<10;i++){
      const res=await fetch("/api/chat",{method:"POST",headers:{"Content-Type":"application/json","X-EvoGraph":"sandbox"},
        body:JSON.stringify({question:"输入"+i+" <img src=x>",slot:"CHAT",context:i===0?"最初附件":"",
                             thread:value?.id||null,revision:i})});
      value=JSON.parse((await res.text()).trim().split("\n").pop()).value;
    }
  });
  await page.reload();
  await page.click("#mobileThreads");
  await page.locator(".threadRow button").first().click();
  await page.waitForFunction(()=>document.querySelectorAll(".bubble.agent").length===10);
  await page.fill("#prompt","最后一轮流式验证");
  await page.press("#prompt","Enter");
  await page.waitForSelector(".streaming .answerBody");
  await page.waitForFunction(()=>document.querySelector(".streaming .answerBody")?.textContent.includes("第一段流式正文"));
  assert.equal(await page.locator(".agent").count(),10);
  assert.match(await page.innerText("#chatTrace"),/直连模型/);
  assert(!(await page.innerText(".streaming .answerBody")).includes("正在调用"));
  await page.waitForFunction(()=>document.querySelectorAll(".agent").length===11&&!document.querySelector(".streaming"));
  const final=page.locator(".agent").last();
  assert.match(await final.innerText(),/修订后的完整答案/);
  assert(!(await final.innerText()).includes("第一段流式正文"));
  assert.equal(await final.locator("table").count(),1);
  assert.equal(await final.locator("blockquote").count(),1);
  const [download]=await Promise.all([page.waitForEvent("download"),page.click("#exportChat")]);
  const file=process.argv[3];
  await download.saveAs(file);
  const html=require("node:fs").readFileSync(file,"utf8");
  assert(!html.includes(pass)&&!html.includes("_destination")&&!html.includes("eg_desk_session"));
  assert(html.includes("最初附件")&&html.includes("最后一轮"));
  assert(html.includes("修订后的完整答案")&&html.includes("保留完整证据编号"));
  assert(!html.includes("第一段流式正文"));
  const offline=await browser.newPage();
  await offline.context().setOffline(true);
  await offline.goto(pathToFileURL(file).href);
  assert.equal(await offline.locator("article").count(),11);
  assert.equal(await offline.locator("table").count(),11);
  assert.equal(await offline.locator("blockquote").count(),1);
  assert.equal(await offline.locator("script,img").count(),0);
  await offline.close();
  await page.evaluate(async()=>{
    const response=await fetch("/api/account",{method:"POST",
      headers:{"Content-Type":"application/json","X-EvoGraph":"sandbox"},
      body:JSON.stringify({action:"bind",email:"browser@example.invalid",password:"local-pass",memory:""})});
    if(!response.ok)throw Error(await response.text());
  });
  await page.reload();
  await page.waitForSelector("#answerModel option[value=CHAT]",{state:"attached"});
  await page.selectOption("#answerModel","nexent");
  await page.selectOption("#domain","fixture");
  await page.fill("#prompt","证据链接验证");
  await page.press("#prompt","Enter");
  await page.waitForFunction(()=>document.querySelectorAll(".agent").length===1);
  const evidenceLink=page.locator(".agent .evidenceRef");
  assert.equal(await evidenceLink.count(),1);
  assert.equal(await page.locator("#refs button").count(),1);
  await evidenceLink.click();
  await page.waitForSelector("#detail[open]");
  assert.match(await page.innerText("#detail"),/历史工单摘录/);
  await page.click("#close");
  await page.setViewportSize({width:1450,height:990});
  await page.click("#accountBtn");
  assert.equal(await page.isChecked("#illustrations"),false);
  await page.check("#illustrations");
  await page.click("#saveProfile");
  await page.waitForSelector("#settings",{state:"hidden"});
  await page.click("#newChat");
  await page.selectOption("#answerModel","CHAT");

  // Delay just the first response until the second turn already has its image.
  let release,requests=0;
  const gate=new Promise(resolve=>{release=resolve;});
  await page.route("**/illustrations",async route=>{
    requests++;
    const response=await route.fetch();
    if(route.request().postDataJSON().seq===1)await gate;
    await route.fulfill({response});
  });
  const images=page.locator("#messages .agent .illustration img");
  try{
    for(const turn of ["首轮","次轮"]){
      await page.fill("#prompt",turn+"配图验证");
      await page.press("#prompt","Enter");
      await page.waitForSelector("#prompt:enabled");
    }
    await page.waitForSelector('.agent[data-turn="2"] .illustration');
    assert.equal(await images.count(),1);
  }finally{release();}
  const checkOrder=async()=>{
    await images.nth(1).waitFor();
    assert.deepEqual(await images.evaluateAll(nodes=>nodes.map(img=>img.alt)),
                     ["intitle:switchboard ship","marine diesel engine"]);
    assert.equal(requests,2);
  };
  await checkOrder();
  await page.setViewportSize({width:390,height:844});
  await page.reload();
  await page.click("#mobileThreads");
  await page.locator('.threadRow button[title="首轮配图验证"]').click();
  await checkOrder();
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({channel:"msedge",headless:true});
  try{await verify(browser);}finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
