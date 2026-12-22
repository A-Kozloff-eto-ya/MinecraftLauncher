const {chromium,launchOptions}=require('./browser.cjs');
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {resolve}=require("node:path");
const site=resolve(__dirname,"../../skin-service/public");
const config=require("../../skin-service/vercel.json");
const root="https://launcher.test";
(async()=>{
 const browser=await chromium.launch(launchOptions);
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  const errors=[];
  assert.deepEqual(readFileSync(resolve(site,"favicon.ico")),readFileSync(resolve(site,"../../assets/launcher.ico")));
  assert.deepEqual(readFileSync(resolve(site,"demo/ui/brand/256.png")),readFileSync(resolve(site,"../../desktop_ui/brand/256.png")));
  page.on("pageerror",error=>errors.push(String(error)));
  page.on("console",m=>{ if(m.type()==="error")errors.push(m.text()); });
  page.setDefaultTimeout(4500);
  await page.route("**/*",route=>{
   const url=new URL(route.request().url()),path=url.pathname;
   if(url.origin!==root || path.startsWith("/api/") || path.startsWith("/csl/")){
    errors.push("Unexpected request "+url);
    return route.abort();
   }
   const rule=config.headers.find(r=>new RegExp("^"+r.source+"$").test(path));
   const headers=Object.fromEntries(rule.headers.map(h=>[h.key,h.value]));
   return route.fulfill({path:resolve(site,path==="/"?"index.html":path.slice(1)),headers});
  });
  await page.goto(root);
  await page.locator("#demo").scrollIntoViewIfNeeded();
  const ui=page.frameLocator(".demo iframe");
  const find=s=>ui.locator(s).first(),click=async s=>find(s).click();
  const submit=()=>click("#dialog button[type=submit]");
  const close=()=>click("#dialog .dialog-close");
  try{
   await find(".instance").waitFor();
   assert.equal(await ui.locator(".instance").count(),4);
   for(const name of ["glass","inventory-glass","inventory"]){
    await page.locator(`[data-theme="${name}"]`).click();
    await find(`html[data-theme="${name}"]`).waitFor();
   }
   await find('html[data-theme=inventory]').waitFor();
   if(process.env.DEMO_SHOTS)await page.locator(".demo").screenshot({path:resolve(process.env.DEMO_SHOTS,"demo.png")});
   await click(".library [data-do=importBuild]");
   assert.match(await find("#toast").textContent(),/Windows/);
   await click(".feature [data-do=play]");
   await find("#toast").waitFor();
   assert.match(await find("#toast").textContent(),/Windows/);
   await click(".instance [data-do=buildMenu]");
   await click("#context-menu [data-do=coverEdit]");
   await find(".art-editor").waitFor();
   await close();
   for(const action of ["statistics","backups","trash"]){
    await click("#library-footer [data-do="+action+"]");
    await find("#dialog[open]").waitFor();
    await close();
   }
   await click(".feature [data-do=open]");
   await click("[data-do=tab][data-key=content]");
   await click("[data-do=toggleMod]");
   await click("#sections [data-do=discover]");
   await click(".result-title");
   await click("#bookmark");
   await close();
   const install=find("#catalog-results [data-do=install]");
   const project=await install.getAttribute("data-key");
   await install.click();await submit();
   await find('[data-project="'+project+'"][data-installed=true]').waitFor();
   for(const kind of ["modpack","shader","resourcepack"]){
    await click('[data-do=packKind][data-key='+kind+']');
    await find(".catalog-result").waitFor();
    assert.equal(await ui.locator(".filters .modpack-note").count(),kind==="modpack"?1:0);
    assert.equal(await ui.locator(".filters #catalog-target + .select-trigger").count(),kind==="modpack"?0:1);
   }
   await page.locator("[data-screen=character]").click();
   await find("#avatar[data-ready=true]").waitFor();
   await click('[data-do=skinPreview][data-key="game-alex"]');
   await click('[data-do=skinEquip]');
   await find('.current-look[data-key="game-alex"]').waitFor();
   await click('[data-do=skinAdd]');
   await click(".picker-row");await submit();
   await find(".skin-tile[aria-pressed=true]").waitFor();
   await click('#utilities [data-do=settings]');
   await click('[data-choice=inventory-glass]');
   await page.locator('[data-theme=inventory-glass][aria-pressed=true]').waitFor();
   await click("#sections [data-do=home]");
   await click(".library [data-do=create]");
   await find("#new-name").fill("Демо сборка");await submit();
   await find(".detail-page").waitFor();
   assert.match(await find(".detail-name").textContent(),/Демо сборка/);
   await click("#sections [data-do=home]");
   assert.equal(await ui.locator(".instance").count(),5);
   await page.click("#reset-demo");
   await find("html:not([data-theme]) .instance").waitFor();
   assert.equal(await ui.locator(".instance").count(),4);
   for(const width of [1280,900,390,320]){
    await page.setViewportSize({width,height:820});
    await page.waitForTimeout(100);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth===innerWidth));
    await page.click("#expand-demo");
    await page.locator(".demo.expanded").waitFor();
    await click("#sections [data-do=discover]");
    await find(".catalog-result").waitFor();
    if(width<720){
     await page.click('[data-pan="1"]');
     assert(await page.locator("#demo-window").evaluate(node=>node.scrollLeft>0));
     await page.click('[data-pan="-1"]');
    }
    await click("#sections [data-do=home]");
    await page.keyboard.press("Escape");
    await page.locator(".demo.expanded").waitFor({state:"detached"});
   }
   assert.deepEqual(errors,[]);
   console.log("Website demo OK: isolated UI, library, catalog, local install, skins, themes, reset and expanded view.");
  }catch(error){
   console.log(errors.slice(0,5),await page.locator('#demo-label').textContent());
   if(process.env.DEMO_SHOTS)await page.screenshot({path:resolve(process.env.DEMO_SHOTS,"fail.png")});
   throw error;
  }
 }finally{await browser.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
