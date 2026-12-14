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
  await page.click('[data-tab="home"]');
  const node=page.locator('[data-node="1"]');
  await node.waitFor();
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
  await page.fill("#prompt","最后一轮");
  await page.press("#prompt","Enter");
  await page.waitForFunction(()=>document.querySelectorAll(".agent").length===11);
  const [download]=await Promise.all([page.waitForEvent("download"),page.click("#exportChat")]);
  const file=process.argv[3];
  await download.saveAs(file);
  const html=require("node:fs").readFileSync(file,"utf8");
  assert(!html.includes(pass)&&!html.includes("_destination")&&!html.includes("eg_desk_session"));
  assert(html.includes("最初附件")&&html.includes("最后一轮"));
  const offline=await browser.newPage();
  await offline.context().setOffline(true);
  await offline.goto(pathToFileURL(file).href);
  assert.equal(await offline.locator("article").count(),11);
  assert.equal(await offline.locator("table").count(),11);
  assert.equal(await offline.locator("script,img").count(),0);
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({channel:"msedge",headless:true});
  try{await verify(browser);}finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
