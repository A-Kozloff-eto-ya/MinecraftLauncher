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
  const requests=[];
  let offline=false;
  const projectData={project_id:"demo1234",slug:"map",project_type:"mod",title:"Test Map",author:"Author",
   description:"Live result",display_categories:["adventure"],downloads:12345,icon_url:"https://cdn.modrinth.com/icon.png"};
  assert.deepEqual(readFileSync(resolve(site,"favicon.ico")),readFileSync(resolve(site,"../../assets/launcher.ico")));
  assert.deepEqual(readFileSync(resolve(site,"demo/ui/brand/256.png")),readFileSync(resolve(site,"../../desktop_ui/brand/256.png")));
  page.on("pageerror",error=>errors.push(String(error)));
  page.on("console",m=>{ if(m.type()==="error")errors.push(m.text()); });
  page.setDefaultTimeout(4500);
  await page.route("**/*",route=>{
   const url=new URL(route.request().url()),path=url.pathname;
   if(url.origin===root && path==="/api/modrinth"){
    const params=Object.fromEntries(url.searchParams);
    requests.push(params);
    if(offline)return route.fulfill({json:{unavailable:true}});
    if(params.project)return route.fulfill({json:{...projectData,
     body:'**Details** <span style="color: red">Info</span> ![Caption](https://external.test/image.png)',
     gallery:[{url:"https://cdn.modrinth.com/sample.png"}]}});
    return route.fulfill({json:{hits:[{...projectData,project_type:params.kind}],total_hits:1}});
   }
   if(url.origin==="https://cdn.modrinth.com")return route.fulfill({path:resolve(site,"demo/ui/brand/256.png")});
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
   const chooseContent=kind=>click('[data-do=contentKind][data-key='+kind+']');
   await chooseContent("shader");
   await find(".pack-row [data-do=packEnable]").waitFor();
   assert.equal(await ui.locator(".pack-row").count(),2);
   const shader=await find("[data-do=packEnable]").getAttribute("data-key");
   await click("[data-do=packEnable]");
   await find('[data-do=packDisable][data-key="'+shader+'"]').waitFor();
   assert.equal(await ui.locator("[data-do=packDisable]").count(),1);
   await click("[data-do=packUpdates]");
   await ui.getByText("Обновить до 1.1").first().click();
   await find("#pack-version + .select-trigger").waitFor();
   await submit();await find("#dialog h2").filter({hasText:"1.1"}).waitFor();await submit();
   await find(".pack-row .meta").filter({hasText:"1.1"}).waitFor();
   await chooseContent("resourcepack");
   await find("[data-do=packDown]:enabled").waitFor();
   const first=await find(".pack-row .result-title").textContent();
   await click("[data-do=packDown]:enabled");
   await ui.locator(".pack-row .result-title").nth(1).filter({hasText:first}).waitFor();
   await click("[data-do=importPacks]");
   await click(".picker-row");await submit();await find("#dialog h2").filter({hasText:"Добавить наборы"}).waitFor();await submit();
   await find('[data-do=removePack][data-key="Aurora.zip"]').waitFor();
   await find("#pack-search").fill("Aurora");
   assert.equal(await ui.locator(".pack-row").count(),1);
   await click("[data-do=removePack]");await submit();
   await find(".pack-row").waitFor({state:"detached"});
   await chooseContent("mod");
   await find("#mod-results .installed-result").waitFor();
   await click("#sections [data-do=discover]");
   await find(".catalog-result .mod-image.has-image").waitFor();
   assert.equal(await find(".result-title").textContent(),"Test Map");
   assert.equal(requests[0].version,"1.21.1");
   assert.equal(requests[0].loader,"fabric");
   assert.equal(await page.locator("#demo-label").textContent(),"Демо · Modrinth");
   await click(".result-title");
   await find("#dialog .gallery img").waitFor();
   assert.match(await find(".project-copy").textContent(),/Details Info Caption/);
   assert.equal(requests.at(-1).project,projectData.project_id);
   await click("#bookmark");
   await close();
   const install=find("#catalog-results [data-do=install]");
   const project=await install.getAttribute("data-key");
   await install.click();await submit();
   await find('[data-project="'+project+'"][data-installed=true]').waitFor();
   for(const kind of ["modpack","shader","resourcepack"]){
    await click('[data-do=packKind][data-key='+kind+']');
    await find(".result-list:not([inert]) .catalog-result").waitFor();
    assert.equal(requests.at(-1).kind,kind);
    assert.equal(requests.at(-1).loader,undefined);
    assert.equal(requests.at(-1).version,kind==="modpack"?undefined:"1.21.1");
    assert.equal(await ui.locator(".filters .modpack-note").count(),kind==="modpack"?1:0);
    assert.equal(await ui.locator(".filters #catalog-target + .select-trigger").count(),kind==="modpack"?0:1);
   }
   offline=true;
   await click('[data-do=packKind][data-key=mod]');
   await find('[data-project="P7dR8mSH"]').waitFor();
   assert.match(await page.locator("#demo-label").textContent(),/Показаны примеры/);
   await click('[data-project="P7dR8mSH"] .result-title');
   await find("#bookmark").waitFor();
   assert.match(await find(".project-copy").textContent(),/Полное описание временно недоступно/);
   await close();
   offline=false;
   await find("#catalog-search").fill("Test Map");
   await find('[data-project="demo1234"][data-installed=true]').waitFor();
   assert.equal(requests.at(-1).q,"Test Map");
   assert.equal(await page.locator("#demo-label").textContent(),"Демо · Modrinth");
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
