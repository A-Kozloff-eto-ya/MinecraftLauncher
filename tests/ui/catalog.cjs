const {chromium,launchOptions,uiServer}=require('./browser.cjs');
const assert=require('node:assert/strict');
const server=uiServer();
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch(launchOptions);
 try{
  const page=await browser.newPage({viewport:{width:860,height:600}});
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on('pageerror',error=>errors.push(String(error)));
  await page.addInitScript(()=>{
   const profiles=['fabric','vanilla','forge'].map((loader,i)=>({id:String(i),loader,name:'Сборка '+i,edition:'1.21 · '+loader,version:'1.21'}));
   const snapshot={profiles,selected:'0',recent:['2'],nickname:'Tester',memory:4096,activity:{}};
   window.requests=[];window.cancelled=[];
   const installed=new Map();
   const key=({kind,identifier})=>kind+'-'+identifier;
   window.pywebview={api:{invoke:async(cmd,args)=>{
    const ok=data=>({ok:true,data});
    if(cmd==='pack_plan'||cmd==='install'){
     if(window.holdPlan)await new Promise(resolve=>window.finishPlan=resolve);
     if(window.alreadyInstalled)return ok({existing:true,installed:cmd==='install'?[args.project]:'existing.zip'});
     return ok({title:'Проверка',label:'Скачать',token:JSON.stringify({kind:'mod',...args})});
    }
    if(cmd==='commit'){
     const plan=JSON.parse(args.token);
     if(window.holdCommit)await new Promise(resolve=>window.finishCommit=resolve);
     if(window.cancelCommit)return {ok:false,cancelled:true,error:'Отменено'};
     const ids=[...(installed.get(key(plan))||[]),plan.project];
     if(plan.kind==='mod')ids.push('mod1','mod21');
     installed.set(key(plan),ids);
     return ok(plan.kind==='mod'?{installed:ids,modCount:4}:{installed:'test.zip'});
    }
    if(cmd==='cancel')window.discarded=JSON.parse(args.token);
    if(cmd==='cancel_search')window.cancelled.push(args.request);
    if(cmd==='project')return ok({title:'Project',project_type:'shader',body:'[Modrinth](./guide)'});
    if(cmd!=='search')return ok(cmd==='snapshot'?snapshot:{});
    window.requests.push(args);
    const {kind,query,offset}=args;
    const ids=installed.get(key(args))||[];
    if(window.holdPage&&offset)await new Promise(resolve=>window.finishPage=resolve);
    if(query==='slow')await new Promise(resolve=>window.release=resolve);
    if(window.failOnce){window.failOnce=false;return {ok:false,error:'api.modrinth.com unavailable'};}
    const hits=Array.from({length:offset?2:20},(_,i)=>({project_id:kind+(i+offset),title:kind+' '+(i+offset),description:'Test Modrinth'}));
    return ok({hits,installed:ids,total_hits:22});
   }}};
  });
  const click=selector=>page.locator(selector).first().click();
  const tab=kind=>click('[data-do=packKind][data-key='+kind+']');
  const ready=kind=>page.locator('[data-project="'+kind+'0"]').waitFor();
  const checkCover=async kind=>{
   const hero=page.locator('.catalog-hero');
   await hero.evaluate(async(el,kind)=>{
    const url=new URL('catalog/'+kind+'.webp',document.baseURI).href;
    if(!getComputedStyle(el,'::after').backgroundImage.includes(url))throw Error('Wrong cover for '+kind);
    const image=new Image();
    image.src=url;
    await image.decode();
    const header=el.getBoundingClientRect();
    for(const button of el.querySelectorAll('.catalog-tab')){
     const rect=button.getBoundingClientRect();
     if(rect.left<header.left||rect.right>header.right||rect.top<header.top||rect.bottom>header.bottom)
      throw Error('Clipped catalog tab for '+kind);
    }
   },kind);
  };
  const last=()=>page.evaluate(()=>window.requests.at(-1));
  await page.goto('http://127.0.0.1:'+server.address().port);
  await click('#sections [data-do=discover]');
  await ready('mod');
  await checkCover('mod');
  assert.equal(await page.locator('#catalog-target option').count(),2);
  await click('#catalog-target + button');
  await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter');
  assert.equal((await last()).identifier,'2');
  await tab('modpack');await ready('modpack');
  await checkCover('modpack');
  assert.equal(await page.locator('#catalog-target').count(),0);
  assert.equal((await last()).identifier,undefined);
  await page.fill('#catalog-search','slow');await page.keyboard.press('Enter');
  await page.waitForFunction(()=>window.release!==undefined);
  const slow=await last();
  await tab('shader');await ready('shader');
  await checkCover('shader');
  assert.equal((await last()).identifier,'2');
  assert(await page.evaluate(id=>window.cancelled.includes(id),slow.request));
  await page.evaluate(()=>window.release());
  await click('#catalog-target + button');
  await page.getByRole('option',{name:/Сборка 1/}).click();
  assert.equal((await last()).identifier,'1');
  await click('#catalog-category + button');
  await page.fill('.catalog-select:popover-open .select-filter','Тени');
  await page.keyboard.press('ArrowDown');await page.keyboard.press('Enter');
  assert.equal((await last()).category,'shadows');
  await click('.catalog-result [data-do=project]');
  await page.getByText('Карточка шейдера',{exact:true}).waitFor();
  assert.doesNotMatch(await page.locator('#dialog').innerText(),/modrinth/i);
  assert.equal(await page.locator('.project-copy a').getAttribute('href'),'https://modrinth.com/shader/guide');
  await page.keyboard.press('Escape');
  await tab('resourcepack');await ready('resourcepack');
  await checkCover('resourcepack');
  assert.equal((await last()).category,'');
  await page.fill('#catalog-search','texture');
  await page.waitForFunction(()=>window.requests.at(-1).query==='texture');
  assert.equal((await last()).sort,'relevance');
  await click('#catalog-sort + button');
  await page.getByRole('option',{name:'По загрузкам'}).click();
  assert.equal((await last()).sort,'downloads');
  await page.evaluate(()=>{window.failOnce=true;const el=document.querySelector('#catalog-results');el.scrollTop=el.scrollHeight;});
  await page.locator('.catalog-tail [data-do=more]').waitFor();
  assert.doesNotMatch(await page.locator('#catalog-results').innerText(),/modrinth/i);
  await click('.catalog-tail [data-do=more]');
  await page.getByText('Показано 22 из 22').waitFor();
  assert.equal(await page.locator('.catalog-result').count(),22);
  assert.deepEqual(await page.evaluate(()=>window.requests.slice(-2).map(x=>x.offset)),[20,20]);
  await tab('shader');await ready('shader');
  assert.equal((await last()).category,'shadows');
  assert.equal((await last()).query,'');
  const card=id=>page.locator('[data-project="'+id+'"]');
  const install=async id=>{
   await card(id).getByRole('button',{name:'Установить',exact:true}).click();
   await click('#dialog button[type=submit]');
  };
  const checkInstalled=async id=>{
   await card(id).getByRole('button',{name:'Установлен',exact:true,disabled:true}).waitFor({state:'attached'});
   assert.equal(await card(id).getAttribute('data-installed'),'true');
  };
  const target=async i=>{
   await click('#catalog-target + button');
   await page.getByRole('option',{name:'Сборка '+i}).click();
  };
  await page.evaluate(()=>window.holdPlan=true);
  await click('[data-project="shader0"] [data-do=packPlan]');
  await page.waitForFunction(()=>window.finishPlan!==undefined);
  await target(2);await ready('shader');
  await page.evaluate(()=>{window.finishPlan();window.holdPlan=false;});
  await page.waitForFunction(()=>window.discarded?.identifier==='1');
  assert.equal(await page.locator('#dialog').isVisible(),false);
  await target(1);await ready('shader');
  await install('shader0');await checkInstalled('shader0');
  await page.evaluate(()=>window.holdCommit=true);
  await install('shader1');
  await card('shader1').getByRole('button',{name:'Установка…',disabled:true}).waitFor();
  await target(2);await ready('shader');
  await page.evaluate(()=>{window.finishCommit();window.holdCommit=false;});
  await card('shader1').locator('[data-do=packPlan]').waitFor();
  assert.equal(await card('shader0').getAttribute('data-installed'),'false');
  await target(1);await checkInstalled('shader0');await checkInstalled('shader1');
  await tab('resourcepack');await ready('resourcepack');
  await page.evaluate(()=>window.cancelCommit=true);
  await install('resourcepack0');
  await page.getByText('Отменено',{exact:true}).waitFor();
  await page.evaluate(()=>window.cancelCommit=false);
  await install('resourcepack0');await checkInstalled('resourcepack0');
  await tab('mod');await ready('mod');
  await page.evaluate(()=>{
   window.holdPage=true;
   const root=document.querySelector('#catalog-results');root.scrollTop=root.scrollHeight;
  });
  await page.waitForFunction(()=>window.finishPage!==undefined);
  await install('mod0');await checkInstalled('mod0');await checkInstalled('mod1');
  await page.evaluate(()=>window.finishPage());
  await checkInstalled('mod21');await checkInstalled('mod0');await checkInstalled('mod1');
  await click('#catalog-visibility + button');
  await page.getByRole('option',{name:'Скрыть установленные'}).click();
  await card('mod2').waitFor();
  assert(await card('mod0').isHidden());
  assert(await card('mod1').isHidden());
  await click('#sections [data-do=home]');
  assert.match(await page.locator('.feature .edition').textContent(),/4 мода/);
  await click('.instance-title[data-key="0"]');
  await click('#sections [data-do=discover]');
  await ready('mod');
  assert.equal((await last()).identifier,'0');
  assert.equal(await card('mod0').getAttribute('data-installed'),'false');
  await page.evaluate(()=>window.alreadyInstalled=true);
  await click('[data-project="mod0"] [data-do=install]');
  await card('mod0').waitFor({state:'hidden'});
  await tab('shader');await ready('shader');
  assert.equal((await last()).identifier,'0');
  await click('[data-project="shader0"] [data-do=packPlan]');
  await checkInstalled('shader0');
  assert.deepEqual(errors,[]);
  console.log('Catalog installation status, targets, dependencies, filters, late responses, cancellation, retry and links OK');
 }finally{await browser.close();server.close();}
})().catch(err=>{server.close();console.error(err);process.exitCode=1;});
