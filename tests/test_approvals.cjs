"use strict";
const assert = require("node:assert/strict");
const {chromium} = require("playwright");
const password = require("node:fs").readFileSync(0, "utf8");

async function verify(browser) {
  const errors = [];
  async function enter(username) {
    const page = await browser.newPage({viewport:{width:1440,height:940}});
    page.setDefaultTimeout(9500);
    page.on("pageerror", e=>errors.push(e.message));
    page.on("dialog", dialog=>dialog.accept());
    await page.goto("http://127.0.0.1:"+process.argv[2]+"/");
    await page.fill("#username", username);
    await page.fill("#pass", password);
    await page.click("#go");
    await page.click('[data-tab="review"]');
    await page.waitForSelector("#apDetail");
    return page;
  }
  const member = await enter("member");
  await member.click('[data-status="pending"]');
  assert.equal(await member.locator("[data-pid]").count(),0);
  await member.click("#newProposal");
  await member.fill("#apCreate [name=title]", "备件替代 <b>审核</b>");
  await member.check("#apCreate [value=D4]");
  await member.click("#apCreate .primary");
  await member.waitForSelector("#apDetail .pending");
  assert.equal(await member.locator("#apDetail h2 b").count(),0);
  assert.equal(await member.locator("#apReview").count(),0);
  await member.fill("#apSearch","备件替代");
  assert.equal(await member.locator("[data-pid]").count(),1);
  await member.close();

  const reviewer = await enter("examiner");
  await reviewer.click(".apSources summary");
  assert.match(await reviewer.innerText(".apSources"),/D4/);
  await reviewer.fill("#apReview textarea","已核对适用条件");
  await reviewer.click('#apReview [value=approve]');
  await reviewer.waitForSelector("#apDetail .approved");
  assert.equal(await reviewer.locator("#apPublish").count(),0);
  await reviewer.close();

  const publisher = await enter("operator");
  await publisher.click("#apPublish");
  await publisher.waitForSelector("#apDetail .applied");
  await publisher.click("#refresh");
  await publisher.waitForSelector("#apDetail .applied");
  assert.match(await publisher.innerText(".apTrail"),/examiner[\s\S]+operator/);
  assert(await publisher.isDisabled("#newProposal"));
  await publisher.setViewportSize({width:390,height:844});
  await publisher.click('[data-status="applied"]');
  assert.equal(await publisher.locator("[data-pid]").count(),3);
  assert(await publisher.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  assert.deepEqual(errors,[]);
}

(async()=>{
  const browser=await chromium.launch({channel:"msedge",headless:true});
  try {await verify(browser);} finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
