const {chromium,launchOptions,uiServer}=require('./browser.cjs');
const assert=require('node:assert/strict');

async function check(browser,url,width,height,deviceScaleFactor){
 const page=await browser.newPage({viewport:{width,height},deviceScaleFactor,reducedMotion:'reduce'});
 page.setDefaultTimeout(5000);
 const errors=[];
 page.on('pageerror',error=>errors.push(String(error)));
 await page.addInitScript(()=>{
  const profiles=Array.from({length:28},(_,i)=>({id:'i'+i,name:i?'Сборка '+i:'Тихая долина',version:'1.21.1',loader:'fabric',edition:'1.21.1 · Fabric',installed:true,modCount:140}));
  const state={launcherUpdate:{current:'1.5.8',supported:true},profiles,selected:'i0',recent:['i0'],nickname:'Player',memory:4096,activity:{}};
  const files=['Загрузки','Мои файлы','Сборки'].map(name=>({name,path:name}));
  const data={file_places:files,file_browse:{path:'Загрузки',entries:files},snapshot:state,activity:{},versions:{loaders:{},versions:profiles.map((_,i)=>({id:'1.'+i,type:'release'}))},
   mods:Array.from({length:140},(_,i)=>({name:'Мод '+i,enabled:true,file:'mod'+i+'.jar',version:'1.0'}))};
  window.pywebview={api:{invoke:async (cmd,args)=>{
   if(cmd==='file_browse'&&args.path==='Мои файлы'){
    await new Promise(resolve=>window.finishBrowse=resolve);
    return {ok:false,error:'Папка недоступна'};
   }
   if(cmd==='search'){
    await new Promise(resolve=>window.finishSearch=resolve);
    return {ok:true,data:{hits:[{title:'Project',project_id:'project',description:'Mod'}],installed:[],total_hits:1}};
   }
   if(cmd==='appearance'){
    await new Promise(resolve=>window.finishAppearance=resolve);
    return {ok:true,data:{looks:[]}};
   }
   return {ok:true,data:data[cmd]||{}};
  }}};
 });
 await page.goto(url);
 const click=sel=>page.locator(sel).first().click();
 const rect=sel=>page.locator(sel).first().boundingBox();
 const stable=async(sel,before)=>{
  const after=await rect(sel);
  for(const key of ['x','y','width','height'])assert(Math.abs(before[key]-after[key])<1,JSON.stringify({sel,key,before,after}));
 };
 const main=page.locator('#main');
 await page.waitForSelector('.instance');
 assert(await main.evaluate(el=>el.scrollHeight>el.clientHeight));
 const banner=await rect('.feature');
 const footer=await rect('.lib-footer');
 assert.equal(footer.y+footer.height,height);
 assert((await rect('.window-controls button')).height<=28);
 assert((await rect('.chrome')).height<=52);
 await main.evaluate(el=>el.scrollTop=el.scrollHeight);
 await stable('.lib-footer',footer);
 assert(await main.evaluate(el=>el.querySelector('.instance:last-child').getBoundingClientRect().bottom<=el.getBoundingClientRect().bottom));
 await main.evaluate(el=>el.scrollTop=0);
 await click('.lib-actions [data-do=importBuild]');
 await page.waitForSelector('.picker-row');
 for(const selector of ['.picker-row','.picker-place']){
  assert(await page.locator(selector).evaluateAll(rows=>rows.length===3&&rows.every((r,i)=>{
   const box=r.getBoundingClientRect();
   return (!i||box.top-rows[i-1].getBoundingClientRect().bottom>=5)&&parseFloat(getComputedStyle(r).paddingInlineStart)>=12;
  })));
 }
 await click('.picker-row');
 const openFile=page.locator('#dialog button[type=submit]');
 assert(await openFile.isEnabled());
 await click('.picker-place[data-path="Мои файлы"]');
 await page.waitForFunction(()=>window.finishBrowse!==undefined);
 assert(await openFile.isDisabled(),'Cannot open a file from the previous directory while navigating');
 await page.evaluate(()=>window.finishBrowse());
 await page.getByText('Папка недоступна',{exact:true}).waitFor();
 assert(await openFile.isEnabled());
 assert.equal(await page.inputValue('#file-address'),'Загрузки');
 await page.keyboard.press('Escape');
 await stable('.feature',banner);
 await page.fill('#library-search','долина');
 await stable('.feature',banner);
 // One row must fit, including at the former frameless Windows client size.
 const originalTheme=await page.locator('html').getAttribute('data-theme');
 for(const theme of ['default','glass','inventory','inventory-glass']){
  await page.evaluate(theme=>{
   if(theme==='default')delete document.documentElement.dataset.theme;
   else document.documentElement.dataset.theme=theme;
   document.body.offsetHeight;
   return document.fonts.ready.then(()=>true);
  },theme);
  assert.equal(await main.evaluate(el=>el.scrollHeight-el.clientHeight),0,
   'Unnecessary library scroll at '+width+'x'+height+' in '+theme);
 }
 await page.evaluate(theme=>{
  if(theme)document.documentElement.dataset.theme=theme;
  else delete document.documentElement.dataset.theme;
 },originalTheme);
 await page.fill('#library-search','');
 await main.evaluate(el=>el.scrollTop=175);
 const library=await rect('.library-top');
 await page.fill('#library-search','нет совпадений');
 await stable('.library-top',library);
 await page.fill('#library-search','');
 await click('.instance-title');
 const hero=await rect('.instance-hero');
 const originalHero=await page.locator('.instance-hero').elementHandle();
 await click('[data-key=settings][data-do=tab]');
 await stable('.instance-hero',hero);
 await click('[data-key=content][data-do=tab]');
 await page.waitForSelector('.installed-result');
 await stable('.instance-hero',hero);
 assert(await originalHero.evaluate(el=>el.isConnected));
 await main.evaluate(el=>el.scrollTop=1650);
 const bar=await rect('.mods-controls');
 await page.fill('#mod-search','mod71.jar');
 await page.getByText('Мод 71',{exact:true}).waitFor();
 await stable('.mods-controls',bar);
 await page.fill('#mod-search','missing');
 await page.getByText('Моды не найдены',{exact:true}).waitFor();
 await stable('.mods-controls',bar);
 await main.focus();
 await page.keyboard.press('n');
 await click('#new-version + .select-trigger');
 const filter=await rect('.select-filter');
 await page.fill('.select-filter','1.27');
 await stable('.select-filter',filter);
 await page.keyboard.press('Enter');
 assert.equal(await page.inputValue('#new-version'),'1.27');
 assert.equal(await page.locator('.select-panel:popover-open').count(),0);
 const field=await rect('#new-name');
 await page.locator('.modal-body').evaluate(el=>{
  const filler=document.createElement('div');filler.style.height='900px';el.append(filler);
 });
 const withScroll=await rect('#new-name');
 assert.equal(field.x,withScroll.x);
 assert.equal(field.width,withScroll.width);
 assert(Math.abs(field.x-(await rect('.dialog-symbol')).x)<1);
 assert(await page.locator('.modal-body').evaluate(el=>el.scrollHeight>el.clientHeight&&el.clientWidth===el.scrollWidth));
 await page.keyboard.press('Escape');
 await click('#profile-button');
 await page.waitForSelector('#profile-menu:popover-open');
 assert.equal(await page.evaluate(()=>document.getAnimations().length),0);
 await page.keyboard.press('Escape');
 await page.emulateMedia({reducedMotion:'no-preference'});
 await page.evaluate(()=>{
  window.transitions=[];
  document.addEventListener('animationstart',e=>window.transitions.push(e.animationName));
  document.addEventListener('transitionrun',e=>window.transitions.push(e.target.id+'.'+e.propertyName));
 });
 await click('#profile-button');
 await page.waitForFunction(()=>window.transitions.includes('profile-menu.opacity'));
 await page.keyboard.press('Escape');
 await click('#utilities [data-do=settings]');
 await page.waitForFunction(()=>window.transitions.includes('page-in'));
 await click('#sections [data-do=home]');
 await page.waitForSelector('.feature');
 // Sample real animation frames with classic scrollbars, including the first paint.
 const frames=await page.evaluate(async()=>{
  const main=document.querySelector('#main'), samples=[];
  const trigger=document.querySelector('#library-sort + .select-trigger');
  trigger.click();
  const options=document.querySelector('.select-options');
  for(let i=0;i<16;i++){
   await new Promise(requestAnimationFrame);
   samples.push([options.scrollHeight-options.clientHeight,options.scrollWidth-options.clientWidth,
    main.scrollTop,main.clientWidth,options.getBoundingClientRect().top]);
  }
  return samples;
 });
 assert(frames.every(frame=>frame[0]===0&&frame[1]===0&&frame[2]===0&&String(frame)===String(frames[0])),JSON.stringify(frames));
 await page.keyboard.press('Escape');
 await click('#sections [data-do=discover]');
 await page.waitForFunction(()=>window.finishSearch!==undefined);
 await page.getByRole('button',{name:'Отменить поиск'}).waitFor();
 const search=await rect('#catalog-search');
 await page.evaluate(()=>window.finishSearch());
 await page.waitForSelector('.catalog-result');
 await stable('#catalog-search',search);
 await click('[data-do=search]');
 await page.getByRole('button',{name:'Отменить поиск'}).waitFor();
 assert(await page.locator('.catalog-result').evaluate(el=>Boolean(el.closest('[inert]'))));
 await page.evaluate(()=>window.finishSearch());
 await page.locator('#catalog-results .pending').waitFor({state:'detached'});
 await click('#sections [data-do=skins]');
 await page.waitForFunction(()=>window.finishAppearance!==undefined);
 const heading=await page.locator('.skin-page h1').elementHandle();
 await page.evaluate(()=>window.finishAppearance());
 await page.waitForSelector('.skin-layout');
 assert(await heading.evaluate(el=>el.isConnected));
 assert.deepEqual(errors,[]);
 await page.close();
 console.log('Stable library, tabs, pinned search, dialog, dropdown, motion and reduced motion',width,height,deviceScaleFactor);
}

(async()=>{
 const server=uiServer();
 const browser=await chromium.launch({...launchOptions,ignoreDefaultArgs:['--hide-scrollbars']});
 try{
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  for(const size of [[860,600,1.5],[1264,761,1],[1280,800,1.25],[1920,1080,1]])
   await check(browser,'http://127.0.0.1:'+server.address().port,...size);
 }finally{await browser.close();server.close();}
})().catch(err=>{console.error(err);process.exitCode=1;});
